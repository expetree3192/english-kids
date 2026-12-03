"""add_words.py 的純函數測試：不連網、不讀 63 MB 字典、不寫 xlsx。

字典查詢的整合驗證放在 test_add_words_live.py（需要 .cache/ecdict.csv）。
"""
from __future__ import annotations

from typing import Any

import pytest

from scripts import add_words, ecdict


def make_entry(
    word: str = "test",
    phonetic: str = "",
    senses: list[tuple[str | None, str]] | None = None,
    *,
    pos: str = "n",
    tag: str = "",
    oxford: int = 0,
    frq: int = 0,
) -> ecdict.Entry:
    if senses is None:      # 注意：senses=[] 要保留成空清單（別被 or 吃掉）
        senses = [(None, "测试")]
    parsed = [
        ecdict.Sense(pos=sense_pos, text=text, order=index)
        for index, (sense_pos, text) in enumerate(senses)
    ]
    return ecdict.Entry(
        word=word, phonetic=phonetic, translation="", pos=pos,
        collins=0, oxford=oxford, tag=tag, bnc=0, frq=frq, senses=parsed,
    )


# ── slugify

@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("owl", "owl"),
        ("fire truck", "fire_truck"),
        ("don't", "dont"),
        ("  Apple  ", "apple"),
        ("ice-cream", "ice_cream"),
        ("yo-yo", "yo_yo"),
    ],
)
def test_slugify(raw: str, expected: str) -> None:
    assert add_words.slugify(raw) == expected


# ── 冠詞 a / an

@pytest.mark.parametrize(
    ("word", "phonetic", "expected"),
    [
        ("owl", "aul", "an"),          # ECDICT 用 aul 不是 aʊl
        ("ant", "ænt", "an"),
        ("umbrella", "ʌm'brelә", "an"),
        ("hour", "auә", "an"),         # 無聲 h，靠音標才對
        ("pizza", "'pi:tsә", "a"),     # 音標前有重音符號
        ("robot", "'rәubәt", "a"),
        ("elephant", "'elifәnt", "an"),
        ("kite", "kait", "a"),
    ],
)
def test_article_from_phonetic(word: str, phonetic: str, expected: str) -> None:
    assert add_words.article_for(word, make_entry(word=word, phonetic=phonetic)) == expected


@pytest.mark.parametrize(
    ("word", "expected"),
    [("apple", "an"), ("egg", "an"), ("ice", "an"), ("orange", "an"),
     ("toy", "a"), ("house", "a"), ("hour", "an"), ("uncle", "an"), ("uniform", "a")],
)
def test_article_without_phonetic(word: str, expected: str) -> None:
    assert add_words.article_for(word, None) == expected


# ── 挑義項

def test_single_candidate_is_high_confidence() -> None:
    entry = make_entry(senses=[("noun", "袋鼠")])
    sense, confidence, reason = add_words.pick_sense(entry, None, "animals")
    assert (sense.text, confidence) == ("袋鼠", "high")
    assert "一個" in reason


def test_topic_hint_beats_dictionary_order() -> None:
    """school 主題要「尺」，不是詞典第一義的「統治者」。"""
    entry = make_entry(senses=[("noun", "统治者"), ("noun", "尺"), ("verb", "用尺量")])
    sense, confidence, _ = add_words.pick_sense(entry, "noun", "school")
    assert sense.text == "尺"
    assert confidence == "high"


def test_no_hint_falls_back_to_first_sense_with_medium_confidence() -> None:
    entry = make_entry(senses=[("noun", "鲸"), ("noun", "鲸鱼")])
    sense, confidence, reason = add_words.pick_sense(entry, "noun", "animals")
    assert sense.text == "鲸"
    assert confidence == "medium"
    assert "詞性 noun" in reason


def test_pos_filter_is_respected() -> None:
    """動作主題要動詞義項，不能拿到名詞。"""
    entry = make_entry(senses=[("noun", "饮料"), ("verb", "喝")])
    sense, _, _ = add_words.pick_sense(entry, "verb", "actions")
    assert sense.text == "喝"


def test_unusable_senses_are_excluded() -> None:
    entry = make_entry(senses=[(None, "[网络] 俚语用词"), (None, "猫头鹰")])
    sense, _, _ = add_words.pick_sense(entry, None, "animals")
    assert sense.text == "猫头鹰"


def test_no_usable_sense_returns_none() -> None:
    entry = make_entry(senses=[(None, "[网络] 只有领域标记")])
    sense, confidence, reason = add_words.pick_sense(entry, None, "animals")
    assert sense is None
    assert confidence == "low"


# ── 中文釋義後處理

def test_zh_is_converted_to_traditional() -> None:
    zh, reason = add_words.finalize_zh("鳄鱼", "animals", "noun")
    assert zh == "鱷魚"
    assert reason == ""


def test_mainland_term_is_localized_to_taiwan_usage() -> None:
    zh, reason = add_words.finalize_zh("鳄梨", "food", "noun")
    assert zh == "酪梨"
    assert "台灣用語" in reason


def test_empty_sense_falls_back_to_spelling_alias() -> None:
    """donut 在 ECDICT 是空義項，doughnut 才有釋義。"""
    entries = {
        "donut": make_entry(word="donut", senses=[], phonetic="'dәu,nʌt"),
        "doughnut": make_entry(word="doughnut", senses=[("noun", "油炸圈饼")]),
    }
    row, notes = add_words.build_row(
        "donut", "food", entries=entries, emoji_map={"donut": "🍩"},
    )
    assert row is not None, notes
    assert row["zh"] == "甜甜圈"


def test_color_adj_gets_de_suffix() -> None:
    zh, reason = add_words.finalize_zh("红", "colors", "adj")
    assert zh == "紅色的"
    assert "色的" in reason


def test_color_adj_already_ending_with_se_is_preserved() -> None:
    zh, reason = add_words.finalize_zh("橙色", "colors", "adj")
    assert zh == "橙色的"
    assert "色的" in reason


def test_non_color_topic_only_gets_traditional_conversion() -> None:
    """非顏色主題不加「色的」，但簡→繁一律要做（回傳的 reason 只代表額外改寫）。"""
    zh, reason = add_words.finalize_zh("红", "weather", "adj")
    assert zh == "紅"
    assert reason == ""


def test_descriptive_sense_is_dropped_when_shorter_prefix_exists() -> None:
    """mushroom 首義是「蘑菇形物」，應選「蘑菇」。"""
    entry = make_entry(senses=[("noun", "蘑菇形物"), ("noun", "蘑菇")])
    sense, _, _ = add_words.pick_sense(entry, "noun", "food")
    assert sense.text == "蘑菇"


# ── 例句

def test_example_uses_article() -> None:
    en, zh = add_words.make_example("animals", "owl", "貓頭鷹", make_entry(phonetic="aul"))
    assert en == "I see an owl."
    assert zh == "我看見一隻貓頭鷹。"


def test_example_for_action_topic_has_no_article() -> None:
    en, _ = add_words.make_example("actions", "climb", "爬")
    assert en == "I can climb."


def test_example_falls_back_to_default_template_for_unknown_topic() -> None:
    en, zh = add_words.make_example("unknown", "thing", "東西")
    assert en == "This is thing."
    assert zh == "這是東西。"


# ── 衝突檢查

def test_check_conflicts_flags_duplicate_word_and_emoji() -> None:
    existing = [
        {"id": "owl", "word": "owl", "topic": "animals", "image_value": "🦉"},
    ]
    new = [
        {"id": "owl2", "word": "Owl", "topic": "animals", "image_value": "🦉",
         "zh": "貓頭鷹", "example_en": "I see an owl.", "example_zh": "我看見一隻貓頭鷹。"},
    ]
    issues = add_words.check_conflicts(existing, new)
    assert any("單字已存在" in issue for issue in issues)
    assert any("emoji 重複" in issue for issue in issues)


def test_check_conflicts_flags_simplified_chars() -> None:
    new = [{"id": "x", "word": "x", "topic": "animals", "image_value": "🦊",
            "zh": "狐狸", "example_en": "I see a fox.", "example_zh": "我看見这只狐狸。"}]
    issues = add_words.check_conflicts([], new)
    assert any("簡體字" in issue for issue in issues)


def test_check_conflicts_flags_long_example() -> None:
    new = [{"id": "x", "word": "x", "topic": "animals", "image_value": "🦊",
            "zh": "狐狸", "example_en": "This is a very long example sentence with many words.",
            "example_zh": "這是很長的例句。"}]
    issues = add_words.check_conflicts([], new)
    assert any("例句超過" in issue for issue in issues)


def test_check_conflicts_accepts_clean_rows() -> None:
    new = [{"id": "owl", "word": "owl", "topic": "animals", "image_value": "🦉",
            "zh": "貓頭鷹", "example_en": "I see an owl.", "example_zh": "我看見一隻貓頭鷹。"}]
    assert add_words.check_conflicts([], new) == []


# ── --update（就地修改）

def test_merge_rows_replaces_in_place_and_keeps_order() -> None:
    existing = [
        {"id": "a", "word": "a"}, {"id": "b", "word": "b"}, {"id": "c", "word": "c"},
    ]
    replaced = [{"id": "b", "word": "B"}]
    merged = add_words.merge_rows(existing, replaced, {"b"})
    assert [row["word"] for row in merged] == ["a", "B", "c"]


def test_merge_rows_appends_new_rows_at_end() -> None:
    existing = [{"id": "a", "word": "a"}]
    merged = add_words.merge_rows(existing, [{"id": "z", "word": "z"}], {"z"})
    assert [row["id"] for row in merged] == ["a", "z"]


def test_update_does_not_count_as_conflict_but_other_rows_do() -> None:
    existing = [
        {"id": "hello", "word": "hello", "topic": "greetings", "image_value": "👋"},
        {"id": "hi", "word": "hi", "topic": "greetings", "image_value": "🙌"},
    ]
    new = [
        # 同 id 改大小寫 → 不算衝突
        {"id": "hello", "word": "Hello", "topic": "greetings", "image_value": "👋",
         "zh": "你好", "example_en": "Hello!", "example_zh": "你好！"},
        # 但 emoji 撞到「沒被更新」的 hi → 要擋
        {"id": "hey", "word": "Hey", "topic": "greetings", "image_value": "🙌",
         "zh": "嘿", "example_en": "Hey!", "example_zh": "嘿！"},
    ]
    issues = add_words.check_conflicts(existing, new, replace_ids={"hello"})
    assert any("emoji 重複" in issue for issue in issues)
    assert not any("單字已存在" in issue and "Hello" in issue for issue in issues)


# ── build_row

def test_build_row_skips_unknown_word() -> None:
    row, notes = add_words.build_row(
        "zzzz", "animals", entries={}, emoji_map={},
    )
    assert row is None
    assert "查無" in notes[0]


def test_build_row_skips_when_emoji_missing() -> None:
    entries = {"owl": make_entry(word="owl", phonetic="aul", senses=[("noun", "猫头鹰")])}
    row, notes = add_words.build_row("owl", "animals", entries=entries, emoji_map={})
    assert row is None
    assert "emoji_map" in notes[0]


def test_build_row_produces_complete_contract_row() -> None:
    entries = {"owl": make_entry(word="owl", phonetic="aul", senses=[("noun", "猫头鹰")])}
    row, notes = add_words.build_row(
        "owl", "animals", entries=entries, emoji_map={"owl": "🦉"},
    )
    assert row is not None, notes
    assert row["id"] == "owl"
    assert row["zh"] == "貓頭鷹"
    assert row["pos"] == "noun"
    assert row["image_type"] == "emoji"
    assert row["image_value"] == "🦉"
    assert row["example_en"] == "I see an owl."
    assert set(row) == set(add_words.build_data.WORD_COLUMNS)
    assert "自動草稿" in row["note"]


def test_build_row_respects_level_override() -> None:
    entries = {"owl": make_entry(word="owl", phonetic="aul", senses=[("noun", "猫头鹰")])}
    row, _ = add_words.build_row(
        "owl", "animals", entries=entries, emoji_map={"owl": "🦉"}, level=3,
    )
    assert row is not None and row["level"] == 3


# ── 建立主題

def test_parse_create_topic_accepts_explicit_id() -> None:
    row, issues = add_words.parse_create_topic("classroom,Classroom English,教室用語,🏫,16")
    assert issues == []
    assert row == {"id": "classroom", "name_en": "Classroom English",
                   "name_zh": "教室用語", "emoji": "🏫", "order": 16, "image": ""}


def test_parse_create_topic_requires_five_fields() -> None:
    row, issues = add_words.parse_create_topic("Greetings,打招呼,👋,15")
    assert row is None
    assert "5 欄" in issues[0]


def test_parse_create_topic_rejects_non_integer_order() -> None:
    row, issues = add_words.parse_create_topic("x,Xy,中文,🙂,abc")
    assert row is None
    assert "order" in issues[0]


def test_parse_create_topic_rejects_zero_order() -> None:
    row, issues = add_words.parse_create_topic("x,Xy,中文,🙂,0")
    assert row is None
    assert ">= 1" in issues[0]


def test_parse_create_topic_rejects_unsafe_id() -> None:
    row, issues = add_words.parse_create_topic("Class Room,Xy,中文,🙂,5")
    assert row is None
    assert "a-z0-9_" in issues[0]


def test_parse_create_topic_rejects_blank_field() -> None:
    row, issues = add_words.parse_create_topic("x,,中文,🙂,5")
    assert row is None
    assert "空欄位" in issues[0]


# ── 手動輸入（片語用）

def test_manual_row_requires_word_zh_emoji() -> None:
    row, notes = add_words.build_manual_row(["only_word"], "time", pos=None, level=None)
    assert row is None
    assert "欄位不足" in notes[0]


def test_manual_row_rejects_blank_field() -> None:
    row, notes = add_words.build_manual_row(["word", "  ", "🙂"], "time", pos=None, level=None)
    assert row is None
    assert "空欄位" in notes[0]


def test_manual_row_defaults_to_phrase_pos_for_multiword() -> None:
    row, _ = add_words.build_manual_row(
        ["good morning", "早安", "🌞"], "time", pos=None, level=None,
    )
    assert row is not None
    assert row["pos"] == "phrase"
    assert row["id"] == "good_morning"


def test_manual_row_does_not_apply_topic_template_to_phrase() -> None:
    """片語套樣板會生出 'It is good morning.' 這種錯句子，所以預設留空。"""
    row, _ = add_words.build_manual_row(
        ["thank you", "謝謝", "🙏"], "time", pos=None, level=None,
    )
    assert row is not None
    assert row["example_en"] == ""
    assert row["example_zh"] == ""


def test_manual_row_keeps_supplied_examples() -> None:
    row, _ = add_words.build_manual_row(
        ["excuse me", "不好意思", "🙋", "Excuse me, please.", "不好意思，請問。"],
        "time", pos=None, level=None,
    )
    assert row is not None
    assert row["example_en"] == "Excuse me, please."
    assert row["example_zh"] == "不好意思，請問。"


def test_manual_row_single_word_uses_topic_template() -> None:
    row, _ = add_words.build_manual_row(["owl", "貓頭鷹", "🦉"], "animals", pos=None, level=None)
    assert row is not None
    assert row["pos"] == "noun"
    assert row["example_en"] == "I see an owl."    # 沒有音標時用字母啟發式，o 開頭 → an


def test_read_manual_file_skips_comments_and_header(tmp_path) -> None:
    path = tmp_path / "manual.tsv"
    path.write_text(
        "# 註解\nword\tzh\temoji\nthank you\t謝謝\t🙏\n\n",
        encoding="utf-8",
    )
    rows = add_words.read_manual_file(path)
    assert rows == [["thank you", "謝謝", "🙏"]]


def test_build_row_uses_explicit_pos() -> None:
    entries = {"drink": make_entry(word="drink", senses=[("noun", "饮料"), ("verb", "喝")])}
    row, _ = add_words.build_row(
        "drink", "actions", entries=entries, emoji_map={"drink": "🥤"}, pos="verb",
    )
    assert row is not None
    assert (row["pos"], row["zh"]) == ("verb", "喝")