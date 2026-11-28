# UniXNU @ sweet (SM7150) —— 构建记录与工具

在 SM7150 平板上尝试启动 [UniXNU](https://github.com/UniXNU/UniXNU) 的过程记录，
以及在一个没法用 POSIX 信号量的环境里编译固件所需的补丁。

**当前状态：固件能起来、屏幕能亮，但菜单花屏，因为帧缓冲几何跟面板不匹配。
工作停在这里。**

与 UniXNU 官方项目无关。除了 `docs/build-sweet.md` 里明确写了"已验证"的部分，
这里没有做过真机验证。

## 目录内容

| 路径 | 内容 |
| --- | --- |
| `tools/pack_v2.py` | 按原厂 Android **v2** 布局打包启动镜像，复用原厂镜像的 dtb 段和全部几何参数 |
| `tools/bootmenu.py` | 改 payload FAT 镜像里的启动项，按 `Config.c`/`Toml.c`/`Ui.c` 的规则校验 |
| `tools/preview_menu.py` | 用固件自己的布局代码重绘菜单（不是示意图） |
| `tools/bootimg_edit.py` | 解析/改写 Android boot image（v0/v2）：查结构、换 ramdisk、抽 dtb |
| `patches/` | 上游修复：edk2 构建脚本、sweet 帧缓冲 PCD、UniXNU 的 FdtLib 兼容层 |
| `docs/build-sweet.md` | sweet 构建记录：布局、逐字段对比、风险 |
| `docs/SOURCES.md` | 改了哪些文件、为什么、复现步骤、以及一路踩过的坑 |

## 两个值得先看的结论

**1. 上游 sweet 固件里的 DTB 是参考板的树，不是手机树。**

`sm7150-sweet-uefi` 附带的 `sweet.dtb` 里 `qcom,msm-id = 0x16d`、
`qcom,board-id = 0x2e`（qrd）。而试的这台设备报的是 `0x16e` / `0x22`
（`sdmmagpiep-idp`）。把这棵树追加到 kernel 尾部打出来的镜像，
bootloader 直接拒绝——掉进 fastboot，屏幕连亮都不亮。

这里的解法是把**原厂镜像的整个 dtb 段**（一张含 10 个 blob 的 QCDT 表）
逐字节保留，让 bootloader 自己挑它认识的那一条。

**2. boot image 的 header 版本很关键。**

按 header v0 打包、把 DTB 追加在 kernel 字段后面，这台机器不接受。
原厂镜像是 header **v2**，设备树在 ramdisk 之后的独立段里。
`tools/pack_v2.py` 精确复现了这个布局；两个镜像因此只在 kernel 和 ramdisk
的内容上不同。

## 用打包器

```sh
python3 tools/pack_v2.py \
    --fd F11_UEFI.fd \
    --stock stock-boot.img \
    --esp small-esp.img \
    -o sweet-v2.img
```

它会重新解析自己的输出，断言 kernel、ramdisk、dtb 三者都逐字节回读一致。
`--size` 默认 `0x4000000`，即原厂镜像大小。

## 用菜单工具

```sh
# 看 payload 里现在有哪些启动项
python3 tools/bootmenu.py -i payload.img

# 加启动项（先预演）
python3 tools/bootmenu.py -i payload.img --entries tools/entries.example.toml
python3 tools/bootmenu.py -i payload.img --entries tools/entries.example.toml --write

# 按你面板的真实分辨率渲染固件会画出的菜单
python3 tools/bootmenu.py -i payload.img --preview menu.png --size 1600x2176
```

`bootmenu.py` 查的是固件会拒绝的东西：未知的 `type`/`action`、缺 `path`、
`confirm_titles`/`confirm_args` 长度不匹配、非法 TOML 转义（`Toml.c` 会因此
拒绝整个文件）、路径不在卷上、以及条目数超出 `Ui.c` 能画的行数。

`preview_menu.py` 是从 UniXNU 源码里读字模、logo 轮廓和配色，而不是带着副本，
所以它需要一份源码：

```sh
git clone --depth 1 https://github.com/UniXNU/UniXNU.git
export UNIXNU_LIB=$PWD/UniXNU/package/UniXNUPkg/Library/UniXNULib
```

没有的话会打印上面的指引并退出，而不是抛 traceback。

## 用补丁

完整流程见 `docs/SOURCES.md` 第五节。简版：

```sh
git clone --recurse-submodules https://github.com/zeroninevibedslop/sm7150-sweet-uefi
git -C sm7150-sweet-uefi apply ../patches/0003-sweet-framebuffer-1600x2176.patch
git -C sm7150-sweet-uefi/edk2 apply ../../patches/0001-edk2-build-thread-shim.patch
git -C sm7150-sweet-uefi/edk2 apply ../../patches/0002-edk2-autogen-worker-thread.patch
```

说明：`0001`/`0002` 的存在只是因为这次编译跑在 proot Android 容器里，
`/dev/shm` 不可用，`multiprocessing.Queue` 建不出来。在正常 Linux 主机上
不需要它们，直接编即可。

## 已知限制

- 帧缓冲几何写死在 `F11/sweet.dsc` 的三个 PCD 里。换面板就改这三个值；
  `SimpleFbDxe.c` 不单独设 stride，宽度错一点整个屏幕就花。
- 固件是按 Redmi Note 10 Pro 配的。显示初始化、按键、UFS 都是那块板的，
  不一定适用于你这台。
- `tools/preview_menu.py` 只转写了 `default` 主题；`oc-like` 来自
  `UiOcLike.c`，没有复现。

## 许可证

BSD-2-Clause-Patent，与 UniXNU 一致。见 `LICENSE`。
