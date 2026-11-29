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


class RunningCheck(BaseModel):
    """A website check of the store that is still running (poll /api/store-checks/{id})."""

    id: str
    site: str | None = None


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
    websiteCheck: WebsiteCheck | None = None
    runningCheck: RunningCheck | None = None  # a website check of this store in progress


class CompareResponse(BaseModel):
    location: str
    itemsTotal: int
    fetchedAt: float
    warnings: list[str]
    stores: list[StoreResult]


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
