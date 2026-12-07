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
    # (Only used without a Google Places key; see services/physical_stores.py.)
    max_store_lookups: int
    # Follow-up Google Shopping searches when few nearby stores have an item.
    max_extra_searches: int
    default_location: str
    default_lat: float
    default_lng: float
    cors_origins: tuple[str, ...]


@lru_cache
def get_settings() -> Settings:
    return Settings(
        serpapi_api_key=os.getenv("SERPAPI_API_KEY", "").strip(),
        max_store_lookups=int(os.getenv("SERPAPI_MAX_STORE_LOOKUPS", "4")),
        max_extra_searches=int(os.getenv("SERPAPI_MAX_EXTRA_SEARCHES", "2")),
        default_location="Boston,Massachusetts,United States",
        default_lat=42.3600825,
        default_lng=-71.0588801,
        cors_origins=tuple(
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS",
                # The website (Vite), the iOS app (capacitor://) and the Android app.
                "http://localhost:5173,http://127.0.0.1:5173,capacitor://localhost,https://localhost",
            ).split(",")
            if origin.strip()
        ),
    )
