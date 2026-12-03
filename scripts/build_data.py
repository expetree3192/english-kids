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

import opencc
from jsonschema import Draft202012Validator
from opencc import OpenCC

# v2：topics 多了可選的 image（Twemoji 圖檔路徑）；words 的 payload 多了 note
SCHEMA_VERSION = 2

WORD_COLUMNS: tuple[str, ...] = (
    "id", "word", "pos", "zh", "topic", "level",
    "image_type", "image_value", "example_en", "example_zh", "ipa", "note",
)
TOPIC_COLUMNS: tuple[str, ...] = ("id", "name_en", "name_zh", "emoji", "order", "image")

# ★ CSV 全部是字串；只有這兩個欄位在輸出前要轉成 int。
COLUMN_TYPES: dict[str, type] = {"level": int, "order": int}

MAX_EXAMPLE_WORDS = 8
# 實測最小的 Twemoji SVG 是 🩸 239 B；低於這條線幾乎就是壞檔
MIN_IMAGE_BYTES = 150

# 台灣通用、但 OpenCC 會改成「標準體」的字。不列會擋掉正常寫法（實測：台灣→臺灣）。
TRADITIONAL_VARIANT_ALLOW = set("台")

_T2S = OpenCC("t2s")
_S2TWP = OpenCC("s2twp")


def _opencc_source_chars(dictionary: str) -> set[str]:
    """讀 OpenCC 字典檔的第一欄（例：STCharacters.txt 的簡體側）。"""
    module_file = getattr(opencc, "__file__", None)
    if module_file is None:
        raise DataError(["找不到 OpenCC 套件路徑，無法載入字典檔（請確認 opencc-python-reimplemented 已安裝）"])
    path = Path(module_file).parent / "dictionary" / dictionary
    chars: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            chars.update(line.split("\t")[0].strip())
    return chars


# 「有簡繁對應」的字集合。用它把「本來就沒有繁體寫法」的字（打、開、家…）排除在偵測之外，
# 這是避免誤報的關鍵：s2twp 會把「打開」詞彙化成「開啟」，s2t 會把「吃」轉成異體「喫」，
# 兩者若不加這層過濾都會把正常繁體判成簡體（兩個坑都實測踩過）。
_SIMPLIFIABLE = _opencc_source_chars("STCharacters.txt")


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

def read_xlsx_rows(path: Path, expected_columns: Sequence[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """讀 Excel（.xlsx）。給家長用 Excel 編輯、避免 CSV 的編碼問題（Big5/UTF-8 亂碼）。

    xlsx 沒有 BOM/換行問題，所以只驗「表頭、欄位數、前後空白、型別」；
    CSV 專屬的檢查留在 read_csv_rows()。
    """
    from openpyxl import load_workbook  # 延遲匯入：只有讀 xlsx 時才需要

    issues: list[str] = []
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as err:  # noqa: BLE001 — 檔案損壞/被 Excel 鎖住，回報而非崩潰
        return [], [f"{path.name}: 無法讀取 xlsx（{err}）"]

    sheet = workbook[workbook.sheetnames[0]]
    rows_iter = sheet.iter_rows(values_only=True)
    header_raw = next(rows_iter, None) or ()
    header = [str(cell).strip() if cell is not None else "" for cell in header_raw]
    if header != list(expected_columns):
        workbook.close()
        return [], [
            f"{path.name}: 欄位名稱/順序不符契約\n      期望 {list(expected_columns)}\n      實得 {header}"
        ]

    rows: list[dict[str, Any]] = []
    for lineno, values in enumerate(rows_iter, start=2):
        cells = list(values or ())
        if all(cell is None or (isinstance(cell, str) and cell.strip() == "") for cell in cells):
            continue
        if len(cells) > len(expected_columns):
            issues.append(f"{path.name}:{lineno} 欄位數多於表頭（多出來的請清空或刪除）")
            continue

        row: dict[str, Any] = {}
        for position, key in enumerate(expected_columns):
            raw = cells[position] if position < len(cells) else None
            if raw is None:
                continue
            if isinstance(raw, str):
                if raw != raw.strip():
                    issues.append(f"{path.name}:{lineno} 欄位 {key} 前後有空白: {raw!r}")
                if raw.strip() == "":
                    continue
                row[key] = raw
                caster = COLUMN_TYPES.get(key)
                if caster is not None:
                    try:
                        row[key] = caster(raw.strip())
                    except ValueError:
                        issues.append(
                            f"{path.name}:{lineno} 欄位 {key}={raw!r} 不是合法 {caster.__name__}（不做靜默轉型）"
                        )
                continue

            caster = COLUMN_TYPES.get(key)
            if caster is None:
                row[key] = str(raw)
            elif isinstance(raw, bool):
                issues.append(f"{path.name}:{lineno} 欄位 {key}={raw!r} 不是合法 {caster.__name__}")
            elif isinstance(raw, int):
                row[key] = raw
            elif isinstance(raw, float) and float(raw).is_integer():
                row[key] = int(raw)
            else:
                issues.append(f"{path.name}:{lineno} 欄位 {key}={raw!r} 不是合法 {caster.__name__}")
        row["__line__"] = lineno
        rows.append(row)

    workbook.close()
    return rows, issues


def locate_table(data_dir: Path, stem: str) -> Path:
    """同名的 .xlsx 優先於 .csv。

    理由：家長用 Excel 編輯，xlsx 不會有編碼問題；CSV 只留給程式化產生或臨時備份。
    兩個都存在時以 xlsx 為準，並在 log 標明來源，避免「改了 A 卻讀 B」。
    """
    xlsx = data_dir / f"{stem}.xlsx"
    if xlsx.is_file():
        return xlsx
    csv_path = data_dir / f"{stem}.csv"
    if csv_path.is_file():
        return csv_path
    raise DataError([f"找不到 {stem}.xlsx 或 {stem}.csv（建議用 Excel 編輯 {stem}.xlsx）"])


def read_table(path: Path, expected_columns: Sequence[str]) -> tuple[list[dict[str, Any]], list[str]]:
    if path.suffix.lower() == ".xlsx":
        return read_xlsx_rows(path, expected_columns)
    return read_csv_rows(path, expected_columns)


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
    """回傳文字中的簡體字（去重、保序）。三段式規則，每個條件都是實測踩坑後加的：

    1. 整串做 t2s → s2twp 的 round-trip（整串才吃得到詞彙級對應，例如 面包 → 麵包）。
    2. 只在字元前後不同時才算；不同代表它不是台灣繁體標準形。
    3. 但只檢查「有簡繁對應」的字（`_SIMPLIFIABLE`），並排除台灣通用異體（台）。

    為什麼不用其他寫法（都實測過）：
    - 手打黑名單：67 字就漏掉「会」，而且無法人工核對。
    - 只用 s2t 逐字：把「吃」轉成異體「喫」→ 誤報。
    - 只用 s2twp 不看過濾：把「打開」詞彙化成「開啟」→ 誤報。
    """
    roundtrip = _S2TWP.convert(_T2S.convert(text))
    found: list[str] = []
    for original, converted in zip(text, roundtrip):
        if original == converted:
            continue
        if original not in _SIMPLIFIABLE:
            continue
        if original in TRADITIONAL_VARIANT_ALLOW:
            continue
        if original not in found:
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
        issues.append(f"words: id 重複 {duplicated_words}")

    # 同一個英文單字不能有兩個詞條：聽音選圖時發音相同、兩張圖都成立，題目無解。
    seen_words: dict[str, str] = {}
    for word in words:
        text = str(word.get("word", "")).strip().lower()
        if not text:
            continue
        if text in seen_words:
            issues.append(f"words: 單字 '{text}' 重複（{seen_words[text]} 與 {word.get('id')}）—— 發音相同會讓聽音選圖無解")
        else:
            seen_words[text] = str(word.get("id"))

    # 同一主題內 emoji 不得重複：否則題目會出現兩張一樣的圖。
    emoji_by_topic: dict[tuple[str, str], str] = {}
    for word in words:
        if word.get("image_type") != "emoji":
            continue
        key = (str(word.get("topic")), str(word.get("image_value")))
        if key in emoji_by_topic:
            issues.append(
                f"words: 主題 {key[0]} 的 emoji {key[1]} 重複（{emoji_by_topic[key]} 與 {word.get('id')}）"
            )
        else:
            emoji_by_topic[key] = str(word.get("id"))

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
            # 絕對路徑由 schema 的 pattern 先擋掉（^images/...），這裡檢查檔案本體
            src = str(word.get("image_value", ""))
            image_path = public_dir / src
            if not image_path.is_file():
                issues.append(f"words.csv: {wid} 找不到圖片 public/{src}")
            elif image_path.stat().st_size < MIN_IMAGE_BYTES:
                # 0 bytes / 半截檔在瀏覽器裡是「空白圖」，比缺檔更難查
                issues.append(
                    f"words.csv: {wid} 圖片太小 public/{src}"
                    f"（{image_path.stat().st_size} B < {MIN_IMAGE_BYTES} B）"
                )

    for topic in topics:
        src = str(topic.get("image") or "").strip()
        if not src:
            continue
        image_path = public_dir / src
        if not image_path.is_file():
            issues.append(f"topics: {topic.get('id')} 找不到主題圖 public/{src}")
        elif image_path.stat().st_size < MIN_IMAGE_BYTES:
            issues.append(
                f"topics: {topic.get('id')} 主題圖太小 public/{src}"
                f"（{image_path.stat().st_size} B < {MIN_IMAGE_BYTES} B）"
            )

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

    def topic_image(topic: dict[str, Any]) -> dict[str, Any]:
        """主題圖與單字圖用同一種 discriminated union，前端只認 type。"""
        src = str(topic.get("image") or "").strip()
        if src:
            return {"type": "file", "src": src, "alt": str(topic["name_en"])}
        return {"type": "emoji", "value": topic["emoji"]}

    topics_out = [
        {
            "id": t["id"],
            "name_en": t["name_en"],
            "name_zh": t["name_zh"],
            "emoji": t["emoji"],
            "image": topic_image(t),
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
                # 家長參考用的註記（義項來源、取第幾種讀音、圖片來源）；沒有就 null
                "note": (str(word.get("note")).strip() or None) if word.get("note") else None,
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
        # 單字圖 + 主題圖分開數：前者 296、後者 16，合計才是磁碟上的實際檔數
        "images": {
            "emoji": sum(1 for w in words_out if w["image"]["type"] == "emoji"),
            "file": sum(1 for w in words_out if w["image"]["type"] == "file"),
            "topic": sum(1 for t in topics_out if t["image"]["type"] == "file"),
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

    topics_path = locate_table(data_dir, "topics")
    words_path = locate_table(data_dir, "words")
    topics, topic_issues = read_table(topics_path, TOPIC_COLUMNS)
    words, word_issues = read_table(words_path, WORD_COLUMNS)
    issues = topic_issues + word_issues
    _log(
        logging.INFO,
        "READ",
        "來源讀取完成",
        topicsSource=topics_path.name,
        wordsSource=words_path.name,
        topics=len(topics),
        words=len(words),
        issues=len(issues),
    )

    if not topics:
        issues.append("topics.csv: 沒有任何資料列")
    if not words:
        issues.append("words.csv: 沒有任何資料列")
    if issues:
        raise DataError(issues)

    issues.extend(validate_rows(topics, _schema_validator(schema, "topicRow"), topics_path.name))
    issues.extend(validate_rows(words, _schema_validator(schema, "wordRow"), words_path.name))
    _log(logging.INFO, "SCHEMA", "schema.json 驗證完成", issues=len(issues))
    if issues:
        raise DataError(issues)

    cross_issues, warnings = check_cross_row(topics, words, public_dir)
    counts: dict[str, int] = {}
    for word in words:
        topic_id = str(word.get("topic", ""))
        counts[topic_id] = counts.get(topic_id, 0) + 1
    topic_order_ids = [str(t["id"]) for t in sorted(topics, key=lambda t: int(t["order"]))]
    _log(logging.INFO, "TOPICS", "各主題字數", **{k: counts.get(k, 0) for k in topic_order_ids})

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