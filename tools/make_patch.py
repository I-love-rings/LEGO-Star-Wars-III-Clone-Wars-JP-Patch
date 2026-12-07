#!/usr/bin/env python3
"""ゲームの DAT と翻訳ファイルから日本語化データを作り、GAME.DAT に追記します（gamedat_patch.py）。
元のデータ部分は書き換えず、--uninstall で完全に元に戻せます。

  python make_patch.py [GAMEDIR] [--uninstall]

追加するファイル
  stuff\\text\\text.csv          ENGLISH / AMERICAN 列を日本語訳で置き換え、JAPANESE 列も追加
  gui\\font\\font_pc_nxg.ft2     元フォントに BIZ UDPGothic の和文字形を追加
  gui\\font\\font_nxg.ft2        同上
  gui\\font\\font_jpn_nxg.ft2    日本語モード用（font_pc_nxg と同じ内容）
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import build_font  # noqa: E402
import gamedat_patch  # noqa: E402
import pack_dat  # noqa: E402
import textcsv  # noqa: E402
import ttdat  # noqa: E402
from ollama_translate import src_hash  # noqa: E402

BS = chr(92)
DEFAULT_GAME = r'D:\GOG Galaxy\Games\LEGO Star Wars - The Clone Wars'
TEXT = BS.join(['stuff', 'text', 'text.csv'])
FONTS = [BS.join(['gui', 'font', 'font_pc_nxg.ft2']), BS.join(['gui', 'font', 'font_nxg.ft2'])]
JPN_FONT = BS.join(['gui', 'font', 'font_jpn_nxg.ft2'])
REPLACE_COLS = ('ENGLISH', 'AMERICAN')

# 訳文に無くても常に入れておく文字（かな・記号）
BASE_CHARS = (''.join(chr(c) for c in range(0x3041, 0x3097)) + ''.join(chr(c) for c in range(0x30a1, 0x30fb))
              + 'ー・「」『』（）【】、。！？：；＝〜…‥―　＋－×÷％＆＃＠＊／０１２３４５６７８９')


def load_translation(path):
    with open(path, encoding='utf-8') as f:
        return {it['key']: it for it in json.load(f)}


def apply_translation(t, trans, mark=''):
    en_col = t.col('ENGLISH')
    if 'JAPANESE' not in t.header:
        t.header.append('JAPANESE')
        for r in t.rows:
            if r:
                r.append('')
    cols = [t.col(c) for c in REPLACE_COLS if c in t.header]
    ja_col = t.col('JAPANESE')
    used, stale = 0, 0
    width = len(t.header)
    keys = iter(t.keys())
    for r in t.rows:
        if len(r) != width:
            continue
        k = next(keys)
        en = r[en_col]
        it = trans.get(k)
        ja = en
        if it:
            if it.get('manual') or it.get('src') == src_hash(en):
                ja = it['ja']
                used += 1
            else:
                stale += 1
        if mark and ja:
            ja = mark + ja
        r[ja_col] = ja
        for c in cols:
            r[c] = ja
    return used, stale


def collect_chars(t):
    ja_col = t.col('JAPANESE')
    s = set(BASE_CHARS)
    for r in t.data_rows:
        s.update(r[ja_col])
    return ''.join(sorted(s))


def make_files(gamedir, trans_path, mark=''):
    """元の（未インストール状態の）GAME.DAT から日本語化ファイル一式を作る。"""
    dats = ttdat.open_all(gamedir)
    files = {}
    dat, e = ttdat.find(dats, TEXT)
    t = textcsv.TextCsv(dat.read(e))
    used, stale = apply_translation(t, load_translation(trans_path), mark)
    files[TEXT] = t.dump()
    chars = collect_chars(t)
    print(f'text.csv: 訳文 {used} 件を適用（原文が変わっていて使えなかった訳 {stale} 件）')
    jp, img, is_ofl = build_font.render_jpfont(chars)
    print(f'和文字 {len(set(chars))} 字を描画（{"OFL 版" if is_ofl else "Windows 同梱版・確認専用"} BIZ UDPGothic）')
    for fp in FONTS:
        dat, e = ttdat.find(dats, fp)
        files[fp] = build_font.compose(dat.read(e), jp)
        if fp == FONTS[0]:
            files[JPN_FONT] = files[fp]
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('gamedir', nargs='?', default=DEFAULT_GAME)
    ap.add_argument('--translation', default=os.path.join(ROOT, 'translation', 'translation_ja.json'))
    ap.add_argument('--uninstall', action='store_true', help='日本語化を外して元に戻す')
    ap.add_argument('--out-dat', help='GAME.DAT を変更せず、確認用の DAT ファイルとして書き出す')
    ap.add_argument('--debug-mark', default='', help='全文言の先頭に付ける目印（読み込み確認用）')
    a = ap.parse_args()
    if not os.path.exists(os.path.join(a.gamedir, 'GAME.DAT')):
        sys.exit('GAME.DAT が見つかりません: ' + a.gamedir)
    if a.uninstall:
        print('元に戻しました' if gamedat_patch.uninstall(a.gamedir) else '日本語化は適用されていません')
        return
    gamedat_patch.uninstall(a.gamedir)  # 必ず元の状態から作る
    files = make_files(a.gamedir, a.translation, a.debug_mark)
    if a.out_dat:
        pack_dat.write_dat(a.out_dat, files)
        print('書き出しました: ' + a.out_dat)
        return
    n = gamedat_patch.install(a.gamedir, files)
    print(f'GAME.DAT に日本語化データ {n} ファイルを追加しました（元に戻すには --uninstall）')


if __name__ == '__main__':
    main()
