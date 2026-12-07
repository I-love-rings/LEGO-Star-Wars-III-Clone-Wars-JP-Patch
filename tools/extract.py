"""Extract files from the game's DAT archives.

usage: python extract.py GAMEDIR OUTDIR PREFIX [PREFIX...]
  PREFIX is a path prefix such as stuff/text/ (case-insensitive, / or backslash)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ttdat  # noqa: E402

BS = chr(92)


def main():
    gd, out, prefixes = sys.argv[1], sys.argv[2], sys.argv[3:]
    prefixes = [p.lower().replace('/', BS) for p in prefixes]
    n = 0
    for dat in ttdat.open_all(gd):
        for e in dat.entries:
            nm = e.name.lower()
            if any(nm.startswith(p) for p in prefixes):
                path = os.path.join(out, *e.name.split(BS))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                try:
                    data = dat.read(e)
                except Exception as ex:  # noqa: BLE001
                    print(f'skip {e.name}: {ex}', file=sys.stderr)
                    continue
                with open(path, 'wb') as f:
                    f.write(data)
                n += 1
    print(f'extracted {n} files')


if __name__ == '__main__':
    main()
