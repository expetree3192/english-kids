#!/usr/bin/env python3
"""把 emoji 換成 Twemoji SVG 實圖（CC BY 4.0，需在頁尾標註）。

流程：讀 words.xlsx → emoji 轉 Twemoji 檔名 → 下載 SVG → 寫 public/images/{id}.svg
→ 把該列的 image_type 改成 `file`、image_value 改成 `images/{id}.svg`。

為什麼是 SVG：實測平均 2,073 B／檔（14 檔樣本），音檔每字 11.92 KB，所以 2000 字時
圖只佔音檔的 1/6；而且 SVG 是純文字，git diff 看得懂、不會像 PNG 每換一次就多存一份 blob。

用法：
    ./.venv/Scripts/python.exe scripts/fetch_images.py --dry-run
    ./.venv/Scripts/python.exe scripts/fetch_images.py
    ./.venv/Scripts/python.exe scripts/fetch_images.py --ids dog,cat --force
    npm run images       # 上面的簡寫

已下載過的 emoji 會記在 scripts/twemoji_map.json（可當快取，也方便稽核）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Iterable, Sequence, cast

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import build_data  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PUBLIC = ROOT / "public"
IMAGES = PUBLIC / "images"
MAP_FILE = ROOT / "scripts" / "twemoji_map.json"

TWEMOJI_VERSION = "15.1.0"
CDNS = (
    "https://cdn.jsdelivr.net/gh/jdecked/twemoji@{version}/assets/svg/{name}.svg",
    "https://raw.githubusercontent.com/jdecked/twemoji/v{version}/assets/svg/{name}.svg",
)
UA = "english-kids/1.0 (personal kids vocabulary site)"
MIN_SVG_BYTES = 150          # 實測最小是 🩸 239 B；低於這個值幾乎一定是壞檔
WORKERS = 8


def log(tag: str, message: str, **fields: Any) -> None:
    extra = " " + json.dumps(fields, ensure_ascii=False, sort_keys=True) if fields else ""
    print(f"[Img][{tag}] {message}{extra}", file=sys.stderr)


def candidates(emoji: str) -> list[str]:
    """emoji → Twemoji 檔名候選（依序嘗試）。

    實測規則：
      - 單體去掉 VS16（✌️ → 270c、❤️ → 2764、🖌️ → 1f58c）
      - ZWJ 序列**保留** VS16（👨‍⚕️ → 1f468-200d-2695-fe0f）
    兩種順序都試，第一個 HTTP 200 的就是答案。
    """
    points = [ord(char) for char in emoji]
    without_vs16 = [point for point in points if point != 0xFE0F]
    ordered = [
        "-".join(f"{point:x}" for point in without_vs16),
        "-".join(f"{point:x}" for point in points),
    ]
    return list(dict.fromkeys(name for name in ordered if name))


def validate_svg(path: Path) -> list[str]:
    """回傳問題清單；空清單代表這個檔看起來是正常的 SVG。"""
    issues: list[str] = []
    if not path.is_file():
        return [f"檔案不存在：{path}"]
    size = path.stat().st_size
    if size < MIN_SVG_BYTES:
        issues.append(f"檔案太小（{size} B < {MIN_SVG_BYTES} B）")
    head = path.read_bytes()[:200].lstrip()
    if not head.startswith(b"<svg"):
        issues.append(f"不是 SVG（開頭 {head[:16]!r}）")
    return issues


def fetch_one(emoji: str, cache: dict[str, str]) -> tuple[str | None, bytes, str]:
    """回傳 (Twemoji 檔名, SVG 內容, 失敗原因)。

    回傳 bytes 而不是先落檔：跨主題會共用同一個 emoji（🦷 tooth/dentist、🪑 chair/sit、
    ✍️ write/writer），先寫暫存檔的話第二個字就找不到那個 .tmp 了（實測會炸）。
    """
    cached = cache.get(emoji)
    tried: list[str] = []
    names = ([cached] if cached else []) + [n for n in candidates(emoji) if n != cached]
    for name in names:
        for template in CDNS:
            url = template.format(version=TWEMOJI_VERSION, name=name)
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    payload = response.read()
            except urllib.error.HTTPError as exc:
                tried.append(f"{name}@{url.split('/')[2]}→{exc.code}")
                continue
            except Exception as exc:                      # 網路錯誤也要說清楚
                tried.append(f"{name}@{url.split('/')[2]}→{type(exc).__name__}")
                continue
            if not payload.lstrip().startswith(b"<svg"):
                tried.append(f"{name}→不是 SVG")
                continue
            return name, payload, ""
    return None, b"", "、".join(tried) or "沒有候選檔名"


TOPIC_FILE = DATA / "topics.xlsx"
TOPIC_COLUMNS = ("id", "name_en", "name_zh", "emoji", "order", "image")


def read_topics() -> tuple[list[dict[str, Any]], list[str]]:
    workbook = load_workbook(TOPIC_FILE, read_only=True, data_only=True)
    sheet = workbook[workbook.sheetnames[0]]
    rows = list(sheet.iter_rows(values_only=True))
    header = [str(cell) for cell in rows[0]]
    data = [dict(zip(header, row)) for row in rows[1:] if row and row[0]]
    return cast("list[dict[str, Any]]", data), header


def write_topics(rows: Sequence[dict[str, Any]]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    if sheet is None:
        raise RuntimeError("openpyxl 沒有建立預設工作表")
    sheet.title = "topics"
    sheet.append(list(TOPIC_COLUMNS))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="FFF3C4")
    for row in sorted(rows, key=lambda item: int(item["order"])):
        sheet.append([row.get(column) or None for column in TOPIC_COLUMNS])
    for index, width in enumerate([14, 18, 16, 8, 8, 26], start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    workbook.save(TOPIC_FILE)


def run_topics(args: argparse.Namespace, cache: dict[str, str]) -> int:
    r"""主題卡圖：topics.xlsx 的 emoji → images/topic_{id}.svg。

    檔名固定加 `topic_` 前綴 —— 契約的 image_value 不允許子目錄
    （`^images/[a-z0-9_-]+\.(svg|png|webp)$`），靠前綴跟單字圖區隔。
    """
    rows, _header = read_topics()
    targets = [row for row in rows if args.force or not str(row.get("image") or "").strip()]
    log("START", "開始轉主題圖", targets=len(targets), dry_run=args.dry_run)
    if not targets:
        log("DONE", "主題圖都已換完")
        return 0

    failures: list[str] = []
    resolved: dict[str, tuple[str | None, bytes, str]] = {}
    to_fetch = sorted({str(row["emoji"]) for row in targets})
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for emoji, outcome in zip(to_fetch, pool.map(lambda item: fetch_one(item, cache), to_fetch)):
            resolved[emoji] = outcome

    converted = 0
    for row in targets:
        emoji = str(row["emoji"])
        name, payload, reason = resolved[emoji]
        if name is None:
            failures.append(f"{row['id']}（{emoji}）：{reason}")
            continue
        target = IMAGES / f"topic_{row['id']}.svg"
        if args.dry_run:
            log("PLAN", "將寫入", id=row["id"], emoji=emoji, twemoji=name, bytes=len(payload))
            continue
        tmp = IMAGES / f".topic_{row['id']}.svg.tmp"
        tmp.write_bytes(payload)
        os.replace(tmp, target)
        issues = validate_svg(target)
        if issues:
            failures.append(f"{row['id']}：寫入後檢查失敗 {'；'.join(issues)}")
            continue
        cache[emoji] = name
        row["image"] = f"images/topic_{row['id']}.svg"
        converted += 1

    for leftover in IMAGES.glob(".*.svg.tmp"):
        leftover.unlink(missing_ok=True)

    if not args.dry_run and converted:
        write_topics(rows)
        save_map(cache)

    log("DONE", "主題圖完成", converted=converted, failed=len(failures))
    for failure in failures:
        log("FAIL", failure)
    return 1 if failures else 0


def read_words() -> tuple[list[dict[str, Any]], list[str]]:
    workbook = load_workbook(DATA / "words.xlsx", read_only=True, data_only=True)
    sheet = workbook[workbook.sheetnames[0]]
    rows = list(sheet.iter_rows(values_only=True))
    header = [str(cell) for cell in rows[0]]
    data = [dict(zip(header, row)) for row in rows[1:] if row and row[0]]
    return cast("list[dict[str, Any]]", data), header


def write_words(rows: Sequence[dict[str, Any]], header: Sequence[str]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    if sheet is None:
        raise RuntimeError("openpyxl 沒有建立預設工作表")
    sheet.title = "words"
    sheet.append(list(header))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="FFF3C4")
    for row in rows:
        sheet.append([row.get(column) or None for column in header])
    widths = {"id": 14, "word": 16, "pos": 7, "zh": 12, "topic": 12, "level": 6,
              "image_type": 11, "image_value": 22, "example_en": 26, "example_zh": 22,
              "ipa": 14, "note": 46}
    for index, column in enumerate(header, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = widths.get(column, 14)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(header))}{sheet.max_row}"
    workbook.save(DATA / "words.xlsx")


def load_map() -> dict[str, str]:
    if MAP_FILE.is_file():
        return json.loads(MAP_FILE.read_text(encoding="utf-8"))
    return {}


def save_map(mapping: dict[str, str]) -> None:
    MAP_FILE.write_bytes(
        (json.dumps(dict(sorted(mapping.items())), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )


def check_all() -> int:
    """驗證 public/images 裡的 SVG，並比對 words.xlsx 的引用。"""
    rows, _ = read_words()
    referenced = {
        str(row["image_value"]).removeprefix("images/")
        for row in rows if str(row.get("image_type") or "") == "file"
    }
    topic_rows, _ = read_topics()
    topic_referenced = {
        str(row["image"]).removeprefix("images/")
        for row in topic_rows if str(row.get("image") or "").strip()
    }
    referenced |= topic_referenced
    files = {path.name for path in IMAGES.glob("*.svg")}
    problems: list[str] = []

    for name in sorted(referenced):
        path = IMAGES / name
        for issue in validate_svg(path):
            problems.append(f"{name}：{issue}")
    orphans = files - referenced
    if orphans:
        problems.append(f"有 {len(orphans)} 個沒被引用的圖：{sorted(orphans)[:5]}")
    still_emoji = [str(row["id"]) for row in rows if str(row.get("image_type") or "") != "file"]

    total_bytes = sum((IMAGES / name).stat().st_size for name in files if (IMAGES / name).is_file())
    print(f"引用 {len(referenced)} 個｜檔案 {len(files)} 個｜合計 {total_bytes / 1024:.1f} KB"
          f"（平均 {total_bytes / max(len(files), 1):.0f} B）")
    if still_emoji:
        print(f"仍是 emoji 的：{len(still_emoji)} 個 → {still_emoji[:8]}{' …' if len(still_emoji) > 8 else ''}")
    topic_missing = [str(row["id"]) for row in topic_rows if not str(row.get("image") or "").strip()]
    if topic_missing:
        print(f"主題仍是 emoji 的：{len(topic_missing)} 個 → {topic_missing[:8]}")
    if problems:
        print(f"✗ 有 {len(problems)} 個問題：")
        for problem in problems:
            print("  -", problem)
        return 1
    print("✓ 全部 SVG 正常")
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="emoji → Twemoji SVG")
    parser.add_argument("--dry-run", action="store_true", help="只印計畫，不下載不寫檔")
    parser.add_argument("--force", action="store_true", help="已經是 file 的也重抓")
    parser.add_argument("--ids", help="只處理這些 id（逗號分隔）")
    parser.add_argument("--limit", type=int, help="只處理前 N 個（除錯用）")
    parser.add_argument("--check", action="store_true", help="只驗證已下載的 SVG，不下載")
    parser.add_argument("--topics", action="store_true", help="改處理主題卡圖（topics.xlsx）")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.check:
        return check_all()
    if args.topics:
        IMAGES.mkdir(parents=True, exist_ok=True)
        return run_topics(args, load_map())

    IMAGES.mkdir(parents=True, exist_ok=True)
    rows, header = read_words()
    if args.ids:
        wanted = {part.strip() for part in args.ids.split(",") if part.strip()}
        rows = [row for row in rows if str(row["id"]) in wanted]
        missing = wanted - {str(row["id"]) for row in rows}
        if missing:
            log("FAIL", "找不到這些 id", ids=sorted(missing))
            return 1
    if args.limit:
        rows = rows[: args.limit]

    targets = [
        row for row in rows
        if args.force or str(row.get("image_type") or "") != "file"
    ]
    log("START", "開始轉圖", targets=len(targets), dry_run=args.dry_run)
    if not targets:
        log("DONE", "沒有需要轉的資料（都已換圖）")
        return 0

    cache = load_map()
    resolved: dict[str, tuple[str | None, bytes, str]] = {}
    to_fetch = sorted({str(row["image_value"]) for row in targets})

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for emoji, outcome in zip(to_fetch, pool.map(lambda item: fetch_one(item, cache), to_fetch)):
            resolved[emoji] = outcome

    failures: list[str] = []
    converted = 0
    for row in targets:
        emoji = str(row["image_value"])
        name, payload, reason = resolved[emoji]
        if name is None:
            failures.append(f"{row['id']}（{emoji}）：{reason}")
            continue
        target = IMAGES / f"{row['id']}.svg"
        if args.dry_run:
            log("PLAN", "將寫入", id=row["id"], emoji=emoji, twemoji=name, bytes=len(payload))
            continue
        tmp = IMAGES / f".{row['id']}.svg.tmp"
        tmp.write_bytes(payload)
        os.replace(tmp, target)
        issues = validate_svg(target)
        if issues:
            failures.append(f"{row['id']}：寫入後檢查失敗 {'；'.join(issues)}")
            continue
        cache[emoji] = name
        note = str(row.get("note") or "")
        marker = f"圖：Twemoji {name}"
        row["image_type"] = "file"
        row["image_value"] = f"images/{row['id']}.svg"
        row["note"] = note if marker in note else (f"{note}；{marker}" if note else marker)
        converted += 1

    # 清掉殘留的 .tmp（寫檔中途失敗才會有）
    for leftover in IMAGES.glob(".*.svg.tmp"):
        leftover.unlink(missing_ok=True)

    if args.dry_run:
        log("DONE", "dry-run 結束", ok=len(targets), failed=len(failures))
        for failure in failures:
            log("FAIL", failure)
        return 0 if not failures else 1

    if converted:
        all_rows, all_header = read_words()
        by_id = {str(row["id"]): row for row in targets if row["image_type"] == "file"}
        merged = [by_id.get(str(row["id"]), row) for row in all_rows]
        write_words(merged, all_header)
        save_map(cache)

    log("DONE", "轉圖完成", converted=converted, failed=len(failures), cached=len(cache))
    for failure in failures:
        log("FAIL", failure)
    if failures:
        print()
        print("✗ 這些字沒有可用圖（多半是 CDN 沒有這個 emoji，可改回 emoji 或換圖源）：")
        for failure in failures:
            print("  -", failure)
        return 1

    print()
    print(f"完成：{converted} 個字改用 SVG")
    print("下一步：npm run data && npm run check-images")
    return 0


if __name__ == "__main__":
    sys.exit(main())