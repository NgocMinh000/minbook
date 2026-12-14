"""Chạy: python -m minbook [--host 127.0.0.1] [--port 8000]"""

import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="MinBook: đọc và dịch sách theo ngữ cảnh")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    uvicorn.run("minbook.server:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
