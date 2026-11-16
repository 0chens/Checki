"""Store discovery, phone numbers and hours from the Google Places API (New)."""
import os

import httpx

URL = "https://places.googleapis.com/v1/places:searchNearby"
TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
FIELDS = ",".join([
    "places.id",
    "places.displayName",
    "places.formattedAddress",
    "places.location",
    "places.nationalPhoneNumber",
    "places.currentOpeningHours",
    "places.googleMapsUri",
])


def _api_key():
    key = os.environ.get("GOOGLE_PLACES_API_KEY")
    if not key:
        raise RuntimeError("Set GOOGLE_PLACES_API_KEY in .env")
    return key


def _post(url, body):
    resp = httpx.post(
        url,
        headers={"X-Goog-Api-Key": _api_key(), "X-Goog-FieldMask": FIELDS},
        json=body,
        timeout=10,
    )
    resp.raise_for_status()
    return [_store(place) for place in resp.json().get("places", [])]


def _store(place):
    hours = place.get("currentOpeningHours", {})
    return {
        "id": place["id"],
        "name": place["displayName"]["text"],
        "address": place.get("formattedAddress"),
        "lat": place["location"]["latitude"],
        "lng": place["location"]["longitude"],
        "phone": place.get("nationalPhoneNumber"),
        "openNow": hours.get("openNow"),
        "hours": hours.get("weekdayDescriptions", []),  # Monday first
        "mapsUrl": place.get("googleMapsUri"),
    }


def nearby_grocery_stores(lat, lng, radius=2000):
    """Up to 20 grocery stores within `radius` metres of (lat, lng), nearest first."""
    return _post(URL, {
        "includedTypes": ["grocery_store", "supermarket"],
        "maxResultCount": 20,
        "rankPreference": "DISTANCE",
        "locationRestriction": {
            "circle": {"center": {"latitude": lat, "longitude": lng}, "radius": radius}
        },
    })


def search_places(text, lat, lng, radius=50000):
    """Up to 10 places matching `text` (e.g. "Stop & Shop" or a name plus its
    address), preferring ones near (lat, lng). `radius` is in metres, 50 km at most."""
    return _post(TEXT_SEARCH_URL, {
        "textQuery": text,
        "pageSize": 10,
        "locationBias": {
            "circle": {"center": {"latitude": lat, "longitude": lng}, "radius": radius}
        },
    })
