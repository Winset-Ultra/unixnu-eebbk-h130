/** @file
  Project Mu renamed a few libfdt wrappers that UniXNU calls by their Mu names.
  tianocore's BaseFdtLib exports the same functionality under different names,
  so map one to the other instead of touching UniXNU's sources.
**/
#include <Uefi.h>
#include <Library/BaseLib.h>
#include <Library/FdtLib.h>
#include <libfdt.h>

CONST VOID *
EFIAPI
FdtGetProp (
  IN  CONST VOID   *Fdt,
  IN  INT32        NodeOffset,
  IN  CONST CHAR8  *Name,
  OUT INT32        *Length
  )
{
  return fdt_getprop (Fdt, NodeOffset, Name, Length);
}

INT32
EFIAPI
FdtPathOffset (
  IN CONST VOID   *Fdt,
  IN CONST CHAR8  *Path
  )
{
  return fdt_path_offset (Fdt, Path);
}

INT32
EFIAPI
FdtDelProp (
  IN VOID         *Fdt,
  IN INT32        NodeOffset,
  IN CONST CHAR8  *Name
  )
{
  return fdt_delprop (Fdt, NodeOffset, Name);
}

INT32
EFIAPI
FdtDelNode (
  IN VOID   *Fdt,
  IN INT32  NodeOffset
  )
{
  return fdt_del_node (Fdt, NodeOffset);
}

INT32
EFIAPI
FdtOverlayApply (
  IN VOID        *Fdt,
  IN CONST VOID  *FdtOverlay
  )
{
  return fdt_overlay_apply (Fdt, (VOID *)FdtOverlay);
}

INT32
EFIAPI
FdtOpenInto (
  IN  CONST VOID  *Fdt,
  OUT VOID        *Buf,
  IN  INT32       BufSize
  )
{
  return fdt_open_into (Fdt, Buf, BufSize);
}

INT32
EFIAPI
FdtPack (
  IN VOID  *Fdt
  )
{
  return fdt_pack (Fdt);
}

INT32
EFIAPI
FdtSize (
  IN CONST VOID  *Fdt
  )
{
  return fdt_totalsize (Fdt);
}

CONST CHAR8 *
EFIAPI
FdtStrerror (
  IN INT32  ErrVal
  )
{
  return fdt_strerror (ErrVal);
}
