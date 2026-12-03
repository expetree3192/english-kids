"""fetch_images.py 的純函數測試（不連網、不讀 xlsx）。"""
from __future__ import annotations

from pathlib import Path

import pytest

from scripts import fetch_images


# ── emoji → Twemoji 檔名

@pytest.mark.parametrize(
    ("emoji", "expected_first", "expected_all"),
    [
        ("🐶", "1f436", ["1f436"]),
        ("✌️", "270c", ["270c", "270c-fe0f"]),          # 單體：去 VS16 優先
        ("❤️", "2764", ["2764", "2764-fe0f"]),
        ("🖌️", "1f58c", ["1f58c", "1f58c-fe0f"]),
        # ZWJ 序列：實測要保留 fe0f（1f468-200d-2695-fe0f 才存在）
        ("👨‍⚕️", "1f468-200d-2695", ["1f468-200d-2695", "1f468-200d-2695-fe0f"]),
        ("🧑‍🤝‍🧑", "1f9d1-200d-1f91d-200d-1f9d1",
         ["1f9d1-200d-1f91d-200d-1f9d1", "1f9d1-200d-1f91d-200d-1f9d1"]),
        ("❓", "2753", ["2753"]),
        ("🫸", "1faf8", ["1faf8"]),
    ],
)
def test_candidates_order_and_dedup(emoji: str, expected_first: str, expected_all: list[str]) -> None:
    names = fetch_images.candidates(emoji)
    assert names[0] == expected_first
    assert len(names) == len(set(names)), "候選不得重複"


def test_candidates_never_returns_empty_names() -> None:
    assert all(fetch_images.candidates(emoji) for emoji in ("🐶", "✌️", "👨‍⚕️"))


# ── SVG 驗證

def test_validate_svg_accepts_real_twemoji(tmp_path: Path) -> None:
    path = tmp_path / "ok.svg"
    # 大小要超過 MIN_SVG_BYTES，否則測的是門檻而不是「合法 SVG 通過」
    path.write_bytes(
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 36">'
        b'<path fill="#FFCC4D" d="M36 18a18 18 0 1 1-36 0 18 18 0 0 1 36 0"/>'
        b'<circle cx="12" cy="15" r="2.5"/><circle cx="24" cy="15" r="2.5"/>'
        b"</svg>"
    )
    assert fetch_images.validate_svg(path) == []


def test_validate_svg_rejects_missing_file(tmp_path: Path) -> None:
    issues = fetch_images.validate_svg(tmp_path / "nope.svg")
    assert issues and "不存在" in issues[0]


def test_validate_svg_rejects_too_small(tmp_path: Path) -> None:
    path = tmp_path / "tiny.svg"
    path.write_bytes(b"<svg/>")
    issues = fetch_images.validate_svg(path)
    assert any("太小" in issue for issue in issues)


def test_validate_svg_rejects_non_svg_payload(tmp_path: Path) -> None:
    """CDN 有時會回 HTML 錯誤頁而不是 404 —— 這種一定要擋。"""
    path = tmp_path / "html.svg"
    path.write_bytes(b"<!DOCTYPE html><html><body>" + b"x" * 400 + b"</body></html>")
    issues = fetch_images.validate_svg(path)
    assert any("不是 SVG" in issue for issue in issues)


def test_min_svg_bytes_matches_measured_smallest() -> None:
    """實測最小的 Twemoji 是 🩸 239 B，門檻不能高於它。"""
    assert fetch_images.MIN_SVG_BYTES <= 239