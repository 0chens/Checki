"""SerpApi adapter for live grocery data.

Built on the original ``serpapi_testing.search_groceries`` call. It covers three
SerpApi endpoints:

* Google Shopping (``engine=google_shopping``): product listings and prices.
* Google Maps (``engine=google_maps``): where a nearby store actually is. Only
  used when no Google Places key is set (see ``backend/app/services/store_roster.py``).
* Locations API (``/locations.json``): location autocomplete. This one is free.

Every answer is saved in Checki's database (``storage``) because the free plan
only allows 250 searches a month. A repeated search within its TTL costs nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

import requests

import storage

SEARCH_URL = "https://serpapi.com/search.json"
LOCATIONS_URL = "https://serpapi.com/locations.json"

# Grocery prices rarely change within a day, so a saved search is reused for a day
# (fewer SerpApi credits); store locations and place names barely move.
SHOPPING_TTL_SECONDS = float(os.getenv("SERPAPI_SHOPPING_FRESH_HOURS", "24")) * 60 * 60
# A Google Shopping answer older than its TTL but younger than this is still used at once
# while a fresh one is fetched in the background (no waiting on SerpApi's 1-8 seconds).
SHOPPING_STALE_SECONDS = float(os.getenv("SERPAPI_SHOPPING_STALE_HOURS", "48")) * 60 * 60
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

def _cache_key(params: dict) -> str:
    # The same key the old JSON file cache used, so its imported answers still hit.
    safe = {k: v for k, v in params.items() if k != "api_key"}
    return hashlib.sha1(json.dumps(safe, sort_keys=True).encode()).hexdigest()[:20]


def _request(url: str, params: dict):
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
            return {}  # Google simply found nothing; cache the empty answer.
        raise SerpApiError(f"SerpApi reported an error: {message}")
    if response.status_code != 200:
        raise SerpApiError(
            f"SerpApi returned HTTP {response.status_code}. "
            "Check your API key and account quota."
        )
    if data is None:
        raise SerpApiError("SerpApi returned an unreadable response.")
    return data


def _fetch(url: str, params: dict, kind: str, ttl_seconds: int, stale_seconds: float = 0):
    """GET a SerpApi URL, reusing a saved answer inside its TTL. Returns (data, fetched_at)."""
    return storage.cached(
        f"serpapi_{kind}",
        _cache_key(params),
        ttl_seconds,
        lambda: _request(url, params),
        service="serpapi",
        stale_seconds=stale_seconds,
    )


# --------------------------------------------------------------------------
# Google Shopping
# --------------------------------------------------------------------------

def normalize_search(text: str) -> str:
    """Google ignores case and spacing; normalizing lets "Eggs" reuse the "eggs" answer."""
    return " ".join(text.lower().split())


@dataclass
class ShoppingPage:
    """One Google Shopping search."""

    query: str
    listings: list[dict]
    fetched_at: float
    # Google's "Nearby" filter for this search: {"q", "shoprs"} for the same search
    # narrowed to listings in stock at stores near the location. None if not offered.
    nearby_filter: dict | None = None


def _filter_search(option: dict, query: str) -> dict:
    """The q and shoprs parameters of one Google Shopping filter option."""
    link_q = parse_qs(urlsplit(option.get("serpapi_link") or "").query).get("q")
    return {"q": link_q[0] if link_q else query, "shoprs": option["shoprs"]}


def search_shopping(product: str, location: str, api_key: str, *, shoprs: str | None = None) -> ShoppingPage:
    """Search Google Shopping (1 credit unless saved within a day; up to 2 days old is
    answered at once and refreshed in the background).

    ``shoprs`` applies one of Google's filters from an earlier page, e.g. its
    ``nearby_filter``; pass that filter's ``q`` as ``product``.
    """
    parameters = {
        "engine": "google_shopping",
        "q": normalize_search(product),
        "location": location,
        "gl": "us",
        "hl": "en",
        "api_key": api_key,
    }
    if shoprs:
        parameters["shoprs"] = shoprs
    data, fetched_at = _fetch(SEARCH_URL, parameters, "shopping", SHOPPING_TTL_SECONDS, SHOPPING_STALE_SECONDS)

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

    nearby_filter = next(
        (
            _filter_search(option, parameters["q"])
            for group in data.get("filters", [])
            for option in group.get("options") or []
            if option.get("text") == "Nearby" and option.get("shoprs")
        ),
        None,
    )
    return ShoppingPage(parameters["q"], unique, fetched_at, nearby_filter)


def search_groceries(product, location, api_key):
    """Search Google Shopping and return product listings (original interface)."""
    return search_shopping(product, location, api_key).listings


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


def store_search_name(store_name: str) -> str:
    """A seller name to look up on a map: "shopmarketbasket.com" -> "shopmarketbasket"."""
    return re.sub(r"\.[a-z]{2,6}$", "", store_name.strip(), flags=re.IGNORECASE)


def same_store(wanted_name: str, place_title: str) -> bool:
    """Does a Google Maps place look like the seller we searched for?"""
    wanted = _store_tokens(wanted_name)
    if not wanted or wanted <= _store_tokens(place_title):
        return True
    # Website-style names run words together: "shopmarketbasket" vs "Market Basket".
    squashed_wanted = re.sub(r"[^a-z0-9]", "", wanted_name.lower())
    squashed_title = re.sub(r"[^a-z0-9]", "", place_title.lower())
    return len(squashed_title) >= 5 and squashed_title in squashed_wanted


# Words a chain adds for one kind of branch: "CVS Pharmacy", "Walmart Supercenter".
_BRANCH_KIND_WORDS = {
    "pharmacy", "drug", "drugs", "drugstore", "supercenter", "superstore", "wholesale",
    "club", "express", "neighborhood",
}


def same_chain(name: str, other: str) -> bool:
    """Is ``other`` (a place) the same chain as ``name`` (usually a seller)?

    Every word of ``name`` in ``other`` counts, as for ``same_store`` ("Target" and
    "Target Grocery", "Roche Bros" and "Roche Bros. Downtown Crossing"). The other
    way round counts only when ``name``'s extra words just say what kind of branch
    it is ("CVS Pharmacy" and "CVS"), so "Five Star Foods" isn't "Star Market".
    Names made only of generic words ("The Market") match nothing.
    """
    names, others = _store_tokens(name), _store_tokens(other)
    if not names or not others:
        return False
    if same_store(name, other):
        return True
    return others < names and names - others <= _BRANCH_KIND_WORDS


# Google Maps place types that mean "a shop you can buy groceries in".
_RETAIL_PLACE_WORDS = (
    "store", "market", "grocery", "pharmacy", "drugstore", "convenience",
    "bodega", "deli", "bakery", "butcher", "wholesale", "warehouse club",
    "gas station",
)


def _is_retail_place(place: dict) -> bool:
    kinds = place.get("type") or []
    if isinstance(kinds, str):
        kinds = [kinds]
    kinds = [*kinds, *(place.get("types") or [])]
    text = " ".join(str(kind).lower() for kind in kinds)
    return any(word in text for word in _RETAIL_PLACE_WORDS)


def locate_store(store_name: str, lat: float, lng: float, api_key: str) -> dict | None:
    """Find the nearest physical branch of a store around (lat, lng) with Google Maps.

    Only places Google classifies as a shop count (grocery, convenience store,
    pharmacy, ...), so "Little Sprouts day care" never stands in for "Sprouts".
    Costs one search credit per uncached store/area pair.
    Returns {"title", "address", "type", "lat", "lng"} or None.
    """
    query = store_search_name(store_name)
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

    candidates = []
    for place in places:
        gps = place.get("gps_coordinates") or {}
        if "latitude" not in gps or "longitude" not in gps:
            continue
        title = place.get("title") or ""
        if not same_store(query, title) or not _is_retail_place(place):
            continue
        candidates.append({
            "title": title,
            "address": place.get("address"),
            "type": place.get("type") if isinstance(place.get("type"), str) else None,
            "lat": gps["latitude"],
            "lng": gps["longitude"],
        })

    if not candidates:
        return None

    def rough_distance(place):
        return (place["lat"] - lat) ** 2 + (place["lng"] - lng) ** 2

    return min(candidates, key=rough_distance)
