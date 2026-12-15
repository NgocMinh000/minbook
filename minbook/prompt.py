"""Soạn lời nhắn dịch theo ngữ cảnh (để dán vào Claude Duet) và đọc lại câu trả lời.

Cách mặc định không gọi API: người đọc bấm "Sao chép để dịch", dán vào Claude Duet,
rồi dán câu trả lời ngược lại vào sách. Nút "Dịch tự động" (translator.py)
gửi đúng lời nhắn này tới API và đọc câu trả lời bằng cùng parse_reply. Lời nhắn gồm:
- thông tin sách (tên, chuyên ngành, ngôn ngữ, văn phong) và bảng thuật ngữ;
- cuối trang trước (kèm bản dịch đã có), toàn bộ trang hiện tại, đầu trang sau;
- các đoạn cần dịch, đánh số [n], và định dạng trả lời cố định để dán lại được.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

TERMS_HEADER = "THUẬT NGỮ"

INSTRUCTIONS = f"""Bạn là dịch giả chuyên nghiệp. Hãy dịch các đoạn trong phần CẦN DỊCH ở cuối.
Phần NGỮ CẢNH chỉ để hiểu mạch văn, không dịch phần đó.

Nguyên tắc:
- Dịch đúng nghĩa trong ngữ cảnh của sách và chuyên ngành, không dịch từng chữ.
- Dùng thuật ngữ chuẩn của chuyên ngành. Từ nào có trong BẢNG THUẬT NGỮ thì luôn dịch đúng như bảng.
- Giữ nguyên tên riêng, công thức, mã nguồn, số liệu, đơn vị và ký hiệu trích dẫn.
- Giữ giọng văn của tác giả và văn phong được yêu cầu. Không thêm giải thích hay lời bình.

Trả lời ĐÚNG định dạng sau, không thêm gì khác:
[số đoạn] bản dịch của đoạn đó
[số đoạn] bản dịch của đoạn tiếp theo
{TERMS_HEADER}:
- thuật ngữ gốc => cách dịch đã dùng
(Chỉ liệt kê tối đa 8 thuật ngữ chuyên ngành mới, chưa có trong bảng. Không có thì để trống.)"""


@dataclass
class PromptRequest:
    book: dict
    glossary: list[dict]
    page: dict
    indices: list[int]
    prev_page: dict | None = None
    next_page: dict | None = None
    prev_translations: dict[int, str] = field(default_factory=dict)
    page_translations: dict[int, str] = field(default_factory=dict)


def _para(p: dict) -> str:
    if p.get("kind") == "img":
        return "[Hình" + (f": {p['text']}" if p.get("text") else "") + "]"
    return ("# " if p.get("kind") == "h" else "") + p["text"]


def build_prompt(req: PromptRequest) -> str:
    s = req.book["settings"]
    out: list[str] = [INSTRUCTIONS, ""]
    out.append("=== THÔNG TIN SÁCH ===")
    out.append(f"Tên sách: {req.book['title']}")
    out.append(f"Chuyên ngành: {s.get('domain') or 'không ghi rõ (tự suy ra từ nội dung)'}")
    out.append(f"Ngôn ngữ gốc: {s.get('source_lang') or 'tự nhận diện'}")
    out.append(f"Dịch sang: {s.get('target_lang') or 'Tiếng Việt'}")
    out.append(f"Văn phong: {s.get('style') or 'trang trọng, rõ ràng, đúng thuật ngữ'}")
    out.append("")
    out.append("=== BẢNG THUẬT NGỮ ===")
    if req.glossary:
        for g in req.glossary:
            out.append(f"- {g['source']} => {g['target']}" + (f" ({g['note']})" if g.get("note") else ""))
    else:
        out.append("(chưa có)")
    out.append("")
    out.append("=== NGỮ CẢNH ===")
    if req.prev_page and req.prev_page["paragraphs"]:
        paras = req.prev_page["paragraphs"]
        start = max(0, len(paras) - 3)
        out.append(f"--- Cuối trang {req.prev_page['page']} ---")
        for i in range(start, len(paras)):
            out.append(_para(paras[i]))
            if req.prev_translations.get(i):
                out.append(f"  (Đã dịch: {req.prev_translations[i]})")
    out.append(f"--- Trang {req.page['page']} ---")
    for i, p in enumerate(req.page["paragraphs"]):
        if p.get("kind") == "img":
            out.append(_para(p))  # hình không có số vì không cần dịch
            continue
        out.append(f"[{i}] {_para(p)}")
        if req.page_translations.get(i) and i not in req.indices:
            out.append(f"    (Đã dịch: {req.page_translations[i]})")
    if req.next_page and req.next_page["paragraphs"]:
        out.append(f"--- Đầu trang {req.next_page['page']} ---")
        for p in req.next_page["paragraphs"][:2]:
            out.append(_para(p))
    out.append("")
    out.append("=== CẦN DỊCH ===")
    for i in req.indices:
        out.append(f"[{i}] {_para(req.page['paragraphs'][i])}")
    return "\n".join(out)


_MARKER = re.compile(r"^\s*(?:\*\*)?\[(\d+)\](?:\*\*)?\s*[:.\-–]?\s*", re.M)
_TERMS = re.compile(rf"^\s*(?:\*\*)?(?:{TERMS_HEADER}|THUAT NGU|Thuật ngữ)(?:\*\*)?\s*:?(?:\*\*)?\s*$", re.M | re.I)
_TERM_LINE = re.compile(r"^\s*[-*•]?\s*(.+?)\s*(?:=>|→|->|⇒)\s*(.+?)\s*$")


def parse_reply(text: str, indices: list[int]) -> tuple[dict[int, str], list[dict]]:
    """Tách câu trả lời của Claude thành {số đoạn: bản dịch} và danh sách thuật ngữ."""
    text = text.replace("\r\n", "\n").strip()
    # Bỏ khung ```...``` nếu có
    text = re.sub(r"^```[^\n]*\n|\n```\s*$", "", text)

    body, terms_part = text, ""
    m = _TERMS.search(text)
    if m:
        body, terms_part = text[: m.start()], text[m.end():]

    items: dict[int, str] = {}
    markers = list(_MARKER.finditer(body))
    if markers:
        for k, mk in enumerate(markers):
            end = markers[k + 1].start() if k + 1 < len(markers) else len(body)
            idx = int(mk.group(1))
            chunk = body[mk.end(): end].strip()
            if idx in indices and chunk:
                items[idx] = chunk
    elif len(indices) == 1 and body.strip():
        # Chỉ dịch một đoạn và câu trả lời không có số: lấy cả câu trả lời
        items[indices[0]] = body.strip()

    terms = []
    for line in terms_part.splitlines():
        tm = _TERM_LINE.match(line)
        if tm:
            src = tm.group(1).strip().strip("*`\"'")
            tgt = tm.group(2).strip().strip("*`\"'")
            if src and tgt:
                terms.append({"source": src, "target": tgt})
    return items, terms
