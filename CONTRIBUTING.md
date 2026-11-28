# 给接手的人

这个仓库是一次未完成尝试的快照，不维护。

## 最有用的入手点

`docs/SOURCES.md` 第七节列了五个观察到但没修的上游问题，任一个都是合理的起点：

1. sweet 固件带的是参考板设备树，不是手机树。
2. ARM64 头的 `image_size` 写死 2 MiB，而固件卷实际 4 MiB。
3. `Main.c` 给带确认项的启动项拼的参数副本从不释放。
4. 菜单不能滚动；超出 `VisibleRows` 的条目能被选中但永远不画。
5. 文档里的 `[boot_image_kernel] append_dtb` 代码从未读取。

## 复现构建

`docs/SOURCES.md` 第五节有完整命令，包括一个不明显的前置：SimpleInit 的
freetype 子模块必须用钉住的 commit
`6a2b3e4007e794bfc6c91030d0ed987f925164a8`（2.10.4）。更新的 freetype
会链接失败，报 `undefined reference to 'hvf_driver_class'`。

## 代码风格

工具沿用它触碰的那些仓库的约定：类型标注、`pathlib`，除 Pillow（预览用）
和 mtools（FAT 镜像用）外没有依赖。校验器要保持诚实——它的意义就是在主机上
抓住固件会在设备上拒绝的东西。
