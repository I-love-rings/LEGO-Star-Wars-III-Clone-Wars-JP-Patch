"""Japanese glyphs for the TT Games .ft2 fonts.

Two steps, so that the installer needs no image processing:

1. render_jpfont()  (release time, needs Pillow + BIZ UDPGothic Bold OFL TTF)
   Renders the Japanese glyphs into a "region" REGION_W pixels wide, encodes it as DXT5
   for each mip level and writes patch_data/jpfont.bin.

2. compose()  (install time, pure bytes; mirrored in installer/Installer.cs)
   New texture = [original font texture | Japanese region], width = ORIG_W + REGION_W.
   DXT5 is made of 4x4 blocks, so both parts are copied block by block. Original glyph
   rectangles stay valid; Japanese glyph x is shifted by ORIG_W.

jpfont.bin (little endian)
  'LSW3JPF1', u32 region_w, u32 region_h, u32 levels, u32 nglyphs,
  nglyphs * {u32 code, u16 x, u16 y, u16 w, u16 0},
  levels * {u32 size, DXT5 blocks of region level k (region_w>>k by region_h>>k)}
"""
import io
import os
import struct

import ft2

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OFL_FONT = os.path.join(ROOT, 'fonts', 'BIZUDPGothic-Bold.ttf')
SYSTEM_FONT = ('C:/Windows/Fonts/BIZ-UDGothicB.ttc', 1)  # 開発中の確認用（Microsoft 版・配布不可）

MAGIC = b'LSW3JPF1'
ORIG_W = 512          # all LSW3 fonts are 512 wide
REGION_W = 1536       # texture becomes 2048 wide
MAX_LEVELS = 8        # 1536 >> 7 = 12, still a multiple of 4
ROW_H = 48
BASE = 37
SIZE = 36
STROKE = 3
FILL = (255, 255, 255, 255)
OUTLINE = (40, 40, 40, 255)
EMPTY_BLOCK = bytes(16)  # DXT5 block, alpha 0


def find_font(allow_system=True):
    if os.path.exists(OFL_FONT):
        return OFL_FONT, 0, True
    if allow_system and os.path.exists(SYSTEM_FONT[0]):
        return SYSTEM_FONT[0], SYSTEM_FONT[1], False
    raise FileNotFoundError('fonts/BIZUDPGothic-Bold.ttf（OFL 版）がありません')


def _next_pow2(v):
    p = 1
    while p < v:
        p *= 2
    return p


def _dxt5(img):
    from PIL import Image  # noqa: F401
    b = io.BytesIO()
    img.save(b, format='DDS', pixel_format='DXT5')
    return b.getvalue()[128:]


def render_jpfont(chars, allow_system=True):
    from PIL import Image, ImageDraw, ImageFont
    path, index, is_ofl = find_font(allow_system)
    tt = ImageFont.truetype(path, SIZE, index=index)
    chars = sorted({c for c in chars if 0x80 <= ord(c) < 0xffff and not c.isspace()})
    def shape(c):
        m = tt.getmask(c)
        return m.size, bytes(m)
    notdef = shape(chr(0xE000))
    missing = [c for c in chars if shape(c) == notdef]
    if missing:
        print('フォントに無いため除外した文字: ' + ' '.join('U+%04X' % ord(c) for c in missing))
    chars = [c for c in chars if c not in missing]
    glyphs = []
    x = y = 0
    for c in chars:
        adv = tt.getlength(c)
        l, t, r, b = tt.getbbox(c, stroke_width=STROKE)
        cell = max(int(round(adv)) + STROKE * 2, r - min(l, 0) + 1)
        if x + cell > REGION_W:
            x, y = 0, y + ROW_H
        glyphs.append((c, x, y, cell))
        x += cell + 2
    h = max(512, _next_pow2(y + ROW_H))
    img = Image.new('RGBA', (REGION_W, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for c, gx, gy, cell in glyphs:
        d.text((gx + STROKE, gy + BASE), c, font=tt, fill=FILL, anchor='ls',
               stroke_width=STROKE, stroke_fill=OUTLINE)
    levels = []
    cur = img
    for k in range(MAX_LEVELS):
        levels.append(_dxt5(cur))
        if k + 1 < MAX_LEVELS:
            cur = img.resize((REGION_W >> (k + 1), h >> (k + 1)), Image.LANCZOS)
    out = io.BytesIO()
    out.write(MAGIC + struct.pack('<IIII', REGION_W, h, len(levels), len(glyphs)))
    for c, gx, gy, cell in glyphs:
        out.write(struct.pack('<IHHHH', ord(c), gx, gy, cell, 0))
    for lv in levels:
        out.write(struct.pack('<I', len(lv)) + lv)
    return out.getvalue(), img, is_ofl


def parse_jpfont(data):
    assert data[:8] == MAGIC
    rw, rh, nl, ng = struct.unpack_from('<IIII', data, 8)
    p = 24
    glyphs = []
    for _ in range(ng):
        code, x, y, w, _z = struct.unpack_from('<IHHHH', data, p)
        glyphs.append((code, x, y, w))
        p += 12
    levels = []
    for _ in range(nl):
        n, = struct.unpack_from('<I', data, p)
        p += 4
        levels.append(data[p:p + n])
        p += n
    return rw, rh, glyphs, levels


def _level_dims(w, h, k):
    return max(1, w >> k), max(1, h >> k)


def _blocks(w, h):
    return max(1, (w + 3) // 4), max(1, (h + 3) // 4)


def compose(orig_ft2, jpfont):
    """Return new .ft2 bytes = original font + Japanese glyphs. Pure byte operations."""
    font = ft2.Font.parse(orig_ft2)
    rw, rh, glyphs, jlevels = parse_jpfont(jpfont)
    dds = font.dds
    flags, oh, ow = struct.unpack_from('<III', dds, 8)
    omips = struct.unpack_from('<I', dds, 28)[0] if flags & 0x20000 else 1
    omips = max(1, omips)
    assert dds[84:88] == b'DXT5' and ow == ORIG_W, (dds[84:88], ow)
    # original levels
    olevels, p = [], 128
    for k in range(omips):
        bw, bh = _blocks(*_level_dims(ow, oh, k))
        n = bw * bh * 16
        olevels.append(dds[p:p + n])
        p += n
    nlev = min(omips, len(jlevels))
    W, H = ow + rw, max(oh, rh)
    out_levels = []
    for k in range(nlev):
        obw, obh = _blocks(*_level_dims(ow, oh, k))
        jbw, jbh = _blocks(*_level_dims(rw, rh, k))
        tbh = _blocks(*_level_dims(W, H, k))[1]
        rows = []
        for by in range(tbh):
            o = olevels[k][by * obw * 16:(by + 1) * obw * 16] if by < obh else EMPTY_BLOCK * obw
            j = jlevels[k][by * jbw * 16:(by + 1) * jbw * 16] if by < jbh else EMPTY_BLOCK * jbw
            rows.append(o + j)
        out_levels.append(b''.join(rows))
    hdr = bytearray(dds[:128])
    struct.pack_into('<II', hdr, 12, H, W)
    struct.pack_into('<I', hdr, 20, len(out_levels[0]))
    if nlev > 1:
        struct.pack_into('<I', hdr, 8, flags | 0x20000)
        struct.pack_into('<I', hdr, 28, nlev)
    else:
        struct.pack_into('<I', hdr, 8, flags & ~0x20000)
        struct.pack_into('<I', hdr, 28, 0)
    font.dds = bytes(hdr) + b''.join(out_levels)
    for code, x, y, w in glyphs:
        if code in font.cmap:
            continue
        font.cmap[code] = len(font.glyphs)
        font.glyphs.append([float(ow + x), float(y), float(w)])
    unk = 16 * (max(len(font.glyphs), len(font.cmap) + 1) + 8)
    return font.build(unk)
