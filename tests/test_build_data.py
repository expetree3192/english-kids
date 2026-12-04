"""Task 3 驗收：scripts/build_data.py 的契約驗證與輸出決定性。

測試哲學：
- 每個「驗證器」都要有對應的紅測試（故意塞壞資料），否則綠燈可能只是沒牙。
- 契約以**真實的** data/schema.json 驗，不用測試專用的假 schema（假 schema 綠、真 schema 紅沒有意義）。
- 輸出決定性用「連跑兩次比較位元組」與「換列序不變 hash」兩條獨立證明。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from scripts import build_data

REAL_SCHEMA = Path(__file__).resolve().parents[1] / "data" / "schema.json"

# v2 契約：topics 多了 image 欄（空字串 = 用 emoji 顯示）
TOPICS_CSV = (
    "id,name_en,name_zh,emoji,order,image\n"
    "animals,Animals,動物,🐾,1,\n"
    "food,Food & Drink,食物與飲料,🍎,2,\n"
)

WORDS_CSV = (
    "id,word,pos,zh,topic,level,image_type,image_value,example_en,example_zh,ipa,note\n"
    "dog,dog,noun,狗,animals,1,emoji,🐶,A dog can run.,狗會跑。,/dɔɡ/,\n"
    "apple,apple,noun,蘋果,food,1,emoji,🍎,I eat an apple.,我吃一顆蘋果。,/ˈæpəl/,\n"
)


def make_project(
    tmp_path: Path,
    words: str = WORDS_CSV,
    topics: str = TOPICS_CSV,
    schema: dict | None = None,
) -> Path:
    """建立一個最小可建置的專案根（data/ + public/）。一律用 bytes 寫入以保證 LF。"""
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "public").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "topics.csv").write_bytes(topics.encode("utf-8"))
    (tmp_path / "data" / "words.csv").write_bytes(words.encode("utf-8"))
    if schema is None:
        shutil.copy(REAL_SCHEMA, tmp_path / "data" / "schema.json")
    else:
        (tmp_path / "data" / "schema.json").write_bytes(
            json.dumps(schema, ensure_ascii=False, indent=2).encode("utf-8")
        )
    return tmp_path


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def issues_of(exc_info: pytest.ExceptionInfo[build_data.DataError]) -> str:
    return "\n".join(exc_info.value.issues)


# --------------------------------------------------------------- 正常路徑 ---

def test_builds_three_json_files_with_expected_shape(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    manifest = build_data.run(root)

    out = root / "public" / "data"
    assert (out / "topics.json").is_file()
    assert (out / "words.json").is_file()
    assert (out / "manifest.json").is_file()

    topics = read_json(out / "topics.json")
    words = read_json(out / "words.json")

    assert topics["schema_version"] == build_data.SCHEMA_VERSION == 2
    assert [t["id"] for t in topics["topics"]] == ["animals", "food"]
    assert [t["word_count"] for t in topics["topics"]] == [1, 1]
    assert [w["id"] for w in words["words"]] == ["dog", "apple"]
    assert manifest["counts"] == {"topics": 2, "words": 2}


def test_audio_paths_are_relative_for_subpath_deploy(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    build_data.run(root)
    words = read_json(root / "public" / "data" / "words.json")["words"]
    for word in words:
        assert word["audio"]["normal"] == f"audio/words/{word['id']}.mp3"
        assert word["audio"]["slow"] == f"audio/words/{word['id']}.slow.mp3"
        assert not word["audio"]["normal"].startswith("/"), "Pages 子路徑下絕對路徑會 404"


def test_output_is_byte_identical_on_rerun(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    build_data.run(root)
    out = root / "public" / "data"
    first = {p.name: p.read_bytes() for p in out.iterdir()}

    build_data.run(root)
    second = {p.name: p.read_bytes() for p in out.iterdir()}

    assert first == second, "同一份輸入連跑兩次必須位元組完全相同（冪等）"


def test_output_uses_lf_not_crlf(tmp_path: Path) -> None:
    """跨平台決定性：Windows 的 write_text 會把 \\n 轉 CRLF，必須用 bytes 寫入。"""
    root = make_project(tmp_path)
    build_data.run(root)
    for name in ("topics.json", "words.json", "manifest.json"):
        raw = (root / "public" / "data" / name).read_bytes()
        assert b"\r\n" not in raw, f"{name} 含 CRLF"
        assert raw.endswith(b"\n")


def test_row_order_does_not_change_content_hash(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    hash_a = build_data.run(root)["content_hash"]

    lines = WORDS_CSV.strip().splitlines()
    reordered = "\n".join([lines[0], *reversed(lines[1:])]) + "\n"  # 只反轉資料列，表頭必須在最前
    root_b = make_project(tmp_path / "b", words=reordered)
    hash_b = build_data.run(root_b)["content_hash"]

    assert hash_a == hash_b, "只是換列序不應該改變內容指紋"


def test_missing_audio_is_reported_not_fatal(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    manifest = build_data.run(root)
    assert manifest["audio"]["expected"] == 4  # 2 字 × (正常 + 慢速)
    assert manifest["audio"]["present"] == 0
    assert sorted(manifest["audio"]["missing"]) == [
        "apple.mp3",
        "apple.slow.mp3",
        "dog.mp3",
        "dog.slow.mp3",
    ]


def test_audio_present_is_counted_when_files_exist(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    audio = root / "public" / "audio" / "words"
    audio.mkdir(parents=True)
    (audio / "dog.mp3").write_bytes(b"ID3fake")
    (audio / "dog.slow.mp3").write_bytes(b"ID3fake")

    manifest = build_data.run(root)
    assert manifest["audio"]["present"] == 2
    assert sorted(manifest["audio"]["missing"]) == ["apple.mp3", "apple.slow.mp3"]


def test_topic_without_words_warns_but_passes(tmp_path: Path) -> None:
    words = WORDS_CSV.replace("apple,apple,noun,蘋果,food", "apple,apple,noun,蘋果,animals")
    root = make_project(tmp_path, words=words)
    manifest = build_data.run(root)
    assert manifest["counts"]["words"] == 2
    assert read_json(root / "public" / "data" / "topics.json")["topics"][1]["word_count"] == 0


def test_keycap_emoji_is_preserved(tmp_path: Path) -> None:
    words = WORDS_CSV + "three,three,num,三,food,1,emoji,3️⃣,I have three books.,我有三本書。,/θriː/,\n"
    root = make_project(tmp_path, words=words)
    build_data.run(root)
    stored = {w["id"]: w for w in read_json(root / "public" / "data" / "words.json")["words"]}
    assert stored["three"]["image"] == {"type": "emoji", "value": "3️⃣"}


# ------------------------------------------------------------- 紅測試（牙） ---

def test_missing_required_field_is_rejected(tmp_path: Path) -> None:
    broken = WORDS_CSV.replace("dog,dog,noun,狗,animals", "dog,dog,noun,,animals")
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "dog" in issues_of(exc)
    assert "zh" in issues_of(exc)


def test_duplicate_id_is_rejected(tmp_path: Path) -> None:
    broken = WORDS_CSV + "dog,doggy,noun,狗,food,1,emoji,🐶,A dog.,狗。,/dɔɡ/,\n"
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "id 重複" in issues_of(exc)
    assert "dog" in issues_of(exc)


FILE_WORDS_CSV = (
    "id,word,pos,zh,topic,level,image_type,image_value,example_en,example_zh,ipa,note\n"
    "dog,dog,noun,狗,animals,1,file,images/dog.svg,A dog can run.,狗會跑。,/dɔɡ/,\n"
)


def test_file_image_builds_with_type_file(tmp_path: Path) -> None:
    root = make_project(tmp_path, words=FILE_WORDS_CSV)
    (root / "public" / "images").mkdir(parents=True, exist_ok=True)
    (root / "public" / "images" / "dog.svg").write_bytes(
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 36">'
        b'<path fill="#FFCC4D" d="M36 18a18 18 0 1 1-36 0 18 18 0 0 1 36 0"/>'
        b'<circle cx="12" cy="15" r="2.5"/><circle cx="24" cy="15" r="2.5"/>'
        b"</svg>"
    )
    build_data.run(root)
    word = read_json(root / "public" / "data" / "words.json")["words"][0]
    assert word["image"] == {"type": "file", "src": "images/dog.svg", "alt": "dog"}


def test_missing_image_file_is_rejected(tmp_path: Path) -> None:
    root = make_project(tmp_path, words=FILE_WORDS_CSV)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "找不到圖片" in issues_of(exc)


def test_tiny_image_file_is_rejected(tmp_path: Path) -> None:
    """0 byte / 半截的 SVG 在瀏覽器裡是空白圖，比缺檔更難查 → build 就要擋。"""
    root = make_project(tmp_path, words=FILE_WORDS_CSV)
    (root / "public" / "images").mkdir(parents=True, exist_ok=True)
    (root / "public" / "images" / "dog.svg").write_bytes(b"<svg/>")

    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "圖片太小" in issues_of(exc)


def test_duplicate_word_text_is_rejected(tmp_path: Path) -> None:
    """同一個英文單字兩個詞條（例如 orange 橘子／橘色）→ 聽音選圖發音相同，題目無解。"""
    broken = WORDS_CSV + "orange2,apple,noun,蘋果,food,1,emoji,🍊,I eat one.,我吃一顆。,/ˈæpəl/,\n"
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "重複" in issues_of(exc)
    assert "apple" in issues_of(exc)


def test_duplicate_emoji_in_same_topic_is_rejected(tmp_path: Path) -> None:
    """同主題兩張一樣的圖 → 題目出現兩個相同選項。"""
    # 兩列都放在 animals、用同一個 emoji（同主題才算重複）
    broken = WORDS_CSV.replace("apple,apple,noun,蘋果,food,1,emoji,🍎", "apple,apple,noun,蘋果,animals,1,emoji,🐶")
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "emoji" in issues_of(exc)


def test_unknown_topic_is_rejected(tmp_path: Path) -> None:
    broken = WORDS_CSV.replace("apples", "x").replace("apple,apple,noun,蘋果,food", "apple,apple,noun,蘋果,space")
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "topic=space" in issues_of(exc)


def test_non_integer_level_is_rejected_not_coerced(tmp_path: Path) -> None:
    broken = WORDS_CSV.replace("dog,dog,noun,狗,animals,1", "dog,dog,noun,狗,animals,one")
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "不是合法 int" in issues_of(exc)


def test_level_out_of_range_is_rejected(tmp_path: Path) -> None:
    broken = WORDS_CSV.replace("dog,dog,noun,狗,animals,1", "dog,dog,noun,狗,animals,9")
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "level" in issues_of(exc)


def test_example_sentence_word_limit(tmp_path: Path) -> None:
    broken = WORDS_CSV.replace(
        "A dog can run.", "This example sentence has far too many words inside it."
    )
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "上限 8" in issues_of(exc)


def test_simplified_chinese_is_rejected(tmp_path: Path) -> None:
    broken = WORDS_CSV.replace("狗會跑。", "狗会跑。")
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "簡體字" in issues_of(exc)
    assert "会" in issues_of(exc)


def test_s2twp_phrase_conversion_is_not_a_false_positive(tmp_path: Path) -> None:
    """回歸：OpenCC 的 s2twp 會把「打開」詞彙級改寫成「開啟」，
    若拿 s2twp 做偵測，合法的繁體句子會被誤判成簡體（實際踩到，擋下了「打開你的筆記本」）。
    """
    words = WORDS_CSV.replace("狗會跑。", "打開你的筆記本。")
    root = make_project(tmp_path, words=words)
    build_data.run(root)  # 不該丟 DataError


def test_traditional_variant_is_not_false_positive(tmp_path: Path) -> None:
    words = WORDS_CSV.replace("蘋果是紅色的", "台灣的蘋果").replace("狗會跑。", "狗在裡面。")
    root = make_project(tmp_path, words=words)
    build_data.run(root)  # 台灣 / 裡面 都是台灣通用形，不該被當簡體


def test_header_order_mismatch_is_rejected(tmp_path: Path) -> None:
    broken = WORDS_CSV.replace(
        "id,word,pos,zh,topic,level,image_type,image_value,example_en,example_zh,ipa,note",
        "id,word,pos,zh,topic,level,image_type,image_value,example_zh,example_en,ipa,note",
    )
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "欄位名稱/順序不符契約" in issues_of(exc)


def test_bom_is_rejected(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    words_path = root / "data" / "words.csv"
    words_path.write_bytes(b"\xef\xbb\xbf" + words_path.read_bytes())
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "BOM" in issues_of(exc)


def test_missing_trailing_newline_is_rejected(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    words_path = root / "data" / "words.csv"
    words_path.write_bytes(words_path.read_bytes().rstrip(b"\n"))
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "檔尾缺少換行" in issues_of(exc)


def test_topic_order_gap_is_rejected(tmp_path: Path) -> None:
    broken_topics = TOPICS_CSV.replace("food,Food & Drink,食物與飲料,🍎,2", "food,Food & Drink,食物與飲料,🍎,5")
    root = make_project(tmp_path, topics=broken_topics)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "連續的 1..N" in issues_of(exc)


def test_missing_image_file_is_rejected(tmp_path: Path) -> None:
    broken = WORDS_CSV.replace("emoji,🐶", "file,images/dog.webp")
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "找不到圖片 public/images/dog.webp" in issues_of(exc)


def test_image_path_must_not_be_absolute(tmp_path: Path) -> None:
    broken = WORDS_CSV.replace("emoji,🐶", "file,/images/dog.webp")
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    # 由 schema 的 image_value pattern 攔下（^images/...），訊息會提到 image_value
    assert "image_value" in issues_of(exc)
    assert "does not match" in issues_of(exc)


# ------------------------------------------------------- v2：主題圖與 note ---

VALID_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 36">'
    b'<path fill="#FFCC4D" d="M36 18a18 18 0 1 1-36 0 18 18 0 0 1 36 0"/>'
    b'<circle cx="12" cy="15" r="2.5"/></svg>'
)

TOPICS_WITH_IMAGE = (
    "id,name_en,name_zh,emoji,order,image\n"
    "animals,Animals,動物,🐾,1,images/topic_animals.svg\n"
    "food,Food & Drink,食物與飲料,🍎,2,\n"
)


def test_topic_image_becomes_file_type(tmp_path: Path) -> None:
    root = make_project(tmp_path, topics=TOPICS_WITH_IMAGE)
    (root / "public" / "images").mkdir(parents=True, exist_ok=True)
    (root / "public" / "images" / "topic_animals.svg").write_bytes(VALID_SVG)
    build_data.run(root)
    topics = read_json(root / "public" / "data" / "topics.json")["topics"]
    by_id = {topic["id"]: topic for topic in topics}
    assert by_id["animals"]["image"] == {
        "type": "file", "src": "images/topic_animals.svg", "alt": "Animals",
    }
    assert by_id["food"]["image"] == {"type": "emoji", "value": "🍎"}


def test_missing_topic_image_is_rejected(tmp_path: Path) -> None:
    root = make_project(tmp_path, topics=TOPICS_WITH_IMAGE)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "找不到主題圖" in issues_of(exc)


def test_tiny_topic_image_is_rejected(tmp_path: Path) -> None:
    root = make_project(tmp_path, topics=TOPICS_WITH_IMAGE)
    (root / "public" / "images").mkdir(parents=True, exist_ok=True)
    (root / "public" / "images" / "topic_animals.svg").write_bytes(b"<svg/>")
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "主題圖太小" in issues_of(exc)


def test_absolute_topic_image_path_is_rejected(tmp_path: Path) -> None:
    topics = TOPICS_WITH_IMAGE.replace("images/topic_animals.svg", "/images/topic_animals.svg")
    root = make_project(tmp_path, topics=topics)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "image" in issues_of(exc)


def test_word_note_is_written_to_payload(tmp_path: Path) -> None:
    words = WORDS_CSV.replace(
        "A dog can run.,狗會跑。,/dɔɡ/,\n",
        "A dog can run.,狗會跑。,/dɔɡ/,自動草稿：詞典首義是「狗」\n",
    )
    root = make_project(tmp_path, words=words)
    build_data.run(root)
    dog = read_json(root / "public" / "data" / "words.json")["words"][0]
    assert dog["note"] == "自動草稿：詞典首義是「狗」"
    apple = read_json(root / "public" / "data" / "words.json")["words"][1]
    assert apple["note"] is None, "沒有 note 的列要給 null，不是空字串"


def test_question_mark_is_allowed_in_word(tmp_path: Path) -> None:
    """問句片語（How are you? / Any questions?）要能進資料 —— schema 的 word pattern 必須允許 ?。"""
    words = (
        "id,word,pos,zh,topic,level,image_type,image_value,example_en,example_zh,ipa,note\n"
        "how_are_you,How are you?,phrase,你好嗎,animals,1,emoji,🙂,How are you?,你好嗎？,/haʊ ɑːr juː/,\n"
    )
    root = make_project(tmp_path, words=words)
    build_data.run(root)
    saved = read_json(root / "public" / "data" / "words.json")["words"][0]
    assert saved["word"] == "How are you?"


def test_manifest_counts_topic_images_separately(tmp_path: Path) -> None:
    """manifest.images 要能對上磁碟上的檔數：單字圖 296 + 主題圖 16 = 312。

    v2 之前只數單字圖，跟實際檔案數對不起來（--check 說 312、manifest 說 296）。
    """
    root = make_project(tmp_path, topics=TOPICS_WITH_IMAGE)
    (root / "public" / "images").mkdir(parents=True, exist_ok=True)
    (root / "public" / "images" / "topic_animals.svg").write_bytes(VALID_SVG)
    manifest = build_data.run(root)
    assert manifest["images"] == {"emoji": 2, "file": 0, "topic": 1}


def test_schema_version_mismatch_is_rejected(tmp_path: Path) -> None:
    schema = json.loads(REAL_SCHEMA.read_text(encoding="utf-8"))
    schema["schemaVersion"] = 99
    root = make_project(tmp_path, schema=schema)
    with pytest.raises(build_data.DataError) as exc:
        build_data.run(root)
    assert "schemaVersion" in issues_of(exc)


def test_no_partial_output_written_on_failure(tmp_path: Path) -> None:
    broken = WORDS_CSV.replace("狗會跑。", "狗会跑。")
    root = make_project(tmp_path, words=broken)
    with pytest.raises(build_data.DataError):
        build_data.run(root)
    assert not (root / "public" / "data").exists(), "驗證失敗時不得留下半套輸出"