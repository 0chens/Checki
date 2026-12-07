"""Compare a whole grocery list across nearby brick-and-mortar stores.

For each list item we reuse the shopping search the user ran when adding it
(saved, so no extra credits), pick each store's closest-matching listing, then
hand the per-store inventories to ``compare_stores`` for totals and ranking.
Only physical stores are compared (see ``physical_stores``): online-only
sellers, delivery apps and marketplace sellers are left out.

The stores come from two places: the Google Shopping sellers that pass the
physical-store rules, and the nearby-store roster from Google Places
(``store_roster``), which also confirms those sellers for free. Roster stores
Google Shopping has no prices for are returned as ``otherStores``.

A store whose own website was checked (``store_checks``) uses that branch's
price and stock from the website instead, picked with the same matching rules;
a checked roster store joins the ranking that way.
"""

from concurrent.futures import ThreadPoolExecutor

from backend.app.services.catalog import gather_offers
from backend.app.services.inventory import compare_stores
from backend.app.services.physical_stores import (
    attach_branch,
    confirm_stores,
    is_store_candidate,
    needs_confirmation,
    new_store,
)
from backend.app.services.store_checks import item_key, load_check
from backend.app.services.store_roster import nearby_chains
from integrations.distance_matrix.estimate import estimate_drive_minutes
from store_adapters.matching.grocery_terms import normalize_search
from store_adapters.matching.product_match import match_score, query_coverage

# Below this title similarity a listing is treated as a different product.
MATCH_THRESHOLD = 0.6
# "Any brand" items: share of the search words a listing title must contain.
ANY_BRAND_COVERAGE = 0.6
# Listings this many times pricier than the picked product are usually cases/multipacks.
MAX_PRICE_RATIO = 3


def _matching_offers(item, offers, searches=None):
    """(title score, offer) for every listing that counts as this list item.

    "Any brand" items match on their search words; ``searches`` adds other
    phrasings of them (a store check's). Listings without a price are kept.
    """
    searches = searches or [item.query]
    scored = []
    for offer in offers:
        score = match_score(item.title, offer["title"])
        if score >= MATCH_THRESHOLD or (
            item.anyBrand
            and max(query_coverage(search, offer["title"]) for search in searches) >= ANY_BRAND_COVERAGE
        ):
            scored.append((score, offer))
    if not scored:
        return []

    reference = item.price
    if reference is None:
        prices = sorted(offer["price"] for _, offer in scored if offer["price"] is not None)
        reference = prices[len(prices) // 2] if prices else None
    return [
        (score, offer) for score, offer in scored
        if score == 1.0 or reference is None or offer["price"] is None
        or offer["price"] <= reference * MAX_PRICE_RATIO
    ]


def _is_better(item, candidate, current):
    if current is None:
        return True
    (score, offer), (current_score, current_offer) = candidate, current
    if item.anyBrand:
        return offer["price"] < current_offer["price"]
    # Closest title wins; on a tie, the cheaper listing.
    return (score, -offer["price"]) > (current_score, -current_offer["price"])


def _apply_website_check(store, check, items):
    """Use the store's own website (a saved store check) for the items it checked:
    the best in-stock match replaces Google Shopping's listing, and an item whose
    matches are all out of stock at that branch stops counting as available."""
    out_of_stock, not_found, not_checked, checked_at = [], [], [], []
    for item in items:
        entry = check["items"].get(item_key(item))
        if entry is None:
            not_checked.append(item.id)  # not checked in the last 6 hours: keep Google Shopping's data
            continue
        checked_at.append(entry["checkedAt"])
        offers = [
            {
                "title": result["title"],
                "price": result["price"],
                "link": result["url"],
                "unitPrice": result["unit_price"],
                "stock": result["availability"],
            }
            for result in entry["results"]
        ]
        matches = _matching_offers(item, offers, entry["phrasings"])
        best = None
        for candidate in matches:
            offer = candidate[1]
            if offer["price"] is not None and offer["stock"] != "out_of_stock" and _is_better(item, candidate, best):
                best = candidate
        if best:
            score, offer = best
            google = store["inventory"].get(item.id)
            store["inventory"][item.id] = {
                "price_cents": round(offer["price"] * 100),
                "availability": "in_stock",
                "title": offer["title"],
                "link": offer["link"],
                "unitPrice": offer["unitPrice"],
                "thumbnail": google["thumbnail"] if google else None,
                "match": "exact" if score == 1.0 else "similar",
                "source": "store_website",
                "stock": offer["stock"],
            }
        elif any(offer["stock"] == "out_of_stock" for _, offer in matches):
            store["inventory"][item.id] = {"availability": "out_of_stock"}
            out_of_stock.append(item.id)
        else:
            not_found.append(item.id)  # the site's search missed it: keep Google Shopping's listing, if any

    store["websiteCheck"] = {
        "site": check["site"],
        "checkedAt": min(checked_at, default=check["checkedAt"]),
        "branchName": check.get("branchName"),
        "branchAddress": check.get("branchAddress"),
        "notes": check.get("notes"),
        "outOfStock": out_of_stock,
        "notFound": not_found,
        "notChecked": not_checked,
    }


def compare_list(items, location, lat, lng, api_key, sort_by="price", max_store_lookups=4, max_extra_searches=2):
    warnings = []

    queries = sorted({normalize_search(item.query) for item in items})
    with ThreadPoolExecutor(max_workers=min(6, len(queries)) + 1) as pool:
        # The grocery stores near the user, whatever Google Shopping knows about them,
        # fetched alongside the searches (it doesn't depend on them).
        roster = pool.submit(nearby_chains, lat, lng, warnings)
        results = pool.map(lambda query: gather_offers(query, location, api_key, max_extra_searches), queries)
        fetched = dict(zip(queries, results))
        chains = roster.result()

    stores = {}

    # Google only tags local inventory ("Nearby, 2 mi") for physical stores.
    for found in fetched.values():
        for offer in found.offers:
            store = stores.setdefault(offer["store"], new_store(offer["store"]))
            if offer["nearby"]:
                store["nearby"] = True
            if offer["distance"] is not None and (
                store["distance"] is None or offer["distance"] < store["distance"]
            ):
                store["distance"] = offer["distance"]
                store["distanceSource"] = "google_shopping"

    candidates = {
        name: store for name, store in stores.items()
        if is_store_candidate(name, store["nearby"], chains)
    }

    matched_anywhere = set()
    for item in items:
        best_by_store = {}
        for candidate in _matching_offers(item, fetched[normalize_search(item.query)].offers):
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
                "source": "google_shopping",
                "stock": None,
            }

    stocked = [store for store in candidates.values() if store["inventory"]]
    for store in stocked:
        store["needsConfirmation"] = needs_confirmation(store["name"], store["distance"])
    # Every store gets its branch near the user (Google Places, saved a day), not only the
    # ones store checks need: Google Shopping's "Nearby, 2 mi" is measured from the middle
    # of the Shopping location and names no branch, so the trip plan could route to a
    # farther one ("Stop & Shop" 2.5 mi away in South Boston with one 0.9 mi away).
    confirm_stores(stocked, lat, lng, api_key, max_store_lookups, warnings, chains=chains, resolve_all=True)
    physical = [store for store in stocked if store["confirmed"] or not store["needsConfirmation"]]

    # Roster stores with no Google Shopping listings: priced only by a website check.
    claimed = {store["rosterName"] for store in physical if store["rosterName"]}
    claimed_places = {store["branch"]["placeId"] for store in physical if store["branch"]}
    roster_only = []
    for chain in chains:
        if chain["name"] not in claimed and chain["branch"]["placeId"] not in claimed_places:
            store = new_store(chain["name"])
            store["rosterName"] = chain["name"]
            attach_branch(store, chain["branch"])
            roster_only.append(store)

    # Stores checked on their own website (store_checks): that branch's price and stock.
    for store in physical + roster_only:
        check = load_check(store["branch"]["placeId"]) if store["branch"] else None
        if check:
            _apply_website_check(store, check, items)

    # A roster store joins the ranking once its website shows something in stock; until
    # then (unchecked, or nothing found) it's listed with the other nearby stores.
    def in_stock(store):
        return any(line["availability"] == "in_stock" for line in store["inventory"].values())

    unpriced = [store for store in roster_only if not in_stock(store)]
    physical += [store for store in roster_only if in_stock(store)]
    by_name = {store["name"]: store for store in physical}
    other_stores = [
        {
            "name": store["name"],
            "address": store["address"],
            "distance": store["distance"],
            "website": store["branch"]["website"],
            "placeId": store["branch"]["placeId"],
            "websiteCheck": store["websiteCheck"],
        }
        for store in unpriced
    ]

    def availability_of(availability):
        return {
            item_id for store in physical + unpriced for item_id, line in store["inventory"].items()
            if line["availability"] == availability
        }

    carried = availability_of("in_stock")
    out_of_stock = availability_of("out_of_stock")
    for item in items:
        if item.id in carried:
            continue
        if item.id in out_of_stock:
            warnings.append(f'"{item.title}" is out of stock at the stores whose websites were checked.')
        elif item.id in matched_anywhere:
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

    def branch_field(name, field):
        branch = by_name[name]["branch"]
        return branch[field] if branch else None

    return {
        "location": location,
        "itemsTotal": len(items),
        "fetchedAt": min(found.fetched_at for found in fetched.values()),
        "warnings": warnings,
        "stores": [
            {
                "name": result["name"],
                "total": round(result["price"], 2),
                "distance": result["distance"],
                "driveMinutes": result["driveMinutes"],
                "distanceSource": by_name[result["name"]]["distanceSource"],
                "address": by_name[result["name"]]["address"],
                "website": branch_field(result["name"], "website"),
                "placeId": branch_field(result["name"], "placeId"),
                "lat": branch_field(result["name"], "lat"),
                "lng": branch_field(result["name"], "lng"),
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
                        "source": line["source"],
                        "stock": line["stock"],
                    }
                    for line in result["lines"]
                ],
                "websiteCheck": by_name[result["name"]]["websiteCheck"],
            }
            for result in ranked
        ],
        "otherStores": other_stores,
    }
