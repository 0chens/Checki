"""Put the compared stores on the map.

The comparison names stores ("Stop & Shop", "7-Eleven") but has no map position
for them, so each one is looked up with Google Places: by its address when the
comparison found one, otherwise the branch nearest the search location. The map
then shows exactly the stores the compare page shows.
"""

from concurrent.futures import ThreadPoolExecutor

from integrations.distance_matrix.estimate import haversine_miles
from integrations.google_places import search_places
from store_adapters.retailer_apis.serpapi_client import same_chain, store_search_name


def locate_branch(store_name, address, lat, lng, *, cache=True):
    """The compared store's branch from Google Places: the one at `address` when
    the comparison found it, otherwise the one nearest (lat, lng). None if no match.

    ``cache`` reuses a lookup saved in the last ``PLACES_CACHE_HOURS``; the map
    turns it off because it shows whether the store is open now.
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
