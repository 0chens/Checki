"""Product search: live Google Shopping listings grouped into products.

Only listings from brick-and-mortar stores are shown (see ``physical_stores``),
so search and the comparison agree on which stores count.

When a search finds listings at fewer than MIN_LOCAL_STORES nearby stores,
``gather_offers`` runs follow-up searches, each only while the results are still
thin and at most ``max_extra_searches`` of them (1 SerpApi credit each unless saved):

1. the same words with Google's "Nearby" filter, which returns only listings in
   stock at stores near the location (for "milk" in Boston: 4 stores instead of 1);
2. another phrasing of the search: the grocery dictionary's ("bananas" ->
   "banana", "2% milk" -> "reduced fat milk"), or Claude's when the dictionary
   has none (saved in the database, so each search is asked about once).

The comparison gathers each list item's offers the same way, from the same saved
answers, so it prices the products the search showed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from backend.app.services.physical_stores import is_store_candidate, physical_store_offers
from backend.app.services.store_roster import nearby_chains
from store_adapters.matching.grocery_terms import normalize_search
from store_adapters.matching.product_match import product_key
from store_adapters.retailer_apis.serpapi_client import SerpApiError, normalize_offer, search_shopping

logger = logging.getLogger(__name__)

# Fewer nearby stores than this with listings, and the search tries again.
MIN_LOCAL_STORES = 3
PHRASINGS_TO_TRY = 2


@dataclass
class Offers:
    """Every priced store offer found for one search."""

    query: str  # the search as sent to Google Shopping
    offers: list[dict] = field(default_factory=list)
    fetched_at: float = 0.0  # when the oldest answer used was fetched
    nearby_search: bool = False  # the "Nearby" filter search was added
    also_searched: list[str] = field(default_factory=list)  # other phrasings searched


def _local_store_count(offers: list[dict]) -> int:
    """Sellers that could be a store near the user (no lookups; the cheap first test)."""
    return len({offer["store"] for offer in offers if is_store_candidate(offer["store"], offer["nearby"])})


def _other_phrasings(query: str) -> list[str]:
    """Other ways to word the search: the dictionary's, else Claude's (saved), else none."""
    try:
        # Imported here so the API still starts before anthropic is installed.
        from store_adapters.browser_agent.query_variants import QueryVariantError, similar_queries
    except ImportError:
        from store_adapters.matching.grocery_terms import alternative_searches
        return alternative_searches(query, PHRASINGS_TO_TRY)
    try:
        return similar_queries(query, PHRASINGS_TO_TRY)[1:]
    except QueryVariantError as error:
        logger.info("No other phrasings for %r: %s", query, error)
        return []


def gather_offers(query: str, location: str, api_key: str, max_extra_searches: int = 2) -> Offers:
    """All priced store offers for a search, with follow-up searches when few
    nearby stores have it (see the module docstring)."""
    page = search_shopping(normalize_search(query), location, api_key)
    result = Offers(query=page.query, fetched_at=page.fetched_at)
    seen: set[tuple] = set()

    def add(listings, fetched_at):
        for offer in filter(None, map(normalize_offer, listings)):
            key = (offer["title"], offer["store"], offer["price"])
            if key not in seen:
                seen.add(key)
                result.offers.append(offer)
        result.fetched_at = min(result.fetched_at, fetched_at)

    add(page.listings, page.fetched_at)
    budget = max_extra_searches

    def thin():
        return budget > 0 and _local_store_count(result.offers) < MIN_LOCAL_STORES

    try:
        if thin() and page.nearby_filter:
            nearby = search_shopping(
                page.nearby_filter["q"], location, api_key, shoprs=page.nearby_filter["shoprs"]
            )
            add(nearby.listings, nearby.fetched_at)
            result.nearby_search = True
            budget -= 1
        if thin():
            for phrasing in _other_phrasings(result.query):
                if not thin():
                    break
                other = search_shopping(phrasing, location, api_key)
                add(other.listings, other.fetched_at)
                result.also_searched.append(other.query)
                budget -= 1
    except SerpApiError as error:
        # The first search worked; show what it found rather than failing.
        logger.warning("Follow-up search for %r stopped: %s", result.query, error)
    return result


def search_products(
    query: str,
    location: str,
    lat: float | None,
    lng: float | None,
    api_key: str,
    max_store_lookups: int = 4,
    max_extra_searches: int = 2,
) -> dict:
    """Group physical-store listings that share a title so each product appears
    once, with the price range and the stores that sell it."""
    found = gather_offers(query, location, api_key, max_extra_searches)
    chains = nearby_chains(lat, lng)
    offers = physical_store_offers(found.offers, lat, lng, api_key, max_store_lookups, chains)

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
        "query": found.query,
        "location": location,
        "fetchedAt": found.fetched_at,
        "products": results,
        "nearbySearch": found.nearby_search,
        "alsoSearched": found.also_searched,
    }
