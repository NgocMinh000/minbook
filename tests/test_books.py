from pathlib import Path

from minbook.books import _lines_to_paragraphs, load_book, paginate, render_pdf_page
from minbook.store import fold
from tests.samples import make_epub, make_pdf


def test_pdf_keeps_pages_and_joins_lines(tmp_path: Path):
    pdf = make_pdf(tmp_path / "b.pdf", [
        ["Chapter 1", "", "Gradient descent updates the weights of the", "network step by step until convergence.",
         "", "A second paragraph starts here and goes", "on for a while."],
        ["Page two text."],
    ])
    pages, _ = load_book(pdf, "pdf", 2000)
    assert [p["page"] for p in pages] == [1, 2]
    texts = [p["text"] for p in pages[0]["paragraphs"]]
    assert "Gradient descent updates the weights of the network step by step until convergence." in texts
    assert pages[1]["paragraphs"][0]["text"] == "Page two text."


def test_pdf_render(tmp_path: Path):
    pdf = make_pdf(tmp_path / "b.pdf", [["Hello"]])
    out = render_pdf_page(pdf, 1, tmp_path / "img" / "1.png")
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_hyphenated_line_break_is_joined():
    paras = _lines_to_paragraphs("This is a transla-\ntion example that wraps.\n")
    assert paras[0]["text"] == "This is a translation example that wraps."


def test_epub_chapters_start_new_pages(tmp_path: Path):
    epub = make_epub(tmp_path / "b.epub", "Sách thử", [
        "<h1>Chương 1</h1><p>Đoạn một.</p><p>Đoạn hai.</p>",
        "<h1>Chương 2</h1><ul><li><p>Ý trong danh sách</p></li></ul>",
    ])
    pages, title = load_book(epub, "epub", 2000)
    assert title == "Sách thử"
    assert len(pages) == 2
    assert pages[0]["paragraphs"][0] == {"text": "Chương 1", "kind": "h"}
    assert [p["text"] for p in pages[1]["paragraphs"]] == ["Chương 2", "Ý trong danh sách"]


def test_txt_pagination_does_not_split_paragraphs(tmp_path: Path):
    txt = tmp_path / "b.txt"
    txt.write_text("# Tiêu đề\n\n" + "\n\n".join("x" * 50 for _ in range(10)), encoding="utf-8")
    pages, _ = load_book(txt, "txt", 120)
    assert all(sum(len(p["text"]) for p in page["paragraphs"]) <= 120 for page in pages)
    assert sum(len(page["paragraphs"]) for page in pages) == 11
    assert pages[0]["paragraphs"][0]["kind"] == "h"


def test_paginate_empty_book():
    assert paginate([], 100) == [{"page": 1, "paragraphs": []}]


def test_fold_keeps_length_and_removes_accents():
    s = "Đường Học Máy"
    assert fold(s) == "duong hoc may"
    assert len(fold(s)) == len(s)


def test_heading_not_left_at_page_end():
    from minbook.books import paginate

    chapter = [
        {"text": "Mở đầu", "kind": "h"},
        {"text": "a" * 80, "kind": "p"},
        {"text": "Phần hai", "kind": "h"},
        {"text": "b" * 80, "kind": "p"},
    ]
    pages = paginate([chapter], page_chars=100)
    assert [p["kind"] for p in pages[0]["paragraphs"]] == ["h", "p"]
    assert [p["text"] for p in pages[1]["paragraphs"]] == ["Phần hai", "b" * 80]
