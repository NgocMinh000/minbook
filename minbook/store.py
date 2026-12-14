"""Lưu sách và vị trí đang đọc (SQLite + file trong thư mục dữ liệu)."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import threading
import time
import unicodedata
import uuid
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    format TEXT NOT NULL,
    filename TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    settings TEXT NOT NULL DEFAULT '{}',
    last_page INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS bookmarks (
    book_id TEXT NOT NULL,
    page INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    PRIMARY KEY (book_id, page)
);
CREATE TABLE IF NOT EXISTS glossary (
    book_id TEXT NOT NULL,
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    auto INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (book_id, source)
);
CREATE TABLE IF NOT EXISTS translations (
    book_id TEXT NOT NULL,
    page INTEGER NOT NULL,
    idx INTEGER NOT NULL,
    key TEXT NOT NULL,
    translation TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (book_id, page, idx)
);
"""

DEFAULT_BOOK_SETTINGS = {
    "source_lang": "tự nhận diện",
    "target_lang": "Tiếng Việt",
    "domain": "",
    "style": "",
}


def text_key(text: str, settings: dict) -> str:
    """Dấu vân tay của đoạn gốc + ngôn ngữ đích + chuyên ngành.

    Nếu một trong ba thay đổi, bản dịch đã lưu được đánh dấu "cần dịch lại".
    """
    payload = json.dumps([text, settings.get("target_lang"), settings.get("domain")], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _fold_char(c: str) -> str:
    low = c.lower()[:1] or c
    if low == "đ":
        return "d"
    base = unicodedata.normalize("NFD", low)[:1]
    return base or low


def fold(text: str) -> str:
    """Chữ thường, bỏ dấu (tiếng Việt...), để tìm kiếm không phân biệt dấu.

    Giữ nguyên độ dài: mỗi ký tự gốc thành đúng một ký tự, nên vị trí tìm thấy
    trên chuỗi đã gập dùng được trên chuỗi gốc.
    """
    return "".join(_fold_char(c) for c in text)


class Store:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.books_dir = data_dir / "books"
        self.books_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(data_dir / "minbook.sqlite3", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._pages_cache: dict[str, list[dict]] = {}
        with self._lock:
            self._db.executescript(_SCHEMA)
            self._db.commit()

    # ------------------------------------------------------------ sách

    def book_dir(self, book_id: str) -> Path:
        return self.books_dir / book_id

    def create_book(self, title: str, fmt: str, filename: str, pages: list[dict], settings: dict | None = None) -> dict:
        book_id = uuid.uuid4().hex[:12]
        folder = self.book_dir(book_id)
        folder.mkdir(parents=True)
        (folder / "pages.json").write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
        merged = {**DEFAULT_BOOK_SETTINGS, **{k: str(v).strip() for k, v in (settings or {}).items()
                                              if k in DEFAULT_BOOK_SETTINGS and str(v).strip()}}
        with self._lock:
            self._db.execute(
                "INSERT INTO books (id, title, format, filename, page_count, settings, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (book_id, title, fmt, filename, len(pages), json.dumps(merged, ensure_ascii=False), time.time()),
            )
            self._db.commit()
        return self.get_book(book_id)

    @staticmethod
    def _row(row: sqlite3.Row) -> dict:
        book = dict(row)
        book["settings"] = {**DEFAULT_BOOK_SETTINGS, **json.loads(book["settings"] or "{}")}
        return book

    def list_books(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT b.*, (SELECT COUNT(DISTINCT t.page) FROM translations t WHERE t.book_id = b.id)"
                " AS translated_count FROM books b ORDER BY b.created_at DESC"
            ).fetchall()
        return [self._row(r) for r in rows]

    def get_book(self, book_id: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        return self._row(row) if row else None

    def update_book(self, book_id: str, *, title: str | None = None, settings: dict | None = None,
                    last_page: int | None = None) -> dict | None:
        book = self.get_book(book_id)
        if book is None:
            return None
        if last_page is not None:
            last_page = max(1, min(last_page, book["page_count"]))
        if settings:
            book["settings"].update({k: str(v).strip() for k, v in settings.items() if k in DEFAULT_BOOK_SETTINGS})
        with self._lock:
            self._db.execute(
                "UPDATE books SET title = ?, settings = ?, last_page = ? WHERE id = ?",
                (title.strip() if title and title.strip() else book["title"],
                 json.dumps(book["settings"], ensure_ascii=False),
                 last_page if last_page is not None else book["last_page"], book_id),
            )
            self._db.commit()
        return self.get_book(book_id)

    def delete_book(self, book_id: str) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM books WHERE id = ?", (book_id,))
            for table in ("bookmarks", "glossary", "translations"):
                self._db.execute(f"DELETE FROM {table} WHERE book_id = ?", (book_id,))
            self._db.commit()
        self._pages_cache.pop(book_id, None)
        folder = self.book_dir(book_id)
        if folder.is_dir() and folder.parent == self.books_dir:
            shutil.rmtree(folder)
        return cur.rowcount > 0

    def pages(self, book_id: str) -> list[dict]:
        if book_id not in self._pages_cache:
            path = self.book_dir(book_id) / "pages.json"
            self._pages_cache[book_id] = json.loads(path.read_text(encoding="utf-8"))
        return self._pages_cache[book_id]

    def page(self, book_id: str, number: int) -> dict | None:
        pages = self.pages(book_id)
        if 1 <= number <= len(pages):
            return pages[number - 1]
        return None

    # ------------------------------------------------------------ tìm kiếm

    def search(self, book_id: str, query: str, limit: int = 50) -> list[dict]:
        needle = fold(query.strip())
        if not needle:
            return []
        hits = []
        for page in self.pages(book_id):
            for i, para in enumerate(page["paragraphs"]):
                if para.get("kind") == "img":
                    continue
                folded = fold(para["text"])
                pos = folded.find(needle)
                if pos < 0:
                    continue
                start = max(0, pos - 60)
                end = min(len(para["text"]), pos + len(needle) + 60)
                snippet = ("…" if start else "") + para["text"][start:end] + ("…" if end < len(para["text"]) else "")
                hits.append({"page": page["page"], "index": i, "snippet": snippet})
                if len(hits) >= limit:
                    return hits
        return hits

    # ------------------------------------------------------------ dấu trang

    def bookmarks(self, book_id: str) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT page, note FROM bookmarks WHERE book_id = ? ORDER BY page", (book_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    def set_bookmark(self, book_id: str, page: int, note: str = "") -> list[dict]:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO bookmarks (book_id, page, note, created_at) VALUES (?, ?, ?, ?)",
                (book_id, page, note.strip(), time.time()),
            )
            self._db.commit()
        return self.bookmarks(book_id)

    def remove_bookmark(self, book_id: str, page: int) -> list[dict]:
        with self._lock:
            self._db.execute("DELETE FROM bookmarks WHERE book_id = ? AND page = ?", (book_id, page))
            self._db.commit()
        return self.bookmarks(book_id)

    # ------------------------------------------------------------ thuật ngữ

    def glossary(self, book_id: str) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT source, target, note, auto FROM glossary WHERE book_id = ? ORDER BY source COLLATE NOCASE",
                (book_id,),
            ).fetchall()
        return [{**dict(r), "auto": bool(r["auto"])} for r in rows]

    def replace_glossary(self, book_id: str, entries: list[dict]) -> list[dict]:
        clean: dict[str, tuple[str, str, int]] = {}
        for e in entries:
            src, tgt = str(e.get("source", "")).strip(), str(e.get("target", "")).strip()
            if src and tgt:
                clean[src] = (tgt, str(e.get("note", "")).strip(), 1 if e.get("auto") else 0)
        with self._lock:
            self._db.execute("DELETE FROM glossary WHERE book_id = ?", (book_id,))
            self._db.executemany(
                "INSERT INTO glossary (book_id, source, target, note, auto) VALUES (?, ?, ?, ?, ?)",
                [(book_id, s, t, n, a) for s, (t, n, a) in clean.items()],
            )
            self._db.commit()
        return self.glossary(book_id)

    def add_terms(self, book_id: str, terms: list[dict]) -> list[dict]:
        """Thêm thuật ngữ mới (đánh dấu auto); không ghi đè thuật ngữ đã có."""
        added = []
        with self._lock:
            for t in terms:
                src, tgt = str(t.get("source", "")).strip(), str(t.get("target", "")).strip()
                if not src or not tgt or len(src) > 120 or len(tgt) > 200:
                    continue
                cur = self._db.execute(
                    "INSERT OR IGNORE INTO glossary (book_id, source, target, note, auto) VALUES (?, ?, ?, '', 1)",
                    (book_id, src, tgt),
                )
                if cur.rowcount:
                    added.append({"source": src, "target": tgt, "note": "", "auto": True})
            self._db.commit()
        return added

    # ------------------------------------------------------------ bản dịch dán vào

    def translations(self, book_id: str, page: int) -> dict[int, dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT idx, key, translation FROM translations WHERE book_id = ? AND page = ?",
                (book_id, page),
            ).fetchall()
        return {r["idx"]: dict(r) for r in rows}

    def save_translation(self, book_id: str, page: int, idx: int, key: str, translation: str) -> None:
        with self._lock:
            if translation.strip():
                self._db.execute(
                    "INSERT OR REPLACE INTO translations (book_id, page, idx, key, translation, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (book_id, page, idx, key, translation.strip(), time.time()),
                )
            else:
                self._db.execute(
                    "DELETE FROM translations WHERE book_id = ? AND page = ? AND idx = ?", (book_id, page, idx)
                )
            self._db.commit()

    def translated_pages(self, book_id: str) -> list[int]:
        with self._lock:
            rows = self._db.execute(
                "SELECT DISTINCT page FROM translations WHERE book_id = ? ORDER BY page", (book_id,)
            ).fetchall()
        return [r["page"] for r in rows]
