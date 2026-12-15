# MinBook

Web đọc sách theo từng trang, có cách dịch từng đoạn **đúng ngữ cảnh và đúng thuật ngữ chuyên ngành** bằng Claude Duet.

Mặc định MinBook không gọi API nào. Khi cần dịch, bạn bấm **Sao chép để dịch**: MinBook soạn sẵn một lời nhắn gồm đoạn cần dịch, ngữ cảnh xung quanh, chuyên ngành và bảng thuật ngữ của sách. Bạn dán lời nhắn vào Claude Duet, sao chép câu trả lời rồi bấm **Dán bản dịch**. Bản dịch được lưu cạnh từng đoạn, thuật ngữ mới được thêm vào bảng để các trang sau dịch thống nhất.

Nếu đặt khóa API của OpenAI trong `.env`, MinBook hiện thêm nút **Dịch tự động**: gửi đúng lời nhắn đó tới API và lưu bản dịch ngay, không cần sao chép và dán.

## Tính năng

- Đọc **PDF, EPUB, TXT, MD**, hiển thị từng trang, nút trước/sau, nhảy tới trang, phím ← →.
  - PDF giữ nguyên trang gốc; chữ được ghép thành đoạn theo khoảng cách dòng và thụt đầu dòng. Có chế độ **Ảnh trang gốc** để xem trang PDF như bản in, bên cạnh bản dịch.
  - **Ảnh và biểu đồ** hiện ngay trong trang đọc, đúng chỗ như trong file. Với PDF, MinBook tìm ảnh chụp và biểu đồ vẽ (cột, đường, sơ đồ) rồi cắt đúng vùng đó từ trang, kèm cả nhãn trục. Với EPUB, ảnh giữ đúng thứ tự trong chương. Bấm vào hình để phóng to. Hình không được đưa vào phần cần dịch; chú thích "Hình 1..." vẫn là đoạn chữ để dịch. Bảng trong PDF có khối nền bao cả chú thích "Table 1-2..." (hay gặp ở sách PDF chuyển từ EPUB, như sách O'Reilly) hiện như hình, đúng như trang gốc, còn chú thích vẫn để dịch. Bảng chỉ có đường kẻ hiện dạng chữ.
  - EPUB/TXT/MD được chia trang theo số ký tự (mặc định 2.200), không cắt ngang đoạn, mỗi chương EPUB bắt đầu trang mới.
- Xem song song bản gốc và bản dịch, hoặc **chỉ xem bản dịch**. Chỉnh cỡ chữ. Tự nhớ trang đang đọc.
- **Đọc toàn màn hình**: bấm nút ⛶ trên thanh công cụ hoặc phím **F**. Thanh trên cùng ẩn đi, trang đọc chiếm hết bề ngang; thoát bằng **F**, **Esc** hoặc bấm lại nút. Trình duyệt không hỗ trợ toàn màn hình (vd. Safari trên iPhone) vẫn có bố cục rộng này.
- **Tùy chỉnh trang đọc** (nút **Aa**): bốn chủ đề *Tự động* (theo máy), *Sáng*, *Giấy* (nền ngà dịu mắt) và *Tối*; cỡ chữ; chữ có chân hoặc không chân; giãn dòng gọn, vừa, thoáng; khổ trang hẹp, vừa, rộng. Lựa chọn được nhớ cho lần sau. Ở chế độ toàn màn hình, thanh công cụ tự thu lên khi cuộn xuống đọc và hiện lại khi cuộn lên.
- **Mục lục** (nút mục lục hoặc phím **M**): lấy từ mục lục có sẵn trong PDF, sách không có thì dựng từ các tiêu đề. Có ô lọc không phân biệt dấu, đánh dấu chương đang đọc và phần trăm đã dịch của từng chương. Màn hình rộng thì mục lục ghim bên trái.
- **Thanh kéo trang**: kéo để nhảy nhanh tới trang bất kỳ, rê chuột để xem số trang và tên chương. Thanh tô xanh các trang đã dịch, vạch các chương và chấm các dấu trang.
- **Bảng lệnh nhanh** (**Ctrl K** hoặc **⌘ K**): gõ số trang, tên chương hoặc lệnh như "tối", "giấy", "toàn màn hình", "dán bản dịch".
- Biểu tượng dùng bộ [Lucide](https://lucide.dev) (giấy phép ISC, xem `static/vendor/LUCIDE-LICENSE`), nhúng sẵn trong trang nên chạy được không cần mạng.
- **Phím tắt**: ← → lật trang, **F** toàn màn hình, **T** đổi chủ đề, **+ −** cỡ chữ, **Esc** bỏ chọn hoặc đóng bảng, **M** mục lục, **Ctrl K** lệnh nhanh, **?** mở bảng phím tắt.
- **Dịch theo ngữ cảnh qua Claude Duet**:
  - Chọn một hoặc nhiều đoạn (bấm, Shift + bấm để chọn liền), hoặc không chọn gì để lấy mọi đoạn chưa dịch trên trang.
  - Lời nhắn gồm: thông tin sách (chuyên ngành, ngôn ngữ, văn phong), bảng thuật ngữ, 3 đoạn cuối trang trước (kèm bản dịch đã có), cả trang hiện tại, 2 đoạn đầu trang sau, và yêu cầu trả lời theo dạng `[số đoạn] bản dịch` để dán lại được.
  - Dán câu trả lời: MinBook tách theo số đoạn, lưu bản dịch, đọc mục `THUẬT NGỮ:` và thêm thuật ngữ mới vào bảng (đánh dấu ✦).
  - Bấm đúp vào bản dịch để sửa tay; để trống rồi lưu để xóa.
  - Đổi chuyên ngành hoặc ngôn ngữ đích thì bản dịch cũ hiện màu cam (cần dịch lại).
- **Dịch tự động qua API** (tùy chọn): khi có `OPENAI_API_KEY`, nút **Dịch tự động** gửi lời nhắn có ngữ cảnh tới API Chat Completions của OpenAI, rồi lưu bản dịch và thuật ngữ mới như khi dán tay. Dùng thư viện chuẩn của Python, không cần cài thêm gói.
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

Có khóa API thì bước 3 và 4 gộp làm một: bấm **Dịch tự động** và chờ vài giây.

### Bật dịch tự động

1. Tạo khóa API trên trang dành cho nhà phát triển của OpenAI. API tính tiền theo lượng chữ gửi đi và nhận về, tách riêng với gói ChatGPT Plus.
2. Thêm vào `.env`: `OPENAI_API_KEY=sk-...` (có thể đổi mô hình bằng `MINBOOK_OPENAI_MODEL`).
3. Chạy lại MinBook. Nút **Dịch tự động** hiện cạnh **Sao chép để dịch**.

Khóa API chỉ nằm trong máy chủ MinBook, không gửi về trình duyệt. Đừng đưa file `.env` lên Git.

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
| `OPENAI_API_KEY` | (trống) | Khóa API của OpenAI; có khóa thì bật nút **Dịch tự động** |
| `MINBOOK_OPENAI_MODEL` | `gpt-6.2-sol` | Mô hình dùng để dịch tự động |
| `MINBOOK_OPENAI_BASE_URL` | `https://api.openai.com/v1` | Đổi khi dùng máy chủ tương thích API OpenAI khác |
| `MINBOOK_OPENAI_TIMEOUT` | `180` | Thời gian chờ mỗi lần gọi API (giây) |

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
  translator.py # gửi lời nhắn tới API Chat Completions (dịch tự động)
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
| `POST` | `/api/books/{id}/auto-translate` | Dịch tự động qua API (`{"page": n, "indices": [..] }`, bỏ `indices` để dịch các đoạn chưa dịch) |
| `GET` | `/api/features` | Cho biết có bật dịch tự động không và mô hình đang dùng |
| `GET/PUT` | `/api/books/{id}/glossary` | Bảng thuật ngữ |
| `GET` | `/api/books/{id}/search?q=` | Tìm trong sách |
