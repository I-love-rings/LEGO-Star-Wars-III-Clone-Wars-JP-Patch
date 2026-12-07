// LEGO Star Wars III - The Clone Wars 日本語化パッチ インストーラ
// .NET Framework 4 の csc.exe でビルド（外部ライブラリ不要）。
// 処理内容は tools/ 以下の Python 実装（ttdat.py, pack_dat.py, ft2.py, build_font.py,
// textcsv.py, gamedat_patch.py, make_patch.py）と同じ。
//
// GAME.DAT の末尾に日本語化ファイルを追記し、先頭 8 バイト（目次の位置）だけを書き換える。
// 元のデータは書き換えないので、アンインストールで完全に元に戻る。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Win32;

static class Program
{
    const string TITLE = "LEGO Star Wars III - The Clone Wars 日本語化パッチ";
    static readonly string TEXT = @"stuff\text\text.csv";
    static readonly string[] FONTS = { @"gui\font\font_pc_nxg.ft2", @"gui\font\font_nxg.ft2" };
    static readonly string JPN_FONT = @"gui\font\font_jpn_nxg.ft2";
    static readonly string[] REPLACE_COLS = { "ENGLISH", "AMERICAN" };
    static readonly byte[] PATCH_MAGIC = Encoding.ASCII.GetBytes("LSW3JPPATCH\0");

    static int Main(string[] args)
    {
        Console.OutputEncoding = Encoding.UTF8;
        Console.WriteLine(TITLE);
        Console.WriteLine(new string('-', 60));
        bool uninstall = args.Any(a => a == "/u" || a == "-u" || a == "--uninstall");
        bool quiet = args.Any(a => a == "/q" || a == "-q");
        string gameArg = args.FirstOrDefault(a => !a.StartsWith("/") && !a.StartsWith("-"));
        try
        {
            string game = FindGame(gameArg, quiet);
            if (game == null) { Pause(quiet); return 1; }
            Console.WriteLine("ゲームフォルダ: " + game);
            if (!uninstall && !quiet)
            {
                Console.WriteLine();
                Console.WriteLine("  1) 日本語化する（再インストールも同じ）");
                Console.WriteLine("  2) 元に戻す（アンインストール）");
                Console.Write("番号を入力して Enter: ");
                string s = (Console.ReadLine() ?? "").Trim();
                if (s == "2") uninstall = true;
                else if (s != "1") { Console.WriteLine("中止しました。"); Pause(quiet); return 1; }
            }
            if (System.Diagnostics.Process.GetProcessesByName("LEGOCloneWars").Length > 0)
                throw new Exception("ゲームが起動中です。終了してから実行してください。");
            string dat = Path.Combine(game, "GAME.DAT");
            if (uninstall)
            {
                Console.WriteLine(Uninstall(dat) ? "元に戻しました。" : "日本語化は適用されていません。");
            }
            else
            {
                Install(game, dat);
                Console.WriteLine();
                Console.WriteLine("日本語化が完了しました。ゲームを起動してください。");
                Console.WriteLine("（ゲームの言語設定は English のままで日本語になります）");
            }
            Pause(quiet);
            return 0;
        }
        catch (Exception ex)
        {
            Console.WriteLine();
            Console.WriteLine("エラー: " + ex.Message);
            Pause(quiet);
            return 2;
        }
    }

    static void Pause(bool quiet)
    {
        if (quiet) return;
        Console.WriteLine("Enter キーで終了します。");
        Console.ReadLine();
    }

    static string HereDir() { return AppDomain.CurrentDomain.BaseDirectory; }

    static string FindGame(string arg, bool quiet)
    {
        var cands = new List<string>();
        if (!string.IsNullOrEmpty(arg)) cands.Add(arg);
        cands.Add(HereDir());
        cands.Add(Path.GetDirectoryName(HereDir().TrimEnd('\\')) ?? "");
        foreach (var view in new[] { RegistryView.Registry32, RegistryView.Registry64 })
        {
            try
            {
                using (var hk = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, view))
                using (var k = hk.OpenSubKey(@"SOFTWARE\LucasArts\LEGOCloneWars"))
                    if (k != null && k.GetValue("PathVal") is string) cands.Add((string)k.GetValue("PathVal"));
            }
            catch { }
        }
        foreach (var c in cands)
            if (!string.IsNullOrEmpty(c) && File.Exists(Path.Combine(c, "GAME.DAT")) && File.Exists(Path.Combine(c, "LEGOCloneWars.exe")))
                return Path.GetFullPath(c);
        if (quiet) { Console.WriteLine("ゲームフォルダが見つかりません。"); return null; }
        Console.WriteLine("ゲームフォルダ（LEGOCloneWars.exe があるフォルダ）が見つかりませんでした。");
        Console.Write("フォルダのパスを入力して Enter: ");
        string p = (Console.ReadLine() ?? "").Trim().Trim('"');
        if (File.Exists(Path.Combine(p, "GAME.DAT"))) return Path.GetFullPath(p);
        Console.WriteLine("GAME.DAT が見つかりません: " + p);
        return null;
    }

    // ------------------------------------------------------------------ install
    static void Install(string game, string datPath)
    {
        string data = Path.Combine(HereDir(), "patch_data");
        string trPath = Path.Combine(data, "translation_ja.tsv");
        string fontPath = Path.Combine(data, "jpfont.bin");
        if (!File.Exists(trPath) || !File.Exists(fontPath))
            throw new Exception("patch_data フォルダ（translation_ja.tsv / jpfont.bin）が見つかりません。zip を全て展開してください。");

        Uninstall(datPath); // 必ず元の状態から
        var dat = new Dat(datPath, true);
        Console.WriteLine("GAME.DAT を読み込みました（{0} ファイル）", dat.Entries.Count);

        var files = new Dictionary<string, byte[]>();
        var csv = new TextCsv(dat.Read(TEXT));
        int used, stale;
        ApplyTranslation(csv, LoadTranslation(trPath), out used, out stale);
        files[TEXT] = csv.Dump();
        Console.WriteLine("text.csv: 訳文 {0} 件を適用", used);
        if (stale > 0) Console.WriteLine("  （ゲーム側の原文が異なるため使わなかった訳: {0} 件）", stale);

        byte[] jp = File.ReadAllBytes(fontPath);
        foreach (var fp in FONTS)
        {
            files[fp] = Font.Compose(dat.Read(fp), jp);
            Console.WriteLine("{0}: 日本語の文字を追加", fp);
        }
        files[JPN_FONT] = files[FONTS[0]];

        GameDat.Install(datPath, dat, files);
        Console.WriteLine("GAME.DAT に日本語化データを追加しました（元のデータは変更していません）。");
    }

    static bool Uninstall(string datPath) { return GameDat.Uninstall(datPath); }

    class TrItem { public string Src; public string Ja; public bool Manual; }

    static Dictionary<string, TrItem> LoadTranslation(string path)
    {
        // key \t src \t manual(0/1) \t ja    （\n \t \\ はエスケープ）
        var d = new Dictionary<string, TrItem>();
        foreach (var line in File.ReadAllLines(path, Encoding.UTF8))
        {
            if (line.Length == 0 || line[0] == '#') continue;
            var p = line.Split('\t');
            if (p.Length < 4) continue;
            d[p[0]] = new TrItem { Src = p[1], Manual = p[2] == "1", Ja = Unescape(p[3]) };
        }
        return d;
    }

    static string Unescape(string s)
    {
        var sb = new StringBuilder();
        for (int i = 0; i < s.Length; i++)
        {
            if (s[i] == '\\' && i + 1 < s.Length)
            {
                char c = s[++i];
                sb.Append(c == 'n' ? '\n' : c == 'r' ? '\r' : c == 't' ? '\t' : c);
            }
            else sb.Append(s[i]);
        }
        return sb.ToString();
    }

    static string SrcHash(string en)
    {
        using (var sha = SHA1.Create())
        {
            var h = sha.ComputeHash(Encoding.UTF8.GetBytes(en));
            return BitConverter.ToString(h).Replace("-", "").ToLowerInvariant().Substring(0, 10);
        }
    }

    static void ApplyTranslation(TextCsv t, Dictionary<string, TrItem> tr, out int used, out int stale)
    {
        used = stale = 0;
        int en = t.Col("ENGLISH");
        if (!t.Header.Contains("JAPANESE"))
        {
            t.Header.Add("JAPANESE");
            foreach (var r in t.Rows) if (r.Count > 0) r.Add("");
        }
        int ja = t.Col("JAPANESE");
        var cols = REPLACE_COLS.Where(c => t.Header.Contains(c)).Select(c => t.Col(c)).ToList();
        var keys = t.Keys();
        int i = 0;
        foreach (var r in t.Rows)
        {
            if (r.Count != t.Header.Count) continue;
            string k = keys[i++];
            string s = r[en];
            TrItem it;
            if (tr.TryGetValue(k, out it))
            {
                if (it.Manual || it.Src == SrcHash(r[en])) { s = it.Ja; used++; }
                else stale++;
            }
            r[ja] = s;
            foreach (var c in cols) r[c] = s;
        }
    }

    // ------------------------------------------------------------------ text.csv
    class TextCsv
    {
        public List<string> Header;
        public List<List<string>> Rows = new List<List<string>>();
        string footer;

        public TextCsv(byte[] raw)
        {
            string text = new UTF8Encoding(false).GetString(raw);
            int idx = text.LastIndexOf(" *** DONE *** ", StringComparison.Ordinal);
            int cut = idx >= 0 ? text.LastIndexOf("\r\n", idx, StringComparison.Ordinal) + 2 : text.Length;
            footer = text.Substring(cut);
            var rows = Parse(text.Substring(0, cut));
            Header = rows[0];
            Rows = rows.Skip(1).ToList();
        }

        static List<List<string>> Parse(string s)
        {
            // Python csv.reader 互換（このファイルの範囲で）: 空行は空リスト
            var rows = new List<List<string>>();
            int i = 0, n = s.Length;
            while (i < n)
            {
                var row = new List<string>();
                if (s[i] == '\r' || s[i] == '\n')
                {
                    if (s[i] == '\r' && i + 1 < n && s[i + 1] == '\n') i++;
                    i++;
                    rows.Add(row);
                    continue;
                }
                while (true)
                {
                    var f = new StringBuilder();
                    if (i < n && s[i] == '"')
                    {
                        i++;
                        while (i < n)
                        {
                            if (s[i] == '"')
                            {
                                if (i + 1 < n && s[i + 1] == '"') { f.Append('"'); i += 2; }
                                else { i++; break; }
                            }
                            else f.Append(s[i++]);
                        }
                        while (i < n && s[i] != ',' && s[i] != '\r' && s[i] != '\n') f.Append(s[i++]);
                    }
                    else
                    {
                        while (i < n && s[i] != ',' && s[i] != '\r' && s[i] != '\n') f.Append(s[i++]);
                    }
                    row.Add(f.ToString());
                    if (i < n && s[i] == ',') { i++; continue; }
                    if (i < n && s[i] == '\r') i++;
                    if (i < n && s[i] == '\n') i++;
                    break;
                }
                rows.Add(row);
            }
            return rows;
        }

        public int Col(string name) { return Header.IndexOf(name); }

        public List<string> Keys()
        {
            var data = Rows.Where(r => r.Count == Header.Count).ToList();
            var cnt = new Dictionary<string, int>();
            foreach (var r in data) { int c; cnt.TryGetValue(r[0], out c); cnt[r[0]] = c + 1; }
            var seen = new Dictionary<string, int>();
            var outp = new List<string>();
            foreach (var r in data)
            {
                string k = cnt[r[0]] == 1 ? r[0] : r[0] + "#" + r[1];
                int sc; seen.TryGetValue(k, out sc); seen[k] = ++sc;
                if (sc > 1) k = k + "#" + sc;
                outp.Add(k);
            }
            return outp;
        }

        public byte[] Dump()
        {
            var sb = new StringBuilder();
            WriteRow(sb, Header);
            foreach (var r in Rows)
            {
                if (r.Count == 0) sb.Append("\r\n");
                else WriteRow(sb, r);
            }
            sb.Append(footer);
            return new UTF8Encoding(false).GetBytes(sb.ToString());
        }

        static void WriteRow(StringBuilder sb, List<string> r)
        {
            for (int i = 0; i < r.Count; i++)
            {
                if (i > 0) sb.Append(',');
                sb.Append('"').Append(r[i].Replace("\"", "\"\"")).Append('"');
            }
            sb.Append("\r\n");
        }
    }

    // ------------------------------------------------------------------ DAT
    static uint Crc(string path)
    {
        uint h = 0x811c9dc5;
        foreach (char ch in path.ToUpperInvariant().Replace('/', '\\'))
        {
            h ^= (byte)ch;
            h = unchecked(h * 0x199933u);
        }
        return h;
    }

    class Entry { public string Name; public byte[] Raw; public long Off; public uint ZSize, Size; }

    class Dat
    {
        public string PathName;
        public List<Entry> Entries = new List<Entry>();
        public Dictionary<string, Entry> ByName = new Dictionary<string, Entry>();

        public Dat(string path, bool original)
        {
            PathName = path;
            byte[] info;
            using (var f = File.OpenRead(path))
            {
                var br = new BinaryReader(f);
                uint infoOff = br.ReadUInt32(), infoSize = br.ReadUInt32();
                if (infoOff >= 256)
                {
                    f.Position = infoOff - 256;
                    var blk = br.ReadBytes(256);
                    if (StartsWith(blk, PATCH_MAGIC) && original)
                    {
                        infoOff = BitConverter.ToUInt32(blk, 20);
                        infoSize = BitConverter.ToUInt32(blk, 24);
                    }
                }
                f.Position = infoOff;
                info = br.ReadBytes((int)infoSize);
            }
            int ver = BitConverter.ToInt32(info, 0);
            if (ver != -4) throw new Exception("対応していない GAME.DAT です（形式 " + ver + "）");
            int n = BitConverter.ToInt32(info, 4);
            for (int i = 0; i < n; i++)
            {
                int p = 8 + 16 * i;
                var e = new Entry();
                e.Raw = new byte[16];
                Buffer.BlockCopy(info, p, e.Raw, 0, 16);
                e.Off = ((long)BitConverter.ToUInt32(info, p) << 8) | info[p + 15];
                e.ZSize = BitConverter.ToUInt32(info, p + 4);
                e.Size = BitConverter.ToUInt32(info, p + 8);
                Entries.Add(e);
            }
            int q = 8 + 16 * n;
            int nn = BitConverter.ToInt32(info, q); q += 4;
            var nodes = new int[nn, 3];
            for (int i = 0; i < nn; i++)
            {
                nodes[i, 0] = BitConverter.ToInt16(info, q + 8 * i);
                nodes[i, 1] = BitConverter.ToInt16(info, q + 8 * i + 2);
                nodes[i, 2] = BitConverter.ToInt32(info, q + 8 * i + 4);
            }
            q += 8 * nn;
            int ssz = BitConverter.ToInt32(info, q); q += 4;
            int st = q; q += ssz;
            var crcIdx = new Dictionary<uint, int>();
            for (int i = 0; i < n; i++) crcIdx[BitConverter.ToUInt32(info, q + 4 * i)] = i;
            var paths = new string[nn];
            string full = "";
            for (int i = 0; i < nn; i++)
            {
                int no = nodes[i, 2];
                string name = "";
                if (no >= 0) { int e2 = no; while (info[st + e2] != 0) e2++; name = Encoding.GetEncoding(28591).GetString(info, st + no, e2 - no); }
                if (nodes[i, 1] != 0) full = paths[nodes[i, 1]];
                paths[i] = full;
                if (nodes[i, 0] > 0) { if (name.Length > 0) full = full + name + "\\"; }
                else
                {
                    string nm = full + name;
                    int idx;
                    if (!crcIdx.TryGetValue(Crc(nm), out idx)) throw new Exception("GAME.DAT の目次を解釈できません: " + nm);
                    Entries[idx].Name = nm.ToLowerInvariant();
                }
            }
            foreach (var e in Entries)
            {
                if (e.Name == null) throw new Exception("GAME.DAT の目次を解釈できません");
                ByName[e.Name] = e;
            }
        }

        public byte[] Read(string name)
        {
            Entry e;
            if (!ByName.TryGetValue(name.ToLowerInvariant(), out e)) throw new Exception("GAME.DAT に " + name + " がありません");
            using (var f = File.OpenRead(PathName))
            {
                f.Position = e.Off;
                var buf = new byte[e.ZSize];
                int got = 0;
                while (got < buf.Length) { int r = f.Read(buf, got, buf.Length - got); if (r <= 0) break; got += r; }
                if (e.ZSize != e.Size || (buf.Length >= 4 && Encoding.ASCII.GetString(buf, 0, 4) == "LZ2K"))
                    throw new Exception(name + " が圧縮されています（想定外の GAME.DAT です）");
                return buf;
            }
        }
    }

    static bool StartsWith(byte[] a, byte[] b)
    {
        if (a.Length < b.Length) return false;
        for (int i = 0; i < b.Length; i++) if (a[i] != b[i]) return false;
        return true;
    }

    static class GameDat
    {
        public static bool Uninstall(string path)
        {
            long origSize; byte[] hdr;
            using (var f = File.OpenRead(path))
            {
                var br = new BinaryReader(f);
                uint infoOff = br.ReadUInt32();
                if (infoOff < 256) return false;
                f.Position = infoOff - 256;
                var blk = br.ReadBytes(256);
                if (!StartsWith(blk, PATCH_MAGIC)) return false;
                origSize = BitConverter.ToInt64(blk, 12);
                hdr = blk.Skip(20).Take(8).ToArray();
            }
            using (var f = new FileStream(path, FileMode.Open, FileAccess.Write))
            {
                f.Position = 0;
                f.Write(hdr, 0, 8);
                f.SetLength(origSize);
            }
            return true;
        }

        public static void Install(string path, Dat dat, Dictionary<string, byte[]> files)
        {
            byte[] origHdr = new byte[8];
            using (var f = File.OpenRead(path)) f.Read(origHdr, 0, 8);
            long origSize = new FileInfo(path).Length;
            var entries = new Dictionary<string, byte[]>();
            foreach (var e in dat.Entries) entries[e.Name] = e.Raw;
            try
            {
                using (var f = new FileStream(path, FileMode.Open, FileAccess.ReadWrite))
                {
                    f.Position = f.Length;
                    Pad(f);
                    foreach (var kv in files.OrderBy(k => k.Key, StringComparer.Ordinal))
                    {
                        long off = f.Position;
                        if ((off >> 8) > uint.MaxValue) throw new Exception("GAME.DAT が大きすぎます");
                        f.Write(kv.Value, 0, kv.Value.Length);
                        Pad(f);
                        var raw = new byte[16];
                        BitConverter.GetBytes((uint)(off >> 8)).CopyTo(raw, 0);
                        BitConverter.GetBytes((uint)kv.Value.Length).CopyTo(raw, 4);
                        BitConverter.GetBytes((uint)kv.Value.Length).CopyTo(raw, 8);
                        entries[kv.Key.ToLowerInvariant()] = raw;
                    }
                    var blk = new byte[256];
                    PATCH_MAGIC.CopyTo(blk, 0);
                    BitConverter.GetBytes(origSize).CopyTo(blk, 12);
                    origHdr.CopyTo(blk, 20);
                    f.Write(blk, 0, blk.Length);
                    long infoOff = f.Position;
                    var ordered = entries.OrderBy(kv => Crc(kv.Key)).ToList();
                    byte[] info = BuildInfo(ordered);
                    f.Write(info, 0, info.Length);
                    f.Position = 0;
                    f.Write(BitConverter.GetBytes((uint)infoOff), 0, 4);
                    f.Write(BitConverter.GetBytes((uint)info.Length), 0, 4);
                }
                var chk = new Dat(path, false);
                foreach (var kv in files)
                {
                    var b = chk.Read(kv.Key);
                    if (!b.SequenceEqual(kv.Value)) throw new Exception("書き込み後の検証に失敗しました: " + kv.Key);
                }
            }
            catch
            {
                // 失敗したら元に戻す
                using (var f = new FileStream(path, FileMode.Open, FileAccess.Write))
                {
                    f.Position = 0;
                    f.Write(origHdr, 0, 8);
                    f.SetLength(origSize);
                }
                throw;
            }
        }

        static void Pad(Stream f)
        {
            int pad = (int)((256 - f.Position % 256) % 256);
            if (pad > 0) f.Write(new byte[pad], 0, pad);
        }

        static byte[] BuildInfo(List<KeyValuePair<string, byte[]>> entries)
        {
            var ms = new MemoryStream();
            var w = new BinaryWriter(ms);
            w.Write(-4);
            w.Write(entries.Count);
            foreach (var kv in entries) w.Write(kv.Value);

            var strings = new MemoryStream();
            strings.WriteByte(0);
            var nodes = new List<int[]>();
            nodes.Add(new[] { 0, 0, 0 });
            var folderNode = new Dictionary<string, int> { { "", 0 } };
            var lastChild = new Dictionary<string, int> { { "", -1 } };
            string cur = "";
            Func<string, int> sid = name =>
            {
                int o = (int)strings.Length;
                var b = Encoding.GetEncoding(28591).GetBytes(name);
                strings.Write(b, 0, b.Length);
                strings.WriteByte(0);
                return o;
            };
            Action<string, string, bool, int> add = (parent, name, isDir, fileIndex) =>
            {
                int idx = nodes.Count;
                int prev = lastChild[parent];
                nodes.Add(new[] { isDir ? 0 : -fileIndex, prev < 0 ? 0 : prev, sid(name) });
                lastChild[parent] = idx;
                if (isDir)
                {
                    string full = parent + name + "\\";
                    folderNode[full] = idx;
                    lastChild[full] = -1;
                    cur = full;
                }
                else cur = parent;
            };
            for (int i = 0; i < entries.Count; i++)
            {
                var parts = entries[i].Key.Split('\\');
                string parent = "";
                for (int j = 0; j < parts.Length - 1; j++)
                {
                    string full = parent + parts[j] + "\\";
                    if (!folderNode.ContainsKey(full)) add(parent, parts[j], true, 0);
                    parent = full;
                }
                add(parent, parts[parts.Length - 1], false, i);
            }
            foreach (var kv in folderNode)
            {
                int lc = lastChild[kv.Key];
                nodes[kv.Value][0] = lc < 0 ? 0 : lc;
            }
            if (nodes.Count > 32767) throw new Exception("ファイル数が多すぎます");
            w.Write(nodes.Count);
            foreach (var nd in nodes) { w.Write((short)nd[0]); w.Write((short)nd[1]); w.Write(nd[2]); }
            while (strings.Length % 4 != 0) strings.WriteByte(0);
            w.Write((int)strings.Length);
            w.Write(strings.ToArray());
            foreach (var kv in entries) w.Write(Crc(kv.Key));
            w.Write(new byte[8]);
            return ms.ToArray();
        }
    }

    // ------------------------------------------------------------------ font (.ft2)
    static class Font
    {
        const int ORIG_W = 512;

        static uint BE32(byte[] d, int p) { return (uint)(d[p] << 24 | d[p + 1] << 16 | d[p + 2] << 8 | d[p + 3]); }
        static ushort BE16(byte[] d, int p) { return (ushort)(d[p] << 8 | d[p + 1]); }
        static void WBE32(Stream s, uint v) { s.WriteByte((byte)(v >> 24)); s.WriteByte((byte)(v >> 16)); s.WriteByte((byte)(v >> 8)); s.WriteByte((byte)v); }
        static void WBE16(Stream s, int v) { s.WriteByte((byte)(v >> 8)); s.WriteByte((byte)v); }
        static void WBEF(Stream s, float f) { WBE32(s, BitConverter.ToUInt32(BitConverter.GetBytes(f), 0)); }
        static float BEF(byte[] d, int p) { return BitConverter.ToSingle(BitConverter.GetBytes(BE32(d, p)), 0); }

        static int Blocks(int v) { return Math.Max(1, (v + 3) / 4); }

        public static byte[] Compose(byte[] orig, byte[] jp)
        {
            // --- parse original .ft2
            int bs = (int)BE32(orig, 0);
            if (Encoding.ASCII.GetString(orig, 8, 4) != "TNFN") throw new Exception("フォント形式が想定外です");
            byte[] head = orig.Skip(4).Take(0x12).ToArray();      // 0x04..0x16
            int gc = (int)BE32(orig, 0x1a), mc = (int)BE32(orig, 0x1e);
            byte[] mid = orig.Skip(0x22).Take(0x14).ToArray();    // height, base, space, 2 x u32
            int p = 0x3a;
            var glyphs = new List<float[]>();
            for (int i = 0; i < gc; i++, p += 12) glyphs.Add(new[] { BEF(orig, p), BEF(orig, p + 4), BEF(orig, p + 8) });
            p += 4; // map count
            var cmap = new SortedDictionary<int, int>();
            for (int i = 0; i < mc; i++, p += 4)
            {
                int code = BE16(orig, p), g = BE16(orig, p + 2);
                if (code != 0xffff && !cmap.ContainsKey(code)) cmap[code] = g;
            }
            int kc = (int)BE32(orig, p); p += 4;
            byte[] kern = orig.Skip(p).Take(kc * 8).ToArray();
            p += kc * 8;
            if (p != 4 + bs) throw new Exception("フォント形式が想定外です（サイズ）");
            byte[] dds = orig.Skip(4 + bs).ToArray();
            if (Encoding.ASCII.GetString(dds, 84, 4) != "DXT5") throw new Exception("フォントのテクスチャ形式が想定外です");
            uint flags = BitConverter.ToUInt32(dds, 8);
            int oh = BitConverter.ToInt32(dds, 12), ow = BitConverter.ToInt32(dds, 16);
            if (ow != ORIG_W) throw new Exception("フォントのテクスチャ幅が想定外です");
            int omips = (flags & 0x20000) != 0 ? Math.Max(1, BitConverter.ToInt32(dds, 28)) : 1;

            // --- parse jpfont.bin
            if (Encoding.ASCII.GetString(jp, 0, 8) != "LSW3JPF1") throw new Exception("jpfont.bin が壊れています");
            int rw = BitConverter.ToInt32(jp, 8), rh = BitConverter.ToInt32(jp, 12);
            int nl = BitConverter.ToInt32(jp, 16), ng = BitConverter.ToInt32(jp, 20);
            int q = 24;
            var jg = new List<int[]>();
            for (int i = 0; i < ng; i++, q += 12)
                jg.Add(new[] { BitConverter.ToInt32(jp, q), BitConverter.ToUInt16(jp, q + 4), BitConverter.ToUInt16(jp, q + 6), BitConverter.ToUInt16(jp, q + 8) });
            var jlev = new List<byte[]>();
            for (int i = 0; i < nl; i++)
            {
                int n = BitConverter.ToInt32(jp, q); q += 4;
                jlev.Add(jp.Skip(q).Take(n).ToArray()); q += n;
            }

            // --- compose texture (DXT5 blocks)
            var olev = new List<byte[]>();
            int op = 128;
            for (int k = 0; k < omips; k++)
            {
                int n = Blocks(Math.Max(1, ow >> k)) * Blocks(Math.Max(1, oh >> k)) * 16;
                olev.Add(dds.Skip(op).Take(n).ToArray()); op += n;
            }
            int nlev = Math.Min(omips, jlev.Count);
            int W = ow + rw, H = Math.Max(oh, rh);
            var tex = new MemoryStream();
            var empty = new byte[16];
            int level0 = 0;
            for (int k = 0; k < nlev; k++)
            {
                int obw = Blocks(Math.Max(1, ow >> k)), obh = Blocks(Math.Max(1, oh >> k));
                int jbw = Blocks(Math.Max(1, rw >> k)), jbh = Blocks(Math.Max(1, rh >> k));
                int tbh = Blocks(Math.Max(1, H >> k));
                long start = tex.Length;
                for (int by = 0; by < tbh; by++)
                {
                    if (by < obh) tex.Write(olev[k], by * obw * 16, obw * 16); else for (int i = 0; i < obw; i++) tex.Write(empty, 0, 16);
                    if (by < jbh) tex.Write(jlev[k], by * jbw * 16, jbw * 16); else for (int i = 0; i < jbw; i++) tex.Write(empty, 0, 16);
                }
                if (k == 0) level0 = (int)(tex.Length - start);
            }
            byte[] hdr = dds.Take(128).ToArray();
            BitConverter.GetBytes(H).CopyTo(hdr, 12);
            BitConverter.GetBytes(W).CopyTo(hdr, 16);
            BitConverter.GetBytes(level0).CopyTo(hdr, 20);
            if (nlev > 1) { BitConverter.GetBytes(flags | 0x20000).CopyTo(hdr, 8); BitConverter.GetBytes(nlev).CopyTo(hdr, 28); }
            else { BitConverter.GetBytes(flags & ~0x20000u).CopyTo(hdr, 8); BitConverter.GetBytes(0).CopyTo(hdr, 28); }

            // --- glyphs
            foreach (var g in jg)
            {
                if (cmap.ContainsKey(g[0])) continue;
                cmap[g[0]] = glyphs.Count;
                glyphs.Add(new float[] { ow + g[1], g[2], g[3] });
            }

            // --- build .ft2
            var b = new MemoryStream();
            b.Write(head, 0, head.Length);
            int mcount = cmap.Count + 1;
            WBE32(b, (uint)(16 * (Math.Max(glyphs.Count, mcount) + 8)));
            WBE32(b, (uint)glyphs.Count);
            WBE32(b, (uint)mcount);
            b.Write(mid, 0, mid.Length);
            WBE32(b, (uint)glyphs.Count);
            foreach (var g in glyphs) { WBEF(b, g[0]); WBEF(b, g[1]); WBEF(b, g[2]); }
            WBE32(b, (uint)mcount);
            foreach (var kv in cmap) { WBE16(b, kv.Key); WBE16(b, kv.Value); }
            WBE16(b, 0xffff); WBE16(b, 0xffff);
            WBE32(b, (uint)kc);
            b.Write(kern, 0, kern.Length);
            var block = b.ToArray();
            var outp = new MemoryStream();
            WBE32(outp, (uint)block.Length);
            outp.Write(block, 0, block.Length);
            outp.Write(hdr, 0, hdr.Length);
            tex.Position = 0;
            tex.CopyTo(outp);
            return outp.ToArray();
        }
    }
}

