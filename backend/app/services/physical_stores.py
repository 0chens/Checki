"""Decide which Google Shopping sellers are real stores you can walk into.

1. The seller must have local inventory: Google tags its listings "Nearby, 2 mi"
   or "Also nearby", which only physical stores can report.
2. Delivery apps and marketplace sellers are dropped, even when tagged nearby.
3. A "Nearby, 2 mi" tag is trusted. "Also nearby" with no distance is often a
   chain with no branch in the area, and website-named sellers are unclear, so
   both need a Google Maps lookup that finds a real shop before they count.

Grocery stores, convenience stores, pharmacies and big-box stores all pass;
product search and the comparison page only show stores that pass.
"""

import re

from integrations.distance_matrix.estimate import haversine_miles
from store_adapters.retailer_apis.serpapi_client import SerpApiError, locate_store

# Delivery apps and online-only retailers. Some get a "Nearby" tag because a
# local store fulfils the order, but you can't shop at them in person.
_ONLINE_SERVICES = re.compile(
    r"\b(instacart|uber\s?eats|doordash|go\s?puff|shipt|postmates|grubhub|mercato|"
    r"quicklly|fresh\s?direct|peapod|amazon|ebay|etsy|boxed|thrive\s?market|weee|"
    r"misfits\s?market|imperfect\s?foods|hungryroot|good\s?eggs|farmstead|milkman)\b",
    re.IGNORECASE,
)

# Third-party marketplace sellers, e.g. "Walmart - Atmada Nutrition".
_MARKETPLACE_SELLER = re.compile(
    r"^(walmart|amazon|ebay|target|kroger)\s+-\s+|\bseller\b",
    re.IGNORECASE,
)

# Sellers named like a website, e.g. "lifestylesin360.com".
_WEBSITE_NAME = re.compile(r"\.[a-z]{2,6}$", re.IGNORECASE)


def is_online_service(name: str) -> bool:
    """Delivery app, online-only retailer, or marketplace seller."""
    return bool(_ONLINE_SERVICES.search(name) or _MARKETPLACE_SELLER.search(name))


def looks_like_website(name: str) -> bool:
    return bool(_WEBSITE_NAME.search(name.strip()))


def is_store_candidate(name: str, has_local_inventory: bool) -> bool:
    """Could this seller be a brick-and-mortar store? (Rules 1 and 2.)"""
    return has_local_inventory and not is_online_service(name)


def needs_confirmation(name: str, shopping_distance: float | None) -> bool:
    """Must a Google Maps lookup find this store before it counts? (Rule 3.)"""
    return shopping_distance is None or looks_like_website(name)


def confirm_stores(stores, lat, lng, api_key, max_lookups, warnings):
    """Google Maps lookups (one credit each, cached 30 days) for stores that need
    confirming, most useful first. Fills in the address and any missing distance."""
    if lat is None or lng is None or max_lookups <= 0:
        return
    pending = [store for store in stores if store["needsConfirmation"]]
    pending.sort(key=lambda store: -len(store["inventory"]))
    for store in pending[:max_lookups]:
        try:
            place = locate_store(store["name"], lat, lng, api_key)
        except SerpApiError as error:
            warnings.append(f"Store location lookup stopped: {error}")
            return
        if not place:
            continue
        store["confirmed"] = True
        store["address"] = place["address"]
        if store["distance"] is None:
            store["distance"] = round(haversine_miles(lat, lng, place["lat"], place["lng"]), 1)
            store["distanceSource"] = "google_maps"


def physical_store_offers(offers, lat, lng, api_key, max_lookups):
    """The listings from brick-and-mortar stores only, by the same rules the
    comparison uses. Listings keep their order; a distance found by the Google
    Maps lookup is copied onto listings that had none."""
    stores = {}
    for offer in offers:
        store = stores.setdefault(offer["store"], {
            "name": offer["store"],
            "nearby": False,
            "confirmed": False,
            "distance": None,
            "distanceSource": None,
            "address": None,
            "inventory": [],
        })
        store["inventory"].append(offer)
        if offer["nearby"]:
            store["nearby"] = True
        if offer["distance"] is not None and (
            store["distance"] is None or offer["distance"] < store["distance"]
        ):
            store["distance"] = offer["distance"]
            store["distanceSource"] = "google_shopping"

    candidates = [store for store in stores.values() if is_store_candidate(store["name"], store["nearby"])]
    for store in candidates:
        store["needsConfirmation"] = needs_confirmation(store["name"], store["distance"])
    confirm_stores(candidates, lat, lng, api_key, max_lookups, warnings=[])

    physical = {
        store["name"]: store for store in candidates
        if store["confirmed"] or not store["needsConfirmation"]
    }
    return [
        {**offer, "distance": offer["distance"] if offer["distance"] is not None else physical[offer["store"]]["distance"]}
        for offer in offers
        if offer["store"] in physical
    ]
