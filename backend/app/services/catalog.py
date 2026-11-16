"""Product search: live Google Shopping listings grouped into products.

Only listings from brick-and-mortar stores are shown (see ``physical_stores``),
so search and the comparison agree on which stores count.
"""

from backend.app.services.physical_stores import physical_store_offers
from store_adapters.matching.product_match import product_key
from store_adapters.retailer_apis.serpapi_client import normalize_offer, search_shopping


def fetch_offers(query: str, location: str, api_key: str):
    """All priced store offers for a search. Returns (offers, fetched_at)."""
    raw, fetched_at = search_shopping(query, location, api_key)
    offers = [offer for offer in map(normalize_offer, raw) if offer]
    return offers, fetched_at


def search_products(
    query: str,
    location: str,
    lat: float | None,
    lng: float | None,
    api_key: str,
    max_store_lookups: int = 4,
) -> dict:
    """Group physical-store listings that share a title so each product appears
    once, with the price range and the stores that sell it."""
    offers, fetched_at = fetch_offers(query, location, api_key)
    offers = physical_store_offers(offers, lat, lng, api_key, max_store_lookups)

    products: dict[str, dict] = {}  # insertion order keeps Google's ranking
    for offer in offers:
        key = product_key(offer["title"])
        product = products.get(key)
        if product is None:
            product = products[key] = {
                "id": key,
                "title": offer["title"],
                "thumbnail": offer["thumbnail"],
                "rating": offer["rating"],
                "reviews": offer["reviews"],
                "offers": [],
            }
        product["offers"].append(offer)
        if not product["thumbnail"]:
            product["thumbnail"] = offer["thumbnail"]

    results = []
    for product in products.values():
        product_offers = sorted(product["offers"], key=lambda o: o["price"])
        prices = [o["price"] for o in product_offers]
        results.append({
            **product,
            "offers": product_offers,
            "minPrice": prices[0],
            "maxPrice": prices[-1],
            "storeCount": len({o["store"] for o in product_offers}),
            "nearby": any(o["nearby"] for o in product_offers),
        })

    return {
        "query": query,
        "location": location,
        "fetchedAt": fetched_at,
        "products": results,
    }
