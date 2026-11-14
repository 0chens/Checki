import httpx
from fastapi import APIRouter, HTTPException, Query

from backend.app.core.config import get_settings
from backend.app.schemas.grocery import (
    CompareRequest,
    CompareResponse,
    Location,
    SearchResponse,
)
from backend.app.schemas.stores import NearbyStore, StoreSearch
from backend.app.services.catalog import search_products
from backend.app.services.comparison import compare_list
from integrations.distance_matrix import travel_times
from integrations.google_places import nearby_grocery_stores
from store_adapters.retailer_apis.kroger import KrogerClient, KrogerError
from store_adapters.retailer_apis.kroger import Product as KrogerProduct
from store_adapters.retailer_apis.serpapi_client import SerpApiError, search_locations

router = APIRouter(prefix="/api")
kroger = KrogerClient()


def _require_api_key() -> str:
    key = get_settings().serpapi_api_key
    if not key:
        raise HTTPException(
            status_code=503,
            detail="SERPAPI_API_KEY is not set. Add it to the .env file in the repo root.",
        )
    return key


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
):
    """Live Google Shopping results grouped by product (1 credit unless cached)."""
    api_key = _require_api_key()
    try:
        return search_products(q.strip(), location or get_settings().default_location, api_key)
    except SerpApiError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None


@router.post("/compare", response_model=CompareResponse)
def compare(request: CompareRequest):
    """Price the whole grocery list at every store that carries any of it."""
    api_key = _require_api_key()
    settings = get_settings()
    location = request.location or settings.default_location
    lat, lng = request.lat, request.lng
    if lat is None or lng is None:
        if location == settings.default_location:
            lat, lng = settings.default_lat, settings.default_lng
        else:
            lat = lng = None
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


@router.get("/kroger/products", response_model=list[KrogerProduct])
def kroger_products(
    q: str = Query(min_length=2, max_length=200),
    location_id: str = Query(min_length=1, max_length=20),
):
    """Price and stock at one Kroger store. `location_id` comes from Kroger's /locations API."""
    try:
        return kroger.search_products(q.strip(), location_id)
    except KrogerError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None


@router.post("/stores", response_model=list[NearbyStore])
def nearby_stores(search: StoreSearch):
    """Grocery stores near a point (Google Places), with travel times from `origin` (Routes API)."""
    try:
        stores = nearby_grocery_stores(search.lat, search.lng, search.radius)
        if search.origin:
            times = travel_times(
                (search.origin.lat, search.origin.lng),
                [(store["lat"], store["lng"]) for store in stores],
                search.mode,
            )
            for store, time in zip(stores, times):
                store["travel"] = time
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except httpx.HTTPStatusError as error:
        raise HTTPException(status_code=502, detail=f"Google API error: {error.response.text}") from None
    return stores
