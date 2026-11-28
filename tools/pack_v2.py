#!/usr/bin/env python3
"""Pack a sweet (SM7150) UniXNU boot image in the stock Android boot v2 layout.

The stock sweet boot image is header v2 with the device tree in its own
section *after* the ramdisk:

    [header 1660 B, padded to 4096]
    [kernel]                     gzip(firmware volume)
    [ramdisk]                    the ESP FAT volume
    [second]                     empty
    [recovery_dtbo]              empty
    [dtb section 971132 B]       QCDT table: 9 FDT blobs, ABL picks one

The dtb section is copied verbatim from the stock image so the bootloader sees
exactly the table form it shipped with. `dtb_addr` in the header is the load
address, not a file offset.

    ./pack_v2.py --fd F11_UEFI.fd --stock stock-boot.img \
                 --esp small-esp.img -o sweet-v2.img
"""
import argparse
import gzip
import hashlib
import struct
from pathlib import Path

PAGE = 4096
HEADER = 1660          # sizeof(boot_img_hdr_v2)


def align(n: int, page: int = PAGE) -> int:
    return (n + page - 1) // page * page


def read_dtb_section(stock: bytes) -> tuple[bytes, int, int]:
    """The whole dtb section, plus its declared load address and page."""
    page = struct.unpack_from('<I', stock, 36)[0]
    rec_sz, = struct.unpack_from('<I', stock, 1632)
    dtb_sz, = struct.unpack_from('<I', stock, 1648)
    dtb_addr, = struct.unpack_from('<Q', stock, 1652)
    ks, = struct.unpack_from('<I', stock, 8)
    rs, = struct.unpack_from('<I', stock, 16)
    off = page + align(ks, page) + align(rs, page)
    if rec_sz:
        off += align(rec_sz, page)
    return stock[off:off + dtb_sz], dtb_addr, page


def _msm_id(tree: bytes) -> str:
    """Root qcom,msm-id as the bootloader prints it, for the log line."""
    try:
        _, offs, offstr = struct.unpack_from('>III', tree, 4)
        sb, st = tree[offs:offstr], tree[offstr:]
        p, depth = 0, 0
        while p + 12 <= len(sb):
            tok, = struct.unpack_from('>I', sb, p)
            if tok == 1:
                p = (sb.index(b'\x00', p + 4) + 4) & ~3
                depth += 1
            elif tok == 2:
                p += 4
                depth -= 1
            elif tok == 3:
                ln, no = struct.unpack_from('>II', sb, p + 4)
                name = st[no:st.index(b'\x00', no)].decode('utf-8', 'replace')
                if depth == 1 and name == 'qcom,msm-id':
                    return '0x%x' % struct.unpack_from('>I', sb, p + 12)[0]
                p += 12 + ((ln + 3) & ~3)
            elif tok == 4:
                p += 4
            else:
                break
    except Exception:
        pass
    return '?'


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--fd', required=True, type=Path, help='firmware volume (F11_UEFI.fd)')
    ap.add_argument('--stock', required=True, type=Path,
                    help='the stock boot.img this device came with; its dtb section and '
                         'geometry are reused')
    ap.add_argument('--esp', required=True, type=Path, help='ESP FAT volume for the ramdisk')
    ap.add_argument('-o', '--output', required=True, type=Path)
    ap.add_argument('--size', type=lambda s: int(s, 0), default=0x4000000,
                    help='pad the image to this size (default 0x4000000 = the stock size)')
    ap.add_argument('--cmdline', default=None, help='override the stock cmdline')
    args = ap.parse_args()

    stock = args.stock.read_bytes()
    if stock[:8] != b'ANDROID!':
        raise SystemExit('stock: not an Android boot image')
    version, = struct.unpack_from('<I', stock, 40)
    if version != 2:
        raise SystemExit(f'stock: header v{version}, this packer handles v2')

    dtb, dtb_addr, page = read_dtb_section(stock)
    if dtb[:4] != b'\xd0\x0d\xfe\xed':
        raise SystemExit('stock: dtb section does not start with an FDT header')
    # The section is a QCDT table: FDT blobs packed back to back (not page
    # aligned), each declaring its own totalsize.
    blobs, off, ids = 0, 0, []
    while off + 8 <= len(dtb) and dtb[off:off + 4] == b'\xd0\x0d\xfe\xed':
        total, = struct.unpack_from('>I', dtb, off + 4)
        if total == 0 or off + total > len(dtb):
            break
        ids.append(_msm_id(dtb[off:off + total]))
        blobs += 1
        off += total
    print(f'dtb section {len(dtb)} bytes, {blobs} FDT blob(s), load address 0x{dtb_addr:x}')
    print(f'  msm-ids: {", ".join(ids)}')
    if off != len(dtb):
        print(f'  note: {len(dtb) - off} trailing bytes after the last blob')

    fw = args.fd.read_bytes()
    if fw[56:60] != b'ARMd':
        raise SystemExit('fd: no ARM64 image header at offset 56')
    esp = args.esp.read_bytes()
    bare = esp[0x36:0x3E] if esp[0x36:0x3E].startswith(b'FAT') else esp[0x52:0x5A]
    if not bare.startswith(b'FAT'):
        raise SystemExit('esp: not a FAT boot sector')

    kernel = gzip.compress(fw, mtime=0)
    print(f'kernel  {len(kernel)} bytes = gzip({len(fw)})')
    print(f'ramdisk {len(esp)} bytes ({bare.decode(errors="replace").strip()})')

    # Geometry from the stock image so ABL finds every part where it expects it.
    (_, kernel_addr, _, ramdisk_addr, _, second_addr, tags) = struct.unpack_from('<7I', stock, 8)
    os_version, = struct.unpack_from('<I', stock, 44)

    header = bytearray(HEADER)
    header[0:8] = b'ANDROID!'
    struct.pack_into('<10I', header, 8,
                     len(kernel), kernel_addr,
                     len(esp), ramdisk_addr,
                     0, second_addr,
                     tags, page, 2, os_version)
    name = stock[48:64]
    header[48:64] = name
    if args.cmdline is None:
        stock_cmd = stock[64:576].split(b'\x00')[0]
        header[64:64 + len(stock_cmd)] = stock_cmd
    else:
        cmd = args.cmdline.encode()[:511]
        header[64:64 + len(cmd)] = cmd
    struct.pack_into('<I', header, 1632, 0)          # recovery_dtbo_size
    struct.pack_into('<Q', header, 1636, 0)          # recovery_dtbo_offset
    struct.pack_into('<I', header, 1644, HEADER)     # header_size
    struct.pack_into('<I', header, 1648, len(dtb))   # dtb_size
    struct.pack_into('<Q', header, 1652, dtb_addr)   # dtb load address

    digest = hashlib.sha1()
    for blob in (kernel, esp):
        digest.update(blob)
        digest.update(struct.pack('<I', len(blob)))
    header[576:596] = digest.digest()

    image = bytearray()
    image += bytes(header) + b'\x00' * (page - HEADER)
    image += kernel + b'\x00' * (align(len(kernel)) - len(kernel))
    image += esp + b'\x00' * (align(len(esp)) - len(esp))
    image += dtb + b'\x00' * (align(len(dtb)) - len(dtb))
    if args.size and len(image) < args.size:
        image += b'\x00' * (args.size - len(image))
    args.output.write_bytes(bytes(image))

    # Re-parse the result: every offset after the kernel moves with its size.
    out = args.output.read_bytes()
    ks, = struct.unpack_from('<I', out, 8)
    rs, = struct.unpack_from('<I', out, 16)
    ds, = struct.unpack_from('<I', out, 1648)
    da, = struct.unpack_from('<Q', out, 1652)
    assert out[:8] == b'ANDROID!'
    assert struct.unpack_from('<I', out, 40)[0] == 2
    k_off = page
    r_off = k_off + align(ks)
    d_off = r_off + align(rs)
    assert out[k_off:k_off + ks] == kernel, 'kernel mismatch'
    assert out[r_off:r_off + rs] == esp, 'ramdisk mismatch'
    assert out[d_off:d_off + ds] == dtb, 'dtb mismatch'
    assert len(out) == (args.size or len(image))

    print(f'\nwrote {args.output} ({len(out)} bytes = 0x{len(out):x})')
    print(f'  kernel  @0x{k_off:x}  {ks} B')
    print(f'  ramdisk @0x{r_off:x}  0x{rs:x} B')
    print(f'  dtb     @0x{d_off:x}  0x{ds:x} B (load 0x{da:x})')
    print(f'  sha256 {hashlib.sha256(out).hexdigest()}')
    print('  re-parsed: kernel, ramdisk and dtb all round-trip')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
