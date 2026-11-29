import httpx
from fastapi import APIRouter, HTTPException, Query

from backend.app.core.config import get_settings
from backend.app.schemas.grocery import (
    CompareRequest,
    CompareResponse,
    Location,
    SearchResponse,
    StoreCheckJob,
    StoreCheckRequest,
)
from backend.app.schemas.stores import LocatedStore, LocateStores, Travel, TravelRequest
from backend.app.services import store_checks, store_refresher
from backend.app.services.catalog import search_products
from backend.app.services.comparison import compare_list
from backend.app.services.store_map import locate_stores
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
    return {
        "ok": True,
        "serpapiConfigured": bool(get_settings().serpapi_api_key),
        "storeChecksConfigured": store_checks.is_configured(),
        "storeRefresh": store_refresher.status(),
    }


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
        result = compare_list(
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
    # Check the best stores' own websites in the background, and show checks already running.
    store_refresher.after_comparison(result["stores"], request.items, lat, lng)
    return result


@router.post("/store-checks", response_model=StoreCheckJob, status_code=202)
def start_store_check(request: StoreCheckRequest):
    """Check one store's own website for the list (Browser Use, a few minutes, costs credits).

    Runs in the background: poll GET /api/store-checks/{id}, then fetch /api/compare
    again, which uses the website's price and stock for that store for 6 hours.
    """
    if not store_checks.is_configured():
        raise HTTPException(
            status_code=503,
            detail="Store website checks need BROWSER_USE_API_KEY and GOOGLE_PLACES_API_KEY in the .env file.",
        )
    job = store_checks.start_check(request.storeName, request.address, request.lat, request.lng, request.items)
    # Keep this store's prices fresh from now on.
    store_refresher.record_manual_check(request.storeName, request.address, request.lat, request.lng, request.items)
    return vars(job)


@router.get("/store-checks/{job_id}", response_model=StoreCheckJob)
def store_check_status(job_id: str):
    job = store_checks.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="That store check is gone; the server may have restarted.")
    return vars(job)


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
