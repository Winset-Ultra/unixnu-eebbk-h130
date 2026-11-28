#!/usr/bin/env python3
"""Re-render UniXNU's boot menu from the repository's own layout code.

Fonts, colours and geometry are transcribed from
package/UniXNUPkg/Library/UniXNULib/{Ui.c,UiOcLike.c,Logo.c,Internal.h}, so the
output follows the firmware's arithmetic. It is a reconstruction, not a photo of
a device.
"""
import os
import re
import pathlib
from PIL import Image, ImageDraw

# Where the UniXNU sources to read glyphs, the logo and the colours from.
# Point UNIXNU_LIB at an existing checkout, or default to a sibling of this repo.
LIB = pathlib.Path(os.environ.get(
    'UNIXNU_LIB',
    pathlib.Path(__file__).resolve().parent.parent / 'UniXNU/package/UniXNUPkg/Library/UniXNULib'
))

# ---------------------------------------------------------------- constants
GW, GH = 8, 19          # UNIXNU_GLYPH_WIDTH / HEIGHT
STATUS_LINES = 3
PORTRAIT_STATUS_ROWS = 2
SS = 4                  # logo supersampling

BG = (0x0B, 0x0C, 0x0F)
TEXT = (0xF2, 0xF3, 0xF5)
DIM = (0x7C, 0x83, 0x8D)
ACCENT = (0x2A, 0x5B, 0xD7)
ROW = (0x17, 0x1A, 0x20)
ERROR = (0xFF, 0x8A, 0x80)
RULE = (0x26, 0x2A, 0x31)
MARKER = (0xFF, 0xFF, 0xFF)
BADGE = (0x26, 0x2A, 0x31)
BADGE_ON = (0x1B, 0x44, 0xA6)

# ---------------------------------------------------------------- glyph data
def _require_sources() -> pathlib.Path:
    """Fail early with a clear message when the UniXNU checkout is missing."""
    if not (LIB / 'Font.c').is_file():
        raise SystemExit(
            f'UniXNU sources not found at {LIB}\n'
            f'Set UNIXNU_LIB to <UniXNU checkout>/package/UniXNUPkg/Library/UniXNULib, e.g.\n'
            f'  git clone --depth 1 https://github.com/UniXNU/UniXNU.git\n'
            f'  export UNIXNU_LIB=$PWD/UniXNU/package/UniXNUPkg/Library/UniXNULib'
        )
    return LIB


def load_glyphs():
    text = (_require_sources() / 'Font.c').read_text()
    rows = re.findall(r'\{\s*((?:0x[0-9A-Fa-f]{2})(?:\s*,\s*0x[0-9A-Fa-f]{2}){18})\s*\}', text)
    assert len(rows) == 95, len(rows)
    glyphs = []
    for row in rows:
        vals = [int(v, 16) for v in re.findall(r'0x[0-9A-Fa-f]{2}', row)]
        assert len(vals) == GH
        glyphs.append(vals)
    return glyphs

GLYPHS = load_glyphs()


def load_logo():
    text = (_require_sources() / 'LogoShape.h').read_text()
    pts_block = text.split('mLogoPoints')[1].split('};')[0]
    pts = [(int(a), int(b)) for a, b in re.findall(r'\{\s*(-?\d+),\s*(-?\d+)\s*\}', pts_block)]
    strokes_block = text.split('mLogoStrokes')[1].split('};')[0]
    strokes = [(int(a), int(b), int(c)) for a, b, c in
               re.findall(r'\{\s*(\d+),\s*(\d+),\s*(\d+)\s*\}', strokes_block)]
    return pts, strokes

LOGO_PTS, LOGO_STROKES = load_logo()


def render_logo(size, bg):
    """Port of UniXNULogoRender: round-capped polylines, 4x4 supersampling."""
    sub = size * SS
    unit = sub
    cover = [[0] * size for _ in range(size)]
    for start, count, width in LOGO_STROKES:
        half = max(0.5 * unit / size, width * unit / 1000.0)  # FIX=1 unit == 1/size
        half = max(half, 0.5)
        for i in range(count):
            x0, y0 = LOGO_PTS[start + i]
            x1, y1 = LOGO_PTS[start + min(i + 1, count - 1)]
            bx = (x0 * unit / 1000.0, y0 * unit / 1000.0)
            ex = (x1 * unit / 1000.0, y1 * unit / 1000.0)
            left = max(0, int((min(bx[0], ex[0]) - half) / SS))
            right = min(size - 1, int((max(bx[0], ex[0]) + half) / SS))
            top = max(0, int((min(bx[1], ex[1]) - half) / SS))
            bottom = min(size - 1, int((max(bx[1], ex[1]) + half) / SS))
            dx, dy = ex[0] - bx[0], ex[1] - bx[1]
            ln = dx * dx + dy * dy
            for py in range(top, bottom + 1):
                for px in range(left, right + 1):
                    if cover[py][px] >= SS * SS:
                        continue
                    hits = 0
                    for sy in range(SS):
                        for sx in range(SS):
                            x = (px * SS + sx) * 1.0 + 0.5
                            y = (py * SS + sy) * 1.0 + 0.5
                            if ln == 0:
                                inside = (x - bx[0]) ** 2 + (y - bx[1]) ** 2 <= half * half
                            else:
                                t = ((x - bx[0]) * dx + (y - bx[1]) * dy) / ln
                                t = max(0.0, min(1.0, t))
                                cx, cy = bx[0] + dx * t, bx[1] + dy * t
                                inside = (x - cx) ** 2 + (y - cy) ** 2 <= half * half
                            if inside:
                                hits += 1
                    cover[py][px] = min(SS * SS, cover[py][px] + hits)
    img = Image.new('RGB', (size, size), bg)
    px = img.load()
    for y in range(size):
        for x in range(size):
            c = cover[y][x]
            if not c:
                continue
            inv = SS * SS - c
            px[x, y] = tuple((bg[i] * inv + 255 * c) // (SS * SS) for i in range(3))
    return img


# ---------------------------------------------------------------- primitives
class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = Image.new('RGB', (w, h), BG)
        self.d = ImageDraw.Draw(self.img)

    def fill(self, x, y, w, h, color):
        if x >= self.w or y >= self.h:
            return
        w = min(w, self.w - x)
        h = min(h, self.h - y)
        if w > 0 and h > 0:
            self.d.rectangle([x, y, x + w - 1, y + h - 1], fill=color)

    def glyph(self, ch, x, y, scale, color):
        code = ord(ch)
        idx = code - 0x20 if 0x20 <= code <= 0x7E else ord('?') - 0x20
        rows = GLYPHS[idx]
        for sy in range(GH):
            bits = rows[sy]
            for sx in range(GW):
                if bits & (0x80 >> sx):
                    self.fill(x + sx * scale, y + sy * scale, scale, scale, color)

    def text(self, x, y, s, scale, color, maxw=0):
        cw, ch = GW * scale, GH * scale
        if maxw and len(s) * cw > maxw:
            s = s[:maxw // cw]
        s = s[:max(0, (self.w - x) // cw)]
        for i, c in enumerate(s):
            self.glyph(c, x + i * cw, y, scale, color)
        return len(s) * cw


def fit_text(s, maxchars):
    if len(s) > maxchars:
        if maxchars > 3:
            return s[:maxchars - 3] + '...'
        return s[:maxchars]
    return s


def wrap_text(s, maxchars):
    maxchars = max(1, min(maxchars, 127))
    if len(s) <= maxchars:
        return fit_text(s, maxchars), ''
    cut = maxchars
    while cut > 0 and s[cut] != ' ':
        cut -= 1
    if cut == 0:
        cut = maxchars
    first = s[:cut]
    while cut < len(s) and s[cut] == ' ':
        cut += 1
    return first, fit_text(s[cut:], maxchars)


def centered(cv, left, width, y, s, scale, color):
    cw = GW * scale
    s = fit_text(s, width // cw)
    w = len(s) * cw
    cv.text(left + (width - w) // 2, y, s, scale, color)


def centered_full(cv, y, s, scale, color):
    w = min(len(s) * GW * scale, cv.w)
    cv.text((cv.w - w) // 2, y, s, scale, color)


# ---------------------------------------------------------------- entry model
class Entry:
    def __init__(self, title, kind):
        self.title, self.kind = title, kind


TAGS = {'xnu': 'xnu', 'linux': 'linux', 'efi': 'efi', 'action': 'action'}

SOURCE_LABEL = r'config: \EFI\UniXNU\unixnu.toml'
VERSION = '0.1.0'


def portrait_header(cv, cfg, draw, top, logo, scale, margin, fch, ch):
    inner = cv.w - 2 * margin
    y = top
    if logo > 0:
        if draw:
            img = render_logo(logo, BG)
            cv.img.paste(img, ((cv.w - logo) // 2, y))
        y += logo + ch
    if logo == 0 or cfg['title'] != 'UniXNU':
        title_scale = scale * 3 // 2 if len(cfg['title']) * GW * scale * 3 // 2 <= inner else scale
        if draw:
            centered(cv, margin, inner, y, cfg['title'], title_scale, TEXT)
        y += GH * title_scale + ch // 2
    rule = max(2, scale)
    y += rule + ch // 2
    if draw:
        centered(cv, margin, inner, y, f'version {VERSION}', fch_scale(scale), DIM)
    y += fch + fch // 3
    if draw:
        centered(cv, margin, inner, y, cfg['source'], fch_scale(scale), DIM)
    y += fch
    return y - top


def fch_scale(scale):
    return scale - 1 if scale > 1 else 1


def status_row(cv, row, text, color, scale, margin, footer_top):
    fs = fch_scale(scale)
    pitch = GH * fs + GH * fs // 3
    inner = cv.w - 2 * margin
    y = footer_top + row * pitch
    cv.fill(0, y, cv.w, PORTRAIT_STATUS_ROWS * pitch, BG)
    first, second = wrap_text(text, inner // (GW * fs))
    centered(cv, margin, inner, y, first, fs, color)
    if second:
        centered(cv, margin, inner, y + pitch, second, fs, color)


def render_portrait(cfg, lines, note=None, info=None, size=(1080, 2400), info_first=False):
    w, h = size
    cv = Canvas(w, h)
    scale = max(1, w // 270)
    margin = w // 12
    ch = GH * scale
    fch = GH * fch_scale(scale)
    inner = w - 2 * margin
    status_lines = STATUS_LINES if note else 2
    has_note = bool(note)
    footer_rows = (status_lines + (1 if has_note else 0) + (1 if info else 0)) * PORTRAIT_STATUS_ROWS
    footer_pitch = fch + fch // 3
    footer_top = h - h // 32 - footer_rows * footer_pitch
    cv.fill(0, 0, w, h, BG)
    cv.fill(margin, footer_top - fch, inner, max(1, scale // 2), RULE)

    pad = ch // 2
    card_h = ch + fch + 2 * pad
    pitch = card_h + scale * 3
    list_bottom = footer_top - fch * 2
    top = h // 20

    header_h = portrait_header(cv, cfg, False, 0, 0, scale, margin, fch, ch)
    max_rows = (list_bottom - top - header_h - ch) // pitch if list_bottom > top + header_h + ch else 0
    visible = min(len(cfg['entries']), max(max_rows, 1))
    menu_top = list_bottom - visible * pitch + scale * 3

    other = portrait_header(cv, cfg, False, 0, 1, scale, margin, fch, ch) - 1 - ch
    logo = 0
    free = menu_top - ch - top if menu_top > top + ch else 0
    if cfg['logo'] and free > other + ch * 2:
        logo = min(min(inner * 8 // 10, h // 4), free - other - ch * 2)
        if logo < 128:
            logo = 0
    header_h = portrait_header(cv, cfg, False, 0, logo, scale, margin, fch, ch)
    extra = (free - header_h) // 2 if free > header_h else 0
    portrait_header(cv, cfg, True, top + extra, logo, scale, margin, fch, ch)

    for index, entry in enumerate(cfg['entries'][:visible]):
        y = menu_top + index * pitch
        selected = index == cfg['selected']
        bg = ACCENT if selected else ROW
        cv.fill(margin, y, inner, card_h, bg)
        if selected:
            cv.fill(margin, y, scale * 2, card_h, MARKER)
        badge = ch * 3 // 2
        cv.fill(margin + pad, y + (card_h - badge) // 2, badge, badge, BADGE_ON if selected else BADGE)
        num = str(index + 1)
        digit_w = len(num) * GW * scale
        cv.text(margin + pad + (badge - min(digit_w, badge)) // 2,
                y + (card_h - ch) // 2, num, scale, TEXT)
        text_x = margin + pad + badge + pad
        text_w = margin + inner - pad - text_x
        title = fit_text(entry.title, text_w // (GW * scale))
        cv.text(text_x, y + pad, title, scale, TEXT)
        cv.text(text_x, y + card_h - pad - fch, TAGS[entry.kind], fch_scale(scale),
                TEXT if selected else DIM)

    row = status_lines * PORTRAIT_STATUS_ROWS
    if info_first:
        if note:
            status_row(cv, row, note, ERROR, scale, margin, footer_top)
            row += PORTRAIT_STATUS_ROWS
        if info:
            status_row(cv, row, info, DIM, scale, margin, footer_top)
    for line, text in enumerate(lines):
        if text is not None:
            status_row(cv, line * PORTRAIT_STATUS_ROWS, text, TEXT if line == 0 else DIM,
                       scale, margin, footer_top)
    if not info_first:
        row = status_lines * PORTRAIT_STATUS_ROWS
        if note:
            status_row(cv, row, note, ERROR, scale, margin, footer_top)
            row += PORTRAIT_STATUS_ROWS
        if info:
            status_row(cv, row, info, DIM, scale, margin, footer_top)
    return cv.img


def render_landscape(cfg, lines, note=None, info=None, size=(2400, 1080)):
    w, h = size
    cv = Canvas(w, h)
    scale = max(1, h // 540)
    ch = GH * scale
    cw = GW * scale
    fs = fch_scale(scale)
    cv.fill(0, 0, w, h, BG)

    y = h // 18
    if cfg['logo']:
        logo = max(96, min(w, h) * 3 // 10)
        img = render_logo(logo, BG)
        cv.img.paste(img, ((w - logo) // 2, y))
        y += logo + ch // 2
    if not cfg['logo'] or cfg['title'] != 'UniXNU':
        centered_full(cv, y, cfg['title'], scale * 2, TEXT)
        y += ch * 2 + ch // 2
    centered_full(cv, y, f'version {VERSION}  |  {cfg["source"]}', scale, DIM)
    y += ch + ch // 2

    longest = max([24] + [len(e.title) + 12 for e in cfg['entries']])
    row_h = ch + ch // 2
    menu_w = min(longest * cw, w - 2 * cw)
    menu_left = (w - menu_w) // 2
    cv.fill(menu_left, y, menu_w, max(1, scale // 2), RULE)
    y += ch
    menu_top = y
    footer_top = h - (STATUS_LINES + 2) * (ch + ch // 3)
    max_rows = (footer_top - y) // row_h if footer_top > y + row_h else 1
    visible = min(len(cfg['entries']), max_rows)

    for index, entry in enumerate(cfg['entries'][:visible]):
        ry = menu_top + index * row_h
        selected = index == cfg['selected']
        pad_y = (row_h - ch) // 2
        bg = ACCENT if selected else ROW
        cv.fill(menu_left, ry, menu_w, row_h - scale, bg)
        if selected:
            cv.fill(menu_left, ry, scale * 3, row_h - scale, MARKER)
        tag = TAGS[entry.kind]
        label = f'{index + 1}  {entry.title}'
        cv.text(menu_left + cw, ry + pad_y, label, scale, TEXT, menu_w - (len(tag) + 3) * cw)
        cv.text(menu_left + menu_w - (len(tag) + 1) * cw, ry + pad_y, tag, scale,
                TEXT if selected else DIM)

    for line, text in enumerate(lines):
        if text is None:
            continue
        ry = footer_top + line * (ch + ch // 3)
        cv.fill(0, ry, w, ch, BG)
        centered_full(cv, ry, text, scale, TEXT if line == 0 else DIM)
    if note:
        centered_full(cv, footer_top + STATUS_LINES * (ch + ch // 3), note, scale, ERROR)
    if info:
        centered_full(cv, footer_top + (STATUS_LINES + 1) * (ch + ch // 3), info, scale, DIM)
    return cv.img


if __name__ == "__main__":
    main()
