#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LEGO Star Wars III 日本語化 - Ollama 翻訳スクリプト（PLaMo 2 Translate 用）

work/en_strings.json（extract_text.py が作る英語原文）を Ollama の翻訳専用モデル
mitmul/plamo-2-translate:Q4_K_M で日本語に翻訳し、translation/translation_ja.json を作成・更新します。
translation_ja.json には英語原文を入れません（キー・原文ハッシュ・訳文のみ）。

表記揺れ対策
  1. 固有名詞フェーズ: TYPE が Char（キャラ名）/ Level（ステージ名）などの短い名詞項目を先に訳し、
     translation/auto_glossary_ja.tsv（自動用語集）へ登録。
  2. 本文フェーズ: glossary_ja.tsv（手動・最優先）と自動用語集の英語を保護トークンに置き換えてから翻訳し、
     翻訳後に確定済みの訳語へ戻す → 同じ名詞は必ず同じ表記になる。
     同じ英文は 1 回だけ訳し、全キーに同じ訳を入れる。
  3. キー単位の手動訳: translation/manual_ja.json（常に最優先。PLaMo が HTTP 500 を返す項目などはここで補う）。
  4. 後処理: translation/normalize_ja.tsv のルール（正規表現）を全訳文に適用。
  5. レポート: translation/consistency_report.txt に表記揺れ候補・用語不一致・未訳・失敗を出力。

ゲームの制御記号（[[jump]] 等のボタン、[ACTION] 等、%s/%i/%d、改行）はトークンで保護して検証します。

使い方（例）
  python ollama_translate.py                  # 固有名詞 → 本文 → 後処理 → レポート
  python ollama_translate.py --limit 20       # お試し（20 件だけ）
  python ollama_translate.py --keys NEW_GAME,LOAD_GAME --force   # 指定キーだけ再翻訳
  python ollama_translate.py --grep "Geonosian|Gungan" --force  # 用語集に足した語を含む項目を再翻訳
  python ollama_translate.py --normalize-only # 翻訳せず後処理とレポートだけ
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TR = os.path.join(ROOT, 'translation')
DEFAULT_MODEL = 'mitmul/plamo-2-translate:Q4_K_M'
PC_PLATFORMS = ('All', 'PC')
NAME_TYPES = ('Char', 'Level')

TOKEN_STYLES = [  # 保護トークン（失敗したら次の形式で再挑戦）
    ('<%d>', re.compile(r'<(\d+)>')),
    ('{%d}', re.compile(r'\{(\d+)\}')),
    ('#%d#', re.compile(r'#(\d+)#')),
]
PROTECT_RE = re.compile(r'\[\[[^\[\]]*\]\]|\[[A-Za-z_]+\]|%[-+ 0#]*\d*(?:\.\d+)?[sdifuxXc%]|\r?\n')


def src_hash(en):
    return hashlib.sha1(en.encode('utf-8')).hexdigest()[:10]


# ---------------------------------------------------------------- 保護トークン
def find_protected(text):
    return [(m.start(), m.end(), None) for m in PROTECT_RE.finditer(text)]


def glossary_spans(text, glossary_re, glossary_map, taken):
    out = []
    if glossary_re is None:
        return out
    for m in glossary_re.finditer(text):
        s, e = m.span()
        if any(s < te and e > ts for ts, te, _ in taken):
            continue
        out.append((s, e, glossary_map[m.group(0)]))
    return out


def mask(text, style, glossary_re=None, glossary_map=None):
    fmt = TOKEN_STYLES[style][0]
    spans = find_protected(text)
    spans += glossary_spans(text, glossary_re, glossary_map, spans)
    spans.sort()
    tokens, out, last = [], [], 0
    for s, e, repl in spans:
        out.append(text[last:s])
        out.append(fmt % len(tokens))
        tokens.append(text[s:e] if repl is None else repl)
        last = e
    out.append(text[last:])
    return ''.join(out), tokens


def unmask(text, tokens, style):
    rx = TOKEN_STYLES[style][1]
    found = [int(x) for x in rx.findall(text)]
    if sorted(found) != list(range(len(tokens))):
        return None
    return rx.sub(lambda m: tokens[int(m.group(1))], text)


def needs_translation(text):
    plain = PROTECT_RE.sub('', text)
    return re.search(r'[A-Za-z]{2,}', plain) is not None


# ---------------------------------------------------------------- 用語集
def load_tsv(path):
    rows = []
    if os.path.exists(path):
        with open(path, encoding='utf-8-sig') as f:
            for line in f:
                line = line.rstrip('\r\n')
                if not line or line.startswith('#') or '\t' not in line:
                    continue
                a, b = line.split('\t', 1)
                if a.strip() and b.strip():
                    rows.append((a.strip(), b.strip()))
    return rows


def build_glossary(manual_rows, auto_rows):
    g = {}
    for en, ja in auto_rows:
        g[en] = ja
    for en, ja in manual_rows:  # 手動用語集が優先
        g[en] = ja
    if not g:
        return None, {}
    keys = sorted(g, key=len, reverse=True)
    rx = re.compile(r'(?<![A-Za-z0-9])(?:%s)(?![A-Za-z0-9])' % '|'.join(re.escape(k) for k in keys))
    return rx, g


def save_auto_glossary(path, rows):
    with open(path, 'w', encoding='utf-8') as f:
        f.write('# 自動用語集（固有名詞フェーズで生成）。直接編集してOK。\n')
        f.write('# 手動で確定させたい語は glossary_ja.tsv に書くと、こちらより優先されます。\n')
        for en, ja in sorted(rows.items()):
            f.write('%s\t%s\n' % (en, ja))


# ---------------------------------------------------------------- Ollama
class OllamaError(Exception):
    pass


def plamo(args, text):
    prompt = ('<|plamo:op|>dataset\ntranslation\n'
              '<|plamo:op|>input lang=English\n%s\n'
              '<|plamo:op|>output lang=Japanese\n' % text)
    body = {
        'model': args.model, 'prompt': prompt, 'raw': True, 'stream': False,
        'options': {'temperature': 0, 'repeat_penalty': 1, 'seed': 0,
                    'num_ctx': args.num_ctx, 'num_predict': 1024, 'stop': ['<|plamo:op|>']},
    }
    req = urllib.request.Request(args.host.rstrip('/') + '/api/generate',
                                 data=json.dumps(body).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=args.timeout) as r:
            data = json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as ex:  # PLaMo は特定の入力で 500 を返すことがある
        raise OllamaError('HTTP %d' % ex.code)
    return data.get('response', '').strip('\n').strip()


def translate_one(args, en, glossary_re, glossary_map):
    last_err = None
    for style in range(len(TOKEN_STYLES)):
        masked, tokens = mask(en, style, glossary_re, glossary_map)
        if not re.search(r'[A-Za-z]{2,}', TOKEN_STYLES[style][1].sub('', masked)):
            return unmask(masked, tokens, style), None  # 訳す英語が残っていない
        try:
            out = plamo(args, masked)
        except Exception as ex:  # noqa: BLE001
            last_err = str(ex)
            print('  ! Ollama エラー: %s' % ex, file=sys.stderr)
            time.sleep(1)
            continue
        if not out:
            continue
        res = unmask(out, tokens, style)
        if res is not None:
            return res, None
        last_err = 'トークン不一致'
    return None, last_err


# ---------------------------------------------------------------- 後処理
def to_fullwidth_kana(s):
    return re.sub(r'[｡-ﾟ]+', lambda m: unicodedata.normalize('NFKC', m.group(0)), s)


def to_halfwidth_alnum(s):
    return re.sub(r'[０-９Ａ-Ｚａ-ｚ]', lambda m: chr(ord(m.group(0)) - 0xFEE0), s)


def normalize(s, rules):
    if not s:
        return s
    parts, last, out = find_protected(s), 0, []
    for st, en, _ in parts:
        out.append(('t', s[last:st]))
        out.append(('p', s[st:en]))
        last = en
    out.append(('t', s[last:]))
    res = []
    for kind, seg in out:
        if kind == 't':
            seg = to_halfwidth_alnum(to_fullwidth_kana(seg))
            for pat, rep in rules:
                seg = pat.sub(rep, seg)
        res.append(seg)
    return ''.join(res)


def load_rules(path):
    """正規表現<TAB>置換文字列（置換文字列が <削除> なら空文字に置換）"""
    rules = []
    if not os.path.exists(path):
        return rules
    with open(path, encoding='utf-8-sig') as f:
        for line in f:
            line = line.rstrip('\r\n')
            if not line or line.startswith('#') or '\t' not in line:
                continue
            pat, rep = line.split('\t', 1)
            if not pat:
                continue
            try:
                rep = '' if rep.strip() == '<削除>' else rep.strip('\r').replace('\\t', '\t')
                rules.append((re.compile(pat), rep))
            except re.error as ex:
                print('normalize_ja.tsv の正規表現エラー: %s (%s)' % (pat, ex), file=sys.stderr)
    return rules


# ---------------------------------------------------------------- レポート
KATA_RE = re.compile(r'[ァ-ヺー・=＝]{3,}')


def kata_key(w):
    w = re.sub('[・ー=＝]', '', w)
    for a, b in (('ヴァ', 'バ'), ('ヴィ', 'ビ'), ('ヴェ', 'ベ'), ('ヴォ', 'ボ'), ('ヴ', 'ブ'),
                 ('ティ', 'テ'), ('ディ', 'デ'), ('ウィ', 'ウイ'), ('ウェ', 'ウエ'), ('ッ', '')):
        w = w.replace(a, b)
    return w


def report(data, glossary_re, glossary_map, failed, path):
    lines = []
    groups = {}
    for r in data:
        for w in KATA_RE.findall(r.get('ja') or ''):
            groups.setdefault(kata_key(w), {}).setdefault(w, []).append(r['key'])
    var = [(k, v) for k, v in groups.items() if len(v) > 1]
    lines.append('■ カタカナ語の表記揺れ候補（%d 組）' % len(var))
    lines.append('   ※ normalize_ja.tsv に「揺れた表記<TAB>正しい表記」を追加すると一括統一できます')
    for _, v in sorted(var, key=lambda x: -sum(len(k) for k in x[1].values())):
        lines.append('  ' + ' / '.join('%s(%d件)' % (w, len(keys)) for w, keys in
                                       sorted(v.items(), key=lambda x: -len(x[1]))))
        for w, keys in v.items():
            lines.append('      %s: %s' % (w, ', '.join(keys[:5]) + (' …' if len(keys) > 5 else '')))
    miss = []
    if glossary_re is not None:
        for r in data:
            ja = r.get('ja') or ''
            if not ja or r.get('manual'):
                continue
            plain = PROTECT_RE.sub(lambda m: ' ' * len(m.group(0)), r['en'])
            for m in glossary_re.finditer(plain):
                want = glossary_map[m.group(0)]
                if want not in ja:
                    miss.append('  %s : 「%s」→「%s」がない : %s' % (r['key'], m.group(0), want, ja.replace('\n', ' ')[:80]))
                    break
    lines.append('')
    lines.append('■ 用語集の訳語が使われていない訳文（%d 件）' % len(miss))
    lines += miss
    lines.append('')
    lines.append('■ 翻訳に失敗した項目（%d 件）※ manual_ja.json に手動訳を書いてください' % len(failed))
    lines += ['  %s : %s : %s' % (r['key'], err, r['en'].replace('\n', ' ')[:80]) for r, err in failed]
    untr = [r for r in data if r['target'] and not r.get('ja')]
    lines.append('')
    lines.append('■ 未訳（%d 件）' % len(untr))
    lines += ['  %s : %s' % (r['key'], r['en'].replace('\n', ' ')[:80]) for r in untr]
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return len(var), len(miss), len(untr)


def save_translation(path, data):
    out = []
    for r in data:
        if r.get('ja'):
            it = {'key': r['key'], 'src': src_hash(r['en']), 'ja': r['ja']}
            if r.get('manual'):
                it['manual'] = True
            out.append(it)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


# ---------------------------------------------------------------- メイン
def main():
    ap = argparse.ArgumentParser(description='Ollama (PLaMo 2 Translate) で LEGO Star Wars III を日本語化')
    ap.add_argument('--src', default=os.path.join(ROOT, 'work', 'en_strings.json'))
    ap.add_argument('--out', default=os.path.join(TR, 'translation_ja.json'))
    ap.add_argument('--glossary', default=os.path.join(TR, 'glossary_ja.tsv'))
    ap.add_argument('--auto-glossary', default=os.path.join(TR, 'auto_glossary_ja.tsv'))
    ap.add_argument('--manual', default=os.path.join(TR, 'manual_ja.json'))
    ap.add_argument('--normalize', default=os.path.join(TR, 'normalize_ja.tsv'))
    ap.add_argument('--report', default=os.path.join(TR, 'consistency_report.txt'))
    ap.add_argument('--model', default=DEFAULT_MODEL)
    ap.add_argument('--host', default=os.environ.get('OLLAMA_HOST', 'http://localhost:11434'))
    ap.add_argument('--num-ctx', type=int, default=2048)
    ap.add_argument('--timeout', type=int, default=600)
    ap.add_argument('--keys', default=None, help='カンマ区切りのキーだけ処理')
    ap.add_argument('--grep', default=None, help='英文がこの正規表現に一致する項目だけ処理（用語集を足した後の再翻訳に）')
    ap.add_argument('--force', action='store_true', help='訳済み項目も再翻訳')
    ap.add_argument('--limit', type=int, default=0, help='翻訳する最大件数（お試し用）')
    ap.add_argument('--skip-names', action='store_true')
    ap.add_argument('--normalize-only', action='store_true')
    args = ap.parse_args()
    if not args.host.startswith('http'):
        args.host = 'http://' + args.host
    os.makedirs(TR, exist_ok=True)

    src = json.load(open(args.src, encoding='utf-8'))
    existing = {}
    if os.path.exists(args.out):
        for it in json.load(open(args.out, encoding='utf-8')):
            existing[it['key']] = it
    manual = {}
    if os.path.exists(args.manual):
        manual = {k: v for k, v in json.load(open(args.manual, encoding='utf-8-sig')).items()
                  if not k.startswith('_') and v}
    only = set(args.keys.split(',')) if args.keys else None
    grep = re.compile(args.grep) if args.grep else None

    data = []
    for it in src:
        r = dict(it)
        r['target'] = it['platform'] in PC_PLATFORMS and needs_translation(it['en'])
        ex = existing.get(it['key'])
        r['ja'] = ex['ja'] if ex and ex.get('src') == src_hash(it['en']) and not ex.get('manual') else ''
        if it['key'] in manual:
            r['ja'] = manual[it['key']]
            r['manual'] = True
        data.append(r)

    manual_gl = load_tsv(args.glossary)
    manual_gl_map = dict(manual_gl)
    auto_gl = dict(load_tsv(args.auto_glossary))
    rules = load_rules(args.normalize)

    def target(r):
        return (r['target'] and not r.get('manual') and (args.force or not r['ja'])
                and (only is None or r['key'] in only) and (grep is None or grep.search(r['en'])))

    count = [0]
    failed = []

    def run_phase(name, rows, glossary_re, glossary_map, on_done=None):
        # 同じ英文はまとめて 1 回だけ訳す
        groups = {}
        for r in rows:
            groups.setdefault(r['en'], []).append(r)
        units = list(groups.items())
        if args.limit:
            units = units[:max(0, args.limit - count[0])]
        if not units:
            return
        print('\n== %s: %d 件（%d 項目）==' % (name, len(units), sum(len(v) for _, v in units)))
        t0 = time.time()
        for i, (en, rs) in enumerate(units, 1):
            ja, err = translate_one(args, en, glossary_re, glossary_map)
            if ja is None:
                failed.extend((r, err) for r in rs)
            else:
                ja = normalize(ja, rules)
                for r in rs:
                    r['ja'] = ja
                if on_done:
                    on_done(rs[0])
            count[0] += 1
            if i % 10 == 0 or i == len(units):
                save_translation(args.out, data)
                el = time.time() - t0
                print('  [%d/%d] 失敗 %d / 経過 %ds / 残り約 %ds' % (i, len(units), len(failed), el, el / i * (len(units) - i)))

    if not args.normalize_only:
        print('モデル: %s / 全 %d 項目（PC 用の翻訳対象 %d）/ 訳済み %d' % (
            args.model, len(data), sum(1 for r in data if r['target']), sum(1 for r in data if r['ja'])))
        if not args.skip_names:
            names = [r for r in data if target(r) and r['type'] in NAME_TYPES and len(r['en']) <= 40
                     and not find_protected(r['en'])]
            mre, mmap = build_glossary(manual_gl, [])

            def add_auto(r):
                en = r['en'].strip()
                if len(en) >= 3 and en not in manual_gl_map:
                    auto_gl[en] = r['ja'].strip()
            run_phase('固有名詞フェーズ', names, mre, mmap, add_auto)
            for r in data:
                en = r['en'].strip()
                if (r['type'] in NAME_TYPES and r.get('ja') and 3 <= len(en) <= 40 and not find_protected(en)
                        and en not in manual_gl_map and en not in auto_gl):
                    auto_gl[en] = r['ja'].strip()
            save_auto_glossary(args.auto_glossary, auto_gl)

        gre, gmap = build_glossary(manual_gl, list(auto_gl.items()))
        failed_keys = {r['key'] for r, _ in failed}
        body = [r for r in data if target(r) and r['key'] not in failed_keys]
        run_phase('本文フェーズ', body, gre, gmap)
    else:
        gre, gmap = build_glossary(manual_gl, list(auto_gl.items()))

    for r in data:
        if r.get('ja') and not r.get('manual'):
            r['ja'] = normalize(r['ja'], rules)
    save_translation(args.out, data)

    v, m, u = report(data, gre, gmap, failed, args.report)
    print('\n保存しました: %s' % args.out)
    print('表記揺れ候補 %d 組 / 用語不一致 %d 件 / 未訳 %d 件 / 失敗 %d 件 → %s' % (v, m, u, len(failed), args.report))


if __name__ == '__main__':
    main()
