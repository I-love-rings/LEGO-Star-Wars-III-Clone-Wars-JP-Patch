#!/usr/bin/env python3
"""ゲームの DAT から stuff\\text\\text.csv を読み、翻訳作業用の work/en_strings.json を作ります。

  python extract_text.py [GAMEDIR]

en_strings.json は英語原文を含むため配布物には入れません（work/ は作業用）。
各項目: {"key": "LABEL" または "LABEL#PLATFORM", "label", "platform", "type", "en"}
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import ttdat  # noqa: E402
import textcsv  # noqa: E402

DEFAULT_GAME = r'D:\GOG Galaxy\Games\LEGO Star Wars - The Clone Wars'
TEXT_PATH = 'stuff' + chr(92) + 'text' + chr(92) + 'text.csv'


def load_text_csv(gamedir):
    dats = ttdat.open_all(gamedir)
    dat, e = ttdat.find(dats, TEXT_PATH)
    if e is None:
        raise FileNotFoundError('text.csv がゲームの DAT に見つかりません: ' + gamedir)
    return textcsv.TextCsv(dat.read(e))


def main():
    gamedir = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_GAME
    t = load_text_csv(gamedir)
    en_col = t.col('ENGLISH')
    out = []
    for key, r in zip(t.keys(), t.data_rows):
        out.append({'key': key, 'label': r[0], 'platform': r[1], 'type': r[2], 'en': r[en_col]})
    os.makedirs(os.path.join(ROOT, 'work'), exist_ok=True)
    path = os.path.join(ROOT, 'work', 'en_strings.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f'{len(out)} 項目 → {path}')


if __name__ == '__main__':
    main()
