"""fetch_ipa.py 的轉換規則測試（不連網）。

這些是「音標對不對」的唯一防線 —— CMUdict 給的是 ARPAbet，轉錯不會報錯，只會教錯。
"""
from __future__ import annotations

import pytest

from scripts import fetch_ipa


# ── 音素解析

@pytest.mark.parametrize(
    ("phone", "expected"),
    [("AH0", ("AH", 0)), ("AE1", ("AE", 1)), ("ER2", ("ER", 2)), ("K", ("K", -1))],
)
def test_phone_parts(phone: str, expected: tuple[str, int]) -> None:
    assert fetch_ipa.phone_parts(phone) == expected


def test_phone_parts_rejects_garbage() -> None:
    with pytest.raises(ValueError):
        fetch_ipa.phone_parts("123")


# ── 單音素對應

@pytest.mark.parametrize(
    ("phone", "expected"),
    [
        ("AH0", "ə"),        # 非重音
        ("AH1", "ʌ"),        # 重音
        ("ER0", "ɚ"),
        ("ER1", "ɝː"),
        ("IY", "iː"),        # 長音要標 ː，否則與 /ɪ/ 混淆
        ("UW", "uː"),
        ("AA", "ɑː"),
        ("AO", "ɔː"),
        ("G", "ɡ"),          # 用 IPA 的 ɡ 不是 ASCII g
        ("R", "r"),          # 學習詞典慣例（非 ɹ）
        ("TH", "θ"),
        ("JH", "dʒ"),
    ],
)
def test_single_phone_mapping(phone: str, expected: str) -> None:
    assert fetch_ipa.to_ipa_phone(phone) == expected


# ── 音節首判斷（重音位置就靠這個）

@pytest.mark.parametrize(
    ("cluster", "expected"),
    [
        (["M", "P", "Y"], 2),      # computer：PY 才是音節首，M 屬前音節
        (["S", "T", "R"], 3),      # street
        (["P"], 1),
        (["N"], 1),
        ([], 0),                   # 母音相連
        (["K", "S"], 1),           # 不是合法音節首組合 → 只給最後一個
    ],
)
def test_pick_onset_length(cluster: list[str], expected: int) -> None:
    assert fetch_ipa.pick_onset_length(cluster) == expected


# ── 整字轉換（實測 CMUdict 的實際音素）

@pytest.mark.parametrize(
    ("phones", "expected"),
    [
        # 單音節不標重音（Cambridge/Oxford 慣例）
        (["D", "AO1", "G"], "dɔːɡ"),
        (["K", "AE1", "T"], "kæt"),
        # 重音要落在音節開頭的子音前面，不是母音前面
        (["B", "AH0", "N", "AE1", "N", "AH0"], "bəˈnænə"),
        (["K", "AH0", "M", "P", "Y", "UW1", "T", "ER0"], "kəmˈpjuːtɚ"),
        # 複合字兩個 1 級 → 第二個降成次重音
        (["W", "AO1", "T", "ER0", "M", "EH1", "L", "AH0", "N"], "ˈwɔːtɚˌmɛlən"),
        (["T", "IY1", "CH", "ER0"], "ˈtiːtʃɚ"),
        (["S", "K", "W", "ER1", "AH0", "L"], "ˈskwɝːəl"),
    ],
)
def test_phones_to_ipa(phones: list[str], expected: str) -> None:
    assert fetch_ipa.phones_to_ipa(phones) == expected


def test_single_syllable_has_no_stress_mark() -> None:
    for phones in (["S", "K", "UW1", "L"], ["R", "EH1", "D"], ["TH", "R", "IY1"]):
        assert "ˈ" not in fetch_ipa.phones_to_ipa(phones)


# ── 整列（含片語）

def make_table(**entries: list[str]) -> dict[str, list[list[str]]]:
    return {word: [phones] for word, phones in entries.items()}


def test_word_to_ipa_wraps_nothing_and_joins_phrase() -> None:
    table = make_table(fire=["F", "AY1", "ER0"], truck=["T", "R", "AH1", "K"])
    ipa, note = fetch_ipa.word_to_ipa("fire truck", table)
    assert ipa == "ˈfaɪɚ trʌk"
    assert note == ""


def test_word_to_ipa_reports_missing_tokens() -> None:
    table = make_table(fire=["F", "AY1", "ER0"])
    ipa, note = fetch_ipa.word_to_ipa("fire zzzz", table)
    assert ipa is None
    assert "zzzz" in note


def test_word_to_ipa_notes_first_variant() -> None:
    table = {"hello": [["HH", "AH0", "L", "OW1"], ["HH", "EH0", "L", "OW1"]]}
    ipa, note = fetch_ipa.word_to_ipa("Hello", table)
    assert ipa == "həˈloʊ"
    assert "第一種讀音" in note


def test_word_to_ipa_is_case_insensitive() -> None:
    table = make_table(morning=["M", "AO1", "R", "N", "IH0", "NG"])
    assert fetch_ipa.word_to_ipa("Morning", table)[0] == "ˈmɔːrnɪŋ"


def test_ipa_length_limit_matches_schema() -> None:
    """schema.json 的 ipa maxLength 是 60，超過要被擋（長片語最容易踩）。"""
    assert fetch_ipa.MAX_IPA_LEN == 60