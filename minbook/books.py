"""Đọc sách (PDF, EPUB, TXT/MD) và chia thành các trang gồm nhiều đoạn văn.

Mỗi trang là: {"page": n, "paragraphs": [{"text": "...", "kind": "p" | "h"}]}
- PDF: giữ nguyên trang gốc; văn bản lấy bằng pdfium, ghép dòng thành đoạn.
- EPUB/TXT/MD: không có trang cố định nên chia theo số ký tự, không cắt ngang đoạn,
  và mỗi chương EPUB bắt đầu một trang mới.
"""

from __future__ import annotations

import posixpath
import re
import statistics
import zipfile
from pathlib import Path
from urllib.parse import unquote

from bs4 import BeautifulSoup

SUPPORTED = {".pdf": "pdf", ".epub": "epub", ".txt": "txt", ".md": "txt"}

Paragraph = dict  # {"text": str, "kind": "p" | "h"}


def detect_format(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise ValueError(f"Định dạng chưa hỗ trợ: {ext or '(không có đuôi)'}. Hỗ trợ: PDF, EPUB, TXT, MD")
    return SUPPORTED[ext]


def _clean(text: str) -> str:
    text = text.replace("­", "").replace("\r", "")
    text = re.sub(r"[ \t ]+", " ", text)
    return text.strip()


# ---------------------------------------------------------------- PDF

_END_PUNCT = tuple(".!?:;…。！？」』”\"')")


def _lines_to_paragraphs(raw: str) -> list[Paragraph]:
    """Ghép các dòng PDF thành đoạn văn bằng vài quy tắc đơn giản."""
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    # Nối từ bị gạch nối khi xuống dòng: "transla-\ntion" -> "translation"
    raw = re.sub(r"(\w)-\n(\w)", r"\1\2", raw)
    lines = [_clean(line) for line in raw.split("\n")]
    nonempty = [len(l) for l in lines if l]
    if not nonempty:
        return []
    typical = statistics.median(nonempty)

    paragraphs: list[Paragraph] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            text = " ".join(buf).strip()
            if text:
                paragraphs.append({"text": text, "kind": "p"})
            buf.clear()

    for i, line in enumerate(lines):
        if not line:
            flush()
            continue
        buf.append(line)
        nxt = next((l for l in lines[i + 1 :] if l), "")
        short = len(line) < 0.6 * typical
        ends_sentence = line.endswith(_END_PUNCT)
        next_starts_block = bool(re.match(r"^([\-•●▪*–—]|\d+[.)]\s|[A-ZÀ-Ỵ])", nxt))
        if short and (ends_sentence or next_starts_block):
            flush()
        elif short and len(line) < 0.35 * typical:
            # Dòng rất ngắn (tiêu đề, số mục) thường đứng riêng
            flush()
    flush()
    return paragraphs


def _pdf_lines(textpage) -> list[dict]:
    """Lấy các dòng chữ kèm tọa độ (left, right, bottom, top) từ pdfium."""
    lines: list[dict] = []
    for i in range(textpage.count_rects()):
        left, bottom, right, top = textpage.get_rect(i)
        text = _clean(textpage.get_text_bounded(left, bottom, right, top))
        if not text:
            continue
        height = top - bottom
        last = lines[-1] if lines else None
        # Cùng một dòng (đoạn chữ nằm ngang hàng): ghép lại
        if last and abs(last["bottom"] - bottom) < 0.5 * max(height, 1) and left >= last["right"] - 1:
            last["text"] += " " + text
            last["right"] = right
            last["top"] = max(last["top"], top)
            continue
        lines.append({"text": text, "left": left, "right": right, "bottom": bottom, "top": top})
    return lines


def _geometry_to_paragraphs(lines: list[dict]) -> list[Paragraph]:
    """Chia đoạn theo khoảng cách dòng, thụt đầu dòng và dòng ngắn cuối đoạn."""
    pitches = [a["bottom"] - b["bottom"] for a, b in zip(lines, lines[1:]) if 0 < a["bottom"] - b["bottom"]]
    # Khoảng cách dòng "bình thường": lấy phân vị 25% để không bị các khoảng trống lớn kéo lên
    pitch = sorted(pitches)[len(pitches) // 4] if pitches else 0
    min_left = min(l["left"] for l in lines)
    max_right = max(l["right"] for l in lines)
    width = max(max_right - min_left, 1)

    paragraphs: list[Paragraph] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            text = buf[0]
            for nxt in buf[1:]:
                text = text[:-1] + nxt if re.search(r"\w-$", text) and nxt[:1].islower() else text + " " + nxt
            paragraphs.append({"text": text.strip(), "kind": "p"})
            buf.clear()

    for i, line in enumerate(lines):
        if buf:
            prev = lines[i - 1]
            gap = prev["bottom"] - line["bottom"]
            new_column = gap <= 0 or abs(line["left"] - prev["left"]) > 0.3 * width
            big_gap = pitch and gap > 1.45 * pitch
            indented = line["left"] - min_left > 0.03 * width and prev["left"] - min_left <= 0.03 * width
            prev_short = prev["right"] < max_right - 0.2 * width and prev["text"].endswith(_END_PUNCT)
            if new_column or big_gap or indented or prev_short:
                flush()
        buf.append(line["text"])
    flush()
    return paragraphs


def load_pdf(path: Path) -> list[dict]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    pages = []
    try:
        for i in range(len(pdf)):
            page = pdf[i]
            textpage = page.get_textpage()
            lines = _pdf_lines(textpage)
            if lines:
                paragraphs = _geometry_to_paragraphs(lines)
            else:
                paragraphs = _lines_to_paragraphs(textpage.get_text_range())
            textpage.close()
            page.close()
            pages.append({"page": i + 1, "paragraphs": paragraphs})
    finally:
        pdf.close()
    return pages


def render_pdf_page(path: Path, page_number: int, out: Path, scale: float = 1.6) -> Path:
    """Vẽ một trang PDF ra PNG (có cache trên đĩa)."""
    if out.is_file():
        return out
    import pypdfium2 as pdfium

    out.parent.mkdir(parents=True, exist_ok=True)
    pdf = pdfium.PdfDocument(str(path))
    try:
        page = pdf[page_number - 1]
        image = page.render(scale=scale).to_pil()
        tmp = out.with_suffix(".tmp.png")
        image.save(tmp, format="PNG", optimize=True)
        tmp.replace(out)
        page.close()
    finally:
        pdf.close()
    return out


def pdf_title(path: Path) -> str | None:
    try:
        from pypdf import PdfReader

        meta = PdfReader(str(path)).metadata
        title = (meta.title or "").strip() if meta else ""
        return title or None
    except Exception:
        return None


# ---------------------------------------------------------------- EPUB

_BLOCK_TAGS = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote", "pre", "dt", "dd", "figcaption", "td"]


def _html_to_paragraphs(html: bytes | str) -> list[Paragraph]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "head"]):
        tag.decompose()
    body = soup.body or soup
    out: list[Paragraph] = []
    for el in body.find_all(_BLOCK_TAGS):
        # Bỏ qua phần tử nằm trong một khối khác đã được lấy (vd. <p> trong <li>)
        if el.find_parent(_BLOCK_TAGS):
            continue
        if el.name == "pre":
            text = el.get_text().strip("\n")
        else:
            text = _clean(el.get_text(" "))
        if text:
            out.append({"text": text, "kind": "h" if el.name.startswith("h") and len(el.name) == 2 else "p"})
    if not out:
        text = _clean(body.get_text("\n"))
        out = [{"text": t, "kind": "p"} for t in re.split(r"\n\s*\n", text) if t.strip()]
    return out


def load_epub(path: Path) -> tuple[list[list[Paragraph]], str | None]:
    """Trả về (danh sách chương, tiêu đề sách)."""
    with zipfile.ZipFile(path) as zf:
        container = BeautifulSoup(zf.read("META-INF/container.xml"), "xml")
        rootfile = container.find("rootfile")
        if rootfile is None:
            raise ValueError("EPUB thiếu rootfile trong META-INF/container.xml")
        opf_path = rootfile["full-path"]
        opf_dir = posixpath.dirname(opf_path)
        opf = BeautifulSoup(zf.read(opf_path), "xml")

        title_tag = opf.find("dc:title") or opf.find("title")
        title = title_tag.get_text(strip=True) if title_tag else None

        manifest = {
            item["id"]: item
            for item in opf.find_all("item")
            if item.get("id") and item.get("href")
        }
        chapters: list[list[Paragraph]] = []
        names = set(zf.namelist())
        for itemref in opf.find_all("itemref"):
            item = manifest.get(itemref.get("idref"))
            if item is None or "html" not in item.get("media-type", ""):
                continue
            href = posixpath.normpath(posixpath.join(opf_dir, unquote(item["href"])))
            if href not in names:
                continue
            paras = _html_to_paragraphs(zf.read(href))
            if paras:
                chapters.append(paras)
    return chapters, title


# ---------------------------------------------------------------- TXT / MD

def load_text(path: Path) -> list[Paragraph]:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
    out: list[Paragraph] = []
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        if block.startswith("#"):
            out.append({"text": block.lstrip("#").strip(), "kind": "h"})
        else:
            out.append({"text": _clean(block.replace("\n", " ")), "kind": "p"})
    return out


# ---------------------------------------------------------------- chia trang

def paginate(chapters: list[list[Paragraph]], page_chars: int) -> list[dict]:
    pages: list[dict] = []
    current: list[Paragraph] = []
    size = 0

    def push() -> None:
        nonlocal current, size
        if current:
            pages.append({"page": len(pages) + 1, "paragraphs": current})
        current, size = [], 0

    for chapter in chapters:
        push()  # mỗi chương bắt đầu trang mới
        for para in chapter:
            length = len(para["text"])
            if current and size + length > page_chars:
                # Không để tiêu đề nằm cuối trang: chuyển nó sang trang sau cùng đoạn kế tiếp
                carry: list[Paragraph] = []
                while len(current) > 1 and current[-1]["kind"] == "h":
                    carry.insert(0, current.pop())
                push()
                current = carry
                size = sum(len(p["text"]) for p in carry)
            current.append(para)
            size += length
    push()
    return pages or [{"page": 1, "paragraphs": []}]


def load_book(path: Path, fmt: str, page_chars: int) -> tuple[list[dict], str | None]:
    """Trả về (danh sách trang, tiêu đề đọc được từ file nếu có)."""
    if fmt == "pdf":
        return load_pdf(path), pdf_title(path)
    if fmt == "epub":
        chapters, title = load_epub(path)
        return paginate(chapters, page_chars), title
    if fmt == "txt":
        return paginate([load_text(path)], page_chars), None
    raise ValueError(f"Định dạng chưa hỗ trợ: {fmt}")
