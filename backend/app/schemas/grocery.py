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
