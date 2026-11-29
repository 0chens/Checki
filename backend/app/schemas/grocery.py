"""API request/response models. Field names are camelCase to match the frontend."""

from typing import Literal

from pydantic import BaseModel, Field


class Location(BaseModel):
    name: str | None = None
    canonicalName: str
    countryCode: str | None = None
    targetType: str | None = None
    lat: float | None = None
    lng: float | None = None


class Offer(BaseModel):
    title: str
    store: str
    price: float
    priceText: str | None = None
    unitPrice: str | None = None
    link: str | None = None
    thumbnail: str | None = None
    nearby: bool = False
    distance: float | None = None
    delivery: str | None = None
    rating: float | None = None
    reviews: int | None = None


class Product(BaseModel):
    id: str
    title: str
    thumbnail: str | None = None
    minPrice: float
    maxPrice: float
    storeCount: int
    nearby: bool
    rating: float | None = None
    reviews: int | None = None
    offers: list[Offer]


class SearchResponse(BaseModel):
    query: str
    location: str
    fetchedAt: float
    products: list[Product]


class CompareItem(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    query: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=400)
    quantity: int = Field(default=1, ge=1, le=99)
    # Price seen when the product was picked; used to drop bulk/case listings.
    price: float | None = Field(default=None, ge=0)
    # Accept any listing that matches the search words, not just this product.
    anyBrand: bool = False


class CompareRequest(BaseModel):
    items: list[CompareItem] = Field(min_length=1, max_length=40)
    location: str | None = None
    lat: float | None = None
    lng: float | None = None
    sortBy: Literal["price", "distance"] = "price"


class StoreLine(BaseModel):
    itemId: str
    title: str
    quantity: int
    price: float
    lineTotal: float
    match: Literal["exact", "similar"]
    link: str | None = None
    unitPrice: str | None = None
    thumbnail: str | None = None


class StoreResult(BaseModel):
    """A brick-and-mortar store (grocery, convenience, pharmacy, big-box)."""

    name: str
    total: float
    distance: float | None = None
    driveMinutes: int | None = None
    distanceSource: Literal["google_shopping", "google_maps"] | None = None
    address: str | None = None
    itemsFound: int
    itemsTotal: int
    missing: list[str]
    lines: list[StoreLine]


class CompareResponse(BaseModel):
    location: str
    itemsTotal: int
    fetchedAt: float
    warnings: list[str]
    stores: list[StoreResult]


# --------------------------------------------------------------------------
# Trip plan (services/trip_planner.py)
# --------------------------------------------------------------------------

class TripItem(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=400)
    quantity: int = Field(default=1, ge=1, le=99)


class TripStoreLine(BaseModel):
    itemId: str
    title: str | None = None
    price: float = Field(ge=0)


class TripStore(BaseModel):
    """A compared store, as /api/compare returned it (only the fields the plan needs)."""

    name: str = Field(min_length=1, max_length=200)
    address: str | None = None
    distance: float | None = Field(default=None, ge=0)
    lines: list[TripStoreLine]


class TripPlanRequest(BaseModel):
    items: list[TripItem] = Field(min_length=1, max_length=40)
    stores: list[TripStore] = Field(min_length=1, max_length=40)
    maxStops: int = Field(default=2, ge=1, le=3)
    # Each mile to a store counts as this many dollars when weighing an extra stop.
    mileCost: float = Field(default=0.5, ge=0, le=5)


class TripLine(BaseModel):
    itemId: str
    title: str
    quantity: int
    price: float
    lineTotal: float


class TripStop(BaseModel):
    storeName: str
    address: str | None = None
    distance: float | None = None
    items: list[TripLine]
    subtotal: float


class SingleStore(BaseModel):
    storeName: str
    total: float
    itemsFound: int


class TripPlan(BaseModel):
    stops: list[TripStop]
    total: float
    miles: float | None = None  # stores' distances from the user, added up; None if one is unknown
    itemsFound: int
    itemsTotal: int
    missing: list[str]  # item ids no store in the comparison sells
    savings: float | None = None  # vs. the best single store that gets the same items
    singleStore: SingleStore | None = None
    maxStops: int
    mileCost: float
    summary: str
