#!/usr/bin/env python3
"""
Scrape YouTube audio for the budgie classifier dataset.

Reads a CSV with columns: class, url
Downloads each URL as 16kHz mono WAV, organized into folders by class.
Names files sequentially per class: chatter01.wav, chatter02.wav, etc.

Usage:
    python scrape.py urls.csv

Requirements:
    pip install yt-dlp
    brew install ffmpeg
"""

import csv
import sys
import subprocess
from collections import defaultdict
from pathlib import Path

# Where to save files
OUTPUT_BASE = Path.home() / "Desktop" / "budgie_budie" / "data" / "raw"

# yt-dlp config: best audio, convert to 16kHz mono WAV via ffmpeg
YTDLP_OPTS = [
    "yt-dlp",
    "--quiet",
    "--no-warnings",
    "--extract-audio",
    "--audio-format", "wav",
    "--audio-quality", "0",
    "--postprocessor-args", "ffmpeg:-ar 16000 -ac 1",  # 16kHz mono
    "--no-playlist",
]


def main(csv_path: str) -> None:
    # Read and group URLs by class
    rows_by_class: dict[str, list[str]] = defaultdict(list)
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            cls = row["class"].strip()
            url = row["url"].strip()
            if cls and url:
                rows_by_class[cls].append(url)

    total_urls = sum(len(urls) for urls in rows_by_class.values())
    print(f"Found {total_urls} URLs across {len(rows_by_class)} classes\n")

    # Process each class
    success_count = 0
    fail_count = 0
    failures: list[tuple[str, str, str]] = []  # (class, url, error)

    for cls, urls in rows_by_class.items():
        class_dir = OUTPUT_BASE / cls
        class_dir.mkdir(parents=True, exist_ok=True)
        print(f"[{cls}] {len(urls)} URLs → {class_dir}")

        for i, url in enumerate(urls, start=1):
            source_id = f"{cls}{i:02d}"
            output_path = class_dir / f"{source_id}.wav"

            # Skip if already downloaded
            if output_path.exists():
                print(f"  [{i}/{len(urls)}] {source_id}.wav (already exists, skipping)")
                success_count += 1
                continue

            print(f"  [{i}/{len(urls)}] {source_id}.wav  ←  {url}")

            cmd = YTDLP_OPTS + ["-o", str(class_dir / f"{source_id}.%(ext)s"), url]
            result = subprocess.run(cmd, capture_output=True, text=True)

            if result.returncode == 0 and output_path.exists():
                success_count += 1
            else:
                fail_count += 1
                err = result.stderr.strip().split("\n")[-1] if result.stderr else "unknown error"
                failures.append((cls, url, err))
                print(f"    FAILED: {err}")

        print()

    # Summary
    print("=" * 60)
    print(f"Done. {success_count} succeeded, {fail_count} failed.")
    if failures:
        print("\nFailures:")
        for cls, url, err in failures:
            print(f"  [{cls}] {url}")
            print(f"    {err}")
        print("\nYou can re-run the script — successful downloads will be skipped.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python scrape.py urls.csv")
        sys.exit(1)
    main(sys.argv[1])
