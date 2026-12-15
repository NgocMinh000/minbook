"""Gửi lời nhắn dịch tới API Chat Completions của OpenAI (hoặc máy chủ tương thích).

Dùng thư viện chuẩn (urllib), không cần cài thêm gói. Khóa API đọc từ OPENAI_API_KEY.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from .config import Settings


class TranslateError(Exception):
    """Lỗi khi gọi API, kèm lời giải thích tiếng Việt cho người dùng."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def call_openai(prompt: str, settings: Settings) -> str:
    """Gửi lời nhắn, trả về nội dung câu trả lời của mô hình."""
    if not settings.openai_api_key:
        raise TranslateError("Chưa có khóa API. Đặt OPENAI_API_KEY trong file .env rồi chạy lại MinBook.", 400)
    body = json.dumps({
        "model": settings.openai_model,
        "messages": [{"role": "user", "content": prompt}],
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{settings.openai_base_url}/chat/completions",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.openai_api_key}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=settings.openai_timeout) as res:
            data = json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        detail = ""
        try:
            detail = json.loads(err.read().decode("utf-8")).get("error", {}).get("message", "")
        except Exception:
            pass
        hints = {
            401: "Khóa API không đúng hoặc đã bị thu hồi.",
            403: "Khóa API không có quyền dùng mô hình này.",
            404: f"Không tìm thấy mô hình {settings.openai_model}. Kiểm tra MINBOOK_OPENAI_MODEL.",
            429: "Vượt giới hạn tốc độ hoặc tài khoản API đã hết hạn mức. Thử lại sau hoặc kiểm tra số dư.",
        }
        msg = hints.get(err.code, f"API trả lỗi {err.code}.")
        raise TranslateError(msg + (f" ({detail})" if detail else "")) from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise TranslateError(f"Không kết nối được tới API ({err}). Kiểm tra mạng rồi thử lại.") from err
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as err:
        raise TranslateError("API trả về dữ liệu không đúng dạng.") from err
    if not isinstance(content, str) or not content.strip():
        raise TranslateError("API trả về câu trả lời rỗng.")
    return content
