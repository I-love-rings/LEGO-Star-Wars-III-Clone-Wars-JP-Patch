#!/usr/bin/env python3
"""配布用パッチを作ります。

  python make_release.py [--version 1.0.0] [--allow-system-font]

出力: 配布用/LSW3_JP_Patch_v<版>/ と 同名の .zip
  LSW3_JP_Patch.exe          インストーラ（installer/Installer.cs を .NET Framework 4 の csc でビルド）
  アンインストール.bat
  patch_data/translation_ja.tsv  訳文（キー・原文ハッシュ・訳文のみ。英語原文は含まない）
  patch_data/jpfont.bin          BIZ UDPGothic Bold（OFL 版）で描いた和文字（DXT5）
  README.txt / LICENSE.txt / fonts/OFL.txt

ゲーム本体のファイルや英語原文は含みません（インストーラが利用者の PC で GAME.DAT から読み、日本語化する）。
--allow-system-font は Windows 同梱フォント（Microsoft ライセンス・再配布不可）で試作するときだけ使います。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import build_font  # noqa: E402
from make_patch import BASE_CHARS  # noqa: E402

CSC = r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'


def esc(s):
    return s.replace('\\', '\\\\').replace('\t', '\\t').replace('\r', '\\r').replace('\n', '\\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--version', default='1.0.0')
    ap.add_argument('--allow-system-font', action='store_true')
    a = ap.parse_args()

    name = f'LSW3_JP_Patch_v{a.version}'
    out_root = os.path.join(ROOT, '配布用')
    out = os.path.join(out_root, name)
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, 'patch_data'))
    os.makedirs(os.path.join(out, 'fonts'))

    with open(os.path.join(ROOT, 'translation', 'translation_ja.json'), encoding='utf-8') as f:
        items = json.load(f)
    with open(os.path.join(out, 'patch_data', 'translation_ja.tsv'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# key\tsrc(sha1 先頭10桁)\tmanual\tja\n')
        for it in items:
            f.write('%s\t%s\t%d\t%s\n' % (it['key'], it['src'], 1 if it.get('manual') else 0, esc(it['ja'])))
    chars = set(BASE_CHARS)
    for it in items:
        chars.update(it['ja'])
    jp, img, is_ofl = build_font.render_jpfont(''.join(chars), allow_system=a.allow_system_font)
    if not is_ofl and not a.allow_system_font:
        sys.exit('OFL 版フォントがありません')
    with open(os.path.join(out, 'patch_data', 'jpfont.bin'), 'wb') as f:
        f.write(jp)
    print(f'訳文 {len(items)} 件 / 和文字 {len(chars)} 字 / フォント領域 {img.size}')

    exe = os.path.join(out, 'LSW3_JP_Patch.exe')
    r = subprocess.run([CSC, '/nologo', '/codepage:65001', '/optimize+', '/target:exe', '/out:' + exe,
                        os.path.join(ROOT, 'installer', 'Installer.cs')], capture_output=True)
    if r.returncode != 0:
        sys.exit(r.stdout.decode('cp932', 'replace') + r.stderr.decode('cp932', 'replace'))

    with open(os.path.join(out, 'アンインストール.bat'), 'w', encoding='cp932', newline='\r\n') as f:
        f.write('@echo off\r\n"%~dp0LSW3_JP_Patch.exe" /u\r\n')
    shutil.copy(os.path.join(ROOT, 'docs', 'README_dist.txt'), os.path.join(out, 'README.txt'))
    shutil.copy(os.path.join(ROOT, 'LICENSE'), os.path.join(out, 'LICENSE.txt'))
    shutil.copy(os.path.join(ROOT, 'fonts', 'OFL.txt'), os.path.join(out, 'fonts', 'OFL.txt'))
    if not is_ofl:
        with open(os.path.join(out, '【試作】配布しないでください.txt'), 'w', encoding='utf-8') as f:
            f.write('Windows 同梱フォント（Microsoft ライセンス）で作った試作版です。配布できません。\n')

    zp = out + '.zip'
    with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
        for base, _, names in os.walk(out):
            for nm in names:
                full = os.path.join(base, nm)
                z.write(full, os.path.join(name, os.path.relpath(full, out)))
    print('作成しました: ' + zp)


if __name__ == '__main__':
    main()
