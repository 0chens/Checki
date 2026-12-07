"""Decide which Google Shopping sellers are real stores you can walk into.

1. The seller must have local inventory (Google tags its listings "Nearby, 2 mi"
   or "Also nearby", which only physical stores can report), or be a chain in
   the nearby-store roster (store_roster.py): Whole Foods or Target list their
   prices without a local inventory tag, yet have a branch near the user.
2. Delivery apps, marketplace sellers and shops that sell no groceries (the Apple
   Store, Best Buy, hardware and clothing stores) are dropped, even when tagged nearby.
3. A "Nearby, 2 mi" tag is trusted. "Also nearby" with no distance is often a
   chain with no branch in the area, and website-named sellers are unclear, so
   both need a branch near the user before they count: one in the nearby-store
   roster (store_roster.py, free), else a Google Places lookup by name.

Grocery stores, convenience stores, pharmacies and big-box stores all pass;
product search and the comparison page only show stores that pass.
"""

import logging
import re
from concurrent.futures import ThreadPoolExecutor

import httpx

from backend.app.services.store_roster import chain_of, find_branch
from integrations import google_places
from integrations.distance_matrix.estimate import haversine_miles
from store_adapters.retailer_apis.serpapi_client import SerpApiError, locate_store

logger = logging.getLogger(__name__)

# Google Places name lookups per search or comparison (each is saved for a day).
MAX_PLACES_LOOKUPS = 12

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

# Shops that sell no groceries: electronics, phone carriers, hardware, office supplies,
# clothes. They have local inventory, so without this "apple" lists iPhones from the Apple
# Store. Whole names where a word could also start a grocer's ("Apple Tree Market").
_NOT_GROCERY = re.compile(
    r"^apple(\s+store)?$|^insight$|\b(best\s?buy|micro\s?center|gamestop|b\s?&\s?h\s+photo|"
    r"verizon|at\s?&\s?t|t-?mobile|boost\s+mobile|cricket\s+wireless|staples|office\s?depot|"
    r"office\s?max|home\s?depot|lowe'?s|ace\s+hardware|true\s+value|harbor\s+freight|"
    r"dick'?s\s+sporting|foot\s?locker|nike|adidas|old\s+navy|gap|h\s?&\s?m|uniqlo|"
    r"ulta|sephora|ikea|wayfair|bed\s+bath)\b",
    re.IGNORECASE,
)

# Sellers named like a website, e.g. "lifestylesin360.com".
_WEBSITE_NAME = re.compile(r"\.[a-z]{2,6}$", re.IGNORECASE)


def is_online_service(name: str) -> bool:
    """Delivery app, online-only retailer, or marketplace seller."""
    return bool(_ONLINE_SERVICES.search(name) or _MARKETPLACE_SELLER.search(name))


def sells_no_groceries(name: str) -> bool:
    """Electronics, hardware, clothing and similar shops (see _NOT_GROCERY)."""
    return bool(_NOT_GROCERY.search(name.strip()))


def looks_like_website(name: str) -> bool:
    return bool(_WEBSITE_NAME.search(name.strip()))


def is_store_candidate(name: str, has_local_inventory: bool, chains=()) -> bool:
    """Could this seller be a brick-and-mortar store? (Rules 1 and 2.) ``chains`` is
    the nearby-store roster; a seller in it counts without a local inventory tag."""
    if is_online_service(name) or sells_no_groceries(name):
        return False
    return has_local_inventory or chain_of(name, chains) is not None


def needs_confirmation(name: str, shopping_distance: float | None) -> bool:
    """Must a branch near the user be found before this store counts? (Rule 3.)"""
    return shopping_distance is None or looks_like_website(name)


def new_store(name: str) -> dict:
    return {
        "name": name,
        "nearby": False,
        "confirmed": False,
        "distance": None,
        "distanceSource": None,
        "address": None,
        "branch": None,
        "rosterName": None,
        "inventory": {},
        "websiteCheck": None,
    }


def attach_branch(store: dict, branch: dict) -> None:
    """The store has this branch near the user: it counts, with the branch's address
    and its distance from the user's point. That replaces Google Shopping's "Nearby,
    2 mi", which is measured from the middle of the Shopping location and may be
    another branch, so the card's address and distance always agree."""
    store["branch"] = branch
    store["confirmed"] = True
    store["address"] = branch["address"]
    store["distance"] = branch["distance"]
    store["distanceSource"] = "google_maps"


def confirm_stores(stores, lat, lng, api_key, max_lookups, warnings, chains=(), resolve_all=False):
    """Find each store's branch near the user, which also confirms it's a real shop.

    1. Its entry in the nearby-store roster (``chains``), for free.
    2. Otherwise a Google Places name lookup (saved for a day), for stores that
       need confirming, or for every store when ``resolve_all`` (store website
       checks need each store's branch), at most MAX_PLACES_LOOKUPS.
    3. Without a Google Places key, a SerpApi Google Maps lookup (one credit each,
       saved 30 days) for stores that need confirming, at most ``max_lookups``.
    """
    if lat is None or lng is None:
        return
    for store in stores:
        chain = chain_of(store["name"], chains)
        if chain:
            store["rosterName"] = chain["name"]
            attach_branch(store, chain["branch"])

    pending = [
        store for store in stores
        if store["branch"] is None and (store["needsConfirmation"] or resolve_all)
    ]
    pending.sort(key=lambda store: -len(store["inventory"]))

    if google_places.is_configured():
        failed = []

        def lookup(store):
            try:
                return find_branch(store["name"], None, lat, lng, chains=[])
            except (RuntimeError, httpx.HTTPError) as error:
                logger.warning("Google Places lookup of %s failed: %s", store["name"], error)
                failed.append(store["name"])
                return None

        pending = pending[:MAX_PLACES_LOOKUPS]
        with ThreadPoolExecutor(max_workers=max(1, min(8, len(pending)))) as pool:
            branches = list(pool.map(lookup, pending))
        for store, branch in zip(pending, branches):
            if branch:
                attach_branch(store, branch)
        if failed:
            warnings.append(f"Couldn't find {len(failed)} store(s) on Google Maps, so they may be missing.")
        return

    for store in [store for store in pending if store["needsConfirmation"]][:max(0, max_lookups)]:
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


def physical_store_offers(offers, lat, lng, api_key, max_lookups, chains=()):
    """The listings from brick-and-mortar stores only, by the same rules the
    comparison uses. Listings keep their order; a distance found by a branch
    lookup is copied onto listings that had none."""
    stores = {}
    for offer in offers:
        store = stores.setdefault(offer["store"], new_store(offer["store"]))
        store["inventory"].setdefault(offer["title"], offer)
        if offer["nearby"]:
            store["nearby"] = True
        if offer["distance"] is not None and (
            store["distance"] is None or offer["distance"] < store["distance"]
        ):
            store["distance"] = offer["distance"]
            store["distanceSource"] = "google_shopping"

    candidates = [store for store in stores.values() if is_store_candidate(store["name"], store["nearby"], chains)]
    for store in candidates:
        store["needsConfirmation"] = needs_confirmation(store["name"], store["distance"])
    confirm_stores(candidates, lat, lng, api_key, max_lookups, warnings=[], chains=chains)

    physical = {
        store["name"]: store for store in candidates
        if store["confirmed"] or not store["needsConfirmation"]
    }
    return [
        {**offer, "distance": offer["distance"] if offer["distance"] is not None else physical[offer["store"]]["distance"]}
        for offer in offers
        if offer["store"] in physical
    ]
