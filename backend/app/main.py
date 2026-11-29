"""Checki API.

Run from the repo root:
    .venv/Scripts/python -m uvicorn backend.app.main:app --reload --port 8000
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.routes import router
from backend.app.core.config import get_settings
from backend.app.services import store_refresher


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Keeps watched stores' website prices fresh in the background (see store_refresher.py).
    store_refresher.start_background()
    yield
    store_refresher.stop_background()


app = FastAPI(title="Checki API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_settings().cors_origins),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

app.include_router(router)
