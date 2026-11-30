"""Turn a typed street address, or the browser's current position, into a Checki location.

A location gives Checki two things:

* the exact point, which the nearby-store roster and every distance are measured
  from (store_roster.py);
* a Google Shopping location (a SerpApi canonical name), which decides which
  listings Google tags "Nearby". The finest Google Shopping offers is a ZIP code,
  e.g. "02114,Massachusetts,United States".

A typed address is looked up with Google Places. The current position is looked
up with the Geocoding API when the Google key has it enabled; otherwise the ZIP
code of the nearest grocery store (from the roster, which is fetched anyway)
stands in for the user's own. Neither lookup is saved: it is one person's location.
"""

from __future__ import annotations

import logging
import re

import httpx

from backend.app.services.store_roster import nearby_chains
from integrations import google_places
from store_adapters.retailer_apis.serpapi_client import search_locations

logger = logging.getLogger(__name__)

# "100 Cambridge St Ste 2, Boston, MA 02114, USA" -> ("Boston", "02114")
_CITY_AND_ZIP = re.compile(r"([^,]+),\s*[A-Z]{2}\s+(\d{5})(?:-\d{4})?\b")


class LocationNotFound(LookupError):
    """No usable location. The message is shown to the user."""


def _shopping_location(postal_code: str | None, city: str | None, state: str | None) -> str:
    """The Google Shopping location for a ZIP code, else for the city (SerpApi Locations, free)."""
    if postal_code:
        for place in search_locations(postal_code):
            if place["countryCode"] == "US" and (place["canonicalName"] or "").startswith(f"{postal_code},"):
                return place["canonicalName"]
    if city:
        for place in search_locations(f"{city}, {state}" if state else city):
            if place["countryCode"] == "US" and place["canonicalName"]:
                return place["canonicalName"]
    raise LocationNotFound("Google Shopping has no location for that area.")


def from_address(text: str) -> dict:
    """{"canonicalName", "label", "lat", "lng"} for a typed street address."""
    found = google_places.find_address(text)
    if found is None or found["country"] not in (None, "US"):
        raise LocationNotFound("Couldn't find that address in the US.")
    label = ", ".join(part for part in (found["street"], found["city"]) if part) or found["address"]
    return {
        "canonicalName": _shopping_location(found["postalCode"], found["city"], found["state"]),
        "label": label,
        "lat": found["lat"],
        "lng": found["lng"],
    }


def from_position(lat: float, lng: float) -> dict:
    """{"canonicalName", "label", "lat", "lng"} for the browser's current position."""
    try:
        found = google_places.address_at(lat, lng)
    except httpx.HTTPError as error:
        logger.warning("Reverse geocoding failed: %s", error)
        found = None
    if found and found["country"] == "US":
        label = ", ".join(part for part in (found["street"], found["city"]) if part) or "Current location"
        return {
            "canonicalName": _shopping_location(found["postalCode"], found["city"], found["state"]),
            "label": label,
            "lat": lat,
            "lng": lng,
        }

    # No Geocoding API: the nearest grocery store's ZIP code is the user's area.
    for chain in nearby_chains(lat, lng):
        match = _CITY_AND_ZIP.search(chain["branch"]["address"] or "")
        if match:
            city, postal_code = match.group(1).strip(), match.group(2)
            return {
                "canonicalName": _shopping_location(postal_code, city, None),
                "label": f"Current location, {city}",
                "lat": lat,
                "lng": lng,
            }
    raise LocationNotFound("Couldn't tell which area you're in. Type your address instead.")
