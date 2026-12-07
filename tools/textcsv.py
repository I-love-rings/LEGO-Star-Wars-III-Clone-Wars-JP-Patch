"""Read / write stuff\\text\\text.csv of LEGO Star Wars III (UTF-8, all fields quoted, CRLF)."""
import csv
import io

FOOTER_MARK = ' *** DONE *** '


class TextCsv:
    def __init__(self, raw: bytes):
        text = raw.decode('utf-8')
        idx = text.rfind(FOOTER_MARK)
        # keep everything from the blank lines before the footer verbatim
        cut = text.rfind('\r\n', 0, idx) + 2 if idx >= 0 else len(text)
        self.footer = text[cut:]
        body = text[:cut]
        rows = list(csv.reader(io.StringIO(body, newline='')))
        self.header = rows[0]
        self.rows = rows[1:]  # may include [] for blank lines

    @property
    def data_rows(self):
        return [r for r in self.rows if len(r) == len(self.header)]

    def col(self, name):
        return self.header.index(name)

    def keys(self):
        """Stable key per data row: LABEL, or LABEL#PLATFORM when the label is repeated."""
        from collections import Counter
        cnt = Counter(r[0] for r in self.data_rows)
        out = []
        seen = Counter()
        for r in self.data_rows:
            k = r[0] if cnt[r[0]] == 1 else f'{r[0]}#{r[1]}'
            seen[k] += 1
            if seen[k] > 1:
                k = f'{k}#{seen[k]}'
            out.append(k)
        return out

    def dump(self) -> bytes:
        b = io.StringIO(newline='')
        w = csv.writer(b, quoting=csv.QUOTE_ALL, lineterminator='\r\n')
        w.writerow(self.header)
        for r in self.rows:
            if r:
                w.writerow(r)
            else:
                b.write('\r\n')
        return (b.getvalue() + self.footer).encode('utf-8')
