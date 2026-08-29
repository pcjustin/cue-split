#!/usr/bin/env python3
"""
cue_split.py — 根據 CUE 檔切割 WAV/FLAC/APE，輸出 FLAC 或 WAV

用法:
    python3 cue_split.py <cue_file> [--format {flac,wav}] [--out <output_dir>]
                         [--level <0-12>] [--cover <image>]

範例:
    python3 cue_split.py "album.cue"
    python3 cue_split.py "album.cue" --format wav --out ~/Music/output
    python3 cue_split.py "album.cue" --level 8
    python3 cue_split.py "album.cue" --cover cover.jpg
    python3 cue_split.py "album.cue" --cover none     # 強制不嵌入封面
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import unicodedata


def _cue_file_exists(cue_path: str, lines: list[str]) -> bool:
    """CUE 裡 FILE 指定的音訊檔是否真的在同目錄（比對方式同 find_audio_file）"""
    for line in lines:
        m = re.match(r'FILE\s+"(.+)"\s+(\S+)', line.strip(), re.IGNORECASE)
        if not m:
            continue
        cue_dir = os.path.dirname(cue_path) or "."
        wanted = unicodedata.normalize("NFC", m.group(1)).lower()
        try:
            names = os.listdir(cue_dir)
        except OSError:
            return False
        return any(unicodedata.normalize("NFC", f).lower() == wanted for f in names)
    return False


def parse_cue(cue_path: str) -> tuple[dict, list[dict]]:
    """解析 CUE 檔，回傳 (album_meta, tracks)"""
    # 嘗試多種編碼；gbk/big5 幾乎不會解碼失敗，只會產生亂碼，
    # 所以用「FILE 指到的檔案是否真的存在」來確認選對編碼
    lines = None
    for encoding in ("utf-8-sig", "utf-8", "gbk", "big5", "cp1252", "latin-1"):
        try:
            with open(cue_path, encoding=encoding) as f:
                candidate = f.readlines()
        except (UnicodeDecodeError, LookupError):
            continue
        if lines is None:
            lines = candidate
        if _cue_file_exists(cue_path, candidate):
            lines = candidate
            break
    if lines is None:
        sys.exit(f"錯誤：無法讀取 CUE 檔（嘗試了多種編碼）: {cue_path}")

    album: dict = {}
    tracks: list[dict] = []
    current: dict | None = None

    for line in lines:
        line = line.strip()

        m = re.match(r'FILE\s+"(.+)"\s+(\S+)', line, re.IGNORECASE)
        if m:
            album["file"] = m.group(1)
            album["file_type"] = m.group(2).upper()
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


def find_audio_file(cue_dir: str, filename: str) -> str:
    """在 CUE 同目錄下找來源音訊檔（忽略大小寫）"""
    if not filename:
        sys.exit("錯誤：CUE 檔中沒有找到 FILE 指定的來源音訊檔")

    target = os.path.join(cue_dir, filename)
    if os.path.isfile(target):
        return target

    # 大小寫與 Unicode 正規化（NFC/NFD）不敏感搜尋
    wanted = unicodedata.normalize("NFC", filename).lower()
    for f in os.listdir(cue_dir):
        if unicodedata.normalize("NFC", f).lower() == wanted:
            return os.path.join(cue_dir, f)

    sys.exit(f"錯誤：找不到來源音訊檔 '{filename}'（在 {cue_dir}）")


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


def truncate_filename_component(name: str, max_bytes: int) -> str:
    """將檔名限制在指定位元組長度內，避免超過檔案系統上限"""
    if max_bytes <= 0:
        return ""

    normalized = unicodedata.normalize("NFD", name)
    encoded = normalized.encode("utf-8")
    if len(encoded) <= max_bytes:
        return name

    truncated = encoded[:max_bytes]
    while truncated:
        try:
            return unicodedata.normalize("NFC", truncated.decode("utf-8")).rstrip(" .")
        except UnicodeDecodeError:
            truncated = truncated[:-1]

    return ""


def build_output_name(num: int, title: str, extension: str,
                      max_component_bytes: int = 240) -> str:
    """建立不超過檔名長度上限的輸出檔名"""
    prefix = f"{num:02d}. "
    safe_title = safe_filename(title)
    reserved = len(unicodedata.normalize("NFD", prefix + extension).encode("utf-8"))
    title_limit = max_component_bytes - reserved
    if title_limit <= 0:
        return f"{num:02d}{extension}"

    trimmed_title = truncate_filename_component(safe_title, title_limit)
    if not trimmed_title:
        return f"{num:02d}{extension}"

    return f"{prefix}{trimmed_title}{extension}"


def _parse_int(value: object) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def detect_wav_codec(source_path: str) -> str:
    """偵測適合輸出 WAV 的 PCM codec，盡量保留原始位元深度"""
    probe_cmd = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "a:0",
        "-show_entries", "stream=sample_fmt,bits_per_raw_sample,bits_per_sample",
        "-of", "json",
        source_path,
    ]
    result = subprocess.run(probe_cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return "pcm_s16le"

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return "pcm_s16le"

    streams = data.get("streams") or []
    if not streams:
        return "pcm_s16le"

    stream = streams[0]
    sample_fmt = str(stream.get("sample_fmt", "")).lower()
    bit_depth = _parse_int(stream.get("bits_per_raw_sample"))
    if bit_depth is None:
        bit_depth = _parse_int(stream.get("bits_per_sample"))

    if bit_depth == 8:
        return "pcm_u8"
    if bit_depth == 16:
        return "pcm_s16le"
    if bit_depth == 24:
        return "pcm_s24le"
    if bit_depth == 32:
        return "pcm_s32le"
    if sample_fmt in {"flt", "fltp"}:
        return "pcm_f32le"
    if sample_fmt in {"dbl", "dblp"}:
        return "pcm_f64le"
    if sample_fmt in {"u8", "u8p"}:
        return "pcm_u8"
    if sample_fmt in {"s16", "s16p"}:
        return "pcm_s16le"
    if sample_fmt in {"s32", "s32p"}:
        return "pcm_s32le"
    return "pcm_s16le"


def build_output_config(output_format: str, compression: int,
                        source_path: str) -> dict[str, object]:
    if output_format == "wav":
        return {
            "label": "WAV",
            "extension": ".wav",
            "codec_args": ["-c:a", detect_wav_codec(source_path)],
            "supports_cover": False,
        }

    return {
        "label": "FLAC",
        "extension": ".flac",
        "codec_args": ["-c:a", "flac", "-compression_level", str(compression)],
        "supports_cover": True,
    }


def import_cover_art(cover_path: str, out_path: str, attempts: int = 3) -> bool:
    meta_cmd = [
        "metaflac",
        "--import-picture-from", cover_path,
        out_path,
    ]
    for attempt in range(attempts):
        meta_result = subprocess.run(meta_cmd, capture_output=True, text=True)
        if meta_result.returncode == 0:
            return True
        if attempt + 1 < attempts:
            time.sleep(0.2 * (attempt + 1))
    return False


def split_audio(cue_path: str, out_dir: str, output_format: str, compression: int,
                cover_path: str | None = None) -> None:
    cue_dir = os.path.dirname(os.path.abspath(cue_path))
    album, tracks = parse_cue(cue_path)

    if not tracks:
        sys.exit("錯誤：CUE 檔中沒有找到任何音軌")

    source_path = find_audio_file(cue_dir, album.get("file", ""))
    source_ext = os.path.splitext(source_path)[1].lower()
    if source_ext not in {".wav", ".flac", ".ape"}:
        declared_type = album.get("file_type", "未知")
        sys.exit(
            f"錯誤：目前只支援 WAV/FLAC/APE 來源檔；CUE 宣告為 {declared_type}，"
            f"檔案為 {source_path}"
        )

    output_config = build_output_config(output_format, compression, source_path)
    output_ext = str(output_config["extension"])
    codec_args = list(output_config["codec_args"])
    supports_cover = bool(output_config["supports_cover"])

    os.makedirs(out_dir, exist_ok=True)

    album_title  = album.get("title", "Unknown Album")
    album_artist = album.get("artist", "Unknown Artist")
    album_date   = album.get("date", "")

    print(f"專輯：{album_title}  演出者：{album_artist}")
    print(f"來源：{source_path}")
    print(f"輸出格式：{output_config['label']}")
    if supports_cover:
        print(f"封面：{cover_path or '（無）'}")
    else:
        if cover_path:
            print(f"封面：{cover_path}（WAV 不嵌入封面，已略過）")
        else:
            print("封面：WAV 不嵌入封面")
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

        out_name = build_output_name(num, title, output_ext)
        out_path = os.path.join(out_dir, out_name)

        cmd = [
            "ffmpeg", "-y",
            "-i", source_path,
            "-ss", f"{start:.6f}",
            *dur_args,
            "-map", "0:a:0",
            *codec_args,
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
        if supports_cover and cover_path:
            cover_ok = "✓cover" if import_cover_art(cover_path, out_path) else "封面嵌入失敗"
        else:
            cover_ok = ""

        size_mb = os.path.getsize(out_path) / 1024 / 1024
        print(f"完成 ({size_mb:.1f} MB{', ' + cover_ok if cover_ok else ''})")

    print("\n全部完成！")


def main():
    parser = argparse.ArgumentParser(description="根據 CUE 檔切割 WAV/FLAC/APE，輸出 FLAC 或 WAV")
    parser.add_argument("cue", help="CUE 檔路徑")
    parser.add_argument("--format", default="flac", choices=("flac", "wav"),
                        help="輸出格式（預設：flac）")
    parser.add_argument("--out", default=None,
                        help="輸出目錄（預設：CUE 同目錄下的 FLAC 或 WAV 資料夾）")
    parser.add_argument("--level", type=int, default=8, choices=range(0, 13),
                        metavar="0-12", help="FLAC 壓縮等級（僅 format=flac 時有效，預設：8）")
    parser.add_argument("--cover", default=None,
                        help="封面圖片路徑（jpg/png）；不指定則自動偵測；傳入 'none' 強制略過；僅 FLAC 輸出可嵌入")
    args = parser.parse_args()

    if not os.path.isfile(args.cue):
        sys.exit(f"錯誤：找不到 CUE 檔: {args.cue}")

    cue_dir = os.path.dirname(os.path.abspath(args.cue))
    out_dir = args.out or os.path.join(cue_dir, args.format.upper())

    if args.cover and args.cover.lower() == "none":
        cover = None
    elif args.format == "wav":
        cover = None
    elif args.cover:
        cover = os.path.abspath(args.cover)
        if not os.path.isfile(cover):
            sys.exit(f"錯誤：找不到封面圖片: {cover}")
    else:
        cover = find_cover(cue_dir)
        if cover:
            print(f"自動偵測封面：{cover}")

    split_audio(args.cue, out_dir, args.format, args.level, cover)


if __name__ == "__main__":
    main()
