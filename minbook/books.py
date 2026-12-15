"""Đọc sách (PDF, EPUB, TXT/MD) và chia thành các trang gồm nhiều đoạn văn.

Mỗi trang là: {"page": n, "paragraphs": [{"text": "...", "kind": "p" | "h" | "img"}]}
- Đoạn "img" là một hình (ảnh, biểu đồ) nằm đúng vị trí trong trang; "text" là chú thích ngắn nếu có.
  PDF: kèm "box" [trái, dưới, phải, trên] theo tọa độ trang. EPUB: kèm "src" là đường dẫn file ảnh trong EPUB.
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

Paragraph = dict  # {"text": str, "kind": "p" | "h" | "img", ...}

# Một hình được tính như ngần này ký tự khi chia trang EPUB/TXT
IMAGE_WEIGHT = 500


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
    """Lấy các dòng chữ kèm tọa độ (left, right, bottom, top) từ pdfium.

    Đi theo từng ký tự: chữ của trang lấy bằng get_text_range (đúng thứ tự, không
    lặp), rồi cắt thành dòng ở chỗ pdfium chèn xuống dòng. Khung mỗi dòng ghép từ
    khung các ký tự. Không dùng get_text_bounded theo từng ô chữ, vì các ô chồng
    lên nhau làm chữ bị lặp ("A AI", "compre rehensive") hoặc giãn ("P r a i s e").
    """
    import pypdfium2.raw as pdfium_c

    count = textpage.count_chars()
    if count <= 0:
        return []
    text = textpage.get_text_range(0, count)
    raw_page = textpage.raw

    segments: list[tuple[int, int]] = []
    seg_start = 0
    for i, ch in enumerate(text):
        if ch in "\r\n":
            if i > seg_start:
                segments.append((seg_start, i))
            seg_start = i + 1
    if seg_start < len(text):
        segments.append((seg_start, len(text)))

    lines: list[dict] = []
    for a, b in segments:
        line_text = _clean(text[a:b])
        if not line_text:
            continue
        left = bottom = float("inf")
        right = top = float("-inf")
        first_char = -1
        for i in range(a, b):
            if text[i].isspace():
                continue
            l, bt, r, tp = textpage.get_charbox(i, loose=True)  # left, bottom, right, top
            if r <= l and tp <= bt:
                continue
            if first_char < 0:
                first_char = i
            left, right = min(left, l), max(right, r)
            bottom, top = min(bottom, bt), max(top, tp)
        if first_char < 0:
            continue
        height = top - bottom
        try:
            size = float(pdfium_c.FPDFText_GetFontSize(raw_page, first_char))
        except Exception:
            size = 0.0
        last = lines[-1] if lines else None
        # Cùng một dòng (đoạn chữ nằm ngang hàng): ghép lại
        if last and abs(last["bottom"] - bottom) < 0.5 * max(height, 1) and left >= last["right"] - 1:
            last["text"] += " " + line_text
            last["right"] = right
            last["top"] = max(last["top"], top)
            continue
        lines.append({"text": line_text, "left": left, "right": right, "bottom": bottom, "top": top,
                      "size": size or height})
    return lines


_FOOTNOTE_MARK = re.compile(r"^\d{1,3}(\s*,\s*\d{1,3})*$")
_LIST_ITEM = re.compile(r"^\s*(\d{1,3}[.)]|[a-z][.)]|[•●▪*–—-])\s")


def _line_size(line: dict) -> float:
    return line["size"] or (line["top"] - line["bottom"]) or 1.0


def _geometry_to_paragraphs(lines: list[dict], body_size: float | None = None) -> list[Paragraph]:
    """Chia đoạn theo khoảng cách dòng, thụt đầu dòng và dòng ngắn cuối đoạn.

    body_size: cỡ chữ thân bài của cả sách (nếu biết). Không có thì lấy trung vị
    của trang, nhưng trang nhiều khung ghi chú chữ nhỏ sẽ làm thân bài bị coi là tiêu đề.
    """
    sizes = sorted(l["size"] for l in lines)
    body_h = body_size or (sizes[len(sizes) // 2] if sizes else 0)  # cỡ chữ thân bài
    if body_h:
        # Số chú thích cuối trang viết nhỏ (¹, "1, 2") đứng lẻ thành dòng riêng: bỏ đi
        lines = [l for l in lines if not (_FOOTNOTE_MARK.match(l["text"]) and l["size"] < 0.85 * body_h)]
        if not lines:
            return []
    # Khoảng cách dòng so với cỡ chữ, để chữ to và chữ nhỏ trên cùng trang so được với nhau.
    # Lấy phân vị 25% để không bị các khoảng trống lớn kéo lên.
    ratios = [(a["bottom"] - b["bottom"]) / _line_size(a)
              for a, b in zip(lines, lines[1:]) if 0 < a["bottom"] - b["bottom"]]
    pitch = sorted(ratios)[len(ratios) // 4] if ratios else 0
    min_left = min(l["left"] for l in lines)
    max_right = max(l["right"] for l in lines)
    width = max(max_right - min_left, 1)

    paragraphs: list[Paragraph] = []
    buf: list[str] = []
    first: list[dict] = []

    def flush() -> None:
        if buf:
            text = buf[0]
            for nxt in buf[1:]:
                if text.endswith("\ufffe"):
                    # pdfium đánh dấu gạch nối cuối dòng bằng U+FFFE: giữ gạch nối ("self-supervision")
                    text = text[:-1] + "-" + nxt
                elif re.search(r"\w-$", text) and nxt[:1].islower():
                    text = text[:-1] + nxt
                else:
                    text = text + " " + nxt
            text = text.replace("\ufffe", "-")
            # _top/_left/_right: vị trí dòng đầu, dùng để chèn hình vào đúng chỗ rồi bỏ đi
            kind = "h" if body_h and first[0]["size"] > 1.15 * body_h and len(text) < 200 else "p"
            para = {"text": text.strip(), "kind": kind,
                    "_top": first[0]["top"], "_left": first[0]["left"], "_right": first[0]["right"]}
            if first[0].get("tbl"):
                para["tbl"] = True  # chữ trong bảng
            paragraphs.append(para)
            buf.clear()
            first.clear()

    for i, line in enumerate(lines):
        if buf:
            prev = lines[i - 1]
            gap = prev["bottom"] - line["bottom"]
            new_column = gap <= 0 or abs(line["left"] - prev["left"]) > 0.3 * width
            big_gap = pitch and gap / _line_size(prev) > 1.3 * pitch
            # Dòng sau thụt vào so với dòng trước là đầu đoạn mới, trừ khi dòng đầu đoạn là mục danh sách
            # ("1. ...", "• ...") mà dòng sau thụt vào cho thẳng với chữ của mục (thụt treo).
            hanging = bool(first) and bool(_LIST_ITEM.match(first[0]["text"]))
            indented = (line["left"] - min_left > 0.03 * width and prev["left"] - min_left <= 0.03 * width
                        and not hanging)
            prev_short = prev["right"] < max_right - 0.2 * width and prev["text"].endswith(_END_PUNCT)
            # Cỡ chữ đổi giữa chữ tiêu đề và chữ thân bài
            size_change = bool(body_h) and (prev["size"] > 1.15 * body_h) != (line["size"] > 1.15 * body_h)
            # Bảng: mỗi dòng của bảng là một đoạn, không ghép với chữ ngoài bảng
            in_table = bool(line.get("tbl")) or bool(prev.get("tbl"))
            # Chú thích căn giữa nhiều dòng ("Figure 1-3. ... / visual tokens."): các dòng cùng tâm,
            # cùng cỡ chữ là một đoạn dù lề trái khác nhau
            centered = (gap > 0 and abs(line["size"] - prev["size"]) < 0.5
                        and abs((line["left"] + line["right"]) - (prev["left"] + prev["right"])) / 2 < 4
                        and line["left"] - min_left > 0.03 * width)
            if centered:
                new_column = indented = False
            if new_column or big_gap or indented or prev_short or size_change or in_table:
                flush()
        if not buf:
            first.append(line)
        buf.append(line["text"])
    flush()
    return paragraphs


_CAPTION = re.compile(r"^\s*(Hình|Hinh|Biểu đồ|Bảng|Figure|Fig\.|Table|Chart|Abb\.|Tabelle|Рис|图|表)\s*[\dIVX]", re.I)


def _overlap(a: list[float], b: list[float], pad: float = 0) -> bool:
    return a[0] - pad < b[2] and b[0] - pad < a[2] and a[1] - pad < b[3] and b[1] - pad < a[3]


def _union(a: list[float], b: list[float]) -> list[float]:
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def _merge_boxes(boxes: list[list[float]], pad: float) -> list[list[float]]:
    boxes = [list(b) for b in boxes]
    merged = True
    while merged:
        merged = False
        out: list[list[float]] = []
        for b in boxes:
            for o in out:
                if _overlap(o, b, pad):
                    o[:] = _union(o, b)
                    merged = True
                    break
            else:
                out.append(b)
        boxes = out
    return boxes


_TABLE_CAPTION = re.compile(r"^\s*(Bảng|Table|Tabelle|Tableau|Tabla|表)\s*[\dIVX]", re.I)


def _boxed_tables(shapes: list[list[float]], lines: list[dict], page_width: float) -> list[list[float]]:
    """Thân các bảng nằm trong khối nền có chú thích "Table ..." ở trên cùng.

    Trả về vùng [trái, dưới, phải, trên] của thân bảng, không gồm chú thích.
    """
    found: list[list[float]] = []
    for box in sorted(shapes, key=lambda b: -(b[2] - b[0]) * (b[3] - b[1])):
        if box[2] - box[0] < 0.4 * page_width or box[3] - box[1] < 40:
            continue
        if any(_overlap(box, f) for f in found):
            continue
        caps = [i for i, l in enumerate(lines)
                if _TABLE_CAPTION.match(l["text"]) and l["left"] >= box[0] - 2 and l["right"] <= box[2] + 2
                and box[3] - 60 <= l["top"] <= box[3] + 4]
        if not caps:
            continue
        i = min(caps, key=lambda k: box[3] - lines[k]["top"])
        # Chú thích có thể dài nhiều dòng: các dòng liền sau cùng cỡ chữ
        bottom = lines[i]["bottom"]
        j = i + 1
        while (j < len(lines) and abs(lines[j]["size"] - lines[i]["size"]) < 0.5
               and 0 < lines[j - 1]["bottom"] - lines[j]["bottom"] <= 2 * _line_size(lines[i])):
            bottom = lines[j]["bottom"]
            j += 1
        # Mép trên thân bảng: nền dòng tiêu đề bảng (nếu có), nếu không thì ngay dưới chú thích
        inner = [b[3] for b in shapes if b is not box and b[3] < bottom and _overlap(box, b, -1)]
        body = [box[0], box[1], box[2], max(inner) if inner else bottom - 6]
        if body[3] - body[1] >= 20:
            found.append(body)
    return found


def _pdf_figures(page, lines: list[dict]) -> tuple[list[list[float]], list[dict]]:
    """Tìm vùng hình (ảnh nhúng, biểu đồ vẽ bằng nét) trên trang PDF.

    Trả về (các vùng hình [trái, dưới, phải, trên], các dòng chữ còn lại sau khi bỏ chữ nằm trong hình
    như nhãn trục, số liệu trên biểu đồ). Bảng kẻ ô và nền trang không bị coi là hình.
    """
    import pypdfium2.raw as pdfium_c

    width, height = page.get_size()
    page_area = width * height
    images: list[list[float]] = []
    shapes: list[list[float]] = []
    rules: list[list[float]] = []
    for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE, pdfium_c.FPDF_PAGEOBJ_PATH]):
        left, bottom, right, top = obj.get_bounds()
        # Khối nền của bảng dài có thể vượt ra ngoài trang: cắt theo khổ trang
        left, bottom, right, top = max(left, 0), max(bottom, 0), min(right, width), min(top, height)
        w, h = right - left, top - bottom
        if w <= 0 or h <= 0:
            continue
        if w * h > 0.85 * page_area:
            continue  # nền cả trang
        if obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE:
            # Ảnh dẹt nhưng rộng (vd một dòng token tô màu) vẫn là hình; biểu tượng nhỏ thì bỏ
            if (w >= 24 and h >= 24) or (min(w, h) >= 12 and w * h >= 3000):
                images.append([left, bottom, right, top])
        elif w < 2.5 or h < 2.5:
            if w < 0.8 * width and h < 0.8 * height:  # bỏ khung viền quanh cả trang
                rules.append([left, bottom, right, top])  # đường kẻ: trục, viền bảng, gạch chân
        else:
            shapes.append([left, bottom, right, top])

    # Nền tô sau chữ trong dòng (mã nguồn nội dòng như `4096`): cao cỡ một dòng chữ và nằm gọn
    # trong dòng đó. Không phải hình; bỏ trước khi gom để không ghép thành "hình" giả.
    # Dòng mà nền tô phủ gần hết bề ngang (vd hình minh họa token tô màu) là hình thật, giữ lại.
    def _host_line(b: list[float]) -> int | None:
        for i, l in enumerate(lines):
            lh = l["top"] - l["bottom"]
            if (b[3] - b[1] <= 2.2 * max(lh, l.get("size") or lh)
                    and min(b[3], l["top"]) - max(b[1], l["bottom"]) >= 0.6 * lh
                    and b[0] >= l["left"] - 6 and b[2] <= l["right"] + 6):
                return i
        return None

    hosts = [_host_line(b) for b in shapes]
    covered: dict[int, float] = {}
    for b, i in zip(shapes, hosts):
        if i is not None:
            covered[i] = covered.get(i, 0) + (b[2] - b[0])
    shapes = [b for b, i in zip(shapes, hosts)
              if i is None or covered[i] >= 0.8 * (lines[i]["right"] - lines[i]["left"])]

    # Bảng có nền (thường gặp ở PDF chuyển từ EPUB): một khối nền bao cả chú thích "Table 1-2..."
    # và thân bảng. Lấy thân bảng (dưới chú thích) làm hình để hiện đúng như trang gốc;
    # chú thích vẫn là chữ để dịch.
    figures: list[list[float]] = []
    used: set[int] = set()
    for tbox in _boxed_tables(shapes, lines, width):
        figures.append(tbox)
        used.update(i for i, l in enumerate(lines)
                    if _overlap(tbox, [l["left"], l["bottom"], l["right"], l["top"]], -2))
        shapes = [b for b in shapes if not _overlap(tbox, b, -2)]
        rules = [b for b in rules if not _overlap(tbox, b, -2)]
        images = [b for b in images if not _overlap(tbox, b, -2)]

    candidates = [{"box": b, "image": True} for b in _merge_boxes(images, 4)]
    for cluster in _merge_boxes(shapes, 12):
        # Gom các đường kẻ chạm vào cụm (trục, lưới của biểu đồ)
        grown = True
        while grown:
            grown = False
            for r in rules:
                if _overlap(cluster, r, 3) and _union(cluster, r) != cluster:
                    cluster = _union(cluster, r)
                    grown = True
        candidates.append({"box": cluster, "image": False})

    for cand in candidates:
        box = cand["box"]
        if not cand["image"]:
            w, h = box[2] - box[0], box[3] - box[1]
            if w < 40 or h < 30 or w * h < 0.006 * page_area:
                continue
        # Chữ ngắn nằm trong hoặc sát hình (nhãn, số liệu) thuộc về hình; chú thích "Hình 1..." thì giữ lại để dịch
        def short_label(l: dict) -> bool:
            # Nhãn của hình: ngắn, không rộng hơn hình, không phải chú thích "Hình 1..." (để còn dịch)
            return (len(l["text"]) <= 60 and l["right"] - l["left"] <= box[2] - box[0] + 20
                    and not _CAPTION.match(l["text"]))

        inside = [i for i, l in enumerate(lines) if i not in used and short_label(l)
                  and _overlap(box, [l["left"], l["bottom"], l["right"], l["top"]], 0)]
        near = [i for i, l in enumerate(lines) if i not in used and i not in inside and short_label(l)
                and _overlap(box, [l["left"], l["bottom"], l["right"], l["top"]], 14)]
        absorbed = inside + near
        chars = sum(len(lines[i]["text"]) for i in absorbed)
        if chars > 400:
            continue  # nhiều chữ: là bảng hoặc ảnh nền sau văn bản, giữ chữ để đọc và dịch
        for i in absorbed:
            l = lines[i]
            box = _union(box, [l["left"], l["bottom"], l["right"], l["top"]])
            used.add(i)
        figures.append(box)
    figures = _merge_boxes(figures, 2)
    rest = [l for i, l in enumerate(lines) if i not in used]
    return figures, rest


def _pdf_tables(page, lines: list[dict], figures: list[list[float]]) -> list[list[float]]:
    """Tìm bảng kẻ ô trên trang PDF và đánh dấu các dòng chữ nằm trong bảng (line["tbl"] = True).

    Bảng là nhóm từ 3 đường kẻ ngang trở lên cùng độ dài, hoặc 2 đường ngang có thêm đường dọc,
    nằm ngoài các hình đã tìm thấy.
    """
    import pypdfium2.raw as pdfium_c

    width, height = page.get_size()
    hs: list[list[float]] = []
    vs: list[list[float]] = []
    for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_PATH]):
        box = list(obj.get_bounds())
        w, h = box[2] - box[0], box[3] - box[1]
        if any(_overlap(f, box, 2) for f in figures) or w >= 0.8 * width and h >= 0.8 * height:
            continue
        if h < 2.5 and w >= 100:
            hs.append(box)
        elif w < 2.5 and h >= 8:
            vs.append(box)

    groups: list[list[list[float]]] = []
    for r in sorted(hs, key=lambda b: -b[3]):
        for g in groups:
            last = g[-1]
            if abs(last[0] - r[0]) <= 8 and abs(last[2] - r[2]) <= 8 and last[1] - r[3] <= 0.3 * height:
                g.append(r)
                break
        else:
            groups.append([r])

    tables: list[list[float]] = []
    for g in groups:
        if len(g) < 2:
            continue
        box = [min(r[0] for r in g), min(r[1] for r in g), max(r[2] for r in g), max(r[3] for r in g)]
        verticals = sum(1 for v in vs if _overlap(box, v, 3))
        if len(g) < 3 and verticals < 2:
            continue
        if box[3] - box[1] > 0.6 * height and verticals < 2:
            continue  # đường kẻ đầu trang và cuối trang, không phải bảng
        inside = [l for l in lines if box[0] - 2 <= (l["left"] + l["right"]) / 2 <= box[2] + 2
                  and box[1] < (l["top"] + l["bottom"]) / 2 < box[3]]
        if not inside:
            continue
        for l in inside:
            l["tbl"] = True
        tables.append(box)
    return tables


def _place_figures(paragraphs: list[Paragraph], figures: list[list[float]]) -> list[Paragraph]:
    """Chèn hình vào giữa các đoạn theo vị trí trên trang (từ trên xuống, cùng cột)."""
    out = list(paragraphs)
    for box in sorted(figures, key=lambda b: -b[3]):
        fig = {"text": "", "kind": "img", "box": [round(v, 2) for v in box], "_top": box[3]}
        same_column = [i for i, p in enumerate(out)
                       if p.get("_left") is not None and p["_left"] < box[2] and box[0] < p["_right"]]
        pool = same_column or [i for i, p in enumerate(out) if p.get("_left") is not None]
        at = next((i for i in pool if out[i]["_top"] < box[3] - 1), None)
        if at is None:
            # Hình nằm dưới mọi đoạn trong cột: đặt sau đoạn cuối của cột đó
            at = (pool[-1] + 1) if pool else len(out)
        out.insert(at, fig)
    for p in out:
        for k in ("_top", "_left", "_right"):
            p.pop(k, None)
    return out


def _body_size(all_lines: list[list[dict]]) -> float:
    """Cỡ chữ thân bài của cả sách: cỡ chữ có nhiều ký tự nhất."""
    weight: dict[float, int] = {}
    for lines in all_lines:
        for line in lines:
            if line["size"]:
                key = round(line["size"] * 2) / 2
                weight[key] = weight.get(key, 0) + len(line["text"])
    return max(weight, key=weight.get) if weight else 0.0


def load_pdf(path: Path) -> list[dict]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    raw: list[tuple[list[dict], list[list[float]], str]] = []
    try:
        for i in range(len(pdf)):
            page = pdf[i]
            textpage = page.get_textpage()
            lines = _pdf_lines(textpage)
            try:
                figures, lines = _pdf_figures(page, lines)
            except Exception:  # file lạ: vẫn đọc chữ, chỉ bỏ qua hình
                figures = []
            try:
                _pdf_tables(page, lines, figures)
            except Exception:
                pass
            fallback = "" if lines or figures else textpage.get_text_range()
            textpage.close()
            page.close()
            raw.append((lines, figures, fallback))
    finally:
        pdf.close()

    body = _body_size([lines for lines, _, _ in raw])
    pages = []
    for i, (lines, figures, fallback) in enumerate(raw):
        if lines:
            paragraphs = _geometry_to_paragraphs(lines, body)
        elif figures:
            paragraphs = []
        else:
            paragraphs = _lines_to_paragraphs(fallback)
        paragraphs = _place_figures(paragraphs, figures)
        pages.append({"page": i + 1, "paragraphs": paragraphs})
    return pages


def render_pdf_figure(path: Path, page_number: int, box: list[float], out: Path, scale: float = 2.5) -> Path:
    """Cắt vùng hình từ trang PDF ra PNG (có cache trên đĩa)."""
    if out.is_file():
        return out
    import pypdfium2 as pdfium

    out.parent.mkdir(parents=True, exist_ok=True)
    pdf = pdfium.PdfDocument(str(path))
    try:
        page = pdf[page_number - 1]
        width, height = page.get_size()
        pad = 4
        left, bottom, right, top = box
        crop = (max(0, left - pad), max(0, bottom - pad), max(0, width - right - pad), max(0, height - top - pad))
        image = page.render(scale=scale, crop=crop).to_pil()
        tmp = out.with_suffix(".tmp.png")
        image.save(tmp, format="PNG", optimize=True)
        tmp.replace(out)
        page.close()
    finally:
        pdf.close()
    return out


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

_BLOCK_TAGS = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote", "pre", "dt", "dd", "figcaption", "caption", "td", "th"]


def _html_to_paragraphs(html: bytes | str, href: str = "", names: set[str] | None = None) -> list[Paragraph]:
    """Lấy các khối chữ và hình theo đúng thứ tự trong chương EPUB.

    href là đường dẫn của chương trong EPUB, names là danh sách file trong EPUB: dùng để tìm file ảnh.
    """
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "head"]):
        tag.decompose()
    body = soup.body or soup
    out: list[Paragraph] = []
    seen_src: set[str] = set()
    for el in body.find_all(_BLOCK_TAGS + ["img", "image"]):
        if el.name in ("img", "image"):
            raw = el.get("src") or el.get("xlink:href") or el.get("href") or ""
            if not raw or raw.startswith(("http:", "https:", "data:")) or names is None:
                continue
            src = posixpath.normpath(posixpath.join(posixpath.dirname(href), unquote(raw.split("#")[0])))
            if src in names and src not in seen_src:
                seen_src.add(src)
                out.append({"text": _clean(el.get("alt") or ""), "kind": "img", "src": src})
            continue
        # Bỏ qua phần tử nằm trong một khối khác đã được lấy (vd. <p> trong <li>)
        if el.find_parent(_BLOCK_TAGS):
            continue
        if el.name == "pre":
            text = el.get_text().strip("\n")
        else:
            text = _clean(el.get_text(" "))
        if text:
            para: Paragraph = {"text": text, "kind": "h" if el.name.startswith("h") and len(el.name) == 2 else "p"}
            # Chú thích hình/bảng: hiện căn giữa giống hình
            if el.name in ("figcaption", "caption") or any("caption" in c.lower() for c in el.get("class") or []):
                para["cap"] = True
            elif el.name in ("td", "th") or el.find_parent("table"):
                para["tbl"] = True  # chữ trong bảng
            out.append(para)
    if not any(p["kind"] != "img" for p in out):
        text = _clean(body.get_text("\n"))
        out += [{"text": t, "kind": "p"} for t in re.split(r"\n\s*\n", text) if t.strip()]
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
            paras = _html_to_paragraphs(zf.read(href), href, names)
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
            length = IMAGE_WEIGHT if para["kind"] == "img" else len(para["text"])
            if current and size + length > page_chars:
                # Không để tiêu đề nằm cuối trang: chuyển nó sang trang sau cùng đoạn kế tiếp
                carry: list[Paragraph] = []
                while len(current) > 1 and current[-1]["kind"] == "h":
                    carry.insert(0, current.pop())
                push()
                current = carry
                size = sum(IMAGE_WEIGHT if p["kind"] == "img" else len(p["text"]) for p in carry)
            current.append(para)
            size += length
    push()
    return pages or [{"page": 1, "paragraphs": []}]


def pdf_outline(path: Path) -> list[dict]:
    """Mục lục có sẵn trong PDF (bookmark): [{title, page, level}], trang tính từ 1."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        entries = []
        for item in pdf.get_toc(max_depth=4):
            dest = item.get_dest()
            index = dest.get_index() if dest is not None else None
            title = _clean(item.get_title() or "")
            if index is None or not title:
                continue
            entries.append({"title": title, "page": int(index) + 1, "level": int(item.level)})
        return entries
    finally:
        pdf.close()


def headings_outline(pages: list[dict]) -> list[dict]:
    """Mục lục dựng từ các tiêu đề đã nhận ra trên từng trang (dùng khi file không có mục lục)."""
    entries = []
    for page in pages:
        for para in page["paragraphs"]:
            if para["kind"] == "h" and para["text"].strip():
                entries.append({"title": para["text"].strip()[:160], "page": page["page"], "level": 0})
    return entries


def book_outline(path: Path | None, fmt: str, pages: list[dict]) -> list[dict]:
    if fmt == "pdf" and path is not None and path.is_file():
        try:
            entries = pdf_outline(path)
        except Exception:  # file hỏng phần mục lục: vẫn dựng từ tiêu đề
            entries = []
        if entries:
            return entries
    return headings_outline(pages)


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
