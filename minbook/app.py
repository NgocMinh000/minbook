"""Máy chủ web MinBook (FastAPI). Không gọi API bên ngoài nào."""

from __future__ import annotations

import json
import mimetypes
import shutil
import tempfile
import zipfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .books import book_outline, detect_format, load_book, render_pdf_figure, render_pdf_page
from .config import Settings, load_settings
from .prompt import PromptRequest, build_prompt, parse_reply
from .store import Store, text_key
from . import translator

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


class BookUpdate(BaseModel):
    title: str | None = None
    settings: dict[str, str] | None = None
    last_page: int | None = None


class GlossaryEntry(BaseModel):
    source: str
    target: str
    note: str = ""
    auto: bool = False


class PromptBody(BaseModel):
    page: int
    indices: list[int] | None = Field(default=None, description="Bỏ trống = các đoạn chưa dịch của trang")


class PasteBody(BaseModel):
    page: int
    indices: list[int]
    text: str = Field(min_length=1, max_length=200_000)


class TranslationEdit(BaseModel):
    translation: str = Field(max_length=50_000)


class BookmarkBody(BaseModel):
    note: str = ""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = Store(settings.data_dir)

    app = FastAPI(title="MinBook")
    app.state.store = store
    app.state.settings = settings

    def _book(book_id: str) -> dict:
        book = store.get_book(book_id)
        if book is None:
            raise HTTPException(404, "Không tìm thấy sách")
        return book

    def _page(book_id: str, number: int) -> dict:
        page = store.page(book_id, number)
        if page is None:
            raise HTTPException(404, "Không có trang này")
        return page

    # ------------------------------------------------------------ sách

    @app.get("/api/books")
    def list_books() -> list[dict]:
        return store.list_books()

    @app.post("/api/books")
    def upload_book(
        file: UploadFile = File(...),
        title: str = Form(""),
        domain: str = Form(""),
        source_lang: str = Form(""),
        target_lang: str = Form(""),
        style: str = Form(""),
    ) -> dict:
        try:
            fmt = detect_format(file.filename or "")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

        limit = settings.max_upload_mb * 1024 * 1024
        suffix = Path(file.filename or "").suffix.lower()
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix, dir=settings.data_dir) as tmp:
            tmp_path = Path(tmp.name)
            size = 0
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    break
                tmp.write(chunk)
        if size > limit:
            tmp_path.unlink(missing_ok=True)
            raise HTTPException(413, f"File lớn hơn {settings.max_upload_mb} MB")

        try:
            pages, detected_title = load_book(tmp_path, fmt, settings.page_chars)
        except Exception as exc:  # file hỏng hoặc không đọc được
            tmp_path.unlink(missing_ok=True)
            raise HTTPException(400, f"Không đọc được sách: {exc}") from exc

        name = title.strip() or detected_title or Path(file.filename or "Sách").stem
        book = store.create_book(
            name, fmt, file.filename or f"book{suffix}", pages,
            {"domain": domain, "source_lang": source_lang, "target_lang": target_lang, "style": style},
        )
        shutil.move(str(tmp_path), store.book_dir(book["id"]) / f"source{suffix}")
        return book

    @app.get("/api/books/{book_id}")
    def get_book(book_id: str) -> dict:
        book = _book(book_id)
        book["translated_pages"] = store.translated_pages(book_id)
        book["bookmarks"] = store.bookmarks(book_id)
        return book

    @app.get("/api/books/{book_id}/toc")
    def get_toc(book_id: str) -> list[dict]:
        """Mục lục: bookmark của PDF, hoặc các tiêu đề nhận ra trong sách. Lưu lại sau lần đầu."""
        book = _book(book_id)
        cache = store.book_dir(book_id) / "toc.json"
        if cache.is_file():
            return json.loads(cache.read_text(encoding="utf-8"))
        sources = sorted(store.book_dir(book_id).glob("source.*"))
        entries = book_outline(sources[0] if sources else None, book["format"], store.pages(book_id))
        entries = [e for e in entries if 1 <= e["page"] <= book["page_count"]]
        cache.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
        return entries

    @app.patch("/api/books/{book_id}")
    def update_book(book_id: str, body: BookUpdate) -> dict:
        _book(book_id)
        return store.update_book(book_id, title=body.title, settings=body.settings, last_page=body.last_page)

    @app.delete("/api/books/{book_id}")
    def delete_book(book_id: str) -> dict:
        _book(book_id)
        store.delete_book(book_id)
        return {"ok": True}

    # ------------------------------------------------------------ trang

    @app.get("/api/books/{book_id}/pages/{number}")
    def get_page(book_id: str, number: int) -> dict:
        book = _book(book_id)
        page = _page(book_id, number)
        saved = store.translations(book_id, number)
        paragraphs = []
        for i, p in enumerate(page["paragraphs"]):
            t = saved.get(i)
            stale = bool(t) and t["key"] != text_key(p["text"], book["settings"])
            paragraphs.append({**p, "translation": t["translation"] if t else None, "stale": stale})
        return {"page": number, "page_count": book["page_count"], "format": book["format"], "paragraphs": paragraphs}

    @app.get("/api/books/{book_id}/pages/{number}/image")
    def page_image(book_id: str, number: int) -> FileResponse:
        book = _book(book_id)
        if book["format"] != "pdf":
            raise HTTPException(400, "Chỉ sách PDF có ảnh trang gốc")
        if not 1 <= number <= book["page_count"]:
            raise HTTPException(404, "Không có trang này")
        folder = store.book_dir(book_id)
        png = render_pdf_page(folder / "source.pdf", number, folder / "img" / f"{number}.png")
        return FileResponse(png, media_type="image/png")

    @app.get("/api/books/{book_id}/pages/{number}/figures/{index}")
    def page_figure(book_id: str, number: int, index: int):
        """Ảnh của đoạn hình thứ index trên trang: cắt từ PDF, hoặc lấy file ảnh trong EPUB."""
        book = _book(book_id)
        page = _page(book_id, number)
        if not 0 <= index < len(page["paragraphs"]) or page["paragraphs"][index]["kind"] != "img":
            raise HTTPException(404, "Không có hình này")
        para = page["paragraphs"][index]
        folder = store.book_dir(book_id)
        if book["format"] == "pdf" and para.get("box"):
            png = render_pdf_figure(folder / "source.pdf", number, para["box"], folder / "fig" / f"{number}-{index}.png")
            return FileResponse(png, media_type="image/png", headers={"Cache-Control": "max-age=86400"})
        if book["format"] == "epub" and para.get("src"):
            with zipfile.ZipFile(folder / "source.epub") as zf:
                if para["src"] not in zf.namelist():
                    raise HTTPException(404, "Không thấy file ảnh trong EPUB")
                data = zf.read(para["src"])
            media = mimetypes.guess_type(para["src"])[0] or "application/octet-stream"
            if not media.startswith("image/"):
                raise HTTPException(404, "File không phải ảnh")
            return Response(data, media_type=media, headers={"Cache-Control": "max-age=86400"})
        raise HTTPException(404, "Không có hình này")

    @app.get("/api/books/{book_id}/search")
    def search(book_id: str, q: str) -> list[dict]:
        _book(book_id)
        return store.search(book_id, q)

    # ------------------------------------------------------------ dấu trang

    @app.put("/api/books/{book_id}/bookmarks/{number}")
    def add_bookmark(book_id: str, number: int, body: BookmarkBody) -> list[dict]:
        _page(_book(book_id)["id"], number)
        return store.set_bookmark(book_id, number, body.note)

    @app.delete("/api/books/{book_id}/bookmarks/{number}")
    def delete_bookmark(book_id: str, number: int) -> list[dict]:
        _book(book_id)
        return store.remove_bookmark(book_id, number)

    # ------------------------------------------------------------ thuật ngữ

    @app.get("/api/books/{book_id}/glossary")
    def get_glossary(book_id: str) -> list[dict]:
        _book(book_id)
        return store.glossary(book_id)

    @app.put("/api/books/{book_id}/glossary")
    def put_glossary(book_id: str, entries: list[GlossaryEntry]) -> list[dict]:
        _book(book_id)
        return store.replace_glossary(book_id, [e.model_dump() for e in entries])

    # ------------------------------------------------------------ dịch qua Claude Duet

    def _build(book_id: str, number: int, wanted: list[int] | None) -> tuple[dict, dict, list[int], str]:
        """Soạn lời nhắn có ngữ cảnh cho các đoạn cần dịch trên một trang."""
        book = _book(book_id)
        page = _page(book_id, number)
        n = len(page["paragraphs"])
        saved = store.translations(book_id, number)
        textual = [i for i, p in enumerate(page["paragraphs"]) if p["kind"] != "img"]
        if wanted is None:
            indices = [i for i in textual if i not in saved] or textual
        else:
            if any(i < 0 or i >= n for i in wanted):
                raise HTTPException(400, "Số đoạn không hợp lệ")
            indices = sorted(set(wanted) & set(textual))
        if not indices:
            raise HTTPException(400, "Trang này không có đoạn chữ nào để dịch")
        prev_page = store.page(book_id, number - 1) if number > 1 else None
        req = PromptRequest(
            book=book,
            glossary=store.glossary(book_id),
            page=page,
            indices=indices,
            prev_page=prev_page,
            next_page=store.page(book_id, number + 1),
            prev_translations={i: t["translation"] for i, t in store.translations(book_id, number - 1).items()}
            if prev_page else {},
            page_translations={i: t["translation"] for i, t in saved.items()},
        )
        return book, page, indices, build_prompt(req)

    def _save_reply(book_id: str, book: dict, page: dict, number: int, indices: list[int], text: str) -> dict:
        """Tách câu trả lời theo số đoạn [n], lưu bản dịch và thuật ngữ mới."""
        items, terms = parse_reply(text, indices)
        if not items:
            raise HTTPException(
                422,
                "Không tìm thấy bản dịch nào. Câu trả lời cần có dạng \"[số đoạn] bản dịch\" như lời nhắn đã yêu cầu.",
            )
        for i, t in items.items():
            store.save_translation(book_id, number, i, text_key(page["paragraphs"][i]["text"], book["settings"]), t)
        new_terms = store.add_terms(book_id, terms) if settings.auto_glossary else []
        return {
            "saved": sorted(items),
            "missing": [i for i in indices if i not in items],
            "new_terms": new_terms,
        }

    @app.post("/api/books/{book_id}/prompt")
    def make_prompt(book_id: str, body: PromptBody) -> dict:
        """Soạn lời nhắn có ngữ cảnh để người đọc dán vào Claude Duet."""
        _, _, indices, prompt = _build(book_id, body.page, body.indices)
        return {"page": body.page, "indices": indices, "prompt": prompt}

    @app.post("/api/books/{book_id}/paste")
    def paste_reply(book_id: str, body: PasteBody) -> dict:
        """Nhận câu trả lời đã dán từ Claude Duet, tách và lưu bản dịch từng đoạn."""
        book = _book(book_id)
        page = _page(book_id, body.page)
        n = len(page["paragraphs"])
        indices = sorted({i for i in body.indices if 0 <= i < n and page["paragraphs"][i]["kind"] != "img"})
        if not indices:
            raise HTTPException(400, "Không có đoạn nào để nhận bản dịch")
        return _save_reply(book_id, book, page, body.page, indices, body.text)

    # ------------------------------------------------------------ dịch tự động qua API

    @app.get("/api/features")
    def features() -> dict:
        """Cho giao diện biết có bật dịch tự động không (không trả khóa API)."""
        return {"auto_translate": bool(settings.openai_api_key), "model": settings.openai_model}

    @app.post("/api/books/{book_id}/auto-translate")
    def auto_translate(book_id: str, body: PromptBody) -> dict:
        """Soạn lời nhắn như "Sao chép để dịch", gửi tới API, rồi lưu bản dịch như "Dán bản dịch"."""
        if not settings.openai_api_key:
            raise HTTPException(400, "Chưa bật dịch tự động. Đặt OPENAI_API_KEY trong file .env rồi chạy lại MinBook.")
        book, page, indices, prompt = _build(book_id, body.page, body.indices)
        try:
            reply = translator.call_openai(prompt, settings)
        except translator.TranslateError as err:
            raise HTTPException(err.status, str(err)) from err
        return {"page": body.page, "indices": indices, **_save_reply(book_id, book, page, body.page, indices, reply)}

    @app.put("/api/books/{book_id}/pages/{number}/translations/{index}")
    def edit_translation(book_id: str, number: int, index: int, body: TranslationEdit) -> dict:
        """Sửa tay (hoặc xóa, khi để trống) bản dịch của một đoạn."""
        book = _book(book_id)
        page = _page(book_id, number)
        if not 0 <= index < len(page["paragraphs"]):
            raise HTTPException(400, "Số đoạn không hợp lệ")
        key = text_key(page["paragraphs"][index]["text"], book["settings"])
        store.save_translation(book_id, number, index, key, body.translation)
        return {"ok": True}

    # ------------------------------------------------------------ giao diện

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
