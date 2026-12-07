"""Write a TT Games DAT (info version -4) such as PATCH.DAT.

Files are stored uncompressed. Layout mirrors the original GAME*.DAT:
  0x000: u32 info_off, u32 info_size, "BEGIN_APP_ID_STRINGPakDat v1.01END_APP_ID_STRING", zero padding
  0x200: file data (each aligned to 256 bytes, offset stored as off>>8)
  info : see ttdat.py

usage (CLI): python pack_dat.py OUT.DAT SRC_DIR
  every file under SRC_DIR is stored with its relative path (lower-cased, backslash separated)
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ttdat import crc  # noqa: E402

BS = chr(92)
APP_ID = b'BEGIN_APP_ID_STRINGPakDat v1.01END_APP_ID_STRING'
DATA_START = 0x200


def _norm(path):
    return path.replace('/', BS).strip(BS).lower()


def raw_entry(off, size):
    """16-byte file entry for an uncompressed file stored at off (multiple of 256)."""
    assert off % 256 == 0
    return struct.pack('<IIIBBBB', off >> 8, size, size, 0, 0, 0, 0)


def build_info(entries):
    """entries: list of (path, offset, size) or (path, raw16) already sorted by crc(path)."""
    n = len(entries)
    out = bytearray(struct.pack('<iI', -4, n))
    for ent in entries:
        if len(ent) == 2:
            out += ent[1]
        else:
            out += raw_entry(ent[1], ent[2])

    # name tree: nodes appear in crc order of files; a folder node is inserted
    # the first time a file inside it appears.
    strings = bytearray(b'\0')  # offset 0 = empty name (root); names are not de-duplicated (like the originals)

    def sid(name):
        o = len(strings)
        strings.extend(name.encode('latin1') + b'\0')
        return o

    nodes = [[0, 0, 0]]          # [next, prev, name_off]; node 0 = root folder
    folder_node = {'': 0}        # folder path -> node index
    last_child = {'': None}      # folder path -> last direct child node index
    cur = ''                     # path that sequential reading has at this point

    def add_node(parent, name, is_dir, file_index):
        nonlocal cur
        idx = len(nodes)
        prev = last_child.get(parent)
        if prev is None:
            # first child: must directly follow the parent folder node
            assert cur == parent, (cur, parent)
            prev_val = 0
        else:
            prev_val = prev
        nxt = 0 if is_dir else -file_index
        nodes.append([nxt, prev_val, sid(name)])
        last_child[parent] = idx
        if is_dir:
            full = parent + name + BS
            folder_node[full] = idx
            last_child[full] = None
            cur = full
        else:
            cur = parent
        return idx

    for i, ent in enumerate(entries):
        path = ent[0]
        parts = path.split(BS)
        parent = ''
        for part in parts[:-1]:
            full = parent + part + BS
            if full not in folder_node:
                add_node(parent, part, True, 0)
            parent = full
        if cur != parent and last_child.get(parent) is None:
            raise RuntimeError('tree order problem at ' + path)
        add_node(parent, parts[-1], False, i)

    # folder NEXT = last direct child node index
    for full, idx in folder_node.items():
        lc = last_child.get(full)
        nodes[idx][0] = lc if lc is not None else 0
    if len(nodes) > 32767:
        raise ValueError('too many nodes')

    out += struct.pack('<I', len(nodes))
    for nxt, prv, no in nodes:
        out += struct.pack('<hhi', nxt, prv, no)
    strings += b'\0' * ((-len(strings)) % 4)
    out += struct.pack('<I', len(strings)) + strings
    for ent in entries:
        out += struct.pack('<I', crc(ent[0]))
    out += b'\0' * 8
    return bytes(out)


def write_dat(out_path, files):
    """files: dict {game path: bytes}"""
    items = sorted(((_norm(p), d) for p, d in files.items()), key=lambda x: crc(x[0]))
    crcs = [crc(p) for p, _ in items]
    if len(set(crcs)) != len(crcs):
        raise ValueError('crc collision')
    entries = []
    with open(out_path, 'wb') as f:
        f.write(b'\0' * DATA_START)
        for path, data in items:
            off = f.tell()
            f.write(data)
            pad = (-f.tell()) % 256
            f.write(b'\0' * pad)
            entries.append((path, off, len(data)))
        info_off = f.tell()
        info = build_info(entries)
        f.write(info)
        f.seek(0)
        f.write(struct.pack('<II', info_off, len(info)) + APP_ID)
    return entries


def main():
    out, src = sys.argv[1], sys.argv[2]
    files = {}
    for root, _, names in os.walk(src):
        for nm in names:
            full = os.path.join(root, nm)
            rel = os.path.relpath(full, src)
            with open(full, 'rb') as f:
                files[rel] = f.read()
    ents = write_dat(out, files)
    for p, o, s in ents:
        print(f'{p}\t{o:#x}\t{s}')


if __name__ == '__main__':
    main()
