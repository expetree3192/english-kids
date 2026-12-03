"""ECDICT 英漢字典查詢層（MIT 授權，63 MB CSV）。

用途：新增字詞時提供「中文釋義候選、詞性、音標、詞頻」。
**完全離線、不呼叫任何 LLM** —— 這是把生產流程腳本化的核心，避免每次加字都要花 token。

檔案放 `scripts/.cache/ecdict.csv`（已 gitignore），第一次用時自動下載：
    python scripts/ecdict.py --refresh          # 重新下載
    python scripts/ecdict.py apple banana       # 查字
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "scripts" / ".cache" / "ecdict.csv"
URL = "https://raw.githubusercontent.com/skywind3000/ECDICT/master/ecdict.csv"

POS_PREFIX = re.compile(r"^(n|v|vt|vi|a|adj|adv|pron|prep|conj|num|art|int|aux)\.\s*")
DOMAIN_MARK = re.compile(r"^\[[^\]]+\]\s*")
# 詞典裡不適合當兒童釋義的標記
BAD_SENSE = re.compile(r"比喻|俚语|俚語|骂人|粗俗|委婉")

POS_ALIASES = {
    "n": "noun", "v": "verb", "vt": "verb", "vi": "verb",
    "a": "adj", "adj": "adj", "adv": "adv", "pron": "pron",
    "prep": "prep", "conj": "conj", "num": "num", "art": "art", "int": "int", "aux": "aux",
}


@dataclass(frozen=True)
class Sense:
    pos: str | None      # noun / verb / adj ...
    text: str            # 單一義項（簡體，呼叫端自行轉繁）
    order: int           # 在詞典裡出現的順序，越前面越常用


@dataclass(frozen=True)
class Entry:
    word: str
    phonetic: str
    translation: str
    pos: str             # 詞典的 pos 欄（a/n/v... / 分隔）
    collins: int
    oxford: int
    tag: str             # zk 中考 / gk 高考 / cet4 ...
    bnc: int
    frq: int
    senses: list[Sense] = field(default_factory=list)

    @property
    def is_basic(self) -> bool:
        """中小學常用字：中考標籤或牛津三千或高頻。"""
        return "zk" in self.tag.split() or self.oxford == 1 or (0 < self.frq < 4000)


def download(force: bool = False) -> Path:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    if CACHE.is_file() and not force and CACHE.stat().st_size > 10_000_000:
        return CACHE
    print(f"[ecdict] 下載字典（63 MB，只需一次）→ {CACHE}", file=sys.stderr)
    tmp = CACHE.with_suffix(".csv.tmp")
    with urllib.request.urlopen(URL, timeout=180) as response, tmp.open("wb") as out:
        shutil.copyfileobj(response, out)
    tmp.replace(CACHE)
    print(f"[ecdict] 完成 {CACHE.stat().st_size / 1024 / 1024:.1f} MB", file=sys.stderr)
    return CACHE


def parse_senses(translation: str) -> list[Sense]:
    """把 ECDICT 的 `translation` 拆成有序義項清單。

    注意：ECDICT 用**字面 `\\n`** 分隔行，不是真正的換行（實測踩過）。
    """
    text = translation.replace("\\n", "\n")
    senses: list[Sense] = []
    order = 0
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line or DOMAIN_MARK.match(line):
            continue
        match = POS_PREFIX.match(line)
        pos = POS_ALIASES.get(match.group(1)) if match else None
        body = POS_PREFIX.sub("", line)
        for piece in re.split(r"[；;,，、]", body):
            piece = piece.strip()
            if not piece:
                continue
            senses.append(Sense(pos=pos, text=piece, order=order))
            order += 1
    return senses


def _to_int(value: str | None) -> int:
    try:
        return int(str(value).strip() or 0)
    except ValueError:
        return 0


def load(force: bool = False) -> dict[str, Entry]:
    path = download(force)
    entries: dict[str, Entry] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            word = (row.get("word") or "").strip()
            if not word:
                continue
            entries[word.lower()] = Entry(
                word=word,
                phonetic=(row.get("phonetic") or "").strip(),
                translation=row.get("translation") or "",
                pos=(row.get("pos") or "").strip(),
                collins=_to_int(row.get("collins")),
                oxford=_to_int(row.get("oxford")),
                tag=(row.get("tag") or "").strip(),
                bnc=_to_int(row.get("bnc")),
                frq=_to_int(row.get("frq")),
                senses=parse_senses(row.get("translation") or ""),
            )
    return entries


def lookup(entries: dict[str, Entry], word: str) -> Entry | None:
    return entries.get(word.strip().lower())


def senses_for_pos(entry: Entry, pos: str | None) -> list[Sense]:
    """依目標詞性過濾義項；沒有目標詞性就全部回傳。"""
    if pos is None:
        return entry.senses
    return [sense for sense in entry.senses if sense.pos == pos] or entry.senses


def is_usable_sense(sense: Sense) -> bool:
    return bool(sense.text) and not BAD_SENSE.search(sense.text) and len(sense.text) <= 8


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="查 ECDICT 英漢字典（離線，免 API）")
    parser.add_argument("words", nargs="*", help="要查的英文單字／片語")
    parser.add_argument("--refresh", action="store_true", help="重新下載字典檔")
    parser.add_argument("--json", action="store_true", help="以 JSON 輸出（給腳本用）")
    args = parser.parse_args(list(argv) if argv is not None else None)

    entries = load(force=args.refresh)
    print(f"[ecdict] 載入 {len(entries)} 筆", file=sys.stderr)

    targets = args.words or []
    if not targets:
        parser.print_help()
        return 0

    results = []
    for word in targets:
        entry = lookup(entries, word)
        if entry is None:
            results.append({"word": word, "found": False})
            if not args.json:
                print(f"{word:16} (查無此字)")
            continue
        item = {
            "word": entry.word,
            "found": True,
            "phonetic": entry.phonetic,
            "pos": entry.pos,
            "tags": entry.tag,
            "frq": entry.frq,
            "is_basic": entry.is_basic,
            "senses": [{"pos": s.pos, "text": s.text} for s in entry.senses[:8]],
        }
        results.append(item)
        if not args.json:
            print(f"{entry.word:16} /{entry.phonetic}/  pos={entry.pos or '-':12} tag={entry.tag or '-':14} frq={entry.frq}")
            for index, sense in enumerate(entry.senses[:6]):
                print(f"    {index}. {sense.pos or '?':5} {sense.text}")

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())