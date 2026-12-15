from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from minbook.app import create_app
from minbook.config import Settings
from minbook.prompt import parse_reply
from tests.samples import make_pdf


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path / "data", auto_glossary=True, page_chars=200, max_upload_mb=5)
    settings.data_dir.mkdir()
    return TestClient(create_app(settings))


def upload_txt(client: TestClient, text: str, **form) -> dict:
    res = client.post("/api/books", files={"file": ("sach.txt", text.encode("utf-8"), "text/plain")},
                      data={"domain": "Học máy", **form})
    assert res.status_code == 200, res.text
    return res.json()


SAMPLE = "# Chapter 1\n\nGradient descent minimizes the loss.\n\nThe learning rate controls the step size.\n\n" + \
         "\n\n".join(f"Filler paragraph number {i} with some words." for i in range(12))


def test_upload_read_and_search(client: TestClient):
    book = upload_txt(client, SAMPLE)
    assert book["page_count"] > 1
    assert book["settings"]["domain"] == "Học máy"
    assert book["settings"]["target_lang"] == "Tiếng Việt"

    page = client.get(f"/api/books/{book['id']}/pages/1").json()
    assert page["paragraphs"][1]["text"] == "Gradient descent minimizes the loss."
    assert page["paragraphs"][1]["translation"] is None

    hits = client.get(f"/api/books/{book['id']}/search", params={"q": "learning RATE"}).json()
    assert hits and hits[0]["page"] == 1 and hits[0]["index"] == 2

    assert client.get(f"/api/books/{book['id']}/pages/999").status_code == 404
    assert client.patch(f"/api/books/{book['id']}", json={"last_page": 2}).json()["last_page"] == 2


def test_prompt_contains_context_glossary_and_targets(client: TestClient):
    book = upload_txt(client, SAMPLE)
    client.put(f"/api/books/{book['id']}/glossary", json=[{"source": "loss", "target": "hàm mất mát"}])
    res = client.post(f"/api/books/{book['id']}/prompt", json={"page": 1, "indices": [2]}).json()
    prompt = res["prompt"]
    assert res["indices"] == [2]
    assert "Chuyên ngành: Học máy" in prompt
    assert "- loss => hàm mất mát" in prompt
    assert "[1] Gradient descent minimizes the loss." in prompt  # ngữ cảnh
    assert prompt.rstrip().endswith("[2] The learning rate controls the step size.")
    assert "=== CẦN DỊCH ===" in prompt


def test_paste_reply_saves_translations_and_terms(client: TestClient):
    book = upload_txt(client, SAMPLE)
    bid = book["id"]
    reply = (
        "[1] Hạ gradient cực tiểu hóa hàm mất mát.\n"
        "[2] **Tốc độ học** điều chỉnh độ lớn bước.\n\n"
        "THUẬT NGỮ:\n- gradient descent => hạ gradient\n- learning rate => tốc độ học\n"
    )
    res = client.post(f"/api/books/{bid}/paste", json={"page": 1, "indices": [1, 2, 3], "text": reply}).json()
    assert res["saved"] == [1, 2]
    assert res["missing"] == [3]
    assert {t["source"] for t in res["new_terms"]} == {"gradient descent", "learning rate"}

    listed = next(b for b in client.get("/api/books").json() if b["id"] == bid)
    assert listed["translated_count"] == 1

    page = client.get(f"/api/books/{bid}/pages/1").json()
    assert page["paragraphs"][1]["translation"] == "Hạ gradient cực tiểu hóa hàm mất mát."
    assert page["paragraphs"][1]["stale"] is False

    # Bản dịch đã có được đưa vào lời nhắn làm ngữ cảnh; mặc định chỉ dịch đoạn chưa dịch
    nxt = client.post(f"/api/books/{bid}/prompt", json={"page": 1}).json()
    assert 1 not in nxt["indices"] and 0 in nxt["indices"]
    assert "(Đã dịch: Hạ gradient cực tiểu hóa hàm mất mát.)" in nxt["prompt"]
    assert "- learning rate => tốc độ học" in nxt["prompt"]

    # Đổi chuyên ngành -> bản dịch cũ bị đánh dấu cần dịch lại
    client.patch(f"/api/books/{bid}", json={"settings": {"domain": "Thống kê"}})
    assert client.get(f"/api/books/{bid}/pages/1").json()["paragraphs"][1]["stale"] is True

    # Sửa tay rồi xóa
    client.put(f"/api/books/{bid}/pages/1/translations/1", json={"translation": "Bản sửa"})
    assert client.get(f"/api/books/{bid}/pages/1").json()["paragraphs"][1]["translation"] == "Bản sửa"
    client.put(f"/api/books/{bid}/pages/1/translations/1", json={"translation": ""})
    assert client.get(f"/api/books/{bid}/pages/1").json()["paragraphs"][1]["translation"] is None


def test_paste_without_markers_is_rejected_for_many_paragraphs(client: TestClient):
    book = upload_txt(client, SAMPLE)
    res = client.post(f"/api/books/{book['id']}/paste", json={"page": 1, "indices": [1, 2], "text": "Không có số đoạn"})
    assert res.status_code == 422


def test_parse_reply_single_paragraph_without_marker():
    items, terms = parse_reply("Chỉ một đoạn dịch.", [4])
    assert items == {4: "Chỉ một đoạn dịch."} and terms == []


def test_parse_reply_ignores_unrequested_indices_and_code_fence():
    items, _ = parse_reply("```\n[0] một\n[7] lạ\n```", [0])
    assert items == {0: "một"}


def test_pdf_upload_image_and_bookmarks(client: TestClient, tmp_path: Path):
    pdf = make_pdf(tmp_path / "b.pdf", [["First page"], ["Second page"]])
    res = client.post("/api/books", files={"file": ("b.pdf", pdf.read_bytes(), "application/pdf")})
    book = res.json()
    assert book["format"] == "pdf" and book["page_count"] == 2
    img = client.get(f"/api/books/{book['id']}/pages/2/image")
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    marks = client.put(f"/api/books/{book['id']}/bookmarks/2", json={"note": ""}).json()
    assert marks == [{"page": 2, "note": ""}]
    assert client.get(f"/api/books/{book['id']}").json()["bookmarks"] == marks
    assert client.delete(f"/api/books/{book['id']}").json() == {"ok": True}
    assert client.get(f"/api/books/{book['id']}").status_code == 404


def test_rejects_unknown_format_and_oversize(client: TestClient):
    assert client.post("/api/books", files={"file": ("a.docx", b"x")}).status_code == 400
    big = b"a" * (6 * 1024 * 1024)
    assert client.post("/api/books", files={"file": ("a.txt", big)}).status_code == 413


def test_static_index_served(client: TestClient):
    res = client.get("/")
    assert res.status_code == 200 and "MinBook" in res.text


def test_figures_served_and_not_sent_for_translation(client: TestClient, tmp_path: Path):
    import zipfile

    from tests.samples import make_epub
    from tests.test_books import _figure_pdf

    with _figure_pdf(tmp_path).open("rb") as f:
        book = client.post("/api/books", files={"file": ("fig.pdf", f, "application/pdf")}).json()
    page = client.get(f"/api/books/{book['id']}/pages/1").json()
    figs = [i for i, p in enumerate(page["paragraphs"]) if p["kind"] == "img"]
    assert len(figs) == 2
    r = client.get(f"/api/books/{book['id']}/pages/1/figures/{figs[0]}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert client.get(f"/api/books/{book['id']}/pages/1/figures/0").status_code == 404  # đoạn chữ, không phải hình

    res = client.post(f"/api/books/{book['id']}/prompt", json={"page": 1, "indices": None}).json()
    assert not set(figs) & set(res["indices"])
    assert "[Hình]" in res["prompt"]
    only_fig = client.post(f"/api/books/{book['id']}/prompt", json={"page": 1, "indices": [figs[0]]})
    assert only_fig.status_code == 400

    epub = make_epub(tmp_path / "b.epub", "Sách", ['<p>Chữ.</p><p><img src="../img/a.png" alt="Sơ đồ"/></p>'])
    with zipfile.ZipFile(epub, "a") as zf:
        zf.writestr("OEBPS/img/a.png", b"\x89PNG data")
    with epub.open("rb") as f:
        ebook = client.post("/api/books", files={"file": ("b.epub", f, "application/epub+zip")}).json()
    found = [(n, i) for n in range(1, ebook["page_count"] + 1)
             for i, p in enumerate(client.get(f"/api/books/{ebook['id']}/pages/{n}").json()["paragraphs"])
             if p["kind"] == "img"]
    assert len(found) == 1
    n, i = found[0]
    r = client.get(f"/api/books/{ebook['id']}/pages/{n}/figures/{i}")
    assert r.status_code == 200 and r.content == b"\x89PNG data" and r.headers["content-type"] == "image/png"


def test_auto_translate_off_without_key(client: TestClient):
    assert client.get("/api/features").json()["auto_translate"] is False
    book = upload_txt(client, SAMPLE)
    res = client.post(f"/api/books/{book['id']}/auto-translate", json={"page": 1})
    assert res.status_code == 400
    assert "OPENAI_API_KEY" in res.json()["detail"]


def _fake_openai(status: int, reply: str):
    """Máy chủ giả lập API Chat Completions; ghi lại yêu cầu nhận được."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    seen: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            seen["path"] = self.path
            seen["auth"] = self.headers.get("Authorization")
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if status == 200:
                out = {"choices": [{"message": {"role": "assistant", "content": reply}}]}
            else:
                out = {"error": {"message": "bad key"}}
            data = json.dumps(out).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, seen


def _api_client(tmp_path: Path, port: int) -> TestClient:
    settings = Settings(data_dir=tmp_path / "data", auto_glossary=True, page_chars=200, max_upload_mb=5,
                        openai_api_key="sk-test", openai_model="test-model",
                        openai_base_url=f"http://127.0.0.1:{port}/v1", openai_timeout=10)
    settings.data_dir.mkdir()
    return TestClient(create_app(settings))


def test_auto_translate_sends_prompt_and_saves_reply(tmp_path: Path):
    reply = "[1] Hạ gradient cực tiểu hóa hàm mất mát.\n[2] Tốc độ học điều khiển độ dài bước.\n" \
            "THUẬT NGỮ:\n- learning rate => tốc độ học"
    server, seen = _fake_openai(200, reply)
    try:
        client = _api_client(tmp_path, server.server_port)
        assert client.get("/api/features").json() == {"auto_translate": True, "model": "test-model"}
        bid = upload_txt(client, SAMPLE)["id"]
        res = client.post(f"/api/books/{bid}/auto-translate", json={"page": 1, "indices": [1, 2]})
        assert res.status_code == 200, res.text
        out = res.json()
        assert out["saved"] == [1, 2] and out["missing"] == []
        assert [t["source"] for t in out["new_terms"]] == ["learning rate"]
        # Gửi đúng lời nhắn như "Sao chép để dịch", đúng khóa và mô hình
        prompt = client.post(f"/api/books/{bid}/prompt", json={"page": 1, "indices": [1, 2]}).json()["prompt"]
        assert seen["path"] == "/v1/chat/completions"
        assert seen["auth"] == "Bearer sk-test"
        assert seen["body"]["model"] == "test-model"
        assert seen["body"]["messages"][0]["content"].split("=== BẢNG THUẬT NGỮ ===")[0] == \
            prompt.split("=== BẢNG THUẬT NGỮ ===")[0]
        page = client.get(f"/api/books/{bid}/pages/1").json()
        assert page["paragraphs"][1]["translation"] == "Hạ gradient cực tiểu hóa hàm mất mát."
    finally:
        server.shutdown()


def test_auto_translate_reports_api_error(tmp_path: Path):
    server, _ = _fake_openai(401, "")
    try:
        client = _api_client(tmp_path, server.server_port)
        bid = upload_txt(client, SAMPLE)["id"]
        res = client.post(f"/api/books/{bid}/auto-translate", json={"page": 1})
        assert res.status_code == 502
        assert "Khóa API không đúng" in res.json()["detail"]
        assert client.get(f"/api/books/{bid}/pages/1").json()["paragraphs"][1]["translation"] is None
    finally:
        server.shutdown()


def test_toc_from_headings(client: TestClient):
    book = upload_txt(client, SAMPLE + "\n\n# Chapter 2\n\nLast words here.")
    toc = client.get(f"/api/books/{book['id']}/toc").json()
    titles = [e["title"] for e in toc]
    assert titles[0] == "Chapter 1" and titles[-1] == "Chapter 2"
    assert toc[0]["page"] == 1 and toc[-1]["page"] > 1
    # lần sau đọc từ bản đã lưu
    assert client.get(f"/api/books/{book['id']}/toc").json() == toc
