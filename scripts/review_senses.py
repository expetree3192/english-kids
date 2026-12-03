#!/usr/bin/env python3
"""產生「字典首義 vs 目前釋義」複查清單（xlsx），供家長校對。

分類規則（只有前兩類要認真看）：
  - 義項修正      字典首義和目前釋義沒有共用字 → 真的換了一個意思
  - 詞性修正      詞性不同（例：drink 名詞「飲料」→ 動詞「喝」）
  - 補成詞        共用字但我們比較長（elephant 象 → 大象）
  - 口語化        其餘
  - 用詞（同義）  同義詞表命中（父親→爸爸）
  - 格式          只是去括號或量詞寫法不同
  - 詞性：名詞→形容詞（加「的」）

用法：
    ./.venv/Scripts/python.exe scripts/review_senses.py            # 寫到 docs/zh-review-YYYY-MM-DD.xlsx
    ./.venv/Scripts/python.exe scripts/review_senses.py --stdout   # 只印在終端
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Iterable, cast

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl import load_workbook

from opencc import OpenCC

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import ecdict  # noqa: E402

S2TWP = OpenCC("s2twp")

ROOT = Path(__file__).resolve().parents[1]

# 需要說明理由的字（詞性／義項修正）
REASONS: dict[str, str] = {
    "ruler": "文具主題要「量尺」，不是「統治者」",
    "bag": "小學生的 bag 是書包，不是泛指袋子",
    "pen": "小學生用原子筆；鋼筆太書面",
    "drink": "動作主題要動詞「喝」，字典首義是名詞「飲料」",
    "sleep": "動作主題要動詞「睡覺」，字典首義是名詞「睡眠」",
    "play": "動作主題要動詞「玩」，字典首義是名詞「遊戲」",
    "circle": "小孩畫的是「圓形」，不是「圓周」",
    "hamburger": "字典首義含「漢堡（德國港口）」地名義，要剔除",
    "read": "「閱讀」比單字「讀」完整，搭配 read a book",
    "write": "「寫」比「書寫」口語",
    "jump": "「跳」比「跳躍」口語、且是課本用語",
    "walk": "「走路」比「走」清楚（避免和「走開」混淆）",
    "sing": "「唱歌」比「唱」完整",
    "glue": "「膠水」是具體物品，字典給「膠」（材質）",
    "cow": "「乳牛」比「母牛」精確（cow 特指產乳的牛）",
    "sheep": "「綿羊」比「羊」精確（避免和 goat 混淆）",
    "elephant": "「大象」是課本用語，字典只給「象」",
    "orange": "水果主題取「橘子」；顏色義另外收在 colors 主題",
}

# 同義／正式-口語對照（沒有共用字但意思一樣）
SYNONYMS: set[tuple[str, str]] = {
    ("父親", "爸爸"), ("母親", "媽媽"), ("祖父", "爺爺"), ("祖母", "奶奶"),
    ("姐妹", "姊妹"), ("嬰孩", "嬰兒"), ("教師", "老師"), ("計算機", "電腦"),
    ("柑橘", "橘子"), ("一(个)", "一"), ("一(個)", "一"),
}

COLUMNS = ["優先", "類型", "id", "word", "主題", "level",
           "字典首義", "字典詞性", "目前釋義", "理由", "例句(中)"]
WIDTHS = [11, 16, 14, 14, 10, 6, 12, 10, 12, 46, 22]


def strip_brackets(text: str) -> str:
    return re.sub(r"[（(][^）)]*[）)]", "", text).strip()


def read_words() -> list[dict[str, Any]]:
    workbook = load_workbook(ROOT / "data" / "words.xlsx", read_only=True, data_only=True)
    sheet = workbook[workbook.sheetnames[0]]
    rows = list(sheet.iter_rows(values_only=True))
    header = list(rows[0])
    return cast("list[dict[str, Any]]", [dict(zip(header, row)) for row in rows[1:] if row and row[0]])


def classify(row: dict[str, Any], entry: ecdict.Entry | None) -> dict[str, Any] | None:
    """回傳一筆差異紀錄；沒有差異（或字典查無）回傳 None。"""
    if entry is None or not entry.senses:
        return None
    first = entry.senses[0]
    # 字典是簡體，一定要先轉繁再比 —— 否則「鸟 vs 鳥」會被誤判成義項不同（實測 88 列假警報）
    dict_zh = S2TWP.convert(first.text.strip())
    if not dict_zh:
        return None
    mine_zh = str(row["zh"]).strip()
    if dict_zh == mine_zh:
        return None

    shared = set(dict_zh) & set(mine_zh)
    dict_pos = first.pos
    mine_pos = str(row["pos"])
    pos_differs = bool(dict_pos) and dict_pos != mine_pos

    if strip_brackets(dict_zh) == mine_zh:
        kind = "格式（去括號/量詞）"
    elif (dict_zh, mine_zh) in SYNONYMS:
        kind = "用詞（同義）"
    elif pos_differs and mine_pos == "adj" and dict_pos == "noun" and dict_zh.endswith("色"):
        kind = "詞性：名詞→形容詞（加「的」）"
    elif pos_differs:
        kind = "詞性修正"
    elif not shared:
        kind = "義項修正"
    elif len(mine_zh) > len(dict_zh):
        kind = "補成詞（口語化）"
    else:
        kind = "口語化"

    return {
        "優先": "★ 請複查" if kind in ("義項修正", "詞性修正") else "參考即可",
        "類型": kind,
        "id": row["id"],
        "word": row["word"],
        "主題": row["topic"],
        "level": row["level"],
        "字典首義": dict_zh,
        "字典詞性": dict_pos or "-",
        "目前釋義": mine_zh,
        "理由": REASONS.get(str(row["word"]), ""),
        "例句(中)": row["example_zh"] or "",
    }


def build_records(words: list[dict[str, Any]], entries: dict[str, ecdict.Entry]) -> list[dict[str, Any]]:
    records = [rec for row in words if (rec := classify(row, ecdict.lookup(entries, str(row["word"]))))]
    order = {"★ 請複查": 0, "參考即可": 1}
    records.sort(key=lambda rec: (order[rec["優先"]], rec["類型"], str(rec["word"])))
    return records


def write_xlsx(records: list[dict[str, Any]], out: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    if sheet is None:
        raise RuntimeError("openpyxl 沒有建立預設工作表")
    sheet.title = "中文釋義複查"
    sheet.append(COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="B45309")
        cell.alignment = Alignment(horizontal="center")

    highlight = PatternFill("solid", fgColor="FEF3C7")
    for record in records:
        sheet.append([record[column] for column in COLUMNS])
        if record["優先"] == "★ 請複查":
            for cell in sheet[sheet.max_row]:
                cell.fill = highlight

    for index, width in enumerate(WIDTHS, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for row_index in range(2, sheet.max_row + 1):
        sheet.row_dimensions[row_index].height = 18
        for column_index in (8, 10, 11):
            sheet.cell(row=row_index, column=column_index).alignment = Alignment(vertical="center", wrap_text=True)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{sheet.max_row}"

    second = workbook.create_sheet("只看需複查")
    second.append(COLUMNS)
    for cell in second[1]:
        cell.font = Font(bold=True)
    for record in records:
        if record["優先"] == "★ 請複查":
            second.append([record[column] for column in COLUMNS])
    for index, width in enumerate(WIDTHS, start=1):
        second.column_dimensions[get_column_letter(index)].width = width
    second.freeze_panes = "A2"

    out.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(out)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="產生中文釋義複查清單")
    parser.add_argument("--out", help="輸出 xlsx 路徑（預設 docs/zh-review-YYYY-MM-DD.xlsx）")
    parser.add_argument("--stdout", action="store_true", help="只印在終端，不寫 xlsx")
    args = parser.parse_args(list(argv) if argv is not None else None)

    words = read_words()
    entries = ecdict.load()
    records = build_records(words, entries)
    need = [rec for rec in records if rec["優先"] == "★ 請複查"]

    print(f"比對 {len(words)} 字 | 有差異 {len(records)} 列 | 需複查 {len(need)} 列")
    for kind, count in Counter(rec["類型"] for rec in records).most_common():
        print(f"  {kind:20} {count}")
    print()
    print("=== ★ 請複查 ===")
    for record in need:
        print(f"  {str(record['word']):12} {str(record['字典首義']):>10} → {record['目前釋義']:<8} [{record['類型']}] {record['理由']}")

    if not args.stdout:
        out = Path(args.out) if args.out else ROOT / "docs" / f"zh-review-{date.today().isoformat()}.xlsx"
        write_xlsx(records, out)
        print()
        print("寫出:", out, out.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())