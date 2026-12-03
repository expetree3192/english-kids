"""xlsx 來源的驗收（家長用 Excel 編輯，不能因為 CSV 的檢查而誤擋）。"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from openpyxl import Workbook

from scripts import build_data

REAL_SCHEMA = Path(__file__).resolve().parents[1] / "data" / "schema.json"

COLUMNS = list(build_data.WORD_COLUMNS)
TOPIC_COLUMNS = list(build_data.TOPIC_COLUMNS)


def write_xlsx(path: Path, columns: list[str], rows: list[list[object]], sheet_title: str = "data") -> Path:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_title
    sheet.append(columns)
    for row in rows:
        sheet.append(row)
    workbook.save(path)
    return path


def make_xlsx_project(tmp_path: Path, word_rows: list[list[object]] | None = None) -> Path:
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "public").mkdir(parents=True, exist_ok=True)
    shutil.copy(REAL_SCHEMA, tmp_path / "data" / "schema.json")

    write_xlsx(
        tmp_path / "data" / "topics.xlsx",
        TOPIC_COLUMNS,
        [["animals", "Animals", "動物", "🐾", 1], ["food", "Food & Drink", "食物與飲料", "🍎", 2]],
    )
    if word_rows is None:
        word_rows = [
            ["dog", "dog", "noun", "狗", "animals", 1, "emoji", "🐶", "A dog can run.", "狗會跑。", "/dɔɡ/", None],
            ["apple", "apple", "noun", "蘋果", "food", 1, "emoji", "🍎", "I eat an apple.", "我吃一顆蘋果。", "/ˈæpəl/", None],
        ]
    write_xlsx(tmp_path / "data" / "words.xlsx", COLUMNS, word_rows)
    return tmp_path


def test_xlsx_source_builds(tmp_path: Path) -> None:
    root = make_xlsx_project(tmp_path)
    manifest = build_data.run(root)
    words = json.loads((root / "public" / "data" / "words.json").read_text(encoding="utf-8"))["words"]
    assert manifest["counts"] == {"topics": 2, "words": 2}
    assert [w["id"] for w in words] == ["dog", "apple"]
    assert words[0]["level"] == 1  # Excel 的數字格要正確變成 int


def test_xlsx_level_as_float_integer_is_accepted(tmp_path: Path) -> None:
    """Excel 有時把 1 存成 1.0；只要是整數值就接受，不要因此擋掉家長的檔案。"""
    rows = [["dog", "dog", "noun", "狗", "animals", 1.0, "emoji", "🐶", "A dog can run.", "狗會跑。", None, None]]
    root = make_xlsx_project(tmp_path, word_rows=rows)
    build_data.run(root)


def test_xlsx_header_mismatch_is_rejected(tmp_path: Path) -> None:
    root = make_xlsx_project(tmp_path)
    write_xlsx(root / "data" / "words.xlsx", [*COLUMNS[:-1], "note2"], [])
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "欄位名稱/順序不符契約" in "\n".join(exc.value.issues)


def test_xlsx_wins_over_csv_when_both_exist(tmp_path: Path) -> None:
    """兩個都存在時以 xlsx 為準（避免「改了 A 卻讀 B」）。"""
    root = make_xlsx_project(tmp_path)
    (root / "data" / "words.csv").write_bytes(
        (
            "id,word,pos,zh,topic,level,image_type,image_value,example_en,example_zh,ipa,note\n"
            "cat,cat,noun,貓,animals,1,emoji,🐱,The cat is sleeping.,貓在睡覺。,/kæt/,\n"
        ).encode("utf-8")
    )
    manifest = build_data.run(root)
    words = json.loads((root / "public" / "data" / "words.json").read_text(encoding="utf-8"))["words"]
    assert manifest["counts"]["words"] == 2, "應讀 xlsx 的兩列，而不是 csv 的一列"
    assert {w["id"] for w in words} == {"dog", "apple"}


def test_xlsx_blank_rows_are_skipped(tmp_path: Path) -> None:
    rows = [
        ["dog", "dog", "noun", "狗", "animals", 1, "emoji", "🐶", "A dog can run.", "狗會跑。", None, None],
        [None, None, None, None, None, None, None, None, None, None, None, None],
        ["apple", "apple", "noun", "蘋果", "food", 1, "emoji", "🍎", "I eat an apple.", "我吃一顆蘋果。", None, None],
    ]
    root = make_xlsx_project(tmp_path, word_rows=rows)
    assert build_data.run(root)["counts"]["words"] == 2


def test_xlsx_whitespace_is_flagged(tmp_path: Path) -> None:
    rows = [["dog", "dog", "noun", " 狗 ", "animals", 1, "emoji", "🐶", "A dog can run.", "狗會跑。", None, None]]
    root = make_xlsx_project(tmp_path, word_rows=rows)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "前後有空白" in "\n".join(exc.value.issues)