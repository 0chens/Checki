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


class ResolvedLocation(BaseModel):
    """A typed address or the current position, as the frontend saves a location."""

    canonicalName: str  # Google Shopping location, e.g. "02114,Massachusetts,United States"
    label: str  # "100 Cambridge St, Boston" or "Current location, Boston"
    lat: float  # the exact point stores and distances are measured from
    lng: float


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
    query: str  # the search as sent to Google Shopping (one spelling, see grocery_terms.normalize_search)
    location: str
    fetchedAt: float
    products: list[Product]
    # Few nearby stores had the search, so it was also run with Google's "Nearby" filter
    # and/or other phrasings of it (see services/catalog.py).
    nearbySearch: bool = False
    alsoSearched: list[str] = []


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
    # Where the price came from: a Google Shopping listing, or the store's own website (a store check).
    source: Literal["google_shopping", "store_website"] = "google_shopping"
    # Stock at that branch, from a store check only.
    stock: Literal["in_stock", "low_stock", "unknown"] | None = None


class WebsiteCheck(BaseModel):
    """The store's own website was checked for this branch (see services/store_checks.py)."""

    site: str
    checkedAt: float
    branchName: str | None = None
    branchAddress: str | None = None
    notes: str | None = None
    outOfStock: list[str] = []  # item ids out of stock at this branch
    notFound: list[str] = []  # item ids the site's search didn't confirm; Google Shopping's data is kept
    notChecked: list[str] = []  # item ids not checked on the site in the last 6 hours


class StoreResult(BaseModel):
    """A brick-and-mortar store (grocery, convenience, pharmacy, big-box)."""

    name: str
    total: float
    distance: float | None = None
    driveMinutes: int | None = None
    distanceSource: Literal["google_shopping", "google_maps"] | None = None
    address: str | None = None
    website: str | None = None  # the branch's website, from Google Places
    placeId: str | None = None  # the branch's Google Places ID, when Checki found it
    lat: float | None = None  # the branch's position, when Checki found it
    lng: float | None = None
    itemsFound: int
    itemsTotal: int
    missing: list[str]
    lines: list[StoreLine]
    websiteCheck: WebsiteCheck | None = None


class OtherStore(BaseModel):
    """A grocery store near the user (Google Places) that Google Shopping has no
    prices from for this list. Checking its website prices it."""

    name: str
    address: str | None = None
    distance: float | None = None
    website: str | None = None
    placeId: str
    websiteCheck: WebsiteCheck | None = None  # checked, but nothing in stock was found


class CompareResponse(BaseModel):
    location: str
    itemsTotal: int
    fetchedAt: float
    warnings: list[str]
    stores: list[StoreResult]
    otherStores: list[OtherStore] = []


class StoreCheckRequest(BaseModel):
    """Check one compared store's own website for the list's items."""

    storeName: str = Field(min_length=1, max_length=200)  # as the comparison names it
    address: str | None = Field(default=None, max_length=300)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    items: list[CompareItem] = Field(min_length=1, max_length=40)


class StoreCheckJob(BaseModel):
    id: str
    storeName: str
    status: Literal["running", "done", "failed"]
    site: str | None = None  # e.g. "target.com", once the store's website is known
    error: str | None = None
    startedAt: float
    finishedAt: float | None = None
    reusedItems: int = 0  # items whose check from the last 6 hours was reused instead of searched again
    checkingItems: int = 0  # items the website is being searched for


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
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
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
    lat: float | None = None
    lng: float | None = None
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
