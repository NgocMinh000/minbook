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


def _figure_pdf(tmp_path: Path) -> Path:
    from tests.samples import make_pdf_raw, text_block

    long = "Language models are evaluated on held-out data so that reported accuracy is honest."
    chart = [  # biểu đồ cột vẽ bằng nét: trục, các cột, nhãn số
        "0 0 0 RG 1 w 120 280 m 120 420 l S 120 280 m 480 280 l S",
        "0.3 0.5 0.7 rg 150 280 40 50 re f 230 280 40 80 re f 310 280 40 110 re f 390 280 40 130 re f",
        text_block(160, 266, ["2020"], 9), text_block(240, 266, ["2021"], 9),
        text_block(320, 266, ["2022"], 9), text_block(400, 266, ["2023"], 9),
    ]
    table = [  # bảng chỉ có đường kẻ: không phải hình
        "0 0 0 RG 0.5 w 72 120 m 540 120 l S 72 100 m 540 100 l S 72 80 m 540 80 l S 72 80 m 72 120 l S 540 80 m 540 120 l S",
        text_block(76, 106, ["Small baseline model trained only on news text 71.2"]),
        text_block(76, 86, ["Large model fine-tuned on the domain corpus 88.5"]),
    ]
    ops = "\n".join([
        text_block(72, 740, ["Results", ""], 20),
        text_block(72, 700, [long, "The photo below shows the site.", ""]),
        text_block(72, 500, ["Figure 1. The field site.", "", long, "Accuracy rose every year.", ""]),
        *chart,
        text_block(72, 240, ["Figure 2. Accuracy by year.", ""]),
        *table,
    ])
    return make_pdf_raw(tmp_path / "fig.pdf", [ops], images=[[(150, 530, 300, 130)]])


def test_pdf_figures_are_placed_in_reading_order(tmp_path: Path):
    from minbook.books import load_pdf

    paras = load_pdf(_figure_pdf(tmp_path))[0]["paragraphs"]
    kinds = [p["kind"] for p in paras]
    texts = [p["text"] for p in paras]
    assert kinds.count("img") == 2
    photo, chart = [i for i, k in enumerate(kinds) if k == "img"]
    assert texts[photo - 1].endswith("The photo below shows the site.")
    assert texts[photo + 1] == "Figure 1. The field site."
    assert texts[chart - 1].endswith("Accuracy rose every year.")
    assert texts[chart + 1] == "Figure 2. Accuracy by year."
    # Nhãn năm trên biểu đồ thuộc về hình, không thành đoạn để dịch; bảng vẫn là chữ
    assert not any("2021" in t for t in texts)
    assert any("71.2" in t for t in texts)
    # Chữ trong bảng được đánh dấu, chữ ngoài bảng thì không
    table_rows = [p for p in paras if p.get("tbl")]
    assert [p["text"] for p in table_rows] == [
        "Small baseline model trained only on news text 71.2", "Large model fine-tuned on the domain corpus 88.5"]
    assert not any(p.get("tbl") for p in paras if "Figure" in p["text"] or "Results" in p["text"])
    assert kinds[0] == "h"


def test_pdf_figure_crop(tmp_path: Path):
    from PIL import Image

    from minbook.books import load_pdf, render_pdf_figure

    pdf = _figure_pdf(tmp_path)
    fig = next(p for p in load_pdf(pdf)[0]["paragraphs"] if p["kind"] == "img")
    out = render_pdf_figure(pdf, 1, fig["box"], tmp_path / "f.png")
    w, h = Image.open(out).size
    assert abs(w / h - (fig["box"][2] - fig["box"][0] + 8) / (fig["box"][3] - fig["box"][1] + 8)) < 0.05


def test_epub_keeps_images_in_order(tmp_path: Path):
    import zipfile

    from minbook.books import load_book

    path = make_epub(tmp_path / "b.epub", "Sách", [
        '<h1>Một</h1><p>Trước hình.</p><p><img src="../img/a.png" alt="Sơ đồ"/></p><p>Sau hình.</p>'
        '<img src="../img/missing.png"/>',
    ])
    with zipfile.ZipFile(path, "a") as zf:
        zf.writestr("OEBPS/img/a.png", b"\x89PNG fake")
    pages, _ = load_book(path, "epub", 2000)
    paras = pages[0]["paragraphs"]
    assert [p["kind"] for p in paras] == ["h", "p", "img", "p"]
    assert paras[2] == {"text": "Sơ đồ", "kind": "img", "src": "OEBPS/img/a.png"}


def test_epub_captions_are_marked():
    from minbook.books import _html_to_paragraphs
    html = """<body><p>Body text.</p><figure><img src="a.png"/><figcaption>Hình 1. Một con mèo</figcaption></figure>
    <table><caption>Bảng 2: Số liệu</caption><tr><td>1</td></tr></table><p class="Caption">Figure 3</p></body>"""
    paras = _html_to_paragraphs(html, "OEBPS/ch.xhtml", {"OEBPS/a.png"})
    caps = [p["text"] for p in paras if p.get("cap")]
    assert caps == ["Hình 1. Một con mèo", "Bảng 2: Số liệu", "Figure 3"]
    assert [p["text"] for p in paras if p.get("tbl")] == ["1"]
    assert not paras[0].get("cap")


def test_boxed_table_becomes_figure_and_caption_stays_text(tmp_path: Path):
    """Bảng có nền (kiểu PDF chuyển từ EPUB): thân bảng hiện như hình, chú thích vẫn để dịch."""
    from minbook.books import load_pdf
    from tests.samples import make_pdf_raw, text_block

    body = "Self-supervision lets the model infer labels from the input data itself."
    ops = "\n".join([
        text_block(72, 720, [body, "Each sentence gives several training samples.", ""]),
        # Nền bao cả chú thích lẫn bảng, nền dòng tiêu đề, nền một dòng
        "0.95 0.95 0.97 rg 72 420 468 260 re f",
        "0.9 0.92 0.95 rg 72 600 468 40 re f 72 520 468 40 re f",
        text_block(76, 662, ["Table 1-1. Training samples for language modeling."], 9),
        text_block(80, 615, ["Input (context)                      Output (next token)"]),
        text_block(80, 575, ["<BOS>                                 I"]),
        text_block(80, 535, ["<BOS>, I                              love"]),
        text_block(80, 495, ["<BOS>, I, love                        street"]),
        text_block(72, 380, ["In Table 1-1, BOS marks the beginning of a sequence.", ""]),
        # Số chú thích viết nhỏ đứng riêng một dòng
        text_block(300, 368, ["2"], 7),
    ])
    paras = load_pdf(make_pdf_raw(tmp_path / "t.pdf", [ops]))[0]["paragraphs"]
    kinds = [p["kind"] for p in paras]
    texts = [p.get("text", "") for p in paras]
    assert kinds.count("img") == 1
    i = kinds.index("img")
    assert texts[i - 1] == "Table 1-1. Training samples for language modeling."
    assert texts[i + 1].startswith("In Table 1-1")
    # Chữ trong bảng thuộc về hình, chú thích không bị cắt vào hình
    assert not any("<BOS>" in t for t in texts)
    box = paras[i]["box"]
    assert box[3] <= 650 and box[1] <= 425
    # Số chú thích lẻ không thành đoạn riêng
    assert "2" not in texts


def test_inline_code_highlights_are_not_figures(tmp_path: Path):
    """Nền tô sau mã nội dòng ở hai dòng liền nhau không được gom thành hình giả."""
    from minbook.books import load_pdf
    from tests.samples import make_pdf_raw, text_block

    ops = "\n".join([
        # Nền tô nhỏ quanh "4096" ở hai dòng liền nhau
        "0.93 0.94 0.96 rg 230 704 60 22 re f 330 704 60 22 re f 200 678 60 22 re f",
        text_block(72, 720, [
            "These matrices have a 4096 by 4096 shape and each vector",
            "has the dimension of 4096 in this example model here.",
            "",
        ]),
    ])
    paras = load_pdf(make_pdf_raw(tmp_path / "t.pdf", [ops]))[0]["paragraphs"]
    assert [p["kind"] for p in paras] == ["p"]
    assert paras[0]["text"].startswith("These matrices")
