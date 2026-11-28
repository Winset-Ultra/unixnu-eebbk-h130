# sweet (SM7150) 启动镜像构建记录

按**原厂 boot.img 的 v2 布局**打包：设备树放在 ramdisk 之后的独立段里，
整个镜像补零到原厂文件大小。

（第一版按 header v0 打包、把设备树追加在 kernel 尾部，设备直接拒绝并掉进
fastboot。那条路废弃了；现在能用的是 `tools/pack_v2.py`。）

## 产物

| 文件 | 大小 | sha256 |
| --- | --- | --- |
| **`sweet-v2.img`** | 67,108,864 B（与原厂同尺寸），**1600×2176 竖屏** | `97cd19ed…e5e134c9` |
| `stock-boot.img` | 原厂镜像副本；dtb 段的来源 | — |
| `small-esp.img` | 4 MiB FAT12 ESP | — |
| `tools/pack_v2.py` | v2 打包器 | — |

这些都不在仓库里：它们是构建产物，而且原厂镜像带有设备专有数据。见 `.gitignore`。

## 布局

```
0x0000  header v2, 1660 B, 补零到 4096
0x1000  kernel   gzip(F11_UEFI.fd)         4,075,818 B
0x3e5000 ramdisk  FAT12 ESP (SWEETESP)     4,194,304 B
0x7e5000 dtb      QCDT 表，10 个 FDT blob     971,132 B   （加载地址 0x1f00000）
        补零到 0x4000000，即原厂文件大小
```

## 与原厂逐字段对比

| 字段 | 原厂 | 本版 | |
| --- | --- | --- | --- |
| header_version | 2 | 2 | OK |
| page_size | 4096 | 4096 | OK |
| kernel_addr | 0x8000 | 0x8000 | OK |
| ramdisk_addr | 0x1000000 | 0x1000000 | OK |
| second_addr | 0 | 0 | OK |
| tags_addr | 0x100 | 0x100 | OK |
| header_size | 1660 | 1660 | OK |
| dtb_addr | 0x1f00000 | 0x1f00000 | OK |
| cmdline | — | 原样保留 | OK |
| 文件大小 | 0x4000000 | 0x4000000 | OK |
| **dtb 段字节** | — | **完全相同** | OK |

只有 `kernel_size`、`ramdisk_size` 和两段内容不同，这正是要做的事。

## 为什么 dtb 段原样保留

这一段是 QCDT 表：十棵扁平设备树首尾相接，各自声明 `totalsize`，
bootloader 按 `qcom,msm-id` 和 `qcom,board-id` 从中挑一棵。
原样复制意味着 bootloader 看到的表跟它出厂时完全一致，会挑它认识的那条。

换成上游固件里那棵树不行：那个文件是参考板（`qrd`）的树，
bootloader 会直接拒绝整个镜像。见 `docs/SOURCES.md` 第七节。

## 帧缓冲几何

`SimpleFbDxe.c` 用三个 PCD 建 GOP，而且**不单独设置 stride**，
所以宽度跟面板对不上时每一行都会错位：

| PCD | 上游值 | 这里用的 | 取值来源 |
| --- | --- | --- | --- |
| `PcdMipiFrameBufferAddress` | 0x9c000000 | 0x9c000000 | 与 DTB 的 `cont_splash_region@9c000000` 一致 |
| `PcdMipiFrameBufferWidth` | 1080 | **1600** | `/sys/class/drm/card0-DSI-1/modes` |
| `PcdMipiFrameBufferHeight` | 2400 | **2176** | 同上 |

面板原生模式读出来是 `1600x2176x60x245222`，所以这里按面板方向直接用，
不做旋转。缓冲需要 1600×2176×4 = 13.3 MiB；DTB 在 `cont_splash_region`
保留了 23 MiB，够用。

编译后已确认：`AutoGen.h` 里是 `1600U` 和 `2176U`，
即 `SimpleFbDxe.obj` 编译时用的就是这两个值。

## 刷入

```sh
fastboot flash boot sweet-v2.img
fastboot reboot
```

手上备好 `stock-boot.img`，要回安卓就把它刷回去。

## 验证了什么

- 头部每个标量字段都与原厂镜像一致（见上表）。
- 文件大小与原厂相同。
- dtb 段逐字节相同。
- 解压 kernel 得到有效固件卷：偏移 56 是 `ARM\x64`，0x8000 处是 `_FVH`，
  `FvLength` 为 0x401000，头部校验和累加为零。
- ramdisk 是 FAT12、卷标 `SWEETESP`，正是 `InitrdBlockDxe.c:185` 在偏移 43
  比对的值。
- ESP 里有 `UniXNU.efi`、`unixnu.toml` 和空的 `Payloads/`。

## 没验证什么，以及停在哪一步

固件**能启动、能点亮屏幕**——几何问题正是这样暴露的。之后画面花屏，
没有人确认过在这台硬件上菜单是干净的。工作就停在这里。

其它未决问题：

1. 固件是按 Redmi Note 10 Pro 配的。显示初始化、按键、UFS 都是那块板的，
   不一定是这台平板的。
2. 刷到 `boot` 分区和 `fastboot boot` 行为不同：前者会让 bootloader 去读
   活动槽的 dtb 段，这也是 v2 布局修好了 v0 布局搞坏的东西的原因。
3. 如果改了几何之后画面还花，下一个怀疑对象是像素格式而不是分辨率：
   EDK2 按 32bpp BGRA 绘制，而这台平板 DTB 里写的是
   `qcom,mdss-dsi-bpp = 0x18`（24bpp）。
