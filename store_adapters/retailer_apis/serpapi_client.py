"""SerpApi adapter for live grocery data.

Built on the original ``serpapi_testing.search_groceries`` call. It covers three
SerpApi endpoints:

* Google Shopping (``engine=google_shopping``): product listings and prices.
* Google Maps (``engine=google_maps``): where a nearby store actually is.
* Locations API (``/locations.json``): location autocomplete. This one is free.

Every response is cached on disk under ``data/cache/serpapi`` because the free
plan only allows 250 searches a month. A repeated search within the TTL costs
nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

import requests

SEARCH_URL = "https://serpapi.com/search.json"
LOCATIONS_URL = "https://serpapi.com/locations.json"

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_DIR = REPO_ROOT / "data" / "cache" / "serpapi"

# Prices move during the day; store locations and place names barely move.
SHOPPING_TTL_SECONDS = 6 * 60 * 60
MAPS_TTL_SECONDS = 30 * 24 * 60 * 60
LOCATIONS_TTL_SECONDS = 30 * 24 * 60 * 60

_NO_RESULTS_MARKER = "hasn't returned any results"
_NEARBY_DISTANCE = re.compile(r"nearby,?\s*([\d.]+)\s*(mi|km)\b", re.IGNORECASE)
_KM_TO_MILES = 0.621371


class SerpApiError(RuntimeError):
    """SerpApi could not be reached or rejected the request."""


# --------------------------------------------------------------------------
# Cache + transport
# --------------------------------------------------------------------------

def _cache_dir() -> Path:
    return Path(os.getenv("SERPAPI_CACHE_DIR", DEFAULT_CACHE_DIR))


def _cache_path(kind: str, params: dict) -> Path:
    safe = {k: v for k, v in params.items() if k != "api_key"}
    digest = hashlib.sha1(json.dumps(safe, sort_keys=True).encode()).hexdigest()[:20]
    return _cache_dir() / f"{kind}-{digest}.json"


def _read_cache(path: Path, ttl_seconds: int):
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if time.time() - cached.get("fetched_at", 0) > ttl_seconds:
        return None
    return cached["data"], cached["fetched_at"]


def _write_cache(path: Path, data, fetched_at: float) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"fetched_at": fetched_at, "data": data}), encoding="utf-8")
    except OSError:
        pass  # A cache miss next time is fine; never fail the request over it.


def _fetch(url: str, params: dict, kind: str, ttl_seconds: int):
    """GET a SerpApi URL, using the disk cache. Returns (data, fetched_at)."""
    path = _cache_path(kind, params)
    cached = _read_cache(path, ttl_seconds)
    if cached is not None:
        return cached

    try:
        response = requests.get(url, params=params, timeout=30)
    except requests.RequestException:
        raise SerpApiError("Could not connect to SerpApi.") from None

    try:
        data = response.json()
    except ValueError:
        data = None

    if isinstance(data, dict) and data.get("error"):
        message = str(data["error"])
        if _NO_RESULTS_MARKER in message:
            data = {}  # Google simply found nothing; cache the empty answer.
        else:
            raise SerpApiError(f"SerpApi reported an error: {message}")
    elif response.status_code != 200:
        raise SerpApiError(
            f"SerpApi returned HTTP {response.status_code}. "
            "Check your API key and account quota."
        )
    elif data is None:
        raise SerpApiError("SerpApi returned an unreadable response.")

    fetched_at = time.time()
    _write_cache(path, data, fetched_at)
    return data, fetched_at


# --------------------------------------------------------------------------
# Google Shopping
# --------------------------------------------------------------------------

def search_shopping(product: str, location: str, api_key: str):
    """Search Google Shopping. Returns (raw listings, fetched_at timestamp)."""
    parameters = {
        "engine": "google_shopping",
        # Google ignores case/spacing; normalizing lets "Eggs" reuse the "eggs" cache.
        "q": " ".join(product.lower().split()),
        "location": location,
        "gl": "us",
        "hl": "en",
        "api_key": api_key,
    }
    data, fetched_at = _fetch(SEARCH_URL, parameters, "shopping", SHOPPING_TTL_SECONDS)

    listings = list(data.get("shopping_results", []))
    # Some queries split results into category carousels ("Fresh Eggs", ...).
    for group in data.get("categorized_shopping_results", []):
        listings.extend(group.get("shopping_results", []))

    seen = set()
    unique = []
    for item in listings:
        key = (item.get("title"), item.get("source"), item.get("extracted_price"))
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique, fetched_at


def search_groceries(product, location, api_key):
    """Search Google Shopping and return product listings (original interface)."""
    listings, _ = search_shopping(product, location, api_key)
    return listings


def parse_nearby(extensions) -> tuple[bool, float | None]:
    """Read Google's local-inventory hints, e.g. "Nearby, 2 mi" or "Also nearby"."""
    is_local = False
    distance = None
    for text in extensions or []:
        text = str(text)
        if "nearby" not in text.lower():
            continue
        is_local = True
        match = _NEARBY_DISTANCE.search(text)
        if match:
            value = float(match.group(1))
            if match.group(2).lower() == "km":
                value *= _KM_TO_MILES
            distance = value if distance is None else min(distance, value)
    return is_local, distance


def normalize_offer(raw: dict) -> dict | None:
    """Turn one raw Google Shopping listing into a store offer, or None if unpriced."""
    price = raw.get("extracted_price")
    title = (raw.get("title") or "").strip()
    store = (raw.get("source") or "").strip()
    if price is None or not title or not store:
        return None

    is_local, distance = parse_nearby(raw.get("extensions"))
    # Google reuses "old_price" for unit prices such as "$13/gal".
    old_price = raw.get("old_price") or ""
    unit_price = old_price if "/" in old_price else None

    return {
        "title": title,
        "store": store,
        "price": float(price),
        "priceText": raw.get("price"),
        "unitPrice": unit_price,
        "link": raw.get("product_link"),
        "thumbnail": raw.get("thumbnail") or raw.get("serpapi_thumbnail"),
        "nearby": is_local,
        "distance": distance,
        "delivery": raw.get("delivery"),
        "rating": raw.get("rating"),
        "reviews": raw.get("reviews"),
    }


# --------------------------------------------------------------------------
# Locations + Google Maps
# --------------------------------------------------------------------------

def search_locations(query: str, limit: int = 6) -> list[dict]:
    """Autocomplete a city/region. Free: does not use search credits."""
    params = {"q": query, "limit": limit}
    data, _ = _fetch(LOCATIONS_URL, params, "locations", LOCATIONS_TTL_SECONDS)
    places = []
    for item in data or []:
        gps = item.get("gps") or [None, None]
        places.append({
            "name": item.get("name"),
            "canonicalName": item.get("canonical_name"),
            "countryCode": item.get("country_code"),
            "targetType": item.get("target_type"),
            "lng": gps[0],
            "lat": gps[1],
        })
    return places


_GENERIC_STORE_WORDS = {
    "the", "market", "markets", "supermarket", "supermarkets", "foods", "food",
    "grocery", "store", "stores", "com", "www", "inc", "co", "and",
}


def _store_tokens(name: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9]+", name.lower()))
    return tokens - _GENERIC_STORE_WORDS


def locate_store(store_name: str, lat: float, lng: float, api_key: str) -> dict | None:
    """Find the nearest branch of a store around (lat, lng) with Google Maps.

    Costs one search credit per uncached store/area pair.
    Returns {"title", "address", "lat", "lng"} or None.
    """
    query = re.sub(r"\.(com|net|org)$", "", store_name.strip(), flags=re.IGNORECASE)
    params = {
        "engine": "google_maps",
        "type": "search",
        "q": query,
        # Rounded so nearby users share the cached answer.
        "ll": f"@{lat:.2f},{lng:.2f},13z",
        "api_key": api_key,
    }
    data, _ = _fetch(SEARCH_URL, params, "maps", MAPS_TTL_SECONDS)

    places = list(data.get("local_results") or [])
    if data.get("place_results"):
        places.append(data["place_results"])

    wanted = _store_tokens(query)
    candidates = []
    for place in places:
        gps = place.get("gps_coordinates") or {}
        if "latitude" not in gps or "longitude" not in gps:
            continue
        title = place.get("title") or ""
        if wanted and not wanted <= _store_tokens(title):
            continue
        candidates.append({
            "title": title,
            "address": place.get("address"),
            "lat": gps["latitude"],
            "lng": gps["longitude"],
        })

    if not candidates:
        return None

    def rough_distance(place):
        return (place["lat"] - lat) ** 2 + (place["lng"] - lng) ** 2

    return min(candidates, key=rough_distance)
