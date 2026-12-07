"""Checki API.

Run from the repo root:
    .venv/Scripts/python -m uvicorn backend.app.main:app --reload --port 8000
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from backend.app.api.routes import router
from backend.app.core.config import get_settings

app = FastAPI(title="Checki API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_settings().cors_origins),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# Search and comparison answers are 15-40 KB of JSON; compressed they are a few KB.
app.add_middleware(GZipMiddleware, minimum_size=1000)

app.include_router(router)
