#!/usr/bin/env python3
"""
cue_split.py — 根據 CUE 檔切割 WAV 並轉成 FLAC

用法:
    python3 cue_split.py <cue_file> [--out <output_dir>] [--level <0-12>] [--cover <image>]

範例:
    python3 cue_split.py "album.cue"
    python3 cue_split.py "album.cue" --out ~/Music/output --level 8
    python3 cue_split.py "album.cue" --cover cover.jpg
    python3 cue_split.py "album.cue" --cover none     # 強制不嵌入封面
"""

import argparse
import os
import re
import subprocess
import sys


def parse_cue(cue_path: str) -> tuple[dict, list[dict]]:
    """解析 CUE 檔，回傳 (album_meta, tracks)"""
    # 嘗試多種編碼
    for encoding in ("utf-8-sig", "utf-8", "gbk", "big5", "latin-1"):
        try:
            with open(cue_path, encoding=encoding) as f:
                lines = f.readlines()
            break
        except (UnicodeDecodeError, LookupError):
            continue
    else:
        sys.exit(f"錯誤：無法讀取 CUE 檔（嘗試了多種編碼）: {cue_path}")

    album: dict = {}
    tracks: list[dict] = []
    current: dict | None = None

    for line in lines:
        line = line.strip()

        m = re.match(r'FILE\s+"(.+)"\s+WAVE', line, re.IGNORECASE)
        if m:
            album["file"] = m.group(1)
            continue

        m = re.match(r'PERFORMER\s+"(.+)"', line, re.IGNORECASE)
        if m:
            if current is None:
                album["artist"] = m.group(1)
            else:
                current["artist"] = m.group(1)
            continue

        m = re.match(r'TITLE\s+"(.+)"', line, re.IGNORECASE)
        if m:
            if current is None:
                album["title"] = m.group(1)
            else:
                current["title"] = m.group(1)
            continue

        m = re.match(r'REM DATE\s+(\S+)', line, re.IGNORECASE)
        if m:
            album["date"] = m.group(1)
            continue

        m = re.match(r'TRACK\s+(\d+)\s+AUDIO', line, re.IGNORECASE)
        if m:
            current = {"num": int(m.group(1))}
            tracks.append(current)
            continue

        m = re.match(r'INDEX\s+01\s+(\d+:\d+:\d+)', line, re.IGNORECASE)
        if m and current is not None:
            current["index"] = m.group(1)
            continue

    return album, tracks


def cue_to_seconds(ts: str) -> float:
    """MM:SS:FF (75 frames/sec) → 秒"""
    mm, ss, ff = map(int, ts.split(":"))
    return mm * 60 + ss + ff / 75.0


def find_wav(cue_dir: str, filename: str) -> str:
    """在 CUE 同目錄下找 WAV 檔（忽略大小寫）"""
    target = os.path.join(cue_dir, filename)
    if os.path.isfile(target):
        return target

    # 大小寫不敏感搜尋
    lower = filename.lower()
    for f in os.listdir(cue_dir):
        if f.lower() == lower:
            return os.path.join(cue_dir, f)

    sys.exit(f"錯誤：找不到 WAV 檔 '{filename}'（在 {cue_dir}）")


COVER_NAMES = ("cover", "folder", "front", "artwork", "albumart", "album")
COVER_EXTS  = (".jpg", ".jpeg", ".png")

def find_cover(cue_dir: str) -> str | None:
    """在 CUE 同目錄下自動尋找封面圖片，回傳路徑或 None"""
    entries = {f.lower(): f for f in os.listdir(cue_dir)}
    for name in COVER_NAMES:
        for ext in COVER_EXTS:
            key = name + ext
            if key in entries:
                return os.path.join(cue_dir, entries[key])
    # 退而求其次：任何圖片檔
    for key, orig in entries.items():
        if any(key.endswith(ext) for ext in COVER_EXTS):
            return os.path.join(cue_dir, orig)
    return None


def safe_filename(name: str) -> str:
    """移除檔名中不合法的字元"""
    return re.sub(r'[\\/*?:"<>|]', "_", name)


def split_to_flac(cue_path: str, out_dir: str, compression: int,
                  cover_path: str | None = None) -> None:
    cue_dir = os.path.dirname(os.path.abspath(cue_path))
    album, tracks = parse_cue(cue_path)

    if not tracks:
        sys.exit("錯誤：CUE 檔中沒有找到任何音軌")

    wav_path = find_wav(cue_dir, album.get("file", ""))
    os.makedirs(out_dir, exist_ok=True)

    album_title  = album.get("title", "Unknown Album")
    album_artist = album.get("artist", "Unknown Artist")
    album_date   = album.get("date", "")

    print(f"專輯：{album_title}  演出者：{album_artist}")
    print(f"WAV：{wav_path}")
    print(f"封面：{cover_path or '（無）'}")
    print(f"輸出目錄：{out_dir}")
    print(f"共 {len(tracks)} 首曲目\n")

    for i, track in enumerate(tracks):
        num   = track["num"]
        title = track.get("title", f"Track {num:02d}")
        artist = track.get("artist", album_artist)
        start = cue_to_seconds(track["index"])

        if i + 1 < len(tracks):
            end = cue_to_seconds(tracks[i + 1]["index"])
            dur_args = ["-t", f"{end - start:.6f}"]
        else:
            dur_args = []

        out_name = f"{num:02d}. {safe_filename(title)}.flac"
        out_path = os.path.join(out_dir, out_name)

        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{start:.6f}",   # input seek（WAV 可精確 seek）
            "-i", wav_path,
            *dur_args,
            "-c:a", "flac",
            "-compression_level", str(compression),
            "-metadata", f"TRACKNUMBER={num}",
            "-metadata", f"TITLE={title}",
            "-metadata", f"ARTIST={artist}",
            "-metadata", f"ALBUM={album_title}",
            "-metadata", f"ALBUMARTIST={album_artist}",
            *([ "-metadata", f"DATE={album_date}"] if album_date else []),
            out_path,
        ]

        print(f"[{num:02d}/{len(tracks)}] {title} ...", end=" ", flush=True)
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print("失敗")
            print(result.stderr[-400:], file=sys.stderr)
            continue

        # 用 metaflac 嵌入封面（FLAC PICTURE block 標準做法）
        if cover_path:
            meta_cmd = [
                "metaflac",
                "--import-picture-from", cover_path,
                out_path,
            ]
            meta_result = subprocess.run(meta_cmd, capture_output=True, text=True)
            cover_ok = "✓cover" if meta_result.returncode == 0 else "封面嵌入失敗"
        else:
            cover_ok = ""

        size_mb = os.path.getsize(out_path) / 1024 / 1024
        print(f"完成 ({size_mb:.1f} MB{', ' + cover_ok if cover_ok else ''})")

    print("\n全部完成！")


def main():
    parser = argparse.ArgumentParser(description="根據 CUE 檔切割 WAV 並轉成 FLAC")
    parser.add_argument("cue", help="CUE 檔路徑")
    parser.add_argument("--out", default=None,
                        help="輸出目錄（預設：CUE 同目錄下的 FLAC 資料夾）")
    parser.add_argument("--level", type=int, default=8, choices=range(0, 13),
                        metavar="0-12", help="FLAC 壓縮等級（預設：8）")
    parser.add_argument("--cover", default=None,
                        help="封面圖片路徑（jpg/png）；不指定則自動偵測；傳入 'none' 強制略過")
    args = parser.parse_args()

    if not os.path.isfile(args.cue):
        sys.exit(f"錯誤：找不到 CUE 檔: {args.cue}")

    cue_dir = os.path.dirname(os.path.abspath(args.cue))
    out_dir = args.out or os.path.join(cue_dir, "FLAC")

    if args.cover and args.cover.lower() == "none":
        cover = None
    elif args.cover:
        cover = os.path.abspath(args.cover)
        if not os.path.isfile(cover):
            sys.exit(f"錯誤：找不到封面圖片: {cover}")
    else:
        cover = find_cover(cue_dir)
        if cover:
            print(f"自動偵測封面：{cover}")

    split_to_flac(args.cue, out_dir, args.level, cover)


if __name__ == "__main__":
    main()
