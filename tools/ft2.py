"""TT Games NXG font (.ft2, "TNFN" v2, big-endian) reader/writer.

layout (offsets in file):
  0x00 u32  block_size (bytes from 0x04 up to the DDS)
  0x04 u32  1
  0x08 'TNFN'
  0x0c u32  2
  0x10 u32  0
  0x14 u16  0
  0x16 u32  unk_size      (16 * (glyphs + 7) in the PC fonts; looks like a runtime buffer size)
  0x1a u32  glyph_count
  0x1e u32  map_count
  0x22 f32  height (48)
  0x26 f32  base   (37)
  0x2a f32  space width
  0x2e u32  0, u32 0
  0x36 u32  glyph_count
  0x3a      glyph_count * {f32 x, f32 y, f32 w}   (pixels; glyph height = height)
        u32 map_count, map_count * {u16 code, u16 glyph}   (sorted by code, last = 0xffff/0xffff sentinel)
        u32 kern_count, kern_count * {u16 left, u16 right, f32 adjust}
  then a DDS file (DXT5) to the end
"""
import io
import struct


class Font:
    def __init__(self):
        self.head = b''      # bytes 0x04..0x16 (kept verbatim)
        self.unk_size = 0
        self.height = 48.0
        self.base = 37.0
        self.space = 12.0
        self.mid = b'\0' * 8
        self.glyphs = []     # list of [x, y, w]
        self.cmap = {}       # code -> glyph index (sentinel excluded)
        self.kern = []       # (left, right, adjust)
        self.dds = b''

    @classmethod
    def parse(cls, data):
        f = cls()
        bs, = struct.unpack_from('>I', data, 0)
        if data[8:12] != b'TNFN':
            raise ValueError('not a TNFN font')
        f.head = data[4:0x16]
        f.unk_size, gc, mc = struct.unpack_from('>III', data, 0x16)
        f.height, f.base, f.space = struct.unpack_from('>fff', data, 0x22)
        f.mid = data[0x2e:0x36]
        gc2, = struct.unpack_from('>I', data, 0x36)
        assert gc2 == gc
        p = 0x3a
        for i in range(gc):
            f.glyphs.append(list(struct.unpack_from('>fff', data, p)))
            p += 12
        mc2, = struct.unpack_from('>I', data, p); p += 4
        assert mc2 == mc
        for i in range(mc):
            code, g = struct.unpack_from('>HH', data, p)
            p += 4
            if code != 0xffff and code not in f.cmap:
                f.cmap[code] = g
        kc, = struct.unpack_from('>I', data, p); p += 4
        for i in range(kc):
            f.kern.append(struct.unpack_from('>HHf', data, p))
            p += 8
        assert p == 4 + bs, (p, bs)
        f.dds = data[4 + bs:]
        assert f.dds[:4] == b'DDS '
        return f

    def build(self, unk_size=None):
        gc, mc = len(self.glyphs), len(self.cmap) + 1
        if unk_size is None:
            unk_size = 16 * (gc + 7)
        b = io.BytesIO()
        b.write(self.head)
        b.write(struct.pack('>III', unk_size, gc, mc))
        b.write(struct.pack('>fff', self.height, self.base, self.space))
        b.write(self.mid)
        b.write(struct.pack('>I', gc))
        for x, y, w in self.glyphs:
            b.write(struct.pack('>fff', x, y, w))
        b.write(struct.pack('>I', mc))
        for code in sorted(self.cmap):
            b.write(struct.pack('>HH', code, self.cmap[code]))
        b.write(struct.pack('>HH', 0xffff, 0xffff))
        b.write(struct.pack('>I', len(self.kern)))
        for l, r, a in self.kern:
            b.write(struct.pack('>HHf', l, r, a))
        block = b.getvalue()
        return struct.pack('>I', len(block)) + block + self.dds
