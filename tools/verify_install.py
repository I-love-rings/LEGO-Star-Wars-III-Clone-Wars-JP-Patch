"""インストーラ（C#）が GAME.DAT に書き込んだ内容を、Python 実装の結果と比較する検証用スクリプト。

  python verify_install.py RELEASE_DIR [GAMEDIR]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_font  # noqa: E402
import make_patch  # noqa: E402
import textcsv  # noqa: E402
import ttdat  # noqa: E402


def unesc(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == '\\' and i + 1 < len(s):
            i += 1
            c = {'n': '\n', 'r': '\r', 't': '\t'}.get(s[i], s[i])
        out.append(c)
        i += 1
    return ''.join(out)


def main():
    rel = sys.argv[1]
    game = sys.argv[2] if len(sys.argv) > 2 else make_patch.DEFAULT_GAME
    trans = {}
    with open(os.path.join(rel, 'patch_data', 'translation_ja.tsv'), encoding='utf-8') as f:
        for line in f:
            if line.startswith('#'):
                continue
            k, src, man, ja = line.rstrip('\n').split('\t', 3)
            trans[k] = {'key': k, 'src': src, 'ja': unesc(ja), 'manual': man == '1'}
    jp = open(os.path.join(rel, 'patch_data', 'jpfont.bin'), 'rb').read()
    orig = ttdat.open_all(game)  # original view
    dat, e = ttdat.find(orig, make_patch.TEXT)
    t = textcsv.TextCsv(dat.read(e))
    make_patch.apply_translation(t, trans)
    expect = {make_patch.TEXT: t.dump()}
    for fp in make_patch.FONTS:
        d, e = ttdat.find(orig, fp)
        expect[fp] = build_font.compose(d.read(e), jp)
    expect[make_patch.JPN_FONT] = expect[make_patch.FONTS[0]]

    patched = ttdat.Dat(os.path.join(game, 'GAME.DAT'), original=False)
    print('patched:', patched.patched, 'unmatched names:', patched.unmatched, 'files:', len(patched.entries))
    ok = True
    for k, v in expect.items():
        e = patched.by_name.get(k.lower())
        got = patched.read(e) if e else None
        same = got == v
        ok &= same
        print(('OK  ' if same else 'DIFF'), k, len(v), None if got is None else len(got))
    # untouched entries must be identical to the original
    o = ttdat.Dat(os.path.join(game, 'GAME.DAT'), original=True)
    raw_o = {x.name.lower(): bytes(o.info[x.pos:x.pos + 16]) for x in o.entries}
    diff = [x.name for x in patched.entries
            if x.name.lower() not in {k.lower() for k in expect}
            and bytes(patched.info[x.pos:x.pos + 16]) != raw_o.get(x.name.lower())]
    print('他のエントリの変更:', len(diff))
    sys.exit(0 if ok and not diff else 1)


if __name__ == '__main__':
    main()
