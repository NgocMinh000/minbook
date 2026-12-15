"""Cấu hình đọc từ biến môi trường (và file .env nếu có)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """Đọc file .env đơn giản (KEY=VALUE), không ghi đè biến đã có."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    auto_glossary: bool
    page_chars: int
    max_upload_mb: int
    # Dịch tự động qua API của OpenAI (tùy chọn): để trống khóa thì nút "Dịch tự động" ẩn đi
    openai_api_key: str = ""
    openai_model: str = "gpt-6.2-sol"
    openai_base_url: str = "https://api.openai.com/v1"
    openai_timeout: int = 180


def load_settings() -> Settings:
    _load_dotenv(Path.cwd() / ".env")
    return Settings(
        data_dir=Path(os.environ.get("MINBOOK_DATA_DIR", "./data")).resolve(),
        auto_glossary=os.environ.get("MINBOOK_AUTO_GLOSSARY", "1").strip() not in {"0", "false", "no"},
        page_chars=int(os.environ.get("MINBOOK_PAGE_CHARS", "2200")),
        max_upload_mb=int(os.environ.get("MINBOOK_MAX_UPLOAD_MB", "200")),
        openai_api_key=os.environ.get("OPENAI_API_KEY", "").strip(),
        openai_model=os.environ.get("MINBOOK_OPENAI_MODEL", "").strip() or "gpt-6.2-sol",
        openai_base_url=(os.environ.get("MINBOOK_OPENAI_BASE_URL", "").strip() or "https://api.openai.com/v1").rstrip("/"),
        openai_timeout=int(os.environ.get("MINBOOK_OPENAI_TIMEOUT", "180")),
    )
