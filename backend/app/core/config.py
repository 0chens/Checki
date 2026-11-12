"""Settings read from the environment / the repo-root .env file."""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[3]

load_dotenv(REPO_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    serpapi_api_key: str
    # Google Maps lookups cost one credit each, so cap them per comparison.
    max_store_lookups: int
    default_location: str
    default_lat: float
    default_lng: float
    cors_origins: tuple[str, ...]


@lru_cache
def get_settings() -> Settings:
    return Settings(
        serpapi_api_key=os.getenv("SERPAPI_API_KEY", "").strip(),
        max_store_lookups=int(os.getenv("SERPAPI_MAX_STORE_LOOKUPS", "4")),
        default_location="Boston,Massachusetts,United States",
        default_lat=42.3600825,
        default_lng=-71.0588801,
        cors_origins=tuple(
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if origin.strip()
        ),
    )
