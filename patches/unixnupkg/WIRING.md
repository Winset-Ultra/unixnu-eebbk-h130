# 把 MuFdtCompat 接进 UniXNUPkg

`MuFdtCompat.h` 提供 Project Mu 命名、tianocore edk2 里不存在的 9 个 libfdt 封装：

FdtGetProp / FdtPathOffset / FdtDelProp / FdtDelNode / FdtOverlayApply /
FdtOpenInto / FdtPack / FdtSize / FdtStrerror

## 1. 放文件

```
UniXNUPkg/Include/Library/MuFdtCompat.h
UniXNUPkg/Library/MuFdtCompat/MuFdtCompat.c
UniXNUPkg/Library/MuFdtCompat/MuFdtCompat.inf
```

## 2. UniXNUPkg.dec — 注册头文件

```ini
[LibraryClasses]
  MuFdtCompat|Include/Library/MuFdtCompat.h
```

## 3. UniXNUPkg.dsc — 注册实例 + 补两个 tianocore 侧缺的库

```ini
[LibraryClasses]
  FdtLib|MdePkg/Library/BaseFdtLib/BaseFdtLib.inf
  MuFdtCompat|UniXNUPkg/Library/MuFdtCompat/MuFdtCompat.inf
  NULL|MdePkg/Library/BaseStackCheckLib/BaseStackCheckLib.inf
  NULL|ArmPkg/Library/CompilerIntrinsicsLib/CompilerIntrinsicsLib.inf

[Packages]
  ArmPkg/ArmPkg.dec
```

## 4. UniXNULib.inf — 依赖它

```ini
[Packages]
  MdePkg/MdePkg.dec
  EmbeddedPkg/EmbeddedPkg.dec      # gFdtTableGuid 在这里
  UniXNUPkg/UniXNUPkg.dec

[LibraryClasses]
  MuFdtCompat
  ...
```

## 5. Internal.h — 让源码看到声明

```c
#include <Library/MuFdtCompat.h>
```

## 为什么需要这些

- **EmbeddedPkg**：`gFdtTableGuid` 只在 `EmbeddedPkg.dec` 里定义，Mu 版 edk2 可能合进了
  MdePkg，tianocore 没有。
- **BaseStackCheckLib / CompilerIntrinsicsLib**：GCC5 工具链会生成
  `__stack_chk_guard`、`memcpy` 等引用，tianocore 的 UniXNUPkg.dsc 没映射，链接会失败。
- **MuFdtCompat**：见上，纯函数名映射，不改 UniXNU 源码。
