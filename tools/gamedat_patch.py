"""GAME.DAT に日本語化ファイルを「追記」して目次だけ差し替える / 元に戻す。

元のデータ部分は 1 バイトも書き換えません。
  インストール: ファイル末尾に [新しいファイルのデータ][復元情報ブロック][新しい目次] を追記し、
                先頭 8 バイト（目次の位置とサイズ）を新しい目次に向ける。
  アンインストール: 復元情報ブロックから元の先頭 8 バイトと元のファイルサイズを読み、
                    先頭 8 バイトを戻してファイルを元のサイズに切り詰める。
（このゲームは PATCH.DAT もバラのファイルも読まない作りのため、この方式を採用）
"""
import os
import struct

import pack_dat
import ttdat
from ttdat import crc

BS = chr(92)
MAGIC = b'LSW3JPPATCH\x00'
BLOCK = 256  # 復元情報ブロックのサイズ


def find_restore_block(path):
    """インストール済みなら (orig_size, orig_header8) を返す。"""
    with open(path, 'rb') as f:
        info_off, info_size = struct.unpack('<II', f.read(8))
        if info_off < BLOCK:
            return None
        f.seek(info_off - BLOCK)
        blk = f.read(BLOCK)
    if not blk.startswith(MAGIC):
        return None
    orig_size, = struct.unpack_from('<Q', blk, len(MAGIC))
    hdr = blk[len(MAGIC) + 8:len(MAGIC) + 16]
    return orig_size, hdr


def is_installed(gamedir):
    return find_restore_block(os.path.join(gamedir, 'GAME.DAT')) is not None


def uninstall(gamedir):
    path = os.path.join(gamedir, 'GAME.DAT')
    r = find_restore_block(path)
    if r is None:
        return False
    orig_size, hdr = r
    with open(path, 'r+b') as f:
        f.seek(0)
        f.write(hdr)
        f.truncate(orig_size)
    return True


def install(gamedir, files):
    """files: {game path: bytes}。既存のパスは置き換え、無いパスは追加。"""
    path = os.path.join(gamedir, 'GAME.DAT')
    uninstall(gamedir)
    dat = ttdat.Dat(path)
    if dat.unmatched:
        raise RuntimeError('GAME.DAT の目次を解釈できません')
    with open(path, 'rb') as f:
        orig_hdr = f.read(8)
    orig_size = os.path.getsize(path)

    new = {k.replace('/', BS).lower(): v for k, v in files.items()}
    entries = {e.name.lower(): bytes(dat.info[e.pos:e.pos + 16]) for e in dat.entries}
    with open(path, 'r+b') as f:
        f.seek(0, 2)
        pos = f.tell()
        pad = (-pos) % 256
        f.write(b'\0' * pad)
        for name, data in sorted(new.items()):
            off = f.tell()
            f.write(data)
            f.write(b'\0' * ((-f.tell()) % 256))
            entries[name] = pack_dat.raw_entry(off, len(data))
        blk = MAGIC + struct.pack('<Q', orig_size) + orig_hdr
        f.write(blk + b'\0' * (BLOCK - len(blk)))
        info_off = f.tell()
        ordered = sorted(entries.items(), key=lambda kv: crc(kv[0]))
        info = pack_dat.build_info(ordered)
        f.write(info)
        f.seek(0)
        f.write(struct.pack('<II', info_off, len(info)))
    # 検証
    chk = ttdat.Dat(path, original=False)
    if chk.unmatched:
        uninstall(gamedir)
        raise RuntimeError('書き込み後の検証に失敗したため元に戻しました')
    for name, data in new.items():
        e = chk.by_name.get(name)
        if e is None or chk.read(e) != data:
            uninstall(gamedir)
            raise RuntimeError('書き込み後の検証に失敗したため元に戻しました: ' + name)
    return len(new)
