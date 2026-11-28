#!/usr/bin/env python3
"""Replace the ramdisk of an Android boot image without touching the kernel field.

UniXNU ships as an ordinary Android boot image:

    kernel  = gzip(BootShim + UEFI firmware volume) + appended device tree
    ramdisk = the payload FAT volume (\\EFI\\UniXNU\\unixnu.toml lives here)

So swapping boot-menu entries needs no toolchain and no rebuild: keep the
kernel field byte for byte and write a new ramdisk. Everything that already
boots (BootShim, firmware, DTB, header offsets) stays identical.

    ./bootimg_edit.py info    boot.img
    ./bootimg_edit.py dtb     boot.img -o device.dtb
    ./bootimg_edit.py ramdisk boot.img payload.img -o new-boot.img

Supports header v0 (the shape UniXNU packs) and v3/v4. v1/v2 keep a separate
recovery ramdisk and are refused rather than guessed at.
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
import zlib
from pathlib import Path

MAGIC = b'ANDROID!'
VENDOR_BOOT_MAGIC = b'VNDRBOOT'


def align(value: int, page: int) -> int:
    return (value + page - 1) // page * page


class BootImage:
    def __init__(self, data: bytes):
        if data[:8] == VENDOR_BOOT_MAGIC:
            raise SystemExit('this is a vendor_boot image, not boot; UniXNU packs a boot image')
        if len(data) < 48 or data[:8] != MAGIC:
            raise SystemExit('not an Android boot image (magic is not ANDROID!)')
        self.data = data
        self.version = struct.unpack_from('<I', data, 40)[0]
        if self.version == 1:
            raise SystemExit('header v1 keeps a separate recovery ramdisk; '
                             'repack it with mkbootimg instead of this tool')
        self.recovery_dtbo_size = 0
        self.dtb_size = 0
        if self.version in (0, 2):
            (self.kernel_size, self.kernel_addr, self.ramdisk_size, self.ramdisk_addr,
             self.second_size, self.second_addr, self.tags_addr, self.page,
             self.header_version, self.os_version) = struct.unpack_from('<10I', data, 8)
            self.header_size = self.page
            if self.version == 2:
                self.recovery_dtbo_size, = struct.unpack_from('<I', data, 1632)
                self.dtb_size, = struct.unpack_from('<I', data, 1648)
            start = self.page
        else:
            (self.kernel_size, self.ramdisk_size, self.os_version,
             self.header_size) = struct.unpack_from('<4I', data, 8)
            self.second_size = 0
            self.kernel_addr = self.ramdisk_addr = self.tags_addr = 0
            self.page = 4096
            start = self.page * max(1, align(self.header_size, self.page) // self.page)
        if self.header_size > len(data):
            raise SystemExit('header size runs past the end of the file')
        self.kernel_start = start
        self.ramdisk_start = start + align(self.kernel_size, self.page)
        if self.ramdisk_start + self.ramdisk_size > len(data):
            raise SystemExit('ramdisk boundary runs past the end of the file')
        tail = self.ramdisk_start + align(self.ramdisk_size, self.page)
        self.second_offset = tail
        if self.second_size:
            tail += align(self.second_size, self.page)
        # v2 puts recovery_dtbo and dtb after the second stage; a bootloader reads
        # them by header offset, so their page alignment has to be preserved.
        self.recovery_dtbo_offset = tail
        if self.recovery_dtbo_size:
            tail += align(self.recovery_dtbo_size, self.page)
        self.dtb_offset = tail
        if self.dtb_size:
            tail += align(self.dtb_size, self.page)
        self.trailer = data[tail:]

    # -- inspection -------------------------------------------------------
    @property
    def kernel(self) -> bytes:
        return self.data[self.kernel_start:self.kernel_start + self.kernel_size]

    @property
    def ramdisk(self) -> bytes:
        return self.data[self.ramdisk_start:self.ramdisk_start + self.ramdisk_size]

    def kernel_parts(self):
        """gzip(BootShim + firmware volume) and the appended device tree."""
        try:
            decoder = zlib.decompressobj(31)
            combined = decoder.decompress(self.kernel, 256 << 20)
        except zlib.error as error:
            return None, None, f'kernel field is not gzip: {error}'
        if not decoder.eof:
            return None, None, 'kernel field gzip stream is truncated'
        dtb = decoder.unused_data
        return combined, dtb, None

    def describe(self) -> list[str]:
        lines = [f'header v{self.version}, page {self.page}, size {len(self.data)}']
        lines.append(f'kernel   {self.kernel_size} bytes at 0x{self.kernel_start:x}')
        lines.append(f'ramdisk  {self.ramdisk_size} bytes at 0x{self.ramdisk_start:x}')
        if self.second_size:
            lines.append(f'second   {self.second_size} bytes')
        if self.recovery_dtbo_size:
            lines.append(f'recovery dtbo {self.recovery_dtbo_size} bytes')
        if self.dtb_size:
            lines.append(f'dtb section   {self.dtb_size} bytes at 0x{self.dtb_offset:x}')
        combined, dtb, error = self.kernel_parts()
        if error:
            lines.append(f'kernel field: {error}')
        else:
            lines.append(f'kernel field: gzip -> {len(combined)} bytes')
            # 'ARM\x64' at offset 56 is the ARM64 Linux image header, which both a
            # stock kernel and BootShim carry. The firmware volume is what decides.
            if combined[56:60] == b'ARMd':
                header_addr, header_size = struct.unpack_from('<QQ', combined, 8)
                lines.append(f'  ARM64 image header: text_offset 0x{header_addr:x}, '
                             f'image_size 0x{header_size:x}')
            banner = combined.find(b'Linux version')
            if banner > 0:
                end = combined.find(b'\x00', banner)
                lines.append(f'  {combined[banner:end if end > 0 else banner + 96].decode("utf-8", "replace")}')
            if b'_FVH' in combined or b'BootShim' in combined:
                lines.append('  => BootShim + UEFI firmware volume (this is a UniXNU image)')
            else:
                lines.append('  no firmware volume and no BootShim')
                lines.append('  => a stock Linux kernel; this boot.img holds no UEFI')
            index = combined.find(b'_FVH', 192)
            if index > 40:
                lines.append(f'  firmware volume header at 0x{index - 40:x}')
            if dtb:
                ok = dtb[:4] == b'\xd0\x0d\xfe\xed' and struct.unpack_from('>I', dtb, 4)[0] == len(dtb)
                lines.append(f'  appended device tree: {len(dtb)} bytes, '
                             f'{"valid FDT" if ok else "NOT a valid FDT"}')
            else:
                lines.append('  appended device tree: none')
        rd = self.ramdisk
        if rd[:8] == b'UNXNFAT1':
            lines.append('ramdisk: UniXNU packed FAT payload (UNXNFAT1)')
        elif rd[:2] == b'\x1f\x8b':
            lines.append('ramdisk: gzip')
        elif rd[:4] in (b'\x28\xb5\x2f\xfd',):
            lines.append('ramdisk: zstd')
        elif len(rd) == 0:
            lines.append('ramdisk: empty')
        else:
            lines.append('ramdisk: raw (FAT payload or other)')
        return lines

    # -- editing ----------------------------------------------------------
    def with_ramdisk(self, ramdisk: bytes, compression: str = 'none') -> bytes:
        if compression == 'gzip':
            ramdisk = gzip_compress(ramdisk)
        page = self.page
        header = bytearray(self.data[:self.header_size])
        if self.version == 0:
            struct.pack_into('<I', header, 16, len(ramdisk))
        else:
            struct.pack_into('<I', header, 12, len(ramdisk))
        kernel = self.kernel
        # Layout: header, kernel, padding to page, ramdisk, padding, second, trailer.
        body = bytearray()
        body += kernel
        body += b'\x00' * (align(self.kernel_size, page) - self.kernel_size)
        body += ramdisk
        body += b'\x00' * (align(len(ramdisk), page) - len(ramdisk))
        second = self.data[self.second_offset:self.second_offset + self.second_size]
        if second:
            body += second
            body += b'\x00' * (align(len(second), page) - len(second))
        for size, offset in ((self.recovery_dtbo_size, self.recovery_dtbo_offset),
                             (self.dtb_size, self.dtb_offset)):
            if size:
                section = self.data[offset:offset + size]
                body += section
                body += b'\x00' * (align(len(section), page) - len(section))
        # v0 carries a SHA-1 (20 bytes) of the payload parts at offset 576; a
        # stale digest is a needless risk on a bootloader that checks it.
        if self.version == 0 and len(header) >= 596:
            header[576:596] = payload_sha1(kernel, ramdisk, second)
        return bytes(header) + bytes(body) + self.trailer


def payload_sha1(kernel: bytes, ramdisk: bytes, second: bytes) -> bytes:
    digest = hashlib.sha1()
    for blob in (kernel, ramdisk, second):
        digest.update(blob)
        digest.update(struct.pack('<I', len(blob)))
    return digest.digest()


def gzip_compress(data: bytes) -> bytes:
    import gzip as gz
    return gz.compress(data, mtime=0)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('action', choices=('info', 'dtb', 'ramdisk'))
    ap.add_argument('image', type=Path)
    ap.add_argument('payload', type=Path, nargs='?',
                    help='for "ramdisk": the new payload volume')
    ap.add_argument('-o', '--output', type=Path)
    args = ap.parse_args()

    if not args.image.is_file():
        raise SystemExit(f'no such file: {args.image}')
    boot = BootImage(args.image.read_bytes())

    if args.action == 'info':
        print('\n'.join(boot.describe()))
        return 0

    if args.action == 'dtb':
        combined, dtb, error = boot.kernel_parts()
        if error:
            raise SystemExit(error)
        if not dtb:
            raise SystemExit('no appended device tree in the kernel field')
        if dtb[:4] != b'\xd0\x0d\xfe\xed' or struct.unpack_from('>I', dtb, 4)[0] != len(dtb):
            raise SystemExit('the appended blob is not a valid FDT')
        out = args.output or Path('device.dtb')
        out.write_bytes(dtb)
        print(f'wrote {out} ({len(dtb)} bytes, sha256 {hashlib.sha256(dtb).hexdigest()})')
        return 0

    if not args.payload or not args.payload.is_file():
        raise SystemExit('usage: bootimg_edit.py ramdisk boot.img payload.img -o out.img')
    new_ramdisk = args.payload.read_bytes()
    out = args.output or Path('boot-new.img')
    if out.resolve() == args.image.resolve():
        raise SystemExit('refusing to overwrite the input image; pass -o')
    image = boot.with_ramdisk(new_ramdisk)
    out.write_bytes(image)
    print(f'wrote {out} ({len(image)} bytes)')
    print(f'  kernel field unchanged ({boot.kernel_size} bytes)')
    print(f'  ramdisk {boot.ramdisk_size} -> {len(new_ramdisk)} bytes')
    # Re-parse the result: a size change moves every following offset.
    check = BootImage(image)
    assert check.kernel == boot.kernel, 'kernel field changed'
    assert check.ramdisk == new_ramdisk, 'ramdisk did not round-trip'
    print('  re-parsed: kernel identical, ramdisk identical')
    return 0


if __name__ == '__main__':
    sys.exit(main())
