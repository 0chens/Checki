import httpx
from fastapi import APIRouter, HTTPException, Query

import storage
from backend.app.core.config import get_settings
from backend.app.schemas.grocery import (
    CompareRequest,
    CompareResponse,
    Location,
    ResolvedLocation,
    SearchResponse,
    StoreCheckJob,
    StoreCheckRequest,
    TripPlan,
    TripPlanRequest,
)
from backend.app.schemas.stores import LocatedStore, LocateStores, Travel, TravelRequest, TripRoute, TripRouteRequest
from backend.app.services import store_checks
from backend.app.services.catalog import search_products
from backend.app.services.comparison import compare_list
from backend.app.services.store_map import locate_stores
from backend.app.services.trip_planner import plan_trip
from backend.app.services.user_location import LocationNotFound, from_address, from_position
from integrations import google_places
from integrations.distance_matrix import travel_times
from integrations.google_routes import NoRoute, trip_route
from store_adapters.retailer_apis.serpapi_client import SerpApiError, search_locations

router = APIRouter(prefix="/api")


def _require_api_key() -> str:
    key = get_settings().serpapi_api_key
    if not key:
        raise HTTPException(
            status_code=503,
            detail="SERPAPI_API_KEY is not set. Add it to the .env file in the repo root.",
        )
    return key


def _coordinates(location: str, lat: float | None, lng: float | None):
    """The point to find stores around. Without one, only the default city has a known centre."""
    settings = get_settings()
    if lat is not None and lng is not None:
        return lat, lng
    if location == settings.default_location:
        return settings.default_lat, settings.default_lng
    return None, None


@router.get("/health")
def health():
    return {
        "ok": True,
        "serpapiConfigured": bool(get_settings().serpapi_api_key),
        "placesConfigured": google_places.is_configured(),
        "storeChecksConfigured": store_checks.is_configured(),
    }


@router.get("/usage")
def usage(days: int = Query(default=30, ge=1, le=90)):
    """Requests to each paid service over the last `days`: how many went out live and
    how many the database answered instead (see storage/__init__.py)."""
    return {"days": days, "calls": storage.usage(days)}


@router.get("/locations", response_model=list[Location])
def locations(q: str = Query(min_length=2, max_length=80)):
    """Location autocomplete (SerpApi Locations API, no credits used)."""
    try:
        places = search_locations(q)
    except SerpApiError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None
    return [place for place in places if place["canonicalName"]]


def _resolve(lookup, *args):
    if not google_places.is_configured():
        raise HTTPException(status_code=503, detail="Address lookups need GOOGLE_PLACES_API_KEY in the .env file.")
    try:
        return lookup(*args)
    except LocationNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except SerpApiError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None
    except httpx.HTTPStatusError as error:
        raise HTTPException(status_code=502, detail=f"Google API error: {error.response.text}") from None
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Couldn't reach Google Maps.") from None


@router.get("/locations/address", response_model=ResolvedLocation)
def location_from_address(q: str = Query(min_length=4, max_length=200)):
    """A typed street address: its exact point, and its ZIP code's Google Shopping location."""
    return _resolve(from_address, q.strip())


@router.get("/locations/here", response_model=ResolvedLocation)
def location_here(lat: float = Query(ge=-90, le=90), lng: float = Query(ge=-180, le=180)):
    """The browser's current position: that exact point, and the Google Shopping
    location of its ZIP code (see services/user_location.py)."""
    return _resolve(from_position, lat, lng)


@router.get("/products/search", response_model=SearchResponse)
def product_search(
    q: str = Query(min_length=2, max_length=200),
    location: str | None = Query(default=None, max_length=200),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
):
    """Live Google Shopping results from physical stores, grouped by product.

    1 credit unless saved in the last 24 hours, plus up to SERPAPI_MAX_EXTRA_SEARCHES
    follow-up searches when few nearby stores have it. Stores are confirmed with the
    Google Places nearby-store roster, the same check the comparison uses.
    """
    api_key = _require_api_key()
    settings = get_settings()
    location = location or settings.default_location
    lat, lng = _coordinates(location, lat, lng)
    try:
        return search_products(
            q.strip(),
            location,
            lat,
            lng,
            api_key,
            max_store_lookups=settings.max_store_lookups,
            max_extra_searches=settings.max_extra_searches,
        )
    except SerpApiError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None


@router.post("/compare", response_model=CompareResponse)
def compare(request: CompareRequest):
    """Price the whole grocery list at every store that carries any of it."""
    api_key = _require_api_key()
    settings = get_settings()
    location = request.location or settings.default_location
    lat, lng = _coordinates(location, request.lat, request.lng)
    try:
        return compare_list(
            request.items,
            location,
            lat,
            lng,
            api_key,
            sort_by=request.sortBy,
            max_store_lookups=settings.max_store_lookups,
            max_extra_searches=settings.max_extra_searches,
        )
    except SerpApiError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None


@router.post("/store-checks", response_model=StoreCheckJob, status_code=202)
def start_store_check(request: StoreCheckRequest):
    """Check one store's own website for the list (Browser Use, a few minutes, costs credits).

    Items that branch was checked for in the last 6 hours are reused, not searched
    again; when that covers the whole list the job comes back already done. Otherwise
    it runs in the background: poll GET /api/store-checks/{id}, then fetch /api/compare
    again, which uses the website's price and stock for that store for 6 hours.
    """
    if not store_checks.is_configured():
        raise HTTPException(
            status_code=503,
            detail="Store website checks need BROWSER_USE_API_KEY and GOOGLE_PLACES_API_KEY in the .env file.",
        )
    job = store_checks.start_check(request.storeName, request.address, request.lat, request.lng, request.items)
    return vars(job)


@router.get("/store-checks/{job_id}", response_model=StoreCheckJob)
def store_check_status(job_id: str):
    job = store_checks.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="That store check is gone; the server may have restarted.")
    return vars(job)
@router.post("/trip-plan", response_model=TripPlan)
def trip_plan(request: TripPlanRequest):
    """Split the list across up to `maxStops` of the compared stores for the lowest total,
    counting distance. Uses only the stores sent, so it costs no credits."""
    plan = plan_trip(
        [store.model_dump() for store in request.stores],
        [item.model_dump() for item in request.items],
        max_stops=request.maxStops,
        mile_cost=request.mileCost,
    )
    if plan is None:
        raise HTTPException(status_code=422, detail="None of these stores sells anything on your list.")
    return plan


@router.post("/stores/locate", response_model=list[LocatedStore])
def locate_compared_stores(request: LocateStores):
    """Find each compared store's branch with Google Places, so the map shows the compare page's stores."""
    try:
        return locate_stores(request.stores, request.lat, request.lng)
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except httpx.HTTPStatusError as error:
        raise HTTPException(status_code=502, detail=f"Google API error: {error.response.text}") from None


@router.post("/trip-route", response_model=TripRoute)
def route_for_trip(request: TripRouteRequest):
    """The round trip from `origin` through every stop and back, with Google picking the
    stops' order (Google Routes API, one request)."""
    try:
        return trip_route(
            (request.origin.lat, request.origin.lng),
            [(point.lat, point.lng) for point in request.stops],
            request.mode,
        )
    except NoRoute as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except httpx.HTTPStatusError as error:
        raise HTTPException(status_code=502, detail=f"Google API error: {error.response.text}") from None


@router.post("/travel", response_model=list[Travel | None])
def travel(request: TravelRequest):
    """Travel time and distance from `origin` to each destination (Google Routes API)."""
    try:
        return travel_times(
            (request.origin.lat, request.origin.lng),
            [(point.lat, point.lng) for point in request.destinations],
            request.mode,
        )
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except httpx.HTTPStatusError as error:
        raise HTTPException(status_code=502, detail=f"Google API error: {error.response.text}") from None
