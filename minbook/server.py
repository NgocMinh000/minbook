"""Điểm vào cho uvicorn: uvicorn minbook.server:app"""

from .app import create_app

app = create_app()
