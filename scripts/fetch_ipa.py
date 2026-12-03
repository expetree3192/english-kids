#!/usr/bin/env python3
"""填 IPA 音標：CMUdict（BSD-2，135k 字）→ ARPAbet → IPA，含重音位置。

為什麼不用 ECDICT 的 `phonetic`：實測它用西里爾字母 `ә` 冒充 `ə`，而且格式不統一
（`aul` 而不是 `aʊl`）—— 那是錯的資料，寧可空著。

為什麼不用現成 IPA 字典熱連結：授權不明、多為英式、且沒有重音標記。
CMUdict 是唯一「可散布 + 有重音 + 覆蓋 135k 字」的選擇，缺點是要自己做 ARPAbet→IPA。

用法：
    npm run ipa                 # 只填空的
    npm run ipa -- --force      # 全部重算
    npm run ipa -- --ids dog,cat --dry-run
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, Iterable, Sequence, cast

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CACHE = ROOT / "scripts" / ".cache" / "cmudict.dict"
CMUDICT_URL = "https://raw.githubusercontent.com/cmusphinx/cmudict/master/cmudict.dict"
MAX_IPA_LEN = 60          # 對齊 schema.json 的 maxLength

# ── ARPAbet → IPA（美式，學習詞典慣例：Cambridge/Oxford 用 r 不寫 ɹ）
# 長音用 ː 標（iː / uː / ɑː / ɔː / ɝː）—— 與 Cambridge、Oxford 的美式標音一致。
# 沒有 ː 的 /i/ /u/ 在教學上會和 /ɪ/ /ʊ/ 混淆，這是「看得懂」比「符號最少」重要的地方。
VOWEL_IPA: dict[str, tuple[str, str]] = {
    # phone: (無重音, 有重音)
    "AA": ("ɑː", "ɑː"),
    "AE": ("æ", "æ"),
    "AH": ("ə", "ʌ"),      # AH0 = ə，AH1/AH2 = ʌ
    "AO": ("ɔː", "ɔː"),
    "AW": ("aʊ", "aʊ"),
    "AY": ("aɪ", "aɪ"),
    "EH": ("ɛ", "ɛ"),
    "ER": ("ɚ", "ɝː"),     # 美式 r 化母音
    "EY": ("eɪ", "eɪ"),
    "IH": ("ɪ", "ɪ"),
    "IY": ("iː", "iː"),
    "OW": ("oʊ", "oʊ"),
    "OY": ("ɔɪ", "ɔɪ"),
    "UH": ("ʊ", "ʊ"),
    "UW": ("uː", "uː"),
}
CONSONANT_IPA: dict[str, str] = {
    "B": "b", "CH": "tʃ", "D": "d", "DH": "ð", "F": "f", "G": "ɡ", "HH": "h",
    "JH": "dʒ", "K": "k", "L": "l", "M": "m", "N": "n", "NG": "ŋ", "P": "p",
    "R": "r", "S": "s", "SH": "ʃ", "T": "t", "TH": "θ", "V": "v", "W": "w",
    "Y": "j", "Z": "z", "ZH": "ʒ",
}
VOWELS = set(VOWEL_IPA)

# 合法音節首（onset）的雙／三子音群。用來決定「重音符號要放在哪個子音前面」：
# computer = K AH0 M P Y UW1 … 中間是 M P Y，M 屬前音節結尾、P Y 才是後音節開頭，
# 若一律把整個子音群給後面的音節，會得出 kəmpˈjuːtɚ（錯位）。
ONSET_CLUSTERS = {
    "P L", "P R", "T R", "K R", "K L", "B R", "B L", "F L", "F R", "G L", "G R",
    "D R", "T W", "K W", "S W", "S L", "S M", "S N", "S P", "S T", "S K", "S F",
    "TH R", "SH R", "P Y", "B Y", "K Y", "M Y", "F Y", "V Y", "H Y", "N Y", "HH W",
    "S P L", "S P R", "S T R", "S K R", "S K W", "S P Y",
}


def log(tag: str, message: str, **fields: Any) -> None:
    extra = " " + json.dumps(fields, ensure_ascii=False, sort_keys=True) if fields else ""
    print(f"[Ipa][{tag}] {message}{extra}", file=sys.stderr)


def download(force: bool = False) -> Path:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    if CACHE.is_file() and not force and CACHE.stat().st_size > 1_000_000:
        return CACHE
    log("FETCH", "下載 CMUdict", url=CMUDICT_URL)
    with urllib.request.urlopen(CMUDICT_URL, timeout=120) as response:
        payload = response.read()
    CACHE.write_bytes(payload)
    log("FETCH", "下載完成", bytes=len(payload))
    return CACHE


def load_dict(path: Path) -> dict[str, list[list[str]]]:
    """{小寫單字: [[音素,...], ...]}；`word(2)` 之類的變體保留在清單裡。"""
    table: dict[str, list[list[str]]] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line or line.startswith(";;;"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        base = re.sub(r"\(\d+\)$", "", parts[0]).lower()
        table.setdefault(base, []).append(parts[1:])
    return table


def phone_parts(phone: str) -> tuple[str, int]:
    """`AH0` → ("AH", 0)；`K` → ("K", -1)（子音沒有重音）。"""
    match = re.fullmatch(r"([A-Z]+)([012])?", phone)
    if match is None:
        raise ValueError(f"看不懂的音素：{phone!r}")
    return match.group(1), int(match.group(2)) if match.group(2) is not None else -1


def to_ipa_phone(phone: str) -> str:
    base, stress = phone_parts(phone)
    if base in VOWEL_IPA:
        plain, stressed = VOWEL_IPA[base]
        return stressed if stress in (1, 2) else plain
    if base in CONSONANT_IPA:
        return CONSONANT_IPA[base]
    raise ValueError(f"沒有對應的 ARPAbet 音素：{phone!r}")


def pick_onset_length(cluster: Sequence[str]) -> int:
    """兩個母音之間那群子音，有幾個屬於後面的音節（音節首）。"""
    if not cluster:
        return 0                                   # 母音相連（hiatus）
    for size in (3, 2):
        if len(cluster) >= size:
            key = " ".join(cluster[-size:])
            if key in ONSET_CLUSTERS:
                return size
    return 1                                       # 其餘：只有最後一個子音當音節首


def syllables(phones: Sequence[str]) -> list[tuple[int, int]]:
    """回傳 [(音節起點索引, 該音節的母音索引)]，第一個音節永遠從 0 開始。

    回傳「起點」而不是只有母音位置很重要：重音符號要標在**音節開頭**
    （computer 的 p 前面），不是標在母音前面。第一版只記母音索引，
    結果 banana / computer 的重音全掉（log 一印就看得出來）。
    """
    vowel_index = [i for i, phone in enumerate(phones) if phone_parts(phone)[0] in VOWELS]
    if not vowel_index:
        return [(0, 0)]
    starts = [0]
    for previous, current in zip(vowel_index, vowel_index[1:]):
        cluster = list(phones[previous + 1 : current])
        starts.append(current - pick_onset_length(cluster))
    return list(zip(starts, vowel_index))


def phones_to_ipa(phones: Sequence[str]) -> str:
    """ARPAbet 音素串 → IPA 字串（不含外面那對斜線）。

    重音規則：第一個主重音寫 ˈ，之後的 1 級一律降成 ˌ —— 複合字（watermelon
    = WA1 T ER0 M EH1 L AH0 N）在 CMUdict 裡兩個音節都是 1 級，照抄會出現兩個 ˈ。
    """
    marks: dict[int, str] = {}
    primary_used = False
    syllable_list = syllables(phones)
    # 單音節不標重音：Cambridge / Oxford 的 dog 是 /dɒɡ/ 而不是 /ˈdɒɡ/
    if len(syllable_list) > 1:
        for start, vowel_position in syllable_list:
            stress = phone_parts(phones[vowel_position])[1]
            if stress == 1:
                marks[start] = "ˈ" if not primary_used else "ˌ"
                primary_used = True
            elif stress == 2:
                marks[start] = "ˌ"
    out: list[str] = []
    for index, phone in enumerate(phones):
        if index in marks:
            out.append(marks[index])
        out.append(to_ipa_phone(phone))
    return "".join(out)


def word_to_ipa(word: str, table: dict[str, list[list[str]]]) -> tuple[str | None, str]:
    """回傳 (IPA 或 None, 說明)。片語逐字轉再以空白接起來。"""
    tokens = [token for token in re.split(r"\s+", word.strip().lower()) if token]
    if not tokens:
        return None, "空字串"

    parts: list[str] = []
    missing: list[str] = []
    variants: list[str] = []
    for token in tokens:
        key = token.replace("’", "'")
        pronunciations = table.get(key)
        if not pronunciations:
            missing.append(token)
            continue
        if len(pronunciations) > 1:
            variants.append(f"{token}×{len(pronunciations)}")
        parts.append(phones_to_ipa(pronunciations[0]))

    if missing:
        return None, f"CMUdict 沒有：{missing}"
    note = f"取第一種讀音（{', '.join(variants)}）" if variants else ""
    return " ".join(parts), note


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
              "ipa": 30, "note": 46}
    for index, column in enumerate(header, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = widths.get(column, 14)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(header))}{sheet.max_row}"
    workbook.save(DATA / "words.xlsx")


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="填 IPA（CMUdict → IPA）")
    parser.add_argument("--force", action="store_true", help="已有 IPA 的也重算")
    parser.add_argument("--ids", help="只處理這些 id（逗號分隔）")
    parser.add_argument("--dry-run", action="store_true", help="只印結果，不寫檔")
    args = parser.parse_args(list(argv) if argv is not None else None)

    table = load_dict(download())
    rows, header = read_words()
    if args.ids:
        wanted = {part.strip() for part in args.ids.split(",") if part.strip()}
        rows = [row for row in rows if str(row["id"]) in wanted]
        missing_ids = wanted - {str(row["id"]) for row in rows}
        if missing_ids:
            log("FAIL", "找不到這些 id", ids=sorted(missing_ids))
            return 1

    targets = [row for row in rows if args.force or not str(row.get("ipa") or "").strip()]
    log("START", "開始填音標", dict_entries=len(table), targets=len(targets))

    failures: list[str] = []
    filled = 0
    for row in targets:
        ipa, note = word_to_ipa(str(row["word"]), table)
        if ipa is None:
            failures.append(f"{row['id']}（{row['word']}）：{note}")
            continue
        value = f"/{ipa}/"
        if len(value) > MAX_IPA_LEN:
            failures.append(f"{row['id']}（{row['word']}）：{value} 超過 {MAX_IPA_LEN} 字元")
            continue
        if args.dry_run:
            log("PLAN", "將寫入", id=row["id"], word=row["word"], ipa=value, note=note)
            continue
        row["ipa"] = value
        if note:
            existing = str(row.get("note") or "")
            marker = f"音標：{note}"
            if marker not in existing:
                row["note"] = f"{existing}；{marker}" if existing else marker
        filled += 1

    if not args.dry_run and filled:
        all_rows, all_header = read_words()
        by_id = {str(row["id"]): row for row in targets if row.get("ipa")}
        write_words([by_id.get(str(row["id"]), row) for row in all_rows], all_header)

    log("DONE", "填音標完成", filled=filled, failed=len(failures))
    for failure in failures:
        log("FAIL", failure)
    if failures:
        return 1
    print()
    print(f"完成：{filled} 個字填入 IPA")
    print("下一步：npm run data")
    return 0


if __name__ == "__main__":
    sys.exit(main())