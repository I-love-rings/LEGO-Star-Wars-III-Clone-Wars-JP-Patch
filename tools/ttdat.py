"""TT Games DAT (PakDat v1.01, info version -4) reader for LEGO Star Wars III.

Format notes (verified on GOG GAME*.DAT):
  header: u32 info_off, u32 info_size, then "BEGIN_APP_ID_STRING..." text
  info  : i32 version(-4), u32 nfiles, nfiles * {u32 off>>8, u32 zsize, u32 size, u8 packed, u16, u8 off_lo}
          u32 nnodes, nnodes * {i16 next, i16 prev, i32 name_off}
          u32 strsize, strings, nfiles * u32 crc (sorted), then trailing
  path hash: h=0x811c9dc5; for c in UPPER(path with backslash): h^=c; h*=0x199933 (mod 2^32)
"""
import os
import struct
import sys

FNV_OFF, FNV_PRIME = 0x811c9dc5, 0x199933
BS = chr(92)


def crc(path):
    h = FNV_OFF
    for c in path.upper().replace('/', BS).encode('latin1'):
        h ^= c
        h = (h * FNV_PRIME) & 0xffffffff
    return h


class Entry:
    __slots__ = ('index', 'name', 'off', 'zsize', 'size', 'packed', 'olo', 'pos')


class Dat:
    def __init__(self, path, original=True):
        """original=True: 日本語化パッチ適用済み（gamedat_patch）でも元の目次を読む。"""
        self.path = path
        self.patched = False
        with open(path, 'rb') as f:
            self.info_off, self.info_size = struct.unpack('<II', f.read(8))
            if self.info_off >= 256:
                f.seek(self.info_off - 256)
                blk = f.read(256)
                if blk.startswith(b'LSW3JPPATCH\x00'):
                    self.patched = True
                    if original:
                        self.info_off, self.info_size = struct.unpack_from('<II', blk, 20)
            f.seek(self.info_off)
            self.info = bytearray(f.read(self.info_size))
        d = self.info
        self.version, n = struct.unpack_from('<iI', d, 0)
        if self.version != -4:
            raise ValueError(f'unsupported DAT info version {self.version}')
        self.entries = []
        for i in range(n):
            e = Entry()
            e.index = i
            e.pos = 8 + 16 * i
            o, e.zsize, e.size = struct.unpack_from('<III', d, e.pos)
            e.packed = d[e.pos + 12]
            e.olo = d[e.pos + 15]
            e.off = (o << 8) | e.olo
            e.name = None
            self.entries.append(e)
        p = 8 + 16 * n
        nn, = struct.unpack_from('<I', d, p); p += 4
        nodes = [struct.unpack_from('<hhi', d, p + 8 * i) for i in range(nn)]; p += 8 * nn
        ssz, = struct.unpack_from('<I', d, p); p += 4
        st = bytes(d[p:p + ssz]); p += ssz
        self.crc_pos = p
        crcs = list(struct.unpack_from(f'<{n}I', d, p))
        crcidx = {c: i for i, c in enumerate(crcs)}
        # walk names (algorithm after aluigi's ttgames.bms)
        paths = [''] * nn
        full = ''
        names = []
        for i, (nxt, prv, no) in enumerate(nodes):
            name = '' if no < 0 else st[no:st.index(b'\0', no)].decode('latin1')
            if prv != 0:
                full = paths[prv]
            paths[i] = full
            if nxt > 0:
                if name:
                    full = full + name + BS
            else:
                names.append(full + name)
        self.unmatched = 0
        for nm in names:
            c = crc(nm)
            if c in crcidx:
                self.entries[crcidx[c]].name = nm
            else:
                self.unmatched += 1
        self.by_name = {e.name.lower(): e for e in self.entries if e.name}

    def read_raw(self, e):
        with open(self.path, 'rb') as f:
            f.seek(e.off)
            return f.read(e.zsize)

    def read(self, e):
        raw = self.read_raw(e)
        if raw[:4] == b'LZ2K':
            from lz2k import unpack_chunks
            return unpack_chunks(raw, e.size)
        return raw[:e.size]


def open_all(gamedir):
    if os.path.isfile(gamedir):
        return [Dat(gamedir)]
    out = []
    for fn in sorted(os.listdir(gamedir)):
        if fn.upper().startswith('GAME') and fn.upper().endswith('.DAT'):
            out.append(Dat(os.path.join(gamedir, fn)))
    return out


def find(dats, name):
    key = name.lower().replace('/', BS)
    for dat in dats:
        if key in dat.by_name:
            return dat, dat.by_name[key]
    return None, None


if __name__ == '__main__':
    gd = sys.argv[1]
    for dat in open_all(gd):
        print(f'# {os.path.basename(dat.path)} files={len(dat.entries)} unmatched_names={dat.unmatched}', file=sys.stderr)
        for e in dat.entries:
            print(f'{os.path.basename(dat.path)}\t{e.index}\t{e.name}\t{e.size}\t{e.zsize}\t{e.packed}')
