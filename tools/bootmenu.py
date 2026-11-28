#!/usr/bin/env python3
"""Edit the UniXNU boot-menu entries inside a payload.img, then render a preview.

The payload is the FAT volume UniXNU reads `\\EFI\\UniXNU\\unixnu.toml` from. This
tool replaces or appends `[[entry]]` blocks in that file without touching
anything else, validates them against the rules UniXNULib's Config.c enforces,
and draws the menu with the same geometry the firmware uses.

  ./bootmenu.py show    payload.img
  ./bootmenu.py apply   payload.img entries.toml
  ./bootmenu.py preview payload.img --out menu.png

`entries.toml` uses the configuration's own entry syntax, so a block can be
copied straight out of the documentation:

  [[entry]]
  id = "android"
  title = "Android"
  type = "action"
  action = "exit"
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import preview_menu as pm  # noqa: E402  (same-dir renderer, transcribed from Ui.c)

CONFIG = '::/EFI/UniXNU/unixnu.toml'

# Config.c AddEntry: these are the only accepted values.
TYPES = {'efi', 'linux', 'action', 'xnu'}
ACTIONS = {'reset', 'shutdown', 'exit', 'tools'}

# UniXNULib/Ui.c: glyph 8x19, card = text + footer text + 2*pad, gap = scale*3.
GH, GW = 19, 8


# --------------------------------------------------------------------- mtools
def mtools(*args, capture=True):
    # MTOOLS_SKIP_CHECK tolerates the volume label and FAT variants the firmware
    # itself accepts; TZ keeps timestamps out of the comparison.
    import os
    env = dict(os.environ, MTOOLS_SKIP_CHECK='1', TZ='UTC')
    cmd = ['mcopy' if args[0] == 'copy' else 'mtype', *args[1:]]
    res = subprocess.run(cmd, capture_output=capture, text=True, env=env)
    if res.returncode != 0:
        raise SystemExit(f'{cmd[0]} failed: {res.stderr.strip()}')
    return res.stdout


def image_has(image: Path, rel: str) -> bool:
    """Whether a path an entry points at exists on the volume.

    Paths in unixnu.toml are relative to \\EFI\\UniXNU (Config.c MakePath), so
    "Payloads/kernel.macho" means \\EFI\\UniXNU\\Payloads\\kernel.macho.
    """
    import os
    if rel.lower().startswith('fv:'):
        return True
    path = '::/EFI/UniXNU/' + rel.replace('\\', '/').lstrip('/')
    res = subprocess.run(['mdir', '-i', str(image), '-b', path], capture_output=True, text=True,
                         env={**os.environ, 'MTOOLS_SKIP_CHECK': '1', 'TZ': 'UTC'})
    return res.returncode == 0


def read_config(image: Path) -> str:
    if not image.is_file():
        raise SystemExit(f'no such image: {image}')
    env = {**__import__('os').environ, 'MTOOLS_SKIP_CHECK': '1', 'TZ': 'UTC'}
    probe = subprocess.run(['mdir', '-i', str(image), '-b', CONFIG], capture_output=True,
                           text=True, env=env)
    if probe.returncode != 0:
        raise SystemExit(
            f"{image} has no \\EFI\\UniXNU\\unixnu.toml.\n"
            f"The payload is the FAT volume unixnu.toml lives on; build it with "
            f"'./unixnu build payload' (out/<device>/<os_profile>/<config>/payload/payload.img), "
            f"or point -i at a copy of the volume you extracted from a boot image.")
    return mtools('read', '-i', str(image), CONFIG)


def write_config(image: Path, text: str) -> None:
    with tempfile.NamedTemporaryFile('w', suffix='.toml', delete=False, newline='\n') as fh:
        fh.write(text)
        tmp = Path(fh.name)
    try:
        env_ok = subprocess.run(
            ['mcopy', '-o', '-i', str(image), str(tmp), CONFIG],
            capture_output=True, text=True,
            env={**__import__('os').environ, 'MTOOLS_SKIP_CHECK': '1', 'TZ': 'UTC'})
        if env_ok.returncode != 0:
            raise SystemExit(f'mcopy failed: {env_ok.stderr.strip()}')
    finally:
        tmp.unlink()


# ------------------------------------------------------------------ toml bits
def parse_entries(text: str):
    """Split the file into (preamble, [entry blocks]).

    A block is kept verbatim so anything this tool does not understand survives
    a round trip untouched.
    """
    lines = text.splitlines(keepends=True)
    blocks, current, preamble, seen_entry = [], None, [], False
    for line in lines:
        if re.match(r'\s*\[\[entry\]\]', line):
            seen_entry = True
            if current is not None:
                blocks.append(current)
            current = [line]
        elif re.match(r'\s*\[\[', line) or re.match(r'\s*\[[^[]', line):
            # Another table: [[entry.kext]], [ui], ... belongs to whatever it
            # follows. Attach to the current entry block when there is one.
            if current is not None:
                current.append(line)
            else:
                preamble.append(line)
        elif current is not None:
            current.append(line)
        else:
            preamble.append(line)
    if current is not None:
        blocks.append(current)
    # Comments after the last entry describe the file, not that entry: keep them
    # out of the block so they are not carried along with it.
    if blocks:
        while blocks[-1] and (not blocks[-1][-1].strip()
                              or blocks[-1][-1].lstrip().startswith('#')):
            blocks[-1].pop()
            if not blocks[-1]:
                blocks.pop()
                break
        if blocks and not blocks[-1][-1].endswith('\n'):
            blocks[-1][-1] += '\n'
    if not seen_entry:
        preamble = lines
    return ''.join(preamble), [''.join(b) for b in blocks]


def entry_fields(block: str) -> dict:
    """Top-level key = value pairs of one block, ignoring nested tables."""
    fields = {}
    for line in block.splitlines():
        if re.match(r'\s*\[\[entry\]\]\s*$', line):
            continue
        if re.match(r'\s*\[', line):
            break
        m = re.match(r'\s*([A-Za-z0-9_]+)\s*=\s*(.+?)\s*(#.*)?$', line)
        if not m:
            continue
        key, raw = m.group(1), m.group(2).strip()
        if raw.startswith('['):
            fields[key] = [unescape(v) for v in re.findall(r'"((?:[^"\\]|\\.)*)"', raw)]
        elif raw.startswith('"'):
            bad = []
            fields[key] = unescape(raw.strip('"'), bad)
            if bad:
                fields.setdefault('_bad_escapes', []).extend(f'{key}: {b}' for b in bad)
        elif raw.startswith("'"):
            fields[key] = raw.strip("'")   # TOML literal string: no escapes
        elif raw in ('true', 'false'):
            fields[key] = raw == 'true'
        else:
            fields[key] = raw
    return fields


def unescape(value: str, bad=None) -> str:
    """Toml.c ParseString: only these escapes exist, and an unknown one is a
    parse error rather than literal text."""
    out, i = [], 0
    while i < len(value):
        c = value[i]
        if c == '\\' and i + 1 < len(value):
            nxt = value[i + 1]
            mapping = {'n': '\n', 't': '\t', 'r': '\r', '\\': '\\', '"': '"'}
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
                continue
            if nxt in ('u', 'U'):
                width = 4 if nxt == 'u' else 8
                code = int(value[i + 2:i + 2 + width] or '0', 16)
                out.append(chr(code) if code < 0x80 else '?')
                i += 2 + width
                continue
            if bad is not None:
                bad.append('\\' + nxt)
            out.append(c)
            i += 1
            continue
        out.append(c)
        i += 1
    return ''.join(out)


# ------------------------------------------------------------------ validation
def validate(preamble: str, blocks, default_id=None, image=None):
    """Mirror the checks in Config.c so a bad file fails here, not on the phone."""
    errors, warnings = [], []
    entries, ids = [], []
    for index, block in enumerate(blocks):
        f = entry_fields(block)
        eid = f.get('id') or f'#{index + 1}'
        if f.get('enabled') is False:
            # Config.c AddEntry returns before adding a disabled entry, so it
            # never reaches the menu and must not be validated as if it did.
            continue
        for bad in f.pop('_bad_escapes', []):
            errors.append(f"entry '{eid}': {bad} is not a TOML escape (Toml.c refuses the whole "
                          f"file); use \\\\ for a backslash or forward slashes in paths")
        entries.append(f)
        if f.get('id'):
            if f['id'] in ids:
                errors.append(f"duplicate entry id '{f['id']}'")
            ids.append(f['id'])
        kind = f.get('type', 'efi')
        if kind not in TYPES:
            errors.append(f"entry '{eid}': unknown type '{kind}' (efi, linux, action, xnu)")
        if kind == 'action':
            if f.get('action') not in ACTIONS:
                errors.append(f"entry '{eid}': action must be one of {sorted(ACTIONS)}")
        elif 'path' not in f:
            errors.append(f"entry '{eid}': type '{kind}' needs 'path'")
        if 'confirm_titles' in f or 'confirm_args' in f:
            titles, extra = f.get('confirm_titles'), f.get('confirm_args')
            if not isinstance(titles, list) or not isinstance(extra, list):
                errors.append(f"entry '{eid}': confirm_titles and confirm_args must be arrays")
            elif len(titles) != len(extra) or not titles:
                errors.append(f"entry '{eid}': confirm_titles and confirm_args need equal, nonzero length")
            elif not f.get('confirm'):
                errors.append(f"entry '{eid}': confirm_titles needs 'confirm'")
        for key, value in f.items():
            values = value if isinstance(value, list) else [value]
            for item in values:
                if isinstance(item, str) and any(ord(c) > 0x7E for c in item):
                    warnings.append(f"entry '{eid}': '{key}' has non-ASCII text; the built-in "
                                    f"font draws it as '?'")

    if default_id and default_id not in ids:
        errors.append(f"[boot] default = '{default_id}' matches no entry; it falls back to the first")

    # Config.c: the countdown never boots an entry that asks for confirmation.
    for f in entries:
        if f.get('id') == default_id and f.get('confirm'):
            warnings.append(f"default entry '{default_id}' has confirm, so the countdown boots "
                            f"the first entry without it instead")

    for f in entries:
        kind = f.get('type', 'efi')
        path = f.get('path')
        if kind in ('efi', 'linux', 'xnu') and path and image is not None and not image_has(image, path):
            warnings.append(f"entry '{f.get('id')}': '{path}' is not on the volume, so the "
                            f"entry fails at LoadImage")

    if len(entries) > 9:
        warnings.append(f'{len(entries)} entries: the 1-9 keys only reach the first nine')
    return entries, errors, warnings


def capacity(width: int, height: int, theme: str = 'default', has_info=True, has_notice=False):
    """VisibleRows as Ui.c computes it: entries past it are drawn nowhere."""
    portrait = width * 1000 < 800 * height
    if theme == 'oc-like':
        return None  # UiOcLike.c has its own card budget; measure it on the panel.
    if portrait:
        scale = max(1, width // 270)
        ch = GH * scale
        fch = GH * max(1, scale - 1)
        status = 3 if has_notice else 2
        rows = (status + (1 if has_info or has_notice else 0)) * 2
        footer_top = height - height // 32 - rows * (fch + fch // 3)
        pad = ch // 2
        card = ch + fch + 2 * pad
        pitch = card + scale * 3
        list_bottom = footer_top - fch * 2
        top = height // 20
        margin = width // 12
        inner = width - 2 * margin
        # PortraitHeader with no logo: title (unless it is "UniXNU"), rule,
        # version, source.
        title_scale = scale
        header = (GH * title_scale + ch // 2) + (max(2, scale) + ch // 2) + (fch + fch // 3) + fch
        room = list_bottom - top - header - ch
        return max(1, room // pitch)
    scale = max(1, height // 540)
    ch = GH * scale
    cw = GW * scale
    y = height // 18
    logo = max(96, min(width, height) * 3 // 10)
    y += logo + ch // 2
    y += ch + ch // 2          # version | source line
    row = ch + ch // 2
    menu_top = y + ch
    footer_top = height - (3 + 2) * (ch + ch // 3)
    return max(1, (footer_top - menu_top) // row)


# --------------------------------------------------------------------- preview
def to_preview_entries(entries):
    out = []
    for f in entries:
        kind = f.get('type', 'efi')
        title = f.get('title') or f.get('id') or 'Untitled'
        out.append(pm.Entry(title, kind))
    return out


def render(entries, out: Path, select=0, width=1080, height=2400, timeout=5,
           theme='default', info='drivers 6 loaded / 0 failed    kits 2    acpi 1',
           notice=None, default_id=None):
    portrait = width * 1000 < 800 * height
    # Config.c: the countdown boots [boot] default, but never an entry that asks
    # for confirmation; the fallback is the first entry without one.
    index = next((i for i, e in enumerate(entries) if e.get('id') == default_id), 0)
    booting = next((e for e in entries[index:] + entries[:index] if not e.get('confirm')),
                   entries[0] if entries else None)
    countdown = (f"Booting {booting.get('title') or booting.get('id')} in {timeout} s"
                 if booting else 'Select an entry')
    hint = 'Up/Down: select    Enter: boot    1-9: boot entry    Esc: stop timer'
    cfg = {
        'title': 'UniXNU',
        'logo': True,
        'source': r'config: \EFI\UniXNU\unixnu.toml',
        'selected': select,
        'entries': to_preview_entries(entries),
    }
    if portrait:
        img = pm.render_portrait(cfg, [countdown, hint], note=notice, info=info,
                                 size=(width, height))
    else:
        img = pm.render_landscape(cfg, [countdown, hint], note=notice, info=info,
                                  size=(width, height))
    img.save(out)
    return out


# ------------------------------------------------------------------------ cli
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('-i', '--image', required=True, type=Path, help='payload.img (or any FAT image)')
    ap.add_argument('--entries', type=Path, help='TOML file with the [[entry]] blocks to merge')
    ap.add_argument('--drop', action='append', default=[], metavar='ID',
                    help='remove the entry with this id (repeatable)')
    ap.add_argument('--default', metavar='ID', help='set [boot] default')
    ap.add_argument('--timeout', type=int, help='set [boot] timeout')
    ap.add_argument('--write', action='store_true', help='commit the change to the image')
    ap.add_argument('--preview', type=Path, help='render the menu to this PNG')
    ap.add_argument('--size', default='1080x2400', help='panel for the preview (default 1080x2400)')
    ap.add_argument('--select', type=int, default=0, help='highlighted entry index for the preview')
    ap.add_argument('--theme', default='default', choices=('default', 'oc-like'))
    ap.add_argument('--no-info', action='store_true', help="preview without the injection summary")
    args = ap.parse_args()

    text = read_config(args.image)
    preamble, blocks = parse_entries(text)
    have = [entry_fields(b).get('id') for b in blocks]

    changed = False
    wanted = {}
    if args.entries:
        spec_preamble, spec_blocks = parse_entries(args.entries.read_text())
        for block in spec_blocks:
            fields = entry_fields(block)
            if not fields.get('id'):
                raise SystemExit(f"every [[entry]] in {args.entries} needs an id")
            if fields['id'] in wanted:
                raise SystemExit(f"duplicate id '{fields['id']}' in {args.entries}")
            wanted[fields['id']] = block
        # New entries go before the trailing actions, which the menu keeps at
        # the bottom (payload.py does the same), in the order given here.
        tail = len(blocks)
        while tail > 0 and entry_fields(blocks[tail - 1]).get('type') == 'action':
            tail -= 1
        for eid, block in wanted.items():
            if eid in have:
                blocks[have.index(eid)] = block
                print(f'replaced  {eid}')
            else:
                blocks.insert(tail, block)
                have.insert(tail, eid)
                print(f'added     {eid} at position {tail + 1}')
                tail += 1
            changed = True

    for eid in args.drop:
        if eid in have:
            idx = have.index(eid)
            blocks.pop(idx)
            have.pop(idx)
            print(f'dropped   {eid}')
            changed = True
        else:
            print(f'skip drop {eid}: not present')

    head = preamble
    if args.default:
        if re.search(r'^\s*default\s*=', head, re.M):
            head = re.sub(r'^\s*default\s*=\s*.*$', f'default = "{args.default}"', head, count=1, flags=re.M)
        else:
            # Put it in [boot], creating the table when the file has none.
            if re.search(r'^\s*\[boot\]', head, re.M):
                head = re.sub(r'^\s*\[boot\]\s*$', f'[boot]\ndefault = "{args.default}"', head,
                              count=1, flags=re.M)
            else:
                head = '[boot]\ndefault = "%s"\n' % args.default + head
        print(f'default = {args.default}')
        changed = True
    if args.timeout is not None:
        if re.search(r'^\s*timeout\s*=', head, re.M):
            head = re.sub(r'^\s*timeout\s*=\s*.*$', f'timeout = {args.timeout}', head, count=1, flags=re.M)
        elif re.search(r'^\s*\[boot\]', head, re.M):
            head = re.sub(r'^\s*\[boot\]\s*$', f'[boot]\ntimeout = {args.timeout}', head,
                          count=1, flags=re.M)
        else:
            head = f'[boot]\ntimeout = {args.timeout}\n' + head
        print(f'timeout = {args.timeout}')
        changed = True

    m = re.search(r'^\s*default\s*=\s*"?([A-Za-z0-9_.-]+)"?', head, re.M)
    default_id = m.group(1) if m else None
    entries, errors, warnings = validate(head, blocks, default_id, image=args.image)

    print(f'\n{len(entries)} entries in {args.image}:')
    for i, f in enumerate(entries, 1):
        kind = f.get('type', 'efi')
        extra = f.get('action') if kind == 'action' else f.get('path', '')
        flag = '  [confirm]' if f.get('confirm') else ''
        print(f'  {i}. {f.get("title") or f.get("id")!s:<24} {kind:<7} {extra}{flag}')
    if default_id:
        print(f'  default: {default_id}')

    w, h = (int(v) for v in args.size.lower().split('x'))
    cap = capacity(w, h, args.theme, has_info=not args.no_info)
    if cap is not None:
        print(f'\nvisible rows at {w}x{h} ({args.theme}): {cap}')
        if len(entries) > cap:
            warnings.append(
                f'{len(entries)} entries but only {cap} fit at {w}x{h}: Ui.c draws nothing past '
                f'VisibleRows and the menu never scrolls, so entry {cap + 1} onward can be selected '
                f'with Up/Down but is invisible')

    for e in errors:
        print(f'ERROR   {e}')
    for wn in warnings:
        print(f'warning {wn}')
    if errors:
        print('\nnothing written: the firmware would reject or misread this file')
        return 1

    if changed and args.write:
        write_config(args.image, head + ''.join(blocks))
        print(f'\nwrote {CONFIG} into {args.image}')
    elif changed:
        print('\n(dry run: pass --write to commit)')

    if args.preview and args.theme == 'oc-like':
        print('note: the preview renders the default theme; oc-like (UiOcLike.c) has its own '
              'font and card geometry and is not transcribed here')

    if args.preview:
        tm = re.search(r'^\s*timeout\s*=\s*(-?\d+)', head, re.M)
        rendered = render(entries, args.preview, select=args.select, width=w, height=h,
                          theme=args.theme, timeout=int(tm.group(1)) if tm else 5,
                          default_id=default_id,
                          info=None if args.no_info else
                          'drivers 6 loaded / 0 failed    kits 2    acpi 1')
        print(f'preview {rendered}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
