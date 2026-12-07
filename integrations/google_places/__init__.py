"""Store discovery, phone numbers and hours from the Google Places API (New).

Lookups for the comparison (the nearby-store roster and branch lookups) are saved
in Checki's database for ``PLACES_CACHE_HOURS`` (default 24), so nearby users and
repeat comparisons share them. Branch lookups for the trip plan's map
(``/api/stores/locate``) ask live (``cache=False``) and aren't saved.

Google's terms let apps keep place IDs indefinitely but limit caching other
Places content (names, addresses), so keep that TTL short.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os

import httpx

import storage

TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
NEARBY_SEARCH_URL = "https://places.googleapis.com/v1/places:searchNearby"
FIELDS = ",".join([
    "places.id",
    "places.displayName",
    "places.formattedAddress",
    "places.location",
    "places.primaryType",
    "places.nationalPhoneNumber",
    "places.currentOpeningHours",
    "places.googleMapsUri",
    "places.websiteUri",
])

# Places whose main type is one of these sell groceries; a deli, restaurant or
# farmers market tagged "grocery_store" as a side type doesn't count.
GROCERY_TYPES = ["grocery_store", "supermarket", "warehouse_store", "asian_grocery_store"]
# The roster: the 20 nearest grocery stores, plus the 20 most popular a little
# further out (where the big chains are). Google returns at most 20 per search.
ROSTER_SEARCHES = [("DISTANCE", 8000), ("POPULARITY", 16000)]


def is_configured() -> bool:
    return bool(os.environ.get("GOOGLE_PLACES_API_KEY", "").strip())


def _api_key():
    key = os.environ.get("GOOGLE_PLACES_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Set GOOGLE_PLACES_API_KEY in .env")
    return key


def _cache_seconds() -> float:
    return float(os.getenv("PLACES_CACHE_HOURS", "24")) * 60 * 60


def _post(url, body):
    resp = httpx.post(
        url,
        headers={"X-Goog-Api-Key": _api_key(), "X-Goog-FieldMask": FIELDS},
        json=body,
        timeout=10,
    )
    resp.raise_for_status()
    return [_store(place) for place in resp.json().get("places", [])]


def _search(kind, url, body, cache):
    """POST a Places search, reusing a saved answer for the same request when ``cache``."""
    if not cache:
        places = _post(url, body)
        storage.log_call("google_places", kind, cached=False)
        return places
    key = storage.digest(json.dumps(body, sort_keys=True))
    places, _ = storage.cached(
        f"places_{kind}", key, _cache_seconds(), lambda: _post(url, body), service="google_places"
    )
    return places


def _store(place):
    hours = place.get("currentOpeningHours", {})
    return {
        "id": place["id"],
        "name": place["displayName"]["text"],
        "address": place.get("formattedAddress"),
        "lat": place["location"]["latitude"],
        "lng": place["location"]["longitude"],
        "primaryType": place.get("primaryType"),
        "phone": place.get("nationalPhoneNumber"),
        "openNow": hours.get("openNow"),
        "hours": hours.get("weekdayDescriptions", []),  # Monday first
        "mapsUrl": place.get("googleMapsUri"),
        "website": place.get("websiteUri"),  # the branch's page on the store's own site, if listed
    }


def _circle(lat, lng, radius):
    return {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": radius}}


def search_places(text, lat, lng, radius=50000, *, cache=True):
    """Up to 10 places matching `text` (e.g. "Stop & Shop" or a name plus its
    address), preferring ones near (lat, lng). `radius` is in metres, 50 km at most.

    With ``cache`` the centre is rounded to about 1 km so nearby users share the
    saved answer; turn it off when the answer must be current (opening hours).
    """
    if cache:
        lat, lng = round(lat, 2), round(lng, 2)
    return _search("text", TEXT_SEARCH_URL, {
        "textQuery": text,
        "pageSize": 10,
        "locationBias": _circle(lat, lng, radius),
    }, cache)


# --------------------------------------------------------------------------
# Addresses (for "shop near this address" and "use my current location")
# --------------------------------------------------------------------------
# Not saved in the database: they are one person's own location.

GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"
ADDRESS_FIELDS = "places.formattedAddress,places.location,places.addressComponents"


def _address(formatted, lat, lng, parts):
    """``parts``: address component type -> (short, long) text."""
    number, route = parts.get("street_number", ("", ""))[0], parts.get("route", ("", ""))[0]
    city = (parts.get("locality") or parts.get("postal_town") or parts.get("sublocality") or ("", ""))[0]
    return {
        "address": formatted,
        "street": " ".join(part for part in (number, route) if part) or None,
        "city": city or None,
        "state": parts.get("administrative_area_level_1", ("", ""))[1] or None,  # "Massachusetts"
        "postalCode": parts.get("postal_code", ("", ""))[0] or None,
        "country": parts.get("country", ("", ""))[0] or None,
        "lat": lat,
        "lng": lng,
    }


def find_address(text):
    """The address someone typed ("100 Cambridge St, Boston"), from Google Places
    Text Search, or None. Keys: address, street, city, state, postalCode, country, lat, lng."""
    resp = httpx.post(
        TEXT_SEARCH_URL,
        headers={"X-Goog-Api-Key": _api_key(), "X-Goog-FieldMask": ADDRESS_FIELDS},
        json={"textQuery": text, "pageSize": 1, "regionCode": "us"},
        timeout=10,
    )
    resp.raise_for_status()
    storage.log_call("google_places", "address", cached=False)
    places = resp.json().get("places", [])
    if not places:
        return None
    place = places[0]
    parts = {kind: (c.get("shortText", ""), c.get("longText", "")) for c in place.get("addressComponents", []) for kind in c["types"]}
    return _address(place.get("formattedAddress"), place["location"]["latitude"], place["location"]["longitude"], parts)


def address_at(lat, lng):
    """The street address at a point (Geocoding API), or None when there is none or
    the key doesn't have the Geocoding API enabled. Same keys as ``find_address``."""
    resp = httpx.get(GEOCODE_URL, params={"latlng": f"{lat},{lng}", "key": _api_key()}, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    if data.get("status") != "OK" or not data.get("results"):
        return None  # REQUEST_DENIED (API not enabled), ZERO_RESULTS, ...
    storage.log_call("google_geocoding", "reverse", cached=False)
    result = data["results"][0]
    parts = {kind: (c.get("short_name", ""), c.get("long_name", "")) for c in result["address_components"] for kind in c["types"]}
    return _address(result.get("formatted_address"), lat, lng, parts)


def nearby_grocery_stores(lat, lng):
    """Grocery stores around (lat, lng), whatever Google Shopping knows about them:
    the 20 nearest within 8 km and the 20 most popular within 16 km. Saved for
    ``PLACES_CACHE_HOURS`` per ~1 km area."""
    lat, lng = round(lat, 2), round(lng, 2)

    def search(rank_radius):
        rank, radius = rank_radius
        return _search("nearby", NEARBY_SEARCH_URL, {
            "includedPrimaryTypes": GROCERY_TYPES,
            "maxResultCount": 20,
            "rankPreference": rank,
            "locationRestriction": _circle(lat, lng, radius),
        }, cache=True)

    found = {}
    with ThreadPoolExecutor(max_workers=len(ROSTER_SEARCHES)) as pool:  # both searches at once
        for places in pool.map(search, ROSTER_SEARCHES):
            for place in places:
                found.setdefault(place["id"], place)
    return list(found.values())
