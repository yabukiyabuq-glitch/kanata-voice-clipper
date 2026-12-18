"""記録ページから保存したCSVを読み、YouTubeの音声を一括で切り出す。

使い方:
    python clip.py kanata-voice_20261218-2333.csv
    python clip.py 記録.csv --pad 0.2 --cookies-from-browser firefox

必要なもの: Python 3.10 以上 / yt-dlp (pip install yt-dlp) / ffmpeg (PATH が通っていること)
"""
import argparse
import csv
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent
BAD_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]')


def to_sec(v: str) -> float:
    v = v.strip()
    if re.fullmatch(r"\d+(\.\d+)?", v):
        return float(v)
    total = 0.0
    for part in v.split(":"):
        total = total * 60 + float(part)
    return total


def safe(text: str, limit: int) -> str:
    text = BAD_CHARS.sub("", text).strip().rstrip(".")
    return text[:limit]


def ytdlp_cmd() -> list:
    exe = shutil.which("yt-dlp")
    return [exe] if exe else [sys.executable, "-m", "yt_dlp"]


def fetch_audio(vid: str, cache: Path, cookies: str | None) -> Path:
    found = [p for p in cache.glob(f"{vid}.*") if p.suffix not in (".part", ".ytdl")]
    if found:
        return found[0]
    print(f"  ダウンロード中: {vid}")
    cmd = ytdlp_cmd() + ["-f", "bestaudio/best", "-o", str(cache / "%(id)s.%(ext)s"), "--no-playlist"]
    if cookies:
        cmd += ["--cookies-from-browser", cookies]
    cmd.append(f"https://www.youtube.com/watch?v={vid}")
    subprocess.run(cmd, check=True)
    found = [p for p in cache.glob(f"{vid}.*") if p.suffix not in (".part", ".ytdl")]
    if not found:
        raise RuntimeError(f"{vid} の音声ファイルが見つかりません")
    return found[0]


def main() -> int:
    ap = argparse.ArgumentParser(description="CSVの記録どおりにYouTube音声を切り出す")
    ap.add_argument("csv", type=Path, help="記録ページで保存したCSV")
    ap.add_argument("--out", type=Path, default=BASE / "output", help="出力先 (既定: このフォルダの output)")
    ap.add_argument("--cache", type=Path, default=BASE / "cache", help="元音声の置き場 (既定: このフォルダの cache)")
    ap.add_argument("--pad", type=float, default=0.0, help="前後に足す余白の秒数 (既定 0)")
    ap.add_argument("--rate", type=int, default=48000, help="サンプリングレート (既定 48000)")
    ap.add_argument("--stereo", action="store_true", help="モノラルにせずステレオで出す")
    ap.add_argument("--cookies-from-browser", dest="cookies", help="メン限など用。例: firefox / chrome")
    a = ap.parse_args()

    if not shutil.which("ffmpeg"):
        print("ffmpeg が見つかりません。インストールして PATH を通してください。")
        return 1

    with a.csv.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for col in ("video_id", "in", "out"):
        if rows and col not in rows[0]:
            print(f"CSV に {col} 列がありません")
            return 1

    a.cache.mkdir(parents=True, exist_ok=True)
    if a.out.exists() and any(a.out.rglob("*.wav")):
        print(f"注意: {a.out} に前回のファイルがあります。連番は毎回CSVの順に振り直すので、")
        print("      古いファイルが混ざらないよう、作り直すときは output フォルダを空にしてから実行してください。\n")
    counters = defaultdict(int)
    made = failed = 0
    sources = {}

    for i, r in enumerate(rows, start=2):
        vid = r["video_id"].strip()
        cat = safe(r.get("category") or "その他", 40) or "その他"
        counters[cat] += 1
        try:
            start, end = to_sec(r["in"]), to_sec(r["out"])
            if end <= start:
                raise ValueError("OUT が IN より前")
        except Exception as e:
            print(f"[{i}行目] 時刻が読めません: {e}")
            failed += 1
            continue

        stem = f"{cat}_{counters[cat]:03d}"
        text = safe(r.get("text") or "", 16)
        if text:
            stem += f"_{text}"
        dest = a.out / cat / f"{stem}.wav"
        try:
            if vid not in sources:
                sources[vid] = fetch_audio(vid, a.cache, a.cookies)
            src = sources[vid]
        except Exception as e:
            print(f"[{i}行目] {vid} の取得に失敗しました。yt-dlp が入っているか (pip install -U yt-dlp)、動画が公開中かを確認してください。")
            sources[vid] = None
            failed += 1
            continue
        if src is None:
            failed += 1
            continue

        s = max(0.0, start - a.pad)
        dur = (end + a.pad) - s
        dest.parent.mkdir(parents=True, exist_ok=True)
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
               "-ss", f"{s:.3f}", "-i", str(src), "-t", f"{dur:.3f}",
               "-vn", "-ar", str(a.rate), "-ac", "2" if a.stereo else "1",
               "-c:a", "pcm_s16le", str(dest)]
        res = subprocess.run(cmd)
        if res.returncode == 0:
            made += 1
            print(f"  {dest.relative_to(a.out)}  ({dur:.1f}秒)")
        else:
            failed += 1
            print(f"[{i}行目] ffmpeg が失敗しました")

    print(f"\n完了: 作成 {made} / 失敗 {failed}")
    print(f"出力先: {a.out}")
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
