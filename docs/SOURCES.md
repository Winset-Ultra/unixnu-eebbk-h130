# 源代码与改动清单

所有文件按用途分组，路径相对仓库根目录。

（构建产物未入库，见 `.gitignore`。）

## 一、可复用工具（通用，不限于 sweet）

| 文件 | 行数 | 作用 |
| --- | --- | --- |
| `tools/preview_menu.py` | 370 | 按 UniXNU 固件的绘制代码（`Ui.c` 几何、`Font.c` 位图字模、`Logo.c` 光栅器、配色常量）重绘菜单 |
| `tools/bootmenu.py` | 478 | 改 FAT 镜像里 `\EFI\UniXNU\unixnu.toml` 的启动项，校验规则对照 `Config.c`/`Toml.c`/`Ui.c`，可出预览 |
| `tools/bootimg_edit.py` | 300+ | 解析/改写 Android boot image（v0/v2），支持换 ramdisk、抽 dtb、查结构 |
| `tools/entries.example.toml` | 30 | 启动项示例 |
| `tools/README.md` | 112 | 上述工具的用法 |

## 二、sweet 平台专用

| 文件 | 作用 |
| --- | --- |
| `tools/pack_v2.py` | **v2 打包器**：复用原厂 boot.img 的 dtb 段和全部几何参数，把固件 + ESP 打成 boot 镜像 |
| `（构建产物，未入库）sweet-v2.img` | 最终镜像（1600×2176 竖屏） |
| `（自备）原厂 boot.img` | 原厂镜像，dtb 段来源 + 救砖 |
| `（构建产物）F11_UEFI.fd` | 编译出的 UEFI 固件卷 |
| `assets/UniXNU.efi` | 编译出的启动管理器 |
| `（构建产物）small-esp.img` | 4 MiB FAT12 ESP |
| `docs/build-sweet.md` | 构建记录、逐字段对比、验证项、风险 |

## 三、对上游的修改（补丁）

我改了两个上游仓库才编出来。全部补丁在 `patches/`：

| 文件 | 目标 | 改动 |
| --- | --- | --- |
| `patches/0003-sweet-framebuffer-1600x2176.patch` | `sm7150-sweet-uefi` 的 `F11/sweet.dsc` | 帧缓冲 1080×2400 → **1600×2176** |
| `patches/0001-edk2-build-thread-shim.patch` | `edk2` 的 `BaseTools/.../build/build.py` | 用 `queue`/`threading` 替换 `multiprocessing` |
| `patches/0002-edk2-autogen-worker-thread.patch` | `edk2` 的 `BaseTools/.../AutoGen/AutoGenWorker.py` | worker 改线程，不覆盖 `os.environ` 和 `gFdfParser` |
| `patches/unixnupkg/MuFdtCompat.{c,h,inf}` | **新增**给 `UniXNUPkg` | 9 个 Mu 命名的 libfdt 封装 |
| `patches/unixnupkg/WIRING.md` | 接线说明 | dec/dsc/inf 各改哪几行 |

## 四、为什么改这些

### 1. 分辨率（这是花屏的原因）

`SimpleFbDxe.c:211` 从三个 PCD 建 GOP，**不单独给 stride**：

```c
UINT32 MipiFrameBufferAddr   = FixedPcdGet32(PcdMipiFrameBufferAddress);
UINT32 MipiFrameBufferWidth  = FixedPcdGet32(PcdMipiFrameBufferWidth);
UINT32 MipiFrameBufferHeight = FixedPcdGet32(PcdMipiFrameBufferHeight);
```

原值 1080×2400 是 Redmi Note 10 Pro 的。你的真机面板原生是
`1600x2176x60x245222`（读自 `/sys/class/drm/card0-DSI-1/modes`）。宽写小了 →
每行像素数与面板不符 → 整行错位 → 花屏。

地址 `0x9c000000` 不用改，和 DTB 的 `cont_splash_region@9c000000` 一致；
该区保留 23 MiB，而 1600×2176×4 = 13.3 MiB，够用。

### 2. edk2 构建（这台机器没有 POSIX 信号量）

`/dev/shm` 是空 tmpfs，`sem_open()` 返回 ENOENT，`multiprocessing.Queue` 直接抛
`FileNotFoundError`。proot 里也挂不了新的 tmpfs（`mount` 返回 EPERM）。edk2 只拿这些
原语传日志和护一个文件，换成线程等价物即可。

`AutoGenWorker` 还要额外两处：
- 不覆盖 `os.environ`（线程共享父进程环境，改成 str 会破坏 `subprocess`）
- 不覆盖 `gFdfParser`（pipe 里 pickle 过的那份不是可用的解析器，GenFds 会崩）

### 3. FdtLib 名字差异

UniXNU 调 `FdtGetProp`/`FdtPack`/`FdtPathOffset` 等 Project Mu 命名，tianocore 的
`BaseFdtLib` 导出的是 `FdtGetProperty` 等另一套。写 9 个一行转发函数即可，**产品代码零改动**。

## 五、复现步骤

```sh
# 1. 取源码
git clone --recurse-submodules https://github.com/zeroninevibedslop/sm7150-sweet-uefi
#    再补 edk2 缺的子模块：brotli / libfdt / openssl / oniguruma / berkeley-softfloat-3
#    SimpleInit 的 freetype 要用钉住的那个 commit：
#    git -C F11/Library/SimpleInit/libs/freetype fetch --depth 1 \
#        https://github.com/freetype/freetype.git 6a2b3e4007e794bfc6c91030d0ed987f925164a8

# 2. 打补丁
git -C . apply patches/0003-sweet-framebuffer-1600x2176.patch
git -C edk2 apply ../patches/0001-edk2-build-thread-shim.patch
git -C edk2 apply ../patches/0002-edk2-autogen-worker-thread.patch

# 3. 编固件
export WORKSPACE=$PWD EDK_TOOLS_PATH=$PWD/edk2/BaseTools CONF_PATH=$PWD/edk2/Conf
export PACKAGES_PATH="$PWD/edk2:$PWD/edk2-platforms:$PWD/F11/Library/SimpleInit:$PWD"
export GCC5_AARCH64_PREFIX=aarch64-linux-gnu- PYTHON_COMMAND=python3
export PYTHONPATH=$PWD/edk2/BaseTools/Source/Python
export PATH=$EDK_TOOLS_PATH/BinWrappers/PosixLike:$EDK_TOOLS_PATH/Source/C/bin:$PATH
make -C edk2/BaseTools/Source/C -j4
bash F11/Library/SimpleInit/scripts/gen-rootfs-source.sh \
     "$PWD/F11/Library/SimpleInit" "$PWD/F11/Library/SimpleInit/build"
python3 edk2/BaseTools/Source/Python/build/build.py \
        -a AARCH64 -t GCC5 -p F11/sweet.dsc -n 4
# 产物：Build/F11/DEBUG_GCC5/FV/F11_UEFI.fd

# 4. 编 UniXNU.efi（要先按 patches/unixnupkg/WIRING.md 接好兼容层）
python3 edk2/BaseTools/Source/Python/build/build.py \
        -a AARCH64 -t GCC5 -p UniXNUPkg/UniXNUPkg.dsc \
        -m UniXNUPkg/Application/UniXNU/UniXNU.inf

# 5. 打镜像
cd <repo>/out
python3 pack_v2.py --fd F11_UEFI.fd --stock stock-boot.img \
                   --esp small-esp.img -o sweet-v2.img
```

## 六、踩过的坑（按出现顺序）

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `multiprocessing` 抛 `FileNotFoundError` | 无 POSIX 信号量 | 换 `queue`/`threading` |
| `ModuleNotFoundError: AutoGen` | 未设 `PYTHONPATH` | 指向 `BaseTools/Source/Python` |
| `brotli/.../constants.h` 缺失 | edk2 子模块未初始化 | `git submodule update --init` |
| `libs/freetype/include` 缺失 | SimpleInit 子模块是 gitlab 地址 | 从 GitHub 镜像按钉住 commit 取 |
| `hvf_driver_class` / `ft_sdf_renderer_class` 未定义 | freetype 版本太新 | 检出钉住的 `6a2b3e4`（2.10.4） |
| `build/rootfs.c` 缺失 | 需先跑 `gen-rootfs-source.sh` | 先跑脚本 |
| `str object has no attribute decode` | worker 覆盖了 `os.environ` | 不覆盖 |
| `'bool' object has no attribute CycleReferenceCheck` | worker 覆盖了 `gFdfParser` | 不覆盖 |
| `Uefi.h: No such file`（编 UniXNU 时） | 头文件路径生成成 `/edk2/...` | 在 `/edk2` 建符号链接 |
| `GccBase.lds` 找不到 | 路径成 `/Scripts/...` | 在 `/Scripts` 建符号链接 |
| `gFdtTableGuid` 未定义 | tianocore 里在 EmbeddedPkg | INF 加 `EmbeddedPkg.dec` |
| `undefined FdtGetProp` 等 9 个 | Mu 命名 | MuFdtCompat 兼容层 |
| `undefined __stack_chk_guard` / `memcpy` | GCC5 内建引用 | 补 BaseStackCheckLib + CompilerIntrinsicsLib |
| 刷入后直接进 fastboot | header v0，DTB 放错位置 | 改 v2 独立 dtb 段 |
| 能开机但花屏 | 帧缓冲 1080×2400 ≠ 面板 1600×2176 | 改 PCD |

## 七、观察到的上游问题（未改，供参考）

1. **`sm7150-sweet-uefi` 的 `sweet.dtb` 是 qrd 参考板树**（msm-id `0x16d`、board-id `0x2e`），
   不是真机树。真机是 `0x16e`/`0x22`。我用原厂 boot.img 的 dtb 段绕过了这个问题。
2. **`F11_UEFI.fd` 的 ARM64 header `image_size` 写死 2 MiB**，实际 4 MiB。
   若有 bootloader 按这个字段分配内存就会截断。本次没触发，但值得记。
3. **UniXNU 的 `Main.c:142`** 给带确认项的启动项分配 `BootCopy.Args` 后从不释放，
   取消/返回都会漏。
4. **UniXNU 菜单不能滚动**：`Ui.c` 里 `Index >= VisibleRows` 直接 return，
   但 Up/Down 仍能选中屏外条目，选中后完全不可见。
5. **`docs` 里的 `[boot_image_kernel] append_dtb`** 代码从未读取，写 `false` 无效。
