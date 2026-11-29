import httpx
from fastapi import APIRouter, HTTPException, Query

from backend.app.core.config import get_settings
from backend.app.schemas.grocery import (
    CompareRequest,
    CompareResponse,
    Location,
    SearchResponse,
    TripPlan,
    TripPlanRequest,
)
from backend.app.schemas.stores import LocatedStore, LocateStores, Travel, TravelRequest
from backend.app.services.catalog import search_products
from backend.app.services.comparison import compare_list
from backend.app.services.store_map import locate_stores
from backend.app.services.trip_planner import plan_trip
from integrations.distance_matrix import travel_times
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
    return {"ok": True, "serpapiConfigured": bool(get_settings().serpapi_api_key)}


@router.get("/locations", response_model=list[Location])
def locations(q: str = Query(min_length=2, max_length=80)):
    """Location autocomplete (SerpApi Locations API, no credits used)."""
    try:
        places = search_locations(q)
    except SerpApiError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None
    return [place for place in places if place["canonicalName"]]


@router.get("/products/search", response_model=SearchResponse)
def product_search(
    q: str = Query(min_length=2, max_length=200),
    location: str | None = Query(default=None, max_length=200),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
):
    """Live Google Shopping results from physical stores, grouped by product.

    1 credit unless cached, plus up to SERPAPI_MAX_STORE_LOOKUPS Google Maps
    lookups (cached 30 days) to confirm stores, the same check the comparison uses.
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
        )
    except SerpApiError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None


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
