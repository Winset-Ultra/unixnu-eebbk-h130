/** @file
  Declarations for the Mu-named libfdt wrappers in Library/MuFdtCompat.
  Project Mu renames these from libfdt's originals; this header lets UniXNU's
  sources compile unchanged on a tianocore edk2 tree.
**/
#ifndef MU_FDT_COMPAT_H_
#define MU_FDT_COMPAT_H_

#include <Uefi.h>

CONST VOID *
EFIAPI
FdtGetProp (
  IN  CONST VOID   *Fdt,
  IN  INT32        NodeOffset,
  IN  CONST CHAR8  *Name,
  OUT INT32        *Length
  );

INT32
EFIAPI
FdtPathOffset (
  IN CONST VOID   *Fdt,
  IN CONST CHAR8  *Path
  );

INT32
EFIAPI
FdtDelProp (
  IN VOID         *Fdt,
  IN INT32        NodeOffset,
  IN CONST CHAR8  *Name
  );

INT32
EFIAPI
FdtDelNode (
  IN VOID   *Fdt,
  IN INT32  NodeOffset
  );

INT32
EFIAPI
FdtOverlayApply (
  IN VOID        *Fdt,
  IN CONST VOID  *FdtOverlay
  );

INT32
EFIAPI
FdtOpenInto (
  IN  CONST VOID  *Fdt,
  OUT VOID        *Buf,
  IN  INT32       BufSize
  );

INT32
EFIAPI
FdtPack (
  IN VOID  *Fdt
  );

INT32
EFIAPI
FdtSize (
  IN CONST VOID  *Fdt
  );

CONST CHAR8 *
EFIAPI
FdtStrerror (
  IN INT32  ErrVal
  );

#endif
