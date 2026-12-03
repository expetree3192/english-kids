#!/usr/bin/env python3
"""新增字詞工具：吃一串英文 → 自動產生一列可用的 words.xlsx 資料。

**完全離線、不呼叫任何 LLM。** 中文釋義來自 ECDICT（MIT），emoji 來自 emoji_map.json，
例句來自樣板；規則判斷不出來的會標進「需人工確認」清單，而不是硬猜。

用法：
    # 先看結果、不寫檔
    ./.venv/Scripts/python.exe scripts/add_words.py --topic animals --words kangaroo,crocodile --dry-run
    # 真的寫入（並可順便重生音檔、重建 JSON）
    ./.venv/Scripts/python.exe scripts/add_words.py --topic animals --words kangaroo,crocodile --audio
    # 從檔案讀（一行一個字，可用 # 註解）
    ./.venv/Scripts/python.exe scripts/add_words.py --topic food --file new_words.txt

規則摘要：
  1. 義項：先依詞性過濾，再用「主題關鍵字」加分（例：school 主題偏好「尺/筆/書」），
     同分時取詞典順序前面的；仍不確定就標 ⚠ 讓人看一眼。
  2. 難度：ECDICT 的中考/牛津/詞頻標籤 + 字長 → level 1/2/3。
  3. emoji：查 emoji_map.json；查不到就跳過該字並列出（絕不亂塞）。
  4. 例句：依主題的樣板產生（≤ 8 個單字），事後可手改。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence, cast

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from opencc import OpenCC

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import build_data, ecdict  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
EMOJI_MAP = ROOT / "scripts" / "emoji_map.json"
S2TWP = OpenCC("s2twp")

# 主題關鍵字：用來在多個義項裡挑「符合這個主題」的那一個
TOPIC_HINTS: dict[str, tuple[str, ...]] = {
    "animals": ("動物", "鳥", "魚", "獸", "蟲", "昆蟲", "爬蟲"),
    "food": ("食物", "水果", "蔬菜", "飲料", "食品", "菜", "肉", "麵", "飯", "飲"),
    "colors": ("色", "顏色", "形", "形狀"),
    "family": ("親屬", "親", "家庭", "父", "母", "兄", "弟", "姐", "妹", "親戚"),
    "body": ("身體", "部位", "手", "腳", "眼", "耳", "口", "鼻", "頭", "牙", "骨", "血", "皮膚"),
    "school": ("文具", "學校", "筆", "書", "紙", "尺", "包", "桌", "椅", "師", "生", "教室", "計算", "擦"),
    "actions": ("動",),  # 動作主題靠詞性過濾為主
    "numbers": ("數", "數字", "量"),
    "clothes": ("衣", "褲", "鞋", "帽", "襪", "穿著", "服裝", "配件"),
    "weather": ("天氣", "氣象", "雨", "雪", "風", "晴", "雲", "冷", "熱", "霧"),
    "transport": ("車", "船", "飛機", "交通", "運輸", "航空"),
    "feelings": ("感情", "情緒", "感覺", "快樂", "悲", "怒", "害怕", "疲倦"),
    "time": ("時間", "日子", "期間", "早", "晚", "日", "月", "年", "小時"),
    "jobs": ("職業", "人", "師", "員", "醫生", "工人", "從事"),
    "toys": ("玩具", "遊戲", "娛樂"),
}

# 例句樣板：(英文, 中文)，{word} / {zh} 會被替換。
# 只放「不管換哪個名詞都還說得通」的句型，寧可樸素也不要文法錯。
TEMPLATES: dict[str, tuple[str, str]] = {
    "animals": ("I see {article} {word}.", "我看見一隻{zh}。"),
    "food": ("I like {word}.", "我喜歡{zh}。"),
    "colors": ("It is {word}.", "這是{zh}的。"),
    "family": ("This is my {word}.", "這是我的{zh}。"),
    "body": ("This is my {word}.", "這是我的{zh}。"),
    "school": ("This is my {word}.", "這是我的{zh}。"),
    "clothes": ("This is my {word}.", "這是我的{zh}。"),
    "transport": ("I see {article} {word}.", "我看見一台{zh}。"),
    "jobs": ("My father is a {word}.", "我爸爸是{zh}。"),
    "weather": ("It is {word} today.", "今天是{zh}。"),
    "feelings": ("I am {word}.", "我很{zh}。"),
    "time": ("It is {word}.", "現在是{zh}。"),
    "numbers": ("I have {word}.", "我有{zh}。"),
    "toys": ("I have {article} {word}.", "我有一個{zh}。"),
    "actions": ("I can {word}.", "我會{zh}。"),
}
DEFAULT_TEMPLATE = ("This is {word}.", "這是{zh}。")

# 不可數名詞：食物主題用 "I like X."；其餘可數的要 "This is a X."，否則會出現 "I like donut."
MASS_NOUNS = {
    "milk", "water", "rice", "bread", "cheese", "meat", "corn", "soup", "juice",
    "tea", "coffee", "sugar", "salt", "honey", "butter", "popcorn", "yogurt",
    "chocolate", "ice", "jam", "cereal", "noodle", "pizza",
}

COLOR_CHARS = set("紅藍綠黃黑白紫棕灰橘橙粉金銀青")

# 主題預設詞性：不指定時用它過濾義項。
# 沒有這層，whale 會同時拿到名詞「鯨」和動詞「捕鯨」，判斷不出「只有一個候選」。
TOPIC_DEFAULT_POS: dict[str, str] = {
    "animals": "noun", "food": "noun", "family": "noun", "body": "noun",
    "school": "noun", "clothes": "noun", "transport": "noun", "jobs": "noun",
    "time": "noun", "toys": "noun",
    "actions": "verb",
    "colors": "adj", "feelings": "adj", "weather": "adj",
    "numbers": "num",
}

# 大陸／書面用語 → 台灣口語。只放「不會誤用」的，其餘留給複查清單。
TW_TERMS: dict[str, str] = {
    "鱷梨": "酪梨", "牛油果": "酪梨", "玉蜀黍": "玉米", "油炸圈餅": "甜甜圈",
    "乳酪": "起司", "奶酪": "起司", "自行車": "腳踏車", "單車": "腳踏車",
    "西紅柿": "番茄", "土豆": "馬鈴薯", "菠蘿": "鳳梨", "獼猴桃": "奇異果",
    "鯨": "鯨魚", "象": "大象", "洋白菜": "高麗菜", "捲心菜": "高麗菜",
    "酸奶": "優酪乳", "垃圾箱": "垃圾桶", "橡皮": "橡皮擦",
}

# 詞典沒有義項時的替代拼法（donut 在 ECDICT 是空義項，doughnut 才有）
SPELLING_ALIASES: dict[str, str] = {
    "donut": "doughnut", "yogurt": "yoghurt", "pajamas": "pyjamas",
    "tire": "tyre", "gray": "grey", "mom": "mum", "color": "colour",
}

# 「蘑菇形物」這種描述性義項：只要存在更短的前綴義項就丟掉
DESCRIPTIVE_SUFFIX = ("形物", "狀物", "之物", "的樣子")


def log(tag: str, message: str, **fields: Any) -> None:
    import json as _json

    extra = " " + _json.dumps(fields, ensure_ascii=False, sort_keys=True) if fields else ""
    print(f"[Add][{tag}] {message}{extra}", file=sys.stderr)


def slugify(word: str) -> str:
    """英文 → id。保留片語的空格轉底線；其他符號一律去掉。"""
    slug = word.strip().lower()
    slug = re.sub(r"['’]", "", slug)          # don't → dont
    slug = re.sub(r"[^a-z0-9]+", "_", slug)
    return slug.strip("_")


def pick_sense(entry: ecdict.Entry, pos: str | None, topic: str) -> tuple[ecdict.Sense | None, str, str]:
    """回傳 (義項, 信心, 理由)。信心：high / medium / low。"""
    candidates = [sense for sense in ecdict.senses_for_pos(entry, pos) if ecdict.is_usable_sense(sense)]
    # mushroom：詞典首義是「蘑菇形物」，但「蘑菇」才是小孩要的 → 丟掉描述性義項
    candidates = [
        sense for sense in candidates
        if not (
            sense.text.endswith(DESCRIPTIVE_SUFFIX)
            and any(other is not sense and sense.text.startswith(other.text) for other in candidates)
        )
    ]
    if not candidates:
        return None, "low", "詞典沒有可用義項（可能只有領域標記或過長）"

    if len(candidates) == 1:
        return candidates[0], "high", "詞典只有一個可用義項"

    hints = TOPIC_HINTS.get(topic, ())

    def score(sense: ecdict.Sense) -> tuple[int, int, int]:
        hit = 1 if any(hint in sense.text for hint in hints) else 0
        return (-hit, sense.order, len(sense.text))

    ranked = sorted(candidates, key=score)
    best = ranked[0]
    best_hit = any(hint in best.text for hint in hints)
    same_hit = [s for s in candidates if any(hint in s.text for hint in hints)]

    if best_hit and len(same_hit) == 1:
        return best, "high", f"命中「{topic}」主題關鍵字且唯一"
    if best_hit:
        return best, "medium", f"命中主題關鍵字但有多個候選（共 {len(same_hit)} 個），取詞典順序最前"
    pos_note = f"詞性 {pos}" if pos else f"詞性 {best.pos or '不明'}"
    return best, "medium", f"沒有主題關鍵字，取詞典第一義（{pos_note}），可能還有別的義項"


def finalize_zh(text: str, topic: str, pos: str | None) -> tuple[str, str]:
    """簡 → 繁、（必要時）換成台灣用語、顏色形容詞補「色的」。

    回傳 (zh, 調整原因)；原因為空字串代表只做了簡繁轉換。
    回傳字串而不是 bool，是因為呼叫端要把它寫進 note —— 用 bool 只能寫出
    「以符合顏色形容詞用法」這種牛頭不對馬嘴的說明（實測踩過）。
    """
    converted = S2TWP.convert(text).strip()
    reasons: list[str] = []
    localized = TW_TERMS.get(converted)
    if localized and localized != converted:
        reasons.append(f"台灣用語「{converted}」→「{localized}」")
        converted = localized
    if topic == "colors" and (pos == "adj" or pos is None) and set(converted) & COLOR_CHARS:
        if not converted.endswith("色的"):
            converted = converted.rstrip("色") + "色的" if converted.endswith("色") else converted + "色的"
            reasons.append("顏色形容詞補「色的」")
    return converted, "；".join(reasons)


def pick_level(entry: ecdict.Entry, word: str) -> int:
    if entry.is_basic and len(word) <= 6:
        return 1
    if entry.is_basic:
        return 2
    if 0 < entry.frq < 12000:
        return 2
    return 3


# 反向判定：只要不是以子音音素開頭就是母音開頭 → an。
# 實測 ECDICT 音標格式不統一（owl = `aul`），列母音清單一定漏，列子音才穩。
CONSONANT_PHONEMES = set("bdfghklmnprstvwzjŋʃʒθðdʒtʃ")
H_SILENT = ("hour", "honest", "honor", "heir")
U_LIKE_A = ("uni", "use", "usu", "uti", "ure", "eu", "ewe")


def article_for(word: str, entry: ecdict.Entry | None = None) -> str:
    """a / an。先用 ECDICT 音標首音，沒有音標才用字母啟發式（寧可錯在少數，也不要 'a owl'）。"""
    first = word.strip().split()[0].lower()
    if entry is not None and entry.phonetic:
        # 音標前面常有 ' / [ ˈ ˌ 等符號（pizza = 'pi:tsә）→ 跳到第一個字母為止
        stripped = re.sub(r"^[^A-Za-zæɑʌəɛɪɒɔʊ]+", "", entry.phonetic.strip())
        first_char = stripped[:1]
        if first_char:
            return "a" if first_char in CONSONANT_PHONEMES else "an"
    if first.startswith(H_SILENT):
        return "an"
    if first.startswith(U_LIKE_A):
        return "a"
    return "an" if first[:1] in "aeiou" else "a"


def make_example(
    topic: str, word: str, zh: str, entry: ecdict.Entry | None = None
) -> tuple[str, str]:
    if topic == "food" and word.strip().lower() not in MASS_NOUNS:
        template_en, template_zh = "This is {article} {word}.", "這是{zh}。"
    else:
        template_en, template_zh = TEMPLATES.get(topic, DEFAULT_TEMPLATE)
    article = article_for(word, entry)
    return (
        template_en.format(word=word, zh=zh, article=article),
        template_zh.format(word=word, zh=zh, article=article),
    )


def build_row(
    word: str,
    topic: str,
    *,
    entries: dict[str, ecdict.Entry],
    emoji_map: dict[str, str],
    pos: str | None = None,
    level: int | None = None,
    emoji: str | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """組出一列。回傳 (row 或 None, 問題/提醒清單)。"""
    notes: list[str] = []
    entry = ecdict.lookup(entries, word)
    if entry is None:
        return None, [f"ECDICT 查無「{word}」——請確認拼寫，或先手動填一列"]

    # donut 在 ECDICT 是「有這個字但沒有義項」，換成 doughnut 才查得到
    if not entry.senses:
        alias = SPELLING_ALIASES.get(word.strip().lower())
        alt = ecdict.lookup(entries, alias) if alias else None
        if alt is not None and alt.senses:
            notes.append(f"詞典的「{word}」沒有義項，改用「{alias}」的釋義")
            entry = alt
        else:
            return None, [f"「{word}」在詞典裡沒有義項，請手動填或先補 emoji/釋義"]

    resolved_topic_pos = pos or TOPIC_DEFAULT_POS.get(topic)
    picked, confidence, reason = pick_sense(entry, resolved_topic_pos, topic)
    if picked is None:
        return None, [f"「{word}」：{reason}"]

    resolved_pos = pos or picked.pos or resolved_topic_pos
    if resolved_pos is None:
        return None, [f"「{word}」：無法判定詞性，請用 --pos 指定"]

    zh, adjusted = finalize_zh(picked.text, topic, resolved_pos)
    if confidence != "high":
        notes.append(f"義項待確認：{reason}（候選：{S2TWP.convert(picked.text)}）")
    if adjusted:
        notes.append(f"已改寫釋義：{adjusted}")
    if entry.translation.split("\\n")[0] and picked.text != entry.senses[0].text:
        notes.append(f"詞典首義是「{entry.senses[0].text}」，本列採用「{picked.text}」")

    resolved_emoji = emoji or emoji_map.get(word.strip().lower())
    if not resolved_emoji:
        return None, [f"「{word}」：emoji_map.json 沒有對應圖示，請先補上或 --emoji 指定"]

    example_en, example_zh = make_example(topic, word.strip(), zh, entry)
    row = {
        "id": slugify(word),
        "word": word.strip(),
        "pos": resolved_pos,
        "zh": zh,
        "topic": topic,
        "level": level if level is not None else pick_level(entry, word.strip()),
        "image_type": "emoji",
        "image_value": resolved_emoji,
        "example_en": example_en,
        "example_zh": example_zh,
        "ipa": "",
        "note": "自動草稿：" + ("；".join(notes) if notes else "規則判定無疑義"),
    }
    return row, notes


def read_existing() -> list[dict[str, Any]]:
    wb = load_workbook(DATA / "words.xlsx", read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    header = list(rows[0])
    return cast("list[dict[str, Any]]", [dict(zip(header, r)) for r in rows[1:] if r and r[0]])


def read_topics() -> list[dict[str, Any]]:
    wb = load_workbook(DATA / "topics.xlsx", read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    header = list(rows[0])
    return cast("list[dict[str, Any]]", [dict(zip(header, r)) for r in rows[1:] if r and r[0]])


TOPIC_COLUMNS = ("id", "name_en", "name_zh", "emoji", "order", "image")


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
        letter = sheet.cell(row=1, column=index).column_letter
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"
    workbook.save(DATA / "topics.xlsx")


def parse_create_topic(spec: str) -> tuple[dict[str, Any] | None, list[str]]:
    """`--create-topic "classroom,Classroom English,教室用語,🏫,16"` → 一列 topics。

    **id 一定要明寫**：先前用 name_en 推導，`Classroom English` → `classroom_english`，
    和 `--topic classroom` 對不起來就直接失敗（實測踩過）。
    """
    parts = [part.strip() for part in spec.split(",")]
    if len(parts) != 5:
        return None, [
            "--create-topic 需要 5 欄（id,name_en,name_zh,emoji,order），"
            f"收到 {len(parts)} 欄：{spec}"
        ]
    topic_id, name_en, name_zh, emoji, order_text = parts
    if not topic_id or not name_en or not name_zh or not emoji:
        return None, [f"--create-topic 有空欄位：{spec}"]
    if slugify(topic_id) != topic_id:
        return None, [f"主題 id 只能用 a-z0-9_：{topic_id}"]
    try:
        order = int(order_text)
    except ValueError:
        return None, [f"--create-topic 的 order 不是整數：{order_text}"]
    if order < 1:
        return None, [f"--create-topic 的 order 必須 >= 1：{order}"]
    return {
        "id": topic_id,
        "name_en": name_en,
        "name_zh": name_zh,
        "emoji": emoji,
        "order": order,
        # 主題圖留空 → 先用 emoji 顯示；之後跑 npm run images -- --topics 會補上
        "image": "",
    }, []


def write_words(rows: Sequence[dict[str, Any]]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    if sheet is None:  # openpyxl 型別上是 Optional，實際不會發生
        raise RuntimeError("openpyxl 沒有建立預設工作表")
    sheet.title = "words"
    sheet.append(list(build_data.WORD_COLUMNS))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="FFF3C4")
    for row in rows:
        sheet.append([row.get(column) or None for column in build_data.WORD_COLUMNS])
    widths = {"id": 14, "word": 14, "pos": 7, "zh": 10, "topic": 12, "level": 6,
              "image_type": 11, "image_value": 8, "example_en": 26, "example_zh": 22, "ipa": 14, "note": 46}
    for index, column in enumerate(build_data.WORD_COLUMNS, start=1):
        letter = sheet.cell(row=1, column=index).column_letter
        sheet.column_dimensions[letter].width = widths[column]
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:L{sheet.max_row}"
    workbook.save(DATA / "words.xlsx")


def merge_rows(
    existing: Sequence[dict[str, Any]], rows: Sequence[dict[str, Any]], replace_ids: set[str]
) -> list[dict[str, Any]]:
    """--update 用：同 id 就原地換掉（保留原本順序），新的接在後面。

    保留順序很重要 —— 卡片顯示順序就是 xlsx 列順序，改一個字不該讓它跳到最後。
    """
    pending = {str(row["id"]): row for row in rows}
    merged: list[dict[str, Any]] = []
    for row in existing:
        replacement = pending.pop(str(row["id"]), None)
        merged.append(replacement if replacement is not None else row)
    merged.extend(pending.values())
    return merged


def check_conflicts(
    existing: Sequence[dict[str, Any]],
    new_rows: Sequence[dict[str, Any]],
    replace_ids: set[str] | None = None,
) -> list[str]:
    """replace_ids 裡的列會被視為「即將被取代」，不算衝突（--update 模式）。"""
    skipped = replace_ids or set()
    issues: list[str] = []
    ids = {str(row["id"]) for row in existing if str(row["id"]) not in skipped}
    words = {str(row["word"]).strip().lower() for row in existing if str(row["id"]) not in skipped}
    emojis = {
        (str(row["topic"]), str(row["image_value"]))
        for row in existing if str(row["id"]) not in skipped
    }
    for row in new_rows:
        if row["id"] in ids:
            issues.append(f"id 重複：{row['id']}")
        if row["word"].lower() in words:
            issues.append(f"單字已存在：{row['word']}")
        key = (row["topic"], row["image_value"])
        if key in emojis:
            issues.append(f"同主題 emoji 重複：{row['topic']} 的 {row['image_value']}")
        bad = build_data.simplified_chars(str(row["zh"]) + str(row["example_zh"]))
        if bad:
            issues.append(f"含簡體字：{''.join(bad)}")
        if len(str(row["example_en"]).split()) > build_data.MAX_EXAMPLE_WORDS:
            issues.append(f"例句超過 {build_data.MAX_EXAMPLE_WORDS} 個單字：{row['example_en']}")
        ids.add(row["id"])
        words.add(str(row["word"]).lower())
        emojis.add(key)
    return issues


def build_manual_row(
    fields: list[str], topic: str, *, pos: str | None, level: int | None
) -> tuple[dict[str, Any] | None, list[str]]:
    """手動檔一行：word <TAB> zh <TAB> emoji [<TAB> example_en <TAB> example_zh]

    片語（good morning / thank you）沒有合適的 emoji、字典釋義也常不對，
    這條路徑讓人直接指定，不經過任何規則猜測。
    """
    if len(fields) < 3:
        return None, [f"欄位不足（需要至少 word/zh/emoji）：{fields}"]
    word, zh, emoji = (field.strip() for field in fields[:3])
    if not word or not zh or not emoji:
        return None, [f"有空欄位：{fields}"]
    example_en = fields[3].strip() if len(fields) > 3 else ""
    example_zh = fields[4].strip() if len(fields) > 4 else ""
    # 片語（含空白）預設 phrase；片語不套例句樣板 —— "It is good morning." 是錯的
    is_phrase = " " in word
    resolved_pos = pos or ("phrase" if is_phrase else TOPIC_DEFAULT_POS.get(topic) or "phrase")
    if not example_en and resolved_pos != "phrase":
        example_en, example_zh = make_example(topic, word, zh)
    row = {
        "id": slugify(word),
        "word": word,
        "pos": resolved_pos,
        "zh": zh,
        "topic": topic,
        "level": level if level is not None else 1,
        "image_type": "emoji",
        "image_value": emoji,
        "example_en": example_en,
        "example_zh": example_zh,
        "ipa": "",
        "note": "手動輸入（未經字典規則）",
    }
    return row, []


def read_manual_file(path: Path) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = [field.strip() for field in line.split("\t")]
        if fields[0].lower() == "word":       # 允許有表頭
            continue
        rows.append(fields)
    return rows


def collect_words(args: argparse.Namespace) -> list[str]:
    words: list[str] = []
    if args.words:
        words.extend(part.strip() for part in args.words.split(",") if part.strip())
    if args.file:
        path = Path(args.file)
        if not path.is_absolute():
            path = ROOT / path
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                words.append(line)
    return words


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="新增字詞（離線規則，免 LLM）")
    parser.add_argument("--topic", required=True, help="主題 id（需已存在於 topics.xlsx）")
    parser.add_argument("--words", help="逗號分隔的英文，例如 kangaroo,crocodile")
    parser.add_argument("--file", help="一行一個英文的檔案（# 之後為註解）")
    parser.add_argument("--pos", help="強制詞性：noun/verb/adj/adv/num/pron/prep/phrase")
    parser.add_argument("--level", type=int, help="強制難度 1–3（預設依詞頻自動判斷）")
    parser.add_argument("--emoji", help="強制 emoji（覆蓋 emoji_map）")
    parser.add_argument("--manual-file", help="手動 TSV：word<TAB>zh<TAB>emoji[<TAB>例句英[<TAB>例句中]]（片語用）")
    parser.add_argument("--create-topic", help='同時建立主題："id,name_en,name_zh,emoji,order"，例："classroom,Classroom English,教室用語,🏫,16"')
    parser.add_argument("--update", action="store_true", help="同 id 就地更新（改錯字／大小寫／釋義），不是新增")
    parser.add_argument("--dry-run", action="store_true", help="只印結果，不寫檔")
    parser.add_argument("--audio", action="store_true", help="寫入後產生音檔＋抓圖＋重建 JSON（完整收尾）")
    parser.add_argument("--images", action="store_true", help="只做抓圖（emoji → Twemoji SVG）")
    args = parser.parse_args(list(argv) if argv is not None else None)

    words = collect_words(args)
    manual_rows: list[list[str]] = []
    if args.manual_file:
        manual_path = Path(args.manual_file)
        if not manual_path.is_absolute():
            manual_path = ROOT / manual_path
        manual_rows = read_manual_file(manual_path)
    if not words and not manual_rows:
        parser.error("請用 --words / --file（自動）或 --manual-file（手動）指定內容")

    topic_rows = read_topics()
    topics = {str(row["id"]) for row in topic_rows}
    new_topic: dict[str, Any] | None = None
    if args.create_topic:
        new_topic, topic_issues = parse_create_topic(args.create_topic)
        if new_topic is None:
            for issue in topic_issues:
                log("FAIL", issue)
            return 1
        if new_topic["id"] != args.topic:
            log("FAIL", "主題 id 與 --create-topic 不一致",
                topic=args.topic, create_topic=new_topic["id"])
            return 1
        if new_topic["id"] in topics:
            log("FAIL", f"主題已存在，請直接指定 --topic {args.topic} 而不要 --create-topic")
            return 1
        topics.add(str(new_topic["id"]))
        log("TOPIC", "將建立新主題", **new_topic)
    if args.topic not in topics:
        log("FAIL", f"主題不存在：{args.topic}（現有：{sorted(topics)}）")
        return 1

    entries = ecdict.load()
    emoji_map = json.loads(EMOJI_MAP.read_text(encoding="utf-8"))
    log("START", "開始組資料", topic=args.topic, words=len(words) + len(manual_rows), dry_run=args.dry_run)

    rows: list[dict[str, Any]] = []
    skipped: list[str] = []
    need_review: list[str] = []
    for word in words:
        row, notes = build_row(
            word, args.topic, entries=entries, emoji_map=emoji_map,
            pos=args.pos, level=args.level, emoji=args.emoji,
        )
        if row is None:
            skipped.append(f"{word}：{notes[0]}")
            log("SKIP", "跳過", word=word, reason=notes[0])
            continue
        rows.append(row)
        if notes:
            need_review.append(f"{word}（{row['zh']}）：{'；'.join(notes)}")

    for fields in manual_rows:
        row, notes = build_manual_row(fields, args.topic, pos=args.pos, level=args.level)
        if row is None:
            skipped.append(f"{' / '.join(fields)}：{notes[0]}")
            log("SKIP", "手動列跳過", reason=notes[0])
            continue
        rows.append(row)

    existing = read_existing()
    existing_ids = {str(row["id"]) for row in existing}
    replace_ids = {str(row["id"]) for row in rows} if args.update else set()
    if not args.update:
        replaced = {str(row["id"]) for row in rows} & existing_ids
        if replaced:
            log("HINT", "這些 id 已存在；要修改請加 --update，否則會被當成衝突", ids=sorted(replaced))
    elif not rows:
        log("FAIL", "--update 沒有對應到任何資料")
        return 1
    issues = check_conflicts(existing, rows, replace_ids=replace_ids)
    for issue in issues:
        log("CONFLICT", issue)

    log("RESULT", "組資料完成", ok=len(rows), skipped=len(skipped), conflicts=len(issues), review=len(need_review))
    print()
    print(f"{'word':16}{'id':16}{'pos':7}{'zh':10}{'level':6}{'emoji':6}example")
    print("-" * 92)
    for row in rows:
        print(f"{row['word']:16}{row['id']:16}{row['pos']:7}{row['zh']:10}{row['level']:<6}{row['image_value']:6}{row['example_en']}")

    if need_review:
        print()
        print("⚠ 需要人看一眼（其餘可直接用）：")
        for item in need_review:
            print("  -", item)
    if skipped:
        print()
        print("✗ 無法自動處理：")
        for item in skipped:
            print("  -", item)
    if issues:
        print()
        print("✗ 有衝突，未寫入：")
        for item in issues:
            print("  -", item)

    if args.dry_run or issues or not rows:
        print()
        print("（未寫入檔案）" if args.dry_run or issues else "（沒有可寫入的資料）")
        return 0 if not issues else 1

    if new_topic is not None:
        write_topics(list(topic_rows) + [new_topic])
        log("WRITE", "已寫入 topics.xlsx", added=1, total=len(topic_rows) + 1)

    merged = merge_rows(existing, rows, replace_ids)
    write_words(merged)
    log(
        "WRITE", "已寫入 words.xlsx",
        updated=len(replace_ids) if args.update else 0,
        added=len(merged) - len(existing),
        total=len(merged),
    )

    if args.audio or args.images:
        # 一次性收尾：音檔 → 抓圖 → build。腳本都直接讀 words.xlsx，
        # 所以中間不用反覆 build（先前跑三次，log 會有三份重複的 [Data][DONE]）。
        import subprocess

        ids = ",".join(row["id"] for row in rows)
        if args.audio:
            log("AUDIO", "產生音檔（只處理新字）", ids=len(rows))
            subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "gen_audio.py"), "--ids", ids],
                check=True,
            )
        log("IMAGES", "抓 Twemoji SVG（只處理新字）", ids=len(rows))
        # 抓不到圖不算失敗：該字保留 emoji，前端兩種都支援（例如自訂 emoji 沒有 Twemoji 版）
        fetch_result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "fetch_images.py"), "--ids", ids],
        )
        if fetch_result.returncode != 0:
            log("WARN", "有字沒抓到圖，會保留 emoji（詳見上面 [Img][FAIL]）")
        log("BUILD", "重建 JSON")
        build_data.run(ROOT)

    print()
    if args.update:
        print(f"完成：更新 {len(replace_ids)} 個字（總計 {len(merged)}）")
    else:
        print(f"完成：新增 {len(rows)} 個字（總計 {len(merged)}）")
    if not args.audio:
        print("下一步：npm run data（重建 JSON + 音檔）")
    return 0


if __name__ == "__main__":
    sys.exit(main())