"""Task 4 驗收：scripts/gen_audio.py。

測試不打網路 —— 一律注入假的 synth（複製一個本地生成的音檔），
真打 edge-tts 的驗證由 `gen_audio.py` 的實跑負責（見 CHANGELOG/計畫 Task 4 證據表）。
ffmpeg 是硬需求，沒有就整檔 skip（不要用假的編碼器假裝測過）。
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import gen_audio

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="需要 ffmpeg")

WORDS_CSV = (
    "id,word,pos,zh,topic,level,image_type,image_value,example_en,example_zh,ipa,note\n"
    "dog,dog,noun,狗,animals,1,emoji,🐶,A dog can run.,狗會跑。,/dɔɡ/,\n"
    "cat,cat,noun,貓,animals,1,emoji,🐱,The cat is sleeping.,貓在睡覺。,/kæt/,\n"
)


def ffmpeg(*args: str) -> None:
    result = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr[:400]


def make_tone(path: Path, seconds: float = 0.5, volume: str = "0.25") -> Path:
    """音量壓低到約 -12dB，模擬 edge-tts 的原始輸出（峰值不會貼 0dB）。"""
    ffmpeg("-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
           "-af", f"volume={volume}", "-codec:a", "libmp3lame", "-b:a", "64k", str(path))
    return path


def make_silence(path: Path, seconds: float = 3.0) -> Path:
    ffmpeg("-f", "lavfi", "-i", f"anullsrc=r=24000:cl=mono:d={seconds}",
           "-codec:a", "libmp3lame", "-b:a", "64k", str(path))
    return path


def make_project(tmp_path: Path) -> Path:
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "public" / "audio" / "words").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "words.csv").write_bytes(WORDS_CSV.encode("utf-8"))
    return tmp_path


def fake_synth(source: Path) -> tuple[object, list[str]]:
    """回傳 (synth, calls)。synth 會把 source 複製成 raw 檔，模擬 edge-tts 輸出。"""
    calls: list[str] = []

    async def _synth(job: gen_audio.Job, workdir: Path, voice: str) -> Path:
        calls.append(f"{job.label}@{voice}")
        dest = workdir / f"{job.label}.raw.mp3"
        shutil.copyfile(source, dest)
        return dest

    return _synth, calls


# ------------------------------------------------------------ plan / probe ---

def test_plan_jobs_creates_normal_and_slow_per_word(tmp_path: Path) -> None:
    jobs = gen_audio.plan_jobs(
        [{"id": "dog", "word": "dog"}, {"id": "cat", "word": "cat"}],
        tmp_path / "audio",
    )
    assert [j.label for j in jobs] == ["cat", "cat.slow", "dog", "dog.slow"]
    assert [j.rate for j in jobs] == [gen_audio.RATE_NORMAL, gen_audio.RATE_SLOW] * 2
    assert jobs[0].target.name == "cat.mp3"
    assert jobs[1].target.name == "cat.slow.mp3"


def test_plan_jobs_is_deterministic_regardless_of_row_order(tmp_path: Path) -> None:
    rows = [{"id": "dog", "word": "dog"}, {"id": "cat", "word": "cat"}]
    first = [j.label for j in gen_audio.plan_jobs(rows, tmp_path)]
    second = [j.label for j in gen_audio.plan_jobs(list(reversed(rows)), tmp_path)]
    assert first == second


def test_probe_reads_duration_and_peak(tmp_path: Path) -> None:
    """不猜絕對 dB 值（ffmpeg 的 sine 實際輸出約 -18dB，和直覺不同）；
    改驗「音量調大 → 量到的峰值確實變大」，這是 probe 有沒有真的解析到數值的證明。"""
    quiet = make_tone(tmp_path / "quiet.mp3", seconds=0.5, volume="0.1")
    loud = make_tone(tmp_path / "loud.mp3", seconds=0.5, volume="1.0")

    duration, quiet_peak = gen_audio.probe(quiet)
    _, loud_peak = gen_audio.probe(loud)

    assert 0.45 <= duration <= 0.60
    assert loud_peak > quiet_peak + 6, f"音量放大 10 倍應至少高 6dB：quiet={quiet_peak} loud={loud_peak}"
    assert quiet_peak < 0 and loud_peak < 0


def test_validate_accepts_processed_tone(tmp_path: Path) -> None:
    raw = make_tone(tmp_path / "raw.mp3", seconds=0.5)
    target = tmp_path / "out.mp3"
    gen_audio.postprocess(raw, target)
    assert gen_audio.validate_audio(target) == []


def test_validate_rejects_too_long(tmp_path: Path) -> None:
    long_file = make_silence(tmp_path / "long.mp3", seconds=3.0)
    issues = gen_audio.validate_audio(long_file)
    assert any("長度" in i for i in issues)


def test_validate_rejects_tiny_file(tmp_path: Path) -> None:
    tiny = tmp_path / "tiny.mp3"
    tiny.write_bytes(b"ID3")
    issues = gen_audio.validate_audio(tiny)
    assert any("bytes" in i for i in issues)


def test_postprocess_trims_leading_and_trailing_silence(tmp_path: Path) -> None:
    """原始輸出像 edge-tts：前 0.5s 靜音 + 0.4s 語音 + 1.0s 靜音 → 剪完應接近 0.4s。"""
    raw = tmp_path / "padded.mp3"
    ffmpeg(
        "-f", "lavfi", "-i", "sine=frequency=440:duration=0.4",
        "-af", "volume=0.25,adelay=500,apad=pad_dur=1.0",
        "-codec:a", "libmp3lame", "-b:a", "64k", str(raw),
    )
    before, _ = gen_audio.probe(raw)
    target = tmp_path / "trimmed.mp3"
    gen_audio.postprocess(raw, target)
    after, peak = gen_audio.probe(target)

    assert before > 1.7, "測試素材本身應該有大量靜音"
    assert 0.35 <= after <= 0.75, f"修剪後應接近 0.4s，實得 {after}"
    assert peak <= -1.0


# ------------------------------------------------------------------- run ----

def test_run_generates_then_skips_on_second_pass(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    tone = make_tone(tmp_path / "tone.mp3", seconds=0.5)
    synth, calls = fake_synth(tone)

    first = asyncio.run(gen_audio.run_async(root, synth=synth))
    assert first["generated"] == 4 and first["skipped"] == 0
    assert len(calls) == 4

    second = asyncio.run(gen_audio.run_async(root, synth=synth))
    assert second["generated"] == 0 and second["skipped"] == 4
    assert len(calls) == 4, "第二次不該再呼叫 TTS"

    files = sorted(p.name for p in (root / "public" / "audio" / "words").iterdir())
    assert files == ["cat.mp3", "cat.slow.mp3", "dog.mp3", "dog.slow.mp3"]


def test_run_repairs_invalid_existing_file(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    target_dir = root / "public" / "audio" / "words"
    make_silence(target_dir / "dog.mp3", seconds=3.0)  # 壞檔：太長
    tone = make_tone(tmp_path / "tone.mp3", seconds=0.5)
    synth, _ = fake_synth(tone)

    summary = asyncio.run(gen_audio.run_async(root, synth=synth, verify_existing=True))
    assert summary["repaired"] == 1
    assert gen_audio.validate_audio(target_dir / "dog.mp3") == [], "壞檔應被自我修復"


def test_fast_path_skips_without_probing_existing(tmp_path: Path) -> None:
    """預設（快速路徑）不 probe 既有檔 —— 新增字詞時要能秒級跳過 500 個舊檔。

    代價：壞檔不會被自動修復，需要時用 --verify-existing 全掃一次。
    """
    root = make_project(tmp_path)
    target_dir = root / "public" / "audio" / "words"
    make_silence(target_dir / "dog.mp3", seconds=3.0)  # 壞檔：太長
    tone = make_tone(tmp_path / "tone.mp3", seconds=0.5)
    synth, calls = fake_synth(tone)

    summary = asyncio.run(gen_audio.run_async(root, synth=synth))
    assert summary["repaired"] == 0, "快速路徑不應該發現（也不該處理）壞檔"
    assert str(target_dir / "dog.mp3") in {str(p) for p in calls} or summary["skipped"] >= 1


def test_run_force_regenerates_everything(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    tone = make_tone(tmp_path / "tone.mp3", seconds=0.5)
    synth, calls = fake_synth(tone)

    asyncio.run(gen_audio.run_async(root, synth=synth))
    asyncio.run(gen_audio.run_async(root, synth=synth, force=True))
    assert len(calls) == 8, "force 應重跑全部 4 個 job"


def test_failure_leaves_no_partial_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gen_audio, "BACKOFF_BASE", 0)
    root = make_project(tmp_path)

    async def broken_synth(job: gen_audio.Job, workdir: Path, voice: str) -> Path:
        raise gen_audio.AudioError("模擬 TTS 失敗")

    with pytest.raises(gen_audio.AudioError):
        asyncio.run(gen_audio.run_async(root, synth=broken_synth))

    leftovers = list((root / "public" / "audio" / "words").iterdir())
    assert leftovers == [], "失敗時不得留下半成品（含 .tmp）"


def test_no_words_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir(parents=True)
    (tmp_path / "data" / "words.csv").write_bytes(WORDS_CSV.splitlines()[0].encode() + b"\n")

    from scripts import build_data

    with pytest.raises(build_data.DataError):
        asyncio.run(gen_audio.run_async(tmp_path, synth=None))