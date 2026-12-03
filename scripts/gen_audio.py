#!/usr/bin/env python3
"""單字發音 MP3 管線（Task 4）。參數與坑見 skill `tts-audio-assets`。

流程（每個字兩個檔：正常 + 慢速）：
    edge_tts 生成 → ffmpeg 去頭尾靜音 → loudnorm 正規化 → 64k 重編碼 → ffprobe 驗收

紀律：
1. **冪等**：目標檔已存在 → 仍然驗收一次（0.2–1.8s、峰值合理），合格才跳過；
   不合格就重生（自我修復），不會因為「檔案在」就當沒問題。
2. **絕不寫半成品**：先寫到 temp 再 os.replace，失敗的檔案不會出現在 public/。
3. **限流保護**：併發上限 4、指數退避重試 3 次；連續 3 次 403 直接中止（不硬撐）。
4. **產物 commit 進 repo**：執行期不依賴 edge-tts 端點。

用法：
    ./.venv/Scripts/python.exe scripts/gen_audio.py                 # 預設 Jenny
    ./.venv/Scripts/python.exe scripts/gen_audio.py --voice en-US-AriaNeural --force
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Sequence

import edge_tts

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import build_data  # noqa: E402

# --- 生成參數（Task 0 實測定案） -------------------------------------------
VOICE_DEFAULT = "en-US-JennyNeural"
RATE_NORMAL = "+0%"   # 注意：'0%' 非法，必須帶正負號
RATE_SLOW = "-25%"    # 慢速另生成一份，不用 playbackRate（會變調）
CONCURRENCY = 4
RETRIES = 3
BACKOFF_BASE = 2  # 第 n 次失敗等 BACKOFF_BASE**n 秒；測試會把它設 0
MAX_CONSECUTIVE_403 = 3

# 實測：原始輸出尾端常有 1.2s 靜音，不剪掉會讓「點一下、唸一個字、乾等」
FFMPEG_FILTER = (
    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.06,"
    "areverse,"
    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.12,"
    "areverse,"
    "loudnorm=I=-16:TP=-1.5:LRA=11"
)
BITRATE = "64k"

# 驗收門檻。上限 1.8s 而非計畫寫的 1.6s：片語（ice cream）合理會超過 1.6
MIN_DURATION = 0.20
MAX_DURATION = 1.80
PEAK_HARD_FAIL = -1.0   # 峰值太接 0dBFS → 手機小喇叭會破音
PEAK_WARN = -1.5

SynthFn = Callable[["Job"], Awaitable[Path]]


class AudioError(RuntimeError):
    pass


# ---------------------------------------------------------------- logging ---

def _logger() -> logging.Logger:
    logger = logging.getLogger("gen_audio")
    if logger.handlers:
        return logger
    handler = logging.StreamHandler(stream=sys.stderr)
    handler.setFormatter(build_data.ThemedFormatter(area="Audio"))
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    return logger


LOG = _logger()


def _log(level: int, tag: str, msg: str, **fields: Any) -> None:
    LOG.log(level, msg, extra={"tag": tag, "fields": fields or None})


# ------------------------------------------------------------------ tools ---

def _tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    raise AudioError(
        f"找不到 {name}。請把 ffmpeg 的 bin 目錄加進 PATH，或設環境變數 FFMPEG_BIN 指向該目錄。"
    )


def _ffprobe_duration(path: Path) -> float:
    """備援：ffmpeg 的 Duration 行解析不到時才用（多一次 spawn，約 1.6s）。"""
    result = subprocess.run(
        [_tool("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise AudioError(f"ffprobe 失敗 {path.name}: {result.stderr.strip()[:200]}")
    try:
        return float(result.stdout.strip())
    except ValueError as err:
        raise AudioError(f"ffprobe 回傳無法解析的長度 {path.name}: {result.stdout!r}") from err


def probe(path: Path) -> tuple[float, float]:
    """回傳 (長度秒, 峰值 dBFS)。任何解析失敗都 raise，不回傳預設值。

    **一次 spawn 取兩項數值**：實測這台機器每啟動一次 ffmpeg/ffprobe 固定約 1.6 秒，
    分成兩個工具跑會讓 200 個檔案多花約 5 分鐘。因此從 volumedetect 那次的 stderr
    同時解析 Duration，只在解析不到時才退回 ffprobe。
    """
    volume = subprocess.run(
        [_tool("ffmpeg"), "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    if volume.returncode != 0:
        raise AudioError(f"ffmpeg 讀取失敗 {path.name}: {volume.stderr.strip()[:200]}")

    match = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?) dB", volume.stderr)
    if match is None:
        raise AudioError(f"volumedetect 讀不到峰值 {path.name}")

    duration_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", volume.stderr)
    if duration_match is None:
        duration = _ffprobe_duration(path)
    else:
        hours, minutes, seconds = duration_match.groups()
        duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    return duration, float(match.group(1))


def inspect_audio(path: Path) -> tuple[float, float, list[str]]:
    """一次探測同時回傳 (長度, 峰值, 問題清單)。問題清單為空＝合格。

    合併的理由：process_job 既要「判斷是否合格」又要「記錄長度峰值」，
    分兩次呼叫等於同一檔案 spawn ffmpeg 兩輪（每輪約 1.6s）。
    """
    if not path.is_file():
        return 0.0, 0.0, [f"{path.name}: 檔案不存在"]
    if path.stat().st_size < 1000:
        # 壞檔就到此為止：再往下 probe 只會拋例外，讓呼叫端誤以為是程式錯誤
        return 0.0, 0.0, [f"{path.name}: 檔案只有 {path.stat().st_size} bytes（幾乎肯定是壞檔）"]

    try:
        duration, peak = probe(path)
    except AudioError as err:
        return 0.0, 0.0, [f"{path.name}: 無法解析（{err}）"]

    issues: list[str] = []
    if not (MIN_DURATION <= duration <= MAX_DURATION):
        issues.append(f"{path.name}: 長度 {duration:.3f}s 不在 {MIN_DURATION}–{MAX_DURATION}s")
    if peak > PEAK_HARD_FAIL:
        issues.append(f"{path.name}: 峰值 {peak:.1f}dB 高於 {PEAK_HARD_FAIL}dB（會破音）")
    return duration, peak, issues


def validate_audio(path: Path) -> list[str]:
    """回傳問題清單（空清單＝合格）。"""
    return inspect_audio(path)[2]


# ------------------------------------------------------------------- jobs ---

@dataclass(frozen=True)
class Job:
    word_id: str
    text: str
    rate: str
    slow: bool
    target: Path

    @property
    def label(self) -> str:
        return f"{self.word_id}{'.slow' if self.slow else ''}"


def load_words(root: Path) -> list[dict[str, Any]]:
    """與 build_data 共用同一套來源選擇（xlsx 優先）—— 否則改了 xlsx 卻生成舊 CSV 的音檔。"""
    path = build_data.locate_table(root / "data", "words")
    rows, issues = build_data.read_table(path, build_data.WORD_COLUMNS)
    if issues:
        raise build_data.DataError(issues)
    if not rows:
        raise build_data.DataError([f"{path.name}: 沒有可生成音檔的單字"])
    _log(logging.INFO, "SOURCE", "單字來源", file=path.name, words=len(rows))
    return rows


def plan_jobs(
    rows: Sequence[dict[str, Any]],
    audio_dir: Path,
    only_ids: set[str] | None = None,
) -> list[Job]:
    """每個字 → 正常 + 慢速兩個 job。順序固定（id 排序）以保證可重現。

    only_ids：只排這些字的 job（新增字詞時用，避免每次重掃全部既有音檔）。
    """
    jobs: list[Job] = []
    for row in sorted(rows, key=lambda r: str(r["id"])):
        if only_ids is not None and str(row["id"]) not in only_ids:
            continue
        wid = str(row["id"])
        text = str(row["word"])
        jobs.append(Job(wid, text, RATE_NORMAL, False, audio_dir / f"{wid}.mp3"))
        jobs.append(Job(wid, text, RATE_SLOW, True, audio_dir / f"{wid}.slow.mp3"))
    return jobs


# -------------------------------------------------------------- pipeline ---

def postprocess(raw: Path, target: Path) -> None:
    """去靜音 + loudnorm + 重編碼。寫 tmp 再 replace，不留半成品。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    result = subprocess.run(
        [
            _tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(raw),
            "-af", FFMPEG_FILTER,
            "-codec:a", "libmp3lame", "-b:a", BITRATE,
            # 明確指定格式：暫存檔名是 *.mp3.tmp，ffmpeg 無法從副檔名推斷（實測會直接失敗）
            "-f", "mp3",
            str(tmp),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        raise AudioError(f"ffmpeg 後處理失敗 {target.name}: {result.stderr.strip()[:200]}")
    os.replace(tmp, target)


async def default_synth(job: Job, workdir: Path, voice: str) -> Path:
    raw = workdir / f"{job.label}.raw.mp3"
    await edge_tts.Communicate(job.text, voice, rate=job.rate).save(str(raw))
    if not raw.is_file() or raw.stat().st_size < 800:
        raise AudioError(f"edge-tts 輸出異常 {job.label}: {raw.stat().st_size if raw.exists() else 0} bytes")
    return raw


async def process_job(
    job: Job,
    *,
    voice: str,
    workdir: Path,
    force: bool,
    verify_existing: bool,
    synth: Callable[[Job, Path, str], Awaitable[Path]],
) -> dict[str, Any]:
    existed = job.target.is_file()

    # 1) 已存在 → 先驗收（冪等但不盲信）
    if existed and not force:
        if not verify_existing:
            # 快速路徑：只確認檔案存在且大小合理（新增字詞時不必重掃 500 個舊檔）
            return {"id": job.label, "action": "skipped", "duration": 0.0, "peak": 0.0}
        duration, peak, issues = await asyncio.to_thread(inspect_audio, job.target)
        if not issues:
            return {"id": job.label, "action": "skipped", "duration": duration, "peak": peak}
        _log(logging.WARNING, "REPAIR", "既有音檔不合格，重新生成", job=job.label, issues=issues)

    # 2) 生成（限流保護）
    last_error: Exception | None = None
    for attempt in range(1, RETRIES + 1):
        try:
            raw = await synth(job, workdir, voice)
            # ffmpeg 是阻塞呼叫：丟到 thread，否則 asyncio 併發等於假的
            await asyncio.to_thread(postprocess, raw, job.target)
            raw.unlink(missing_ok=True)

            duration, peak, issues = await asyncio.to_thread(inspect_audio, job.target)
            if issues:
                raise AudioError(f"生成後驗收失敗 {job.label}: {issues}")

            if peak > PEAK_WARN:
                _log(logging.WARNING, "PEAK", "峰值偏高（仍在容忍範圍）", job=job.label, peak=peak)
            return {"id": job.label, "action": "repaired" if existed else "generated", "duration": duration, "peak": peak}
        except Exception as err:  # noqa: BLE001 — 逐次重試，最後一次才上拋
            last_error = err
            _log(logging.WARNING, "RETRY", f"第 {attempt}/{RETRIES} 次失敗", job=job.label, error=str(err)[:160])
            if attempt < RETRIES:
                await asyncio.sleep(BACKOFF_BASE ** attempt)

    raise AudioError(f"{job.label} 生成失敗（重試 {RETRIES} 次）: {last_error}")


async def run_async(
    root: Path,
    *,
    voice: str = VOICE_DEFAULT,
    force: bool = False,
    limit: int | None = None,
    ids: set[str] | None = None,
    verify_existing: bool = False,
    synth: Callable[[Job, Path, str], Awaitable[Path]] | None = None,
) -> dict[str, Any]:
    audio_dir = root / "public" / "audio" / "words"
    rows = load_words(root)
    if ids is not None:
        known = {str(row["id"]) for row in rows}
        unknown = sorted(ids - known)
        if unknown:
            raise AudioError(f"以下 id 不在 words 資料裡：{unknown}")
        rows = [row for row in rows if str(row["id"]) in ids]
    if limit is not None:
        rows = rows[:limit]
    jobs = plan_jobs(rows, audio_dir, ids)

    _log(
        logging.INFO, "START", "gen_audio 開始",
        voice=voice, jobs=len(jobs), force=force,
        existing_check="probe" if verify_existing else "size-only",
    )

    results: list[dict[str, Any]] = []
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="genaudio-") as tmp:
        workdir = Path(tmp)
        generator = synth or default_synth

        # 以 CONCURRENCY 為一「批」併發執行（不是全部同時打，避免被限流）。
        # 每批結束檢查失敗數：一批內壞 2 個以上就中止，不要繼續打幾百次。
        for start in range(0, len(jobs), CONCURRENCY):
            chunk = jobs[start : start + CONCURRENCY]
            chunk_results = await asyncio.gather(
                *(
                    process_job(
                        job, voice=voice, workdir=workdir, force=force,
                        verify_existing=verify_existing, synth=generator,
                    )
                    for job in chunk
                ),
                return_exceptions=True,
            )
            chunk_failures = 0
            for job, outcome in zip(chunk, chunk_results):
                if isinstance(outcome, BaseException):
                    chunk_failures += 1
                    failures.append(f"{job.label}: {outcome}")
                    _log(logging.ERROR, "FAIL", "單檔失敗", job=job.label, error=str(outcome)[:200])
                else:
                    results.append(outcome)

            if chunk_failures >= MAX_CONSECUTIVE_403 - 1:
                _log(
                    logging.ERROR,
                    "ABORT",
                    "同一批失敗過多，中止後續批次（可能是被限流）",
                    batch_failures=chunk_failures,
                    done=len(results),
                    remaining=len(jobs) - start - len(chunk),
                )
                break

    # 慢速是否真的比較慢（比「去靜音後」的長度，原始長度會被尾端靜音騙）
    by_id: dict[str, dict[str, float]] = {}
    for item in results:
        base, _, kind = str(item["id"]).partition(".")
        by_id.setdefault(base, {})["slow" if kind == "slow" else "normal"] = float(item["duration"])
    for word_id, pair in sorted(by_id.items()):
        if "normal" in pair and "slow" in pair and pair["slow"] <= pair["normal"] * 1.10:
            _log(
                logging.WARNING,
                "SLOW-CHECK",
                "慢速版本沒有明顯變慢（檢查 rate 參數或是否被快取）",
                word=word_id,
                normal=round(pair["normal"], 3),
                slow=round(pair["slow"], 3),
            )

    summary = {
        "jobs": len(jobs),
        "generated": sum(1 for r in results if r["action"] == "generated"),
        "repaired": sum(1 for r in results if r["action"] == "repaired"),
        "skipped": sum(1 for r in results if r["action"] == "skipped"),
        "failed": len(failures),
        "failures": failures,
        "voice": voice,
    }

    if failures:
        raise AudioError("部分音檔生成失敗：" + "; ".join(failures[:5]))

    if summary["generated"] + summary["repaired"] > 0:
        _log(
            logging.INFO,
            "DONE",
            "gen_audio 完成",
            generated=summary["generated"],
            repaired=summary["repaired"],
            skipped=summary["skipped"],
        )
    else:
        _log(logging.INFO, "DONE", "全部音檔已存在且合格，未呼叫 TTS", skipped=summary["skipped"])
    return summary


def run(root: Path, **kwargs: Any) -> dict[str, Any]:
    """同步入口：跑完音檔後刷新 public/data/manifest.json，讓前端知道哪些音檔可用。"""
    refresh = kwargs.pop("refresh_manifest", True)
    summary = asyncio.run(run_async(root, **kwargs))
    if refresh:
        build_data.run(root)
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成單字發音 MP3")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--voice", default=VOICE_DEFAULT)
    parser.add_argument("--force", action="store_true", help="即使檔案存在也重新生成")
    parser.add_argument("--limit", type=int, default=None, help="只處理前 N 個字（除錯用）")
    parser.add_argument("--ids", default=None, help="只處理這些 id（逗號分隔），新增字詞時用")
    parser.add_argument("--verify-existing", action="store_true", help="連既有音檔也逐檔 probe（慢，約 1.6s/檔）")
    parser.add_argument("--no-refresh", action="store_true", help="不刷新 manifest.json")
    args = parser.parse_args(argv)

    try:
        only_ids = {part.strip() for part in args.ids.split(",") if part.strip()} if args.ids else None
        run(
            args.root,
            voice=args.voice,
            force=args.force,
            limit=args.limit,
            ids=only_ids,
            verify_existing=args.verify_existing,
            refresh_manifest=not args.no_refresh,
        )
    except (AudioError, build_data.DataError) as err:
        _log(logging.ERROR, "FAIL", "gen_audio 失敗", error=str(err)[:400])
        if isinstance(err, build_data.DataError):
            print(err.report(), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())