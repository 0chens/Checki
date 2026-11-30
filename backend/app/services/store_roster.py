"""The grocery stores near the user, found by location instead of by Google Shopping.

Google Shopping only lists stores that send Google their prices, so on its own
it decides which stores Checki can show. The roster is found separately: Google
Places' grocery stores around the user's location (the nearest and the most
popular, see ``google_places.nearby_grocery_stores``), one entry per chain with
its nearest branch. Search and comparison use it to:

* confirm that a Google Shopping seller has a branch nearby, for free, instead
  of a SerpApi Google Maps lookup (1 search credit each);
* list the nearby stores Google Shopping has no prices for (Market Basket,
  Trader Joe's...), so they can be checked on their own website (store_checks).

A seller that isn't in the roster is looked up by name (``find_branch``). Both
lookups are saved in Checki's database (see ``integrations/google_places``).
"""

from __future__ import annotations

import logging

import httpx

from backend.app.services.store_map import locate_branch
from integrations import google_places
from integrations.distance_matrix.estimate import haversine_miles
from store_adapters.retailer_apis.serpapi_client import same_chain

logger = logging.getLogger(__name__)

# A name lookup can return another region's branch ("Hy-Vee" near Boston finds
# Iowa); farther than this from the user it doesn't count as nearby.
MAX_BRANCH_MILES = 15


def branch_from_place(place: dict, lat: float, lng: float) -> dict:
    """A store branch as search, the comparison and store checks use it."""
    return {
        "placeId": place["id"],
        "name": place["name"],
        "address": place["address"],
        "lat": place["lat"],
        "lng": place["lng"],
        "website": place["website"],
        "distance": round(haversine_miles(lat, lng, place["lat"], place["lng"]), 1),
    }


def nearby_chains(lat: float | None, lng: float | None, warnings: list[str] | None = None) -> list[dict]:
    """One entry per grocery chain near (lat, lng), nearest first: {"name", "branch"}
    with the chain's nearest branch. [] without coordinates or a Google Places key;
    a failed lookup adds to ``warnings`` and also returns []."""
    if lat is None or lng is None or not google_places.is_configured():
        return []
    try:
        places = google_places.nearby_grocery_stores(lat, lng)
    except (RuntimeError, httpx.HTTPError) as error:
        logger.warning("Nearby store roster lookup failed: %s", error)
        if warnings is not None:
            warnings.append("Couldn't load the grocery stores near you from Google Maps, so only Google Shopping's stores are shown.")
        return []

    chains: list[dict] = []
    for branch in sorted((branch_from_place(place, lat, lng) for place in places), key=lambda b: b["distance"]):
        if not any(same_chain(chain["name"], branch["name"]) for chain in chains):
            chains.append({"name": branch["name"], "branch": branch})
    return chains


def chain_of(store_name: str, chains: list[dict]) -> dict | None:
    """The roster entry for a store name ("Target" -> "Target Grocery"), if any."""
    return next((chain for chain in chains if same_chain(store_name, chain["name"])), None)


def find_branch(store_name: str, address: str | None, lat: float, lng: float, chains: list[dict]) -> dict | None:
    """This store's branch near the user: its roster entry, else a Google Places
    lookup by name (at ``address`` when known). None when Google Places finds no
    branch within MAX_BRANCH_MILES. Raises RuntimeError / httpx.HTTPError."""
    chain = chain_of(store_name, chains)
    if chain and (address is None or address == chain["branch"]["address"]):
        return chain["branch"]
    place = locate_branch(store_name, address, lat, lng)
    if place is None:
        return chain["branch"] if chain else None
    branch = branch_from_place(place, lat, lng)
    return branch if branch["distance"] <= MAX_BRANCH_MILES else None
