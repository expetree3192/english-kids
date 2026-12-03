#!/usr/bin/env python3
"""音檔抽驗：長度、峰值、慢速版本是否真的變慢、有沒有缺檔。

`gen_audio.py` 預設走快速路徑（只檢查檔案存在與大小），所以**定期用這支全掃一次**，
或加字之後抽驗；需要修復壞檔時用 `gen_audio.py --verify-existing`。

用法：
    ./.venv/Scripts/python.exe scripts/verify_audio.py                 # 隨機抽 12 檔
    ./.venv/Scripts/python.exe scripts/verify_audio.py --all           # 全掃（500 檔約 13 分鐘）
    ./.venv/Scripts/python.exe scripts/verify_audio.py --ids owl,ant   # 指定字
    exit code 0 = 全部合格；1 = 有問題
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path
from typing import Iterable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import gen_audio  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
AUDIO_DIR = ROOT / "public" / "audio" / "words"


def all_stems() -> list[str]:
    return sorted({path.name.replace(".slow.mp3", "").replace(".mp3", "") for path in AUDIO_DIR.glob("*.mp3")})


def check(stem: str) -> tuple[bool, str]:
    normal = AUDIO_DIR / f"{stem}.mp3"
    slow = AUDIO_DIR / f"{stem}.slow.mp3"
    if not normal.is_file() or not slow.is_file():
        return False, "缺檔"
    problems = gen_audio.validate_audio(normal)
    problems += [f"slow:{issue}" for issue in gen_audio.validate_audio(slow)]
    if problems:
        return False, "、".join(problems)
    duration, peak = gen_audio.probe(normal)
    slow_duration, _ = gen_audio.probe(slow)
    ratio = slow_duration / duration if duration else 0.0
    if ratio <= 1.1:
        return False, f"慢速版沒變慢（ratio {ratio:.2f}）"
    return True, f"{duration:5.2f}s / {peak:5.1f}dB   slow {slow_duration:5.2f}s   ratio {ratio:4.2f}"


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="音檔抽驗")
    parser.add_argument("--all", action="store_true", help="全掃（慢）")
    parser.add_argument("--ids", help="指定字（逗號分隔）")
    parser.add_argument("--sample", type=int, default=12, help="抽樣數量（預設 12）")
    parser.add_argument("--seed", type=int, default=20261203, help="抽樣種子（固定才能重現）")
    args = parser.parse_args(list(argv) if argv is not None else None)

    stems = all_stems()
    if not stems:
        print(f"沒有任何音檔：{AUDIO_DIR}")
        return 1

    if args.ids:
        targets = [part.strip() for part in args.ids.split(",") if part.strip()]
        missing = [stem for stem in targets if stem not in stems]
        if missing:
            print(f"找不到音檔：{missing}")
            return 1
    elif args.all:
        targets = stems
    else:
        targets = random.Random(args.seed).sample(stems, min(args.sample, len(stems)))

    bad: list[str] = []
    for stem in targets:
        ok, detail = check(stem)
        print(f"{'✓' if ok else '✗'} {stem:18} {detail}")
        if not ok:
            bad.append(f"{stem}：{detail}")

    total_files = len(list(AUDIO_DIR.glob("*.mp3")))
    total_bytes = sum(path.stat().st_size for path in AUDIO_DIR.glob("*.mp3"))
    print()
    print(f"檢查 {len(targets)} / 共 {len(stems)} 字（{total_files} 檔，{total_bytes / 1024:.1f} KB）")
    if bad:
        print(f"不合格 {len(bad)} 個：")
        for item in bad:
            print("  -", item)
        print("修復：gen_audio.py --force --ids <id>，或 --verify-existing 全掃修復")
        return 1
    print("全部合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())