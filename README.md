# MinBook

Web đọc sách theo từng trang, có cách dịch từng đoạn **đúng ngữ cảnh và đúng thuật ngữ chuyên ngành** bằng Claude Duet.

MinBook không gọi API nào. Khi cần dịch, bạn bấm **Sao chép để dịch**: MinBook soạn sẵn một lời nhắn gồm đoạn cần dịch, ngữ cảnh xung quanh, chuyên ngành và bảng thuật ngữ của sách. Bạn dán lời nhắn vào Claude Duet, sao chép câu trả lời rồi bấm **Dán bản dịch**. Bản dịch được lưu cạnh từng đoạn, thuật ngữ mới được thêm vào bảng để các trang sau dịch thống nhất.

## Tính năng

- Đọc **PDF, EPUB, TXT, MD**, hiển thị từng trang, nút trước/sau, nhảy tới trang, phím ← →.
  - PDF giữ nguyên trang gốc; chữ được ghép thành đoạn theo khoảng cách dòng và thụt đầu dòng. Có chế độ **Ảnh trang gốc** để xem trang PDF như bản in, bên cạnh bản dịch.
  - **Ảnh và biểu đồ** hiện ngay trong trang đọc, đúng chỗ như trong file. Với PDF, MinBook tìm ảnh chụp và biểu đồ vẽ (cột, đường, sơ đồ) rồi cắt đúng vùng đó từ trang, kèm cả nhãn trục. Với EPUB, ảnh giữ đúng thứ tự trong chương. Bấm vào hình để phóng to. Hình không được đưa vào phần cần dịch; chú thích "Hình 1..." vẫn là đoạn chữ để dịch. Bảng trong PDF có khối nền bao cả chú thích "Table 1-2..." (hay gặp ở sách PDF chuyển từ EPUB, như sách O'Reilly) hiện như hình, đúng như trang gốc, còn chú thích vẫn để dịch. Bảng chỉ có đường kẻ hiện dạng chữ.
  - EPUB/TXT/MD được chia trang theo số ký tự (mặc định 2.200), không cắt ngang đoạn, mỗi chương EPUB bắt đầu trang mới.
- Xem song song bản gốc và bản dịch, hoặc **chỉ xem bản dịch**. Chỉnh cỡ chữ. Tự nhớ trang đang đọc.
- **Dịch theo ngữ cảnh qua Claude Duet**:
  - Chọn một hoặc nhiều đoạn (bấm, Shift + bấm để chọn liền), hoặc không chọn gì để lấy mọi đoạn chưa dịch trên trang.
  - Lời nhắn gồm: thông tin sách (chuyên ngành, ngôn ngữ, văn phong), bảng thuật ngữ, 3 đoạn cuối trang trước (kèm bản dịch đã có), cả trang hiện tại, 2 đoạn đầu trang sau, và yêu cầu trả lời theo dạng `[số đoạn] bản dịch` để dán lại được.
  - Dán câu trả lời: MinBook tách theo số đoạn, lưu bản dịch, đọc mục `THUẬT NGỮ:` và thêm thuật ngữ mới vào bảng (đánh dấu ✦).
  - Bấm đúp vào bản dịch để sửa tay; để trống rồi lưu để xóa.
  - Đổi chuyên ngành hoặc ngôn ngữ đích thì bản dịch cũ hiện màu cam (cần dịch lại).
- **Bảng thuật ngữ** riêng cho từng sách, sửa được trong mục *Cài đặt & thuật ngữ*.
- **Tìm trong sách** (không phân biệt hoa thường và dấu tiếng Việt), **dấu trang**.

## Cài đặt (Ubuntu / WSL2)

Cần Python 3.10 trở lên.

```bash
git clone https://github.com/NgocMinh000/minbook.git
cd minbook
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # tùy chọn: đổi thư mục dữ liệu, số ký tự mỗi trang...
```

## Chạy

```bash
python -m minbook
```

Mở http://127.0.0.1:8000 trong trình duyệt (trên WSL2, mở bằng trình duyệt của Windows với cùng địa chỉ).

Tùy chọn:

```bash
python -m minbook --port 8080          # đổi cổng
python -m minbook --host 0.0.0.0       # cho máy khác trong mạng LAN truy cập
python -m minbook --reload             # tự khởi động lại khi sửa code
```

MinBook không có đăng nhập, nên chỉ mở `--host 0.0.0.0` trong mạng tin cậy. Khi mở bằng địa chỉ IP qua `http://`, trình duyệt có thể chặn sao chép tự động; khi đó MinBook hiện hộp chữ để bạn tự sao chép (Ctrl+A, Ctrl+C).

## Cách dịch một trang

Cần lấy chữ của cả trang để dùng chỗ khác? Bấm **Sao chép cả trang**: MinBook sao chép chữ gốc của mọi đoạn trên trang (mỗi đoạn cách nhau một dòng trống), bỏ ảnh, biểu đồ và chữ trong bảng, không kèm lời nhắn dịch.

1. Mở sách, vào **Cài đặt & thuật ngữ** để điền chuyên ngành (vd. "Học máy", "Luật quốc tế", "Y học tim mạch") và văn phong mong muốn.
2. Chọn các đoạn cần dịch, hoặc không chọn gì để dịch mọi đoạn chưa dịch trên trang.
3. Bấm **Sao chép để dịch** (các đoạn đã chọn, hoặc các đoạn chưa dịch), dán vào Claude Duet và gửi.
4. Sao chép câu trả lời của Claude, quay lại MinBook, bấm **Dán bản dịch**, dán vào và bấm **Lưu bản dịch**.

Mẹo: dịch theo thứ tự trang để lời nhắn luôn có bản dịch của trang trước làm ngữ cảnh, và bảng thuật ngữ được bổ sung dần.

## Giao diện và phông chữ

Giao diện dùng màu trung tính ấm, góc bo mềm, chữ có chân cho phần đọc. Phông chữ đi kèm trong `static/fonts/` để chạy không cần mạng: Be Vietnam Pro cho giao diện và Source Serif 4 cho nội dung sách, đều theo giấy phép SIL Open Font License 1.1 (xem các file `OFL-*.txt` cùng thư mục). Giao diện tự chuyển sang nền tối khi máy để chế độ tối.

Thư viện có bìa sách màu (mỗi cuốn một màu cố định), thanh tiến độ số trang đã dịch và nút đọc tiếp. Khi đọc có thanh tiến độ trên cùng, hiệu ứng lật trang nhẹ, nút lật trang ở cuối trang và thông báo nổi. Chuyển động tự tắt khi máy bật chế độ giảm chuyển động.

## Cấu hình (`.env`)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `MINBOOK_DATA_DIR` | `./data` | Nơi lưu sách, bản dịch, thuật ngữ (SQLite + file) |
| `MINBOOK_PAGE_CHARS` | `2200` | Số ký tự tối đa mỗi trang với EPUB/TXT/MD |
| `MINBOOK_MAX_UPLOAD_MB` | `200` | Dung lượng tải lên tối đa |
| `MINBOOK_AUTO_GLOSSARY` | `1` | Tự thêm thuật ngữ từ câu trả lời đã dán vào bảng |

## Giới hạn hiện tại

- PDF scan (chỉ có ảnh, không có lớp chữ) chưa có OCR: vẫn xem được bằng *Ảnh trang gốc* nhưng không có đoạn để chọn và dịch.
- PDF nhiều cột, có bảng hoặc chú thích phức tạp có thể bị ghép đoạn chưa chuẩn.
- Thứ tự đọc của PDF theo thứ tự chữ trong file.
- Bảng trong PDF được nhận ra khi có đường kẻ (từ 3 đường ngang cùng độ dài, hoặc có đường dọc), hoặc có khối nền bao cả chú thích bảng. Chữ trong bảng có nền không dịch được vì bảng hiện như hình. Bảng không kẻ, không nền được coi như chữ thường.
- Sách tải lên trước khi có tính năng hình cần xoá và tải lại để hiện ảnh, biểu đồ.
- Biểu đồ vẽ quá dày đặc hoặc lẫn với nền trang có thể không được tách thành hình; khi đó dùng *Ảnh trang gốc*.

## Cấu trúc

```
minbook/
  app.py       # API FastAPI và phục vụ giao diện
  books.py     # đọc PDF (pypdfium2), EPUB (zip + BeautifulSoup), TXT/MD; chia trang
  prompt.py    # soạn lời nhắn dịch theo ngữ cảnh, tách câu trả lời đã dán
  store.py     # SQLite: sách, cài đặt, thuật ngữ, bản dịch, dấu trang; tìm kiếm
  config.py    # đọc .env
static/        # giao diện (HTML/CSS/JS thuần, không cần build)
tests/         # pytest
```

## Kiểm thử

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## API chính

| Phương thức | Đường dẫn | Việc |
|---|---|---|
| `POST` | `/api/books` | Tải sách lên (multipart: `file`, `title`, `domain`, `source_lang`, `target_lang`, `style`) |
| `GET` | `/api/books/{id}/pages/{n}` | Các đoạn của trang kèm bản dịch đã lưu |
| `GET` | `/api/books/{id}/pages/{n}/image` | Ảnh PNG của trang PDF |
| `GET` | `/api/books/{id}/pages/{n}/figures/{i}` | Ảnh của hình (đoạn `kind: "img"`) thứ `i` trên trang |
| `POST` | `/api/books/{id}/prompt` | Soạn lời nhắn dịch (`{"page": n, "indices": [..] }`) |
| `POST` | `/api/books/{id}/paste` | Lưu câu trả lời đã dán (`{"page", "indices", "text"}`) |
| `GET/PUT` | `/api/books/{id}/glossary` | Bảng thuật ngữ |
| `GET` | `/api/books/{id}/search?q=` | Tìm trong sách |
