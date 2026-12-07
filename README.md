# LEGO Star Wars III - The Clone Wars 日本語化パッチ（非公式）

PC 版「LEGO® Star Wars™ III - The Clone Wars™」（GOG 版で確認）のメニュー・ヒントなどを日本語で表示する非公式パッチと、その翻訳パイプラインです。

- 利用者向けの説明: [docs/README_dist.txt](docs/README_dist.txt)（配布 zip の README.txt）
- ダウンロード: Releases の `LSW3_JP_Patch_v*.zip`

## しくみ

| 項目 | 内容 |
|---|---|
| ゲームのデータ | `GAME*.DAT`（TT Games の PakDat v1.01、目次形式 -4）。`tools/ttdat.py` で読める |
| 文章 | `stuff\text\text.csv`（UTF-8、列: LABEL, PLATFORM, TYPE, ENGLISH, AMERICAN, …）。日本語列は無い |
| フォント | `gui\font\font_pc_nxg.ft2` / `font_nxg.ft2`（"TNFN" 形式・ビッグエンディアン＋DXT5 テクスチャ）。`tools/ft2.py` |
| 読み込み | ゲームは `PATCH.DAT` もバラのファイルも読まない（PC 版は `upd:\PATCH.DAT` を探す）ため、**GAME.DAT の末尾に追記して目次だけ差し替える**（`tools/gamedat_patch.py` / `installer/Installer.cs`）。元データは書き換えず、先頭 8 バイトを戻して切り詰めれば元通り |
| 日本語表示 | ENGLISH / AMERICAN 列を訳文で置き換え（JAPANESE 列も追加）。言語設定は English のまま |
| 文字 | 元のテクスチャ（欧文・ボタン記号）の右に BIZ UDPGothic Bold（OFL 版）で描いた和文字を DXT5 ブロック単位で連結 |

配布物には **ゲームのファイルも英語原文も含めません**。インストーラ（`LSW3_JP_Patch.exe`、.NET Framework 4 標準のみ）が利用者の PC で GAME.DAT から text.csv とフォントを読み、`patch_data/translation_ja.tsv`（キー・原文ハッシュ・訳文）と `patch_data/jpfont.bin`（和文字）を合成します。

## フォルダ構成

```
tools/            翻訳・ビルド用スクリプト（Python 3.12、Pillow）
  ttdat.py          DAT の読み込み（名前ツリー・FNV 系ハッシュ）
  pack_dat.py       DAT 目次の生成（原本とバイト一致を確認済み）
  gamedat_patch.py  GAME.DAT への追記・復元
  ft2.py            .ft2 フォントの読み書き
  build_font.py     和文字の描画（jpfont.bin）と、DXT5 ブロック単位の合成
  textcsv.py        text.csv の読み書き（原本と往復一致）
  extract_text.py   GAME.DAT → work/en_strings.json（英語原文。配布しない）
  ollama_translate.py  Ollama（PLaMo 2 Translate）で翻訳
  make_patch.py     開発用: 自分の GAME.DAT に直接適用 / --uninstall
  make_release.py   配布 zip の作成
  verify_install.py インストーラの結果を Python 実装と比較
installer/Installer.cs   配布用インストーラ
translation/      訳文と表記揺れ対策のファイル
fonts/            BIZUDPGothic-Bold.ttf（OFL 版）と OFL.txt
docs/             配布用 README・リリースノート
```

## 翻訳の流れ

```powershell
cd tools
python extract_text.py                 # GAME.DAT から原文を抽出 → work/en_strings.json
python ollama_translate.py --limit 20  # お試し
python ollama_translate.py             # 全件（固有名詞 → 本文 → 後処理 → レポート）
python make_patch.py                   # 自分のゲームに適用して確認（--uninstall で解除）
python make_release.py --version 1.0.0 # 配布 zip を作成
```

- モデル: `mitmul/plamo-2-translate:Q4_K_M`（Ollama）。翻訳対象は PLATFORM が All / PC の行のみ。同じ英文は 1 回だけ訳して全キーに同じ訳を入れる。
- 表記揺れ対策（`translation/`）
  - `glossary_ja.tsv` 手動用語集（最優先）。翻訳前に用語を保護トークンへ置き換え、翻訳後に確定訳を入れる
  - `auto_glossary_ja.tsv` 自動用語集（TYPE が Char / Level の短い名詞を先に訳して登録）
  - `manual_ja.json` キー単位の手動訳（PLaMo が HTTP 500 を返す項目などの補完にも使う）
  - `normalize_ja.tsv` 後処理の正規化ルール（正規表現）
  - `consistency_report.txt` 表記揺れ候補・用語不一致・失敗・未訳のレポート
- `[[jump]]` などのボタン記号、`[ACTION]`、`%s` / `%i`、改行はトークンで保護し、訳文に全て残っているか検証する。
- `auto_glossary_ja.tsv` と `consistency_report.txt` はゲームの英語テキストを含むためリポジトリには入れていない（翻訳スクリプトを実行すると生成される）。
- `translation_ja.json` は英語原文を含まない（キー・原文の SHA-1 先頭 10 桁・訳文）。原文が変わった項目は自動で再翻訳対象になる。

## ライセンス

- プログラムと訳文: MIT License（[LICENSE](LICENSE)）
- 和文字: BIZ UDPGothic（SIL Open Font License 1.1、[fonts/OFL.txt](fonts/OFL.txt)）
- LEGO、Star Wars および ゲーム本体の権利は各権利者に帰属します。本パッチは非公式です。
