# UniXNU 启动项

UniXNU 的菜单来自 **payload** FAT 卷里的 `\EFI\UniXNU\unixnu.toml`。而
`scripts/unixnu/payload.py` 每次 `./unixnu build payload` 都会重写这个文件，
所以手工加进去的东西下次构建就没了。这里有两个绕开办法：

1. `entries.example.toml` + `bootmenu.py`：把启动项合并进已经生成的
   `payload.img`。仓库里的东西不动，也就不会被覆盖。
2. 直接改那个文件，如果你更愿意手动编辑卷。

## 哪些东西能做启动项

| `type` | 启动什么 | 用来做 |
| --- | --- | --- |
| `xnu` | 通过加载器协议启动 Darwin 内核 | iPadOS / macOS |
| `efi` | 卷上任意 EFI 程序（`path`） | 另一个 bootloader、Linux 的 EFI stub、EFI Shell |
| `linux` | 带 EFI stub 的 Linux 内核 | `bzImage` + `dtb` |
| `action` | 不启动任何东西，只复位/关机/退出/打开 Tools | 回安卓、重启、关机 |

`path` 相对于 `\EFI\UniXNU`（`Config.c` 的 MakePath），所以
`"Payloads/BOOTAA64.EFI"` 指的是 `\EFI\UniXNU\Payloads\BOOTAA64.EFI`。

**安卓不是 UEFI 载荷** —— 原厂 ABL 从 `boot` 分区启动它，没有
`type = "android"` 这种东西。"回安卓"这一项是个 `action`，具体用哪个取决于
UniXNU 是怎么被拉起来的：

| UniXNU 怎么跑的 | 安卓项该写 | 为什么 |
| --- | --- | --- |
| `fastboot boot boot.img`（RAM，一次性） | `action = "reset"` | 活动槽里还是安卓，冷复位就起它 |
| 刷到**非**活动槽 | `action = "reset"` | 同上，ABL 启动活动槽 |
| 刷到**活动**槽 | 得先切槽 | 复位会回到 UniXNU；UniXNU 不写槽位元数据（misc/bootctrl） |
| `exit` | 只在 BDS 真有下一个选项时可用 | `exit` 回的是固件启动管理器，不是内核 |

因为 UniXNUDxe 把自己插在 `BootOrder` 首位，除非还有别的启动项，
`exit` 一般会被弹回 UniXNU。**可靠地到达安卓的是 `reset`** ——
这也意味着内置的 **Restart** 条目干的是同一件事，两行只差个标签。
删掉一个，免得菜单里 "Android" 和 "Restart" 效果一样：

```sh
python3 tools/bootmenu.py -i payload.img --drop reset --entries entries.example.toml --write
```

## 用法

```sh
# 现在里面有什么
python3 tools/bootmenu.py -i payload.img

# 看会怎么改（预演，不写入）
python3 tools/bootmenu.py -i payload.img --entries entries.example.toml

# 写入，并把结果渲染出来
python3 tools/bootmenu.py -i payload.img --entries entries.example.toml --write \
              --preview menu.png --select 1

# 其它参数
python3 tools/bootmenu.py -i payload.img --drop other            # 删掉一个条目
python3 tools/bootmenu.py -i payload.img --default android --timeout 10 --write
python3 tools/bootmenu.py -i payload.img --preview m.png --size 2400x1080   # 横屏面板
```

## 这个工具查什么

检查项对照的是 `Config.c`、`Toml.c`、`Ui.c` 真正会拒绝的规则，所以固件会在
手机上拒绝或在屏幕上画错的东西，在这里就能先报出来：

- `type` 只能是 `efi` / `linux` / `action` / `xnu`；`action` 只能是
  `reset` / `shutdown` / `exit` / `tools`；除 `action` 外都必须有 `path`。
- `confirm_titles` 和 `confirm_args` 必须等长、非空，且和 `confirm` 一起出现。
- 非法的 TOML 转义直接报错（`Toml.c` 会因为一个坏转义拒绝整个文件）——
  路径里写 `\\` 或用正斜杠。
- `efi`/`linux`/`xnu` 的 `path` 不在卷上会警告：启动时会卡在 `LoadImage`。
- 非 ASCII 标题会警告：内置 8×19 点阵字体会画成 `?`。
- 条目数超过 `Ui.c` 的 VisibleRows（按面板分辨率算）会警告：**菜单不能滚动**，
  第 N+1 个往后能被上下键选中，但什么都不画。1080×2400 带注入摘要放 5 个，
  不带放 6 个；2400×1080 放 5 个；1600×2176 放 2 个。

## 预览

`preview_menu.py` 是把固件自己的绘制代码转写过来的（`Ui.c` 的几何、`Font.c`
的点阵、`Logo.c` 的光栅器、配色常量），不是画个示意图。`oc-like` 主题
**没有**转写——它的卡片来自 `UiOcLike.c`——所以 `--theme oc-like` 只是复用
默认几何。

## 启动前先问一句

给条目加上 `confirm`，菜单就会先显示问题再启动，默认选中 Cancel，
而且倒计时完全跳过它：

```toml
[[entry]]
id = "android"
title = "Android"
type = "action"
action = "reset"
confirm = "Leave UniXNU and boot Android?"
```

## 不重新构建就换 ramdisk

UniXNU 的 `boot.img` 是 kernel 字段放 `gzip(BootShim + 固件卷) + 设备树`，
ramdisk 字段放 payload FAT 卷。所以改菜单既不需要工具链也不需要
`./unixnu bootimg`：保留 kernel 字段，只换 ramdisk。

```sh
python3 tools/bootimg_edit.py info    boot.img                   # 看里面是什么
python3 tools/bootimg_edit.py dtb     boot.img -o device.dtb     # 复用验证过的 DTB
python3 tools/bootimg_edit.py ramdisk boot.img payload.img -o boot-new.img
```

`ramdisk` 会重新解析自己的输出并断言 kernel 字段逐字节相同，所以 BootShim、
固件卷和追加的设备树不会意外被改。支持 header v0（UniXNU 用的）和 v3/v4；
v1/v2 带独立的 recovery ramdisk，直接拒绝而不是猜。

要改固件或 DTB 时，完整重建仍是参考路径：

```sh
./unixnu build payload
./unixnu bootimg --uefi ../uefi-<device> --dtb device.dtb --ramdisk payload.img
```

## 预览需要 UniXNU 源码

`preview_menu.py` 是去 UniXNU 源码里解析 `Font.c`、`LogoShape.h` 和配色常量，
而不是把副本放在仓库里：

```sh
git clone --depth 1 https://github.com/UniXNU/UniXNU.git
export UNIXNU_LIB=$PWD/UniXNU/package/UniXNUPkg/Library/UniXNULib
```

不设这个变量时默认找 `<repo>/UniXNU/package/UniXNUPkg/Library/UniXNULib`；
都没有时会直接打印上面的 clone/export 提示并退出，而不是抛异常。
