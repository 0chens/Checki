"""Compare a whole grocery list across nearby brick-and-mortar stores.

For each list item we reuse the shopping search the user ran when adding it
(cached, so no extra credits), pick each store's closest-matching listing, then
hand the per-store inventories to ``compare_stores`` for totals and ranking.
Only physical stores are compared (see ``physical_stores``): online-only
sellers, delivery apps and marketplace sellers are left out.
"""

from concurrent.futures import ThreadPoolExecutor

from backend.app.services.catalog import fetch_offers
from backend.app.services.inventory import compare_stores
from backend.app.services.physical_stores import is_store_candidate, needs_confirmation
from integrations.distance_matrix.estimate import estimate_drive_minutes, haversine_miles
from store_adapters.matching.product_match import match_score, query_coverage
from store_adapters.retailer_apis.serpapi_client import SerpApiError, locate_store

# Below this title similarity a listing is treated as a different product.
MATCH_THRESHOLD = 0.6
# "Any brand" items: share of the search words a listing title must contain.
ANY_BRAND_COVERAGE = 0.6
# Listings this many times pricier than the picked product are usually cases/multipacks.
MAX_PRICE_RATIO = 3


def _matching_offers(item, offers):
    """(title score, offer) for every listing that counts as this list item."""
    scored = []
    for offer in offers:
        score = match_score(item.title, offer["title"])
        if score >= MATCH_THRESHOLD or (
            item.anyBrand and query_coverage(item.query, offer["title"]) >= ANY_BRAND_COVERAGE
        ):
            scored.append((score, offer))
    if not scored:
        return []

    reference = item.price
    if reference is None:
        prices = sorted(offer["price"] for _, offer in scored)
        reference = prices[len(prices) // 2]
    return [
        (score, offer) for score, offer in scored
        if score == 1.0 or offer["price"] <= reference * MAX_PRICE_RATIO
    ]


def _is_better(item, candidate, current):
    if current is None:
        return True
    (score, offer), (current_score, current_offer) = candidate, current
    if item.anyBrand:
        return offer["price"] < current_offer["price"]
    # Closest title wins; on a tie, the cheaper listing.
    return (score, -offer["price"]) > (current_score, -current_offer["price"])


def _new_store(name):
    return {
        "name": name,
        "nearby": False,
        "confirmed": False,
        "distance": None,
        "distanceSource": None,
        "address": None,
        "inventory": {},
    }


def _confirm_stores(stores, lat, lng, api_key, max_lookups, warnings):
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


def compare_list(items, location, lat, lng, api_key, sort_by="price", max_store_lookups=4):
    warnings = []

    queries = sorted({item.query for item in items})
    with ThreadPoolExecutor(max_workers=min(4, len(queries))) as pool:
        results = pool.map(lambda query: fetch_offers(query, location, api_key), queries)
        fetched = dict(zip(queries, results))

    stores = {}

    # Google only tags local inventory ("Nearby, 2 mi") for physical stores.
    for offers, _ in fetched.values():
        for offer in offers:
            store = stores.setdefault(offer["store"], _new_store(offer["store"]))
            if offer["nearby"]:
                store["nearby"] = True
            if offer["distance"] is not None and (
                store["distance"] is None or offer["distance"] < store["distance"]
            ):
                store["distance"] = offer["distance"]
                store["distanceSource"] = "google_shopping"

    candidates = {
        name: store for name, store in stores.items()
        if is_store_candidate(name, store["nearby"])
    }

    matched_anywhere = set()
    for item in items:
        offers, _ = fetched[item.query]
        best_by_store = {}
        for candidate in _matching_offers(item, offers):
            store_name = candidate[1]["store"]
            if _is_better(item, candidate, best_by_store.get(store_name)):
                best_by_store[store_name] = candidate
        if best_by_store:
            matched_anywhere.add(item.id)

        for store_name, (score, offer) in best_by_store.items():
            if store_name not in candidates:
                continue
            candidates[store_name]["inventory"][item.id] = {
                "price_cents": round(offer["price"] * 100),
                "availability": "in_stock",
                "title": offer["title"],
                "link": offer["link"],
                "unitPrice": offer["unitPrice"],
                "thumbnail": offer["thumbnail"],
                "match": "exact" if score == 1.0 else "similar",
            }

    stocked = [store for store in candidates.values() if store["inventory"]]
    for store in stocked:
        store["needsConfirmation"] = needs_confirmation(store["name"], store["distance"])
    _confirm_stores(stocked, lat, lng, api_key, max_store_lookups, warnings)
    physical = [store for store in stocked if store["confirmed"] or not store["needsConfirmation"]]

    carried = {item_id for store in physical for item_id in store["inventory"]}
    for item in items:
        if item.id in carried:
            continue
        if item.id in matched_anywhere:
            warnings.append(f'Only online sellers have "{item.title}", so no store below carries it.')
        else:
            warnings.append(f'No listings matched "{item.title}" in {location}.')

    store_list = [
        {
            "name": store["name"],
            "distance": store["distance"],
            "driveMinutes": (
                estimate_drive_minutes(store["distance"]) if store["distance"] is not None else None
            ),
            "inventory": store["inventory"],
        }
        for store in physical
    ]

    ranked = compare_stores(
        {item.id: item.quantity for item in items},
        store_list,
        max_price=None,
        max_distance=None,
        sort_by=sort_by,
        require_all=False,
    )

    return {
        "location": location,
        "itemsTotal": len(items),
        "fetchedAt": min(fetched_at for _, fetched_at in fetched.values()),
        "warnings": warnings,
        "stores": [
            {
                "name": result["name"],
                "total": round(result["price"], 2),
                "distance": result["distance"],
                "driveMinutes": result["driveMinutes"],
                "distanceSource": stores[result["name"]]["distanceSource"],
                "address": stores[result["name"]]["address"],
                "itemsFound": result["itemsFound"],
                "itemsTotal": result["itemsTotal"],
                "missing": result["missing"],
                "lines": [
                    {
                        "itemId": line["product"],
                        "title": line["title"],
                        "quantity": line["quantity"],
                        "price": line["price_cents"] / 100,
                        "lineTotal": line["line_cents"] / 100,
                        "match": line["match"],
                        "link": line["link"],
                        "unitPrice": line["unitPrice"],
                        "thumbnail": line["thumbnail"],
                    }
                    for line in result["lines"]
                ],
            }
            for result in ranked
        ],
    }
