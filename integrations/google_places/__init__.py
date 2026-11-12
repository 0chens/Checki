"""Store discovery, phone numbers and hours from the Google Places API (New)."""
import os

import httpx

URL = "https://places.googleapis.com/v1/places:searchNearby"
FIELDS = ",".join([
    "places.id",
    "places.displayName",
    "places.formattedAddress",
    "places.location",
    "places.nationalPhoneNumber",
    "places.currentOpeningHours",
    "places.googleMapsUri",
])


def nearby_grocery_stores(lat, lng, radius=2000):
    """Up to 20 grocery stores within `radius` metres of (lat, lng), nearest first."""
    key = os.environ.get("GOOGLE_PLACES_API_KEY")
    if not key:
        raise RuntimeError("Set GOOGLE_PLACES_API_KEY in .env")

    resp = httpx.post(
        URL,
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS},
        json={
            "includedTypes": ["grocery_store", "supermarket"],
            "maxResultCount": 20,
            "rankPreference": "DISTANCE",
            "locationRestriction": {
                "circle": {"center": {"latitude": lat, "longitude": lng}, "radius": radius}
            },
        },
        timeout=10,
    )
    resp.raise_for_status()

    stores = []
    for place in resp.json().get("places", []):
        hours = place.get("currentOpeningHours", {})
        stores.append({
            "id": place["id"],
            "name": place["displayName"]["text"],
            "address": place.get("formattedAddress"),
            "lat": place["location"]["latitude"],
            "lng": place["location"]["longitude"],
            "phone": place.get("nationalPhoneNumber"),
            "open_now": hours.get("openNow"),
            "hours": hours.get("weekdayDescriptions", []),  # Monday first
            "maps_url": place.get("googleMapsUri"),
        })
    return stores
