"""Find a compared store's branch with Google Places.

The comparison names stores ("Stop & Shop", "7-Eleven") but doesn't always have a
position for them, so each one is looked up: by its address when the comparison
found one, otherwise the branch nearest the search location. The store roster
uses this for branch lookups, and the trip plan's map for stops it can't place.
"""

from concurrent.futures import ThreadPoolExecutor

from integrations.distance_matrix.estimate import haversine_miles
from integrations.google_places import search_places
from store_adapters.retailer_apis.serpapi_client import same_chain, store_search_name


def locate_branch(store_name, address, lat, lng, *, cache=True):
    """The compared store's branch from Google Places: the one at `address` when
    the comparison found it, otherwise the one nearest (lat, lng). None if no match.

    ``cache`` reuses a lookup saved in the last ``PLACES_CACHE_HOURS``;
    ``locate_stores`` turns it off (the removed store map showed opening hours).
    """
    name = store_search_name(store_name)
    query = f"{name}, {address}" if address else name
    matches = [place for place in search_places(query, lat, lng, cache=cache) if same_chain(name, place["name"])]
    if not matches:
        return None
    return min(matches, key=lambda place: haversine_miles(lat, lng, place["lat"], place["lng"]))


def locate_stores(stores, lat, lng):
    """[{"storeName", "place"}] in the same order as `stores`; place is None when
    Google Places has no matching branch."""
    with ThreadPoolExecutor(max_workers=min(8, len(stores))) as pool:
        places = list(pool.map(lambda store: locate_branch(store.name, store.address, lat, lng, cache=False), stores))
    return [{"storeName": store.name, "place": place} for store, place in zip(stores, places)]
