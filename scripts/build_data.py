#!/usr/bin/env python3
"""data/*.csv → public/data/*.json 編譯器（Task 3）。

設計原則（對應 PLAN §3 資料管線紀律）：

1. **契約唯一真相 = `data/schema.json`**。本檔用 `jsonschema` 直接載入它驗證每一列，
   不在 Python 裡重寫一份規則（避免「文件寫一套、程式檢查另一套」的漂移）。
2. **CSV → 型別轉換必須顯式**（`COLUMN_TYPES`）。CSV 每格都是字串，JSON Schema 的
   `integer` 直接驗永遠失敗；轉型失敗一律 raise，禁止靜默變 0。
3. **全部驗證通過才寫檔**，寫入用 `tmp` + `os.replace`，失敗時不會留下半套輸出。
4. **輸出決定性**：`sort_keys`、固定排序（topic order → level → id）、不含時間戳。
   同一份輸入連跑兩次，輸出位元組完全相同 —— 用 `content_hash` 取代 `generated_at`。

用法：
    ./.venv/Scripts/python.exe scripts/build_data.py
    ./.venv/Scripts/python.exe scripts/build_data.py --root <專案根>
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Iterable, Sequence

from jsonschema import Draft202012Validator
from opencc import OpenCC

SCHEMA_VERSION = 1

WORD_COLUMNS: tuple[str, ...] = (
    "id", "word", "pos", "zh", "topic", "level",
    "image_type", "image_value", "example_en", "example_zh", "ipa", "note",
)
TOPIC_COLUMNS: tuple[str, ...] = ("id", "name_en", "name_zh", "emoji", "order")

# ★ CSV 全部是字串；只有這兩個欄位在輸出前要轉成 int。
COLUMN_TYPES: dict[str, type] = {"level": int, "order": int}

MAX_EXAMPLE_WORDS = 8

# 台灣通用異體字：OpenCC round-trip 會把它們轉掉，但我們接受（避免誤報）
TRADITIONAL_VARIANT_ALLOW = set("台裡著麵線")

_T2S = OpenCC("t2s")
_S2TWP = OpenCC("s2twp")


class DataError(RuntimeError):
    """資料不合契約。issues 是全部問題的清單，不是只有第一個。"""

    def __init__(self, issues: Sequence[str]) -> None:
        self.issues: list[str] = list(issues)
        super().__init__(f"{len(self.issues)} 個資料問題")

    def report(self) -> str:
        return "\n".join(f"  - {issue}" for issue in self.issues)


# ---------------------------------------------------------------- logging ---

class ThemedFormatter(logging.Formatter):
    """與前端同一套主題格式：[HH:MM:SS.mmm][Area][TAG] message {fields}

    area 預設 Data；`gen_audio.py` 傳 Audio，讓 grep 能按層過濾。
    """

    def __init__(self, area: str = "Data") -> None:
        super().__init__()
        self.area = area

    def format(self, record: logging.LogRecord) -> str:
        local = time.localtime(record.created)
        stamp = f"{time.strftime('%H:%M:%S', local)}.{int(record.msecs):03d}"
        tag = getattr(record, "tag", "GENERIC")
        line = f"[{stamp}][{self.area}][{tag}] {record.getMessage()}"
        fields = getattr(record, "fields", None)
        if fields:
            line += " " + json.dumps(fields, ensure_ascii=False, sort_keys=True)
        return line


def _build_logger() -> logging.Logger:
    logger = logging.getLogger("build_data")
    if logger.handlers:
        return logger
    handler = logging.StreamHandler(stream=sys.stderr)
    handler.setFormatter(ThemedFormatter())
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    return logger


LOG = _build_logger()


def _log(level: int, tag: str, msg: str, **fields: Any) -> None:
    LOG.log(level, msg, extra={"tag": tag, "fields": fields or None})


# ------------------------------------------------------------- CSV reading ---

def read_csv_rows(path: Path, expected_columns: Sequence[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """讀 CSV 並驗證「檔案層級」的契約。回傳 (rows, issues)，不 raise。"""
    issues: list[str] = []

    if not path.is_file():
        return [], [f"{path.name}: 檔案不存在"]

    raw = path.read_bytes()

    if raw.startswith(b"\xef\xbb\xbf"):
        issues.append(f"{path.name}: 檔頭有 UTF-8 BOM（用 Excel 另存會加；請存成「CSV UTF-8」或無 BOM）")

    if not raw.endswith(b"\n"):
        issues.append(f"{path.name}: 檔尾缺少換行（append 新列時會和最後一列黏成一行）")

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as err:
        return [], issues + [f"{path.name}: 不是合法 UTF-8（{err}）"]

    reader = csv.DictReader(io.StringIO(text))
    header = list(reader.fieldnames or [])
    if header != list(expected_columns):
        issues.append(
            f"{path.name}: 欄位名稱/順序不符契約\n      期望 {list(expected_columns)}\n      實得 {header}"
        )
        # 表頭壞了就不必逐列驗，避免幾百筆噪音
        return [], issues

    rows: list[dict[str, Any]] = []
    for lineno, raw_row in enumerate(reader, start=2):
        if not any(str(v or "").strip() for v in raw_row.values()):
            issues.append(f"{path.name}:{lineno} 空白列")
            continue
        if None in raw_row:
            issues.append(f"{path.name}:{lineno} 欄位數多於表頭（內容含未跳脫的逗號？）")
            continue

        row: dict[str, Any] = {}
        for key, value in raw_row.items():
            if value is None:
                issues.append(f"{path.name}:{lineno} 欄位數少於表頭（缺 {key}）")
                break
            if value != value.strip():
                issues.append(f"{path.name}:{lineno} 欄位 {key} 前後有空白: {value!r}")
            if value == "":
                continue
            caster = COLUMN_TYPES.get(key)
            if caster is None:
                row[key] = value
                continue
            try:
                row[key] = caster(value)
            except ValueError:
                issues.append(
                    f"{path.name}:{lineno} 欄位 {key}={value!r} 不是合法 {caster.__name__}（不做靜默轉型）"
                )
        row["__line__"] = lineno
        rows.append(row)

    return rows, issues


# ------------------------------------------------------------- validation ---

def simplified_chars(text: str) -> list[str]:
    """回傳文字中的簡體字（去重、保序）。

    不手打黑名單（實測手打 67 字就漏掉「会」，且無法人工核對）。
    改用 OpenCC round-trip：t2s 後再 s2twp，字元變了代表原字不是台灣繁體標準形。
    """
    roundtrip = _S2TWP.convert(_T2S.convert(text))
    found: list[str] = []
    for original, converted in zip(text, roundtrip):
        if original != converted and original not in TRADITIONAL_VARIANT_ALLOW and original not in found:
            found.append(original)
    return found


def _schema_validator(schema: dict[str, Any], def_name: str) -> Draft202012Validator:
    return Draft202012Validator({"$defs": schema["$defs"], "$ref": f"#/$defs/{def_name}"})


def validate_rows(
    rows: Iterable[dict[str, Any]],
    validator: Draft202012Validator,
    source: str,
) -> list[str]:
    issues: list[str] = []
    for row in rows:
        payload = {k: v for k, v in row.items() if not k.startswith("__")}
        for err in validator.iter_errors(payload):
            issues.append(f"{source}:{row['__line__']} ({row.get('id', '?')}) {err.json_path}: {err.message}")
    return issues


def check_cross_row(
    topics: list[dict[str, Any]],
    words: list[dict[str, Any]],
    public_dir: Path,
) -> tuple[list[str], list[str]]:
    """回傳 (issues, warnings)。warnings 不阻擋建置。"""
    issues: list[str] = []
    warnings: list[str] = []

    topic_ids = [str(t["id"]) for t in topics]
    duplicated_topics = sorted({i for i in topic_ids if topic_ids.count(i) > 1})
    if duplicated_topics:
        issues.append(f"topics.csv: id 重複 {duplicated_topics}")

    orders = sorted(int(t["order"]) for t in topics)
    if orders != list(range(1, len(orders) + 1)):
        issues.append(f"topics.csv: order 必須是連續的 1..N，實得 {orders}")

    word_ids = [str(w["id"]) for w in words]
    duplicated_words = sorted({i for i in word_ids if word_ids.count(i) > 1})
    if duplicated_words:
        issues.append(f"words.csv: id 重複 {duplicated_words}")

    topic_set = set(topic_ids)
    for word in words:
        wid = word.get("id", "?")
        topic = str(word.get("topic", ""))
        if topic not in topic_set:
            issues.append(f"words.csv: {wid} 的 topic={topic} 不存在於 topics.csv")

        tokens = str(word.get("example_en", "")).split()
        if len(tokens) > MAX_EXAMPLE_WORDS:
            issues.append(f"words.csv: {wid} 例句 {len(tokens)} 個單字（上限 {MAX_EXAMPLE_WORDS}）")

        bad = simplified_chars(str(word.get("zh", "")) + str(word.get("example_zh", "")))
        if bad:
            issues.append(f"words.csv: {wid} 含簡體字 {''.join(bad)}")

        if word.get("image_type") == "file":
            # 絕對路徑由 schema 的 pattern 先擋掉（^images/...），這裡只檢查檔案是否存在
            src = str(word.get("image_value", ""))
            if not (public_dir / src).is_file():
                issues.append(f"words.csv: {wid} 找不到圖片 public/{src}")

    used = {str(w.get("topic", "")) for w in words}
    empty_topics = [t for t in topic_ids if t not in used]
    if empty_topics:
        warnings.append(f"以下主題尚無單字（Task 12 補齊）：{empty_topics}")

    return issues, warnings


# ---------------------------------------------------------------- payload ---

def canonical_hash(topics: list[dict[str, Any]], words: list[dict[str, Any]]) -> str:
    blob = json.dumps({"topics": topics, "words": words}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


def build_payload(
    topics: list[dict[str, Any]],
    words: list[dict[str, Any]],
    public_dir: Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """組出 (topics.json, words.json, manifest.json) 三份 payload。

    排序刻意與 CSV 列序無關（topic order → level → id），
    讓「只是把 CSV 換個順序」不會產生假 diff，也讓 content_hash 穩定。
    """
    topics_sorted = sorted(topics, key=lambda t: (int(t["order"]), str(t["id"])))
    order_of = {str(t["id"]): int(t["order"]) for t in topics}

    words_sorted = sorted(
        words,
        key=lambda w: (order_of.get(str(w.get("topic", "")), 999), int(w.get("level", 0)), str(w["id"])),
    )

    count_by_topic: dict[str, int] = {}
    for word in words_sorted:
        key = str(word.get("topic", ""))
        count_by_topic[key] = count_by_topic.get(key, 0) + 1

    topics_out = [
        {
            "id": t["id"],
            "name_en": t["name_en"],
            "name_zh": t["name_zh"],
            "emoji": t["emoji"],
            "order": int(t["order"]),
            "word_count": count_by_topic.get(str(t["id"]), 0),
        }
        for t in topics_sorted
    ]

    words_out: list[dict[str, Any]] = []
    audio_missing: list[str] = []
    audio_dir = public_dir / "audio" / "words"

    for word in words_sorted:
        wid = str(word["id"])
        if word.get("image_type") == "file":
            image: dict[str, Any] = {"type": "file", "src": word["image_value"], "alt": word["word"]}
        else:
            image = {"type": "emoji", "value": word["image_value"]}

        example = None
        if word.get("example_en") and word.get("example_zh"):
            example = {"en": word["example_en"], "zh": word["example_zh"]}

        for suffix in (".mp3", ".slow.mp3"):
            if not (audio_dir / f"{wid}{suffix}").is_file():
                audio_missing.append(f"{wid}{suffix}")

        words_out.append(
            {
                "id": wid,
                "word": word["word"],
                "pos": word["pos"],
                "zh": word["zh"],
                "topic": word["topic"],
                "level": int(word["level"]),
                "image": image,
                "example": example,
                "ipa": word.get("ipa"),
                "audio": {
                    # 相對路徑、不帶開頭斜線：前端以 import.meta.env.BASE_URL 解析（PLAN §2.3）
                    "normal": f"audio/words/{wid}.mp3",
                    "slow": f"audio/words/{wid}.slow.mp3",
                },
            }
        )

    digest = canonical_hash(topics_out, words_out)
    expected_audio = len(words_out) * 2

    topics_payload = {"schema_version": SCHEMA_VERSION, "content_hash": digest, "topics": topics_out}
    words_payload = {"schema_version": SCHEMA_VERSION, "content_hash": digest, "words": words_out}
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "content_hash": digest,
        "counts": {"topics": len(topics_out), "words": len(words_out)},
        "audio": {
            "expected": expected_audio,
            "present": expected_audio - len(audio_missing),
            "missing": audio_missing,
        },
        "images": {
            "emoji": sum(1 for w in words_out if w["image"]["type"] == "emoji"),
            "file": sum(1 for w in words_out if w["image"]["type"] == "file"),
        },
    }

    return topics_payload, words_payload, manifest


# ----------------------------------------------------------------- output ---

def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    # 用 bytes 寫入：write_text 在 Windows 會把 \n 轉成 \r\n，會讓「輸出決定性」只在 Windows 成立
    tmp.write_bytes(text.encode("utf-8"))
    os.replace(tmp, path)


# ------------------------------------------------------------------- run ----

def run(root: Path) -> dict[str, Any]:
    """完整建置。任何資料問題 → raise DataError（不會留下半套輸出）。"""
    data_dir = root / "data"
    public_dir = root / "public"

    _log(logging.INFO, "START", "build_data 開始", root=str(root))

    schema_path = data_dir / "schema.json"
    if not schema_path.is_file():
        raise DataError([f"找不到契約檔 {schema_path}"])

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    if int(schema.get("schemaVersion", 0)) != SCHEMA_VERSION:
        raise DataError(
            [f"schema.json schemaVersion={schema.get('schemaVersion')} 與程式預期 {SCHEMA_VERSION} 不一致（前端 types.ts 需同步）"]
        )

    topics, topic_issues = read_csv_rows(data_dir / "topics.csv", TOPIC_COLUMNS)
    words, word_issues = read_csv_rows(data_dir / "words.csv", WORD_COLUMNS)
    issues = topic_issues + word_issues
    _log(logging.INFO, "READ", "CSV 讀取完成", topics=len(topics), words=len(words), issues=len(issues))

    if not topics:
        issues.append("topics.csv: 沒有任何資料列")
    if not words:
        issues.append("words.csv: 沒有任何資料列")
    if issues:
        raise DataError(issues)

    issues.extend(validate_rows(topics, _schema_validator(schema, "topicRow"), "topics.csv"))
    issues.extend(validate_rows(words, _schema_validator(schema, "wordRow"), "words.csv"))
    _log(logging.INFO, "SCHEMA", "schema.json 驗證完成", issues=len(issues))
    if issues:
        raise DataError(issues)

    cross_issues, warnings = check_cross_row(topics, words, public_dir)
    for warning in warnings:
        _log(logging.WARNING, "WARN", warning)
    if cross_issues:
        raise DataError(cross_issues)
    _log(logging.INFO, "CHECK", "跨列規則通過", words=len(words), topics=len(topics))

    topics_payload, words_payload, manifest = build_payload(topics, words, public_dir)

    write_json_atomic(public_dir / "data" / "topics.json", topics_payload)
    write_json_atomic(public_dir / "data" / "words.json", words_payload)
    write_json_atomic(public_dir / "data" / "manifest.json", manifest)

    _log(
        logging.INFO,
        "DONE",
        "build_data 完成",
        words=manifest["counts"]["words"],
        topics=manifest["counts"]["topics"],
        audio_present=manifest["audio"]["present"],
        audio_expected=manifest["audio"]["expected"],
        content_hash=manifest["content_hash"][:19],
    )
    if manifest["audio"]["present"] < manifest["audio"]["expected"]:
        _log(
            logging.WARNING,
            "AUDIO",
            "仍有音檔未生成，前端會降級到 Web Speech",
            missing=len(manifest["audio"]["missing"]),
        )

    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="data/*.csv → public/data/*.json")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)

    try:
        run(args.root)
    except DataError as err:
        _log(logging.ERROR, "FAIL", "資料不合契約", issues=len(err.issues))
        print(err.report(), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())