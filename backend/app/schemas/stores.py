"""Nearby-store models for the map page. Field names are camelCase to match the frontend."""

from typing import Literal

from pydantic import BaseModel, Field


class Point(BaseModel):
    lat: float
    lng: float


class Travel(BaseModel):
    seconds: int
    meters: int


class NearbyStore(BaseModel):
    id: str
    name: str
    address: str | None = None
    lat: float
    lng: float
    phone: str | None = None
    openNow: bool | None = None
    hours: list[str] = []  # Monday first
    mapsUrl: str | None = None


class StoreToLocate(BaseModel):
    name: str = Field(min_length=1, max_length=200)  # as the comparison names it
    address: str | None = Field(default=None, max_length=300)


class LocateStores(BaseModel):
    """The compare page's stores, to find on the map near (lat, lng)."""

    stores: list[StoreToLocate] = Field(min_length=1, max_length=40)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class LocatedStore(BaseModel):
    storeName: str
    place: NearbyStore | None = None  # None when Google Places has no matching branch


class TripRouteRequest(BaseModel):
    origin: Point
    stops: list[Point] = Field(min_length=1, max_length=10)
    mode: Literal["DRIVE", "WALK"] = "DRIVE"  # transit can't route through several stops


class TripRoute(BaseModel):
    order: list[int]  # indexes into `stops`, in visiting order
    seconds: int
    meters: int
    legs: list[Travel]  # home -> first stop, ..., last stop -> home
    path: list[list[float]]  # [lng, lat] points along the route


class TravelRequest(BaseModel):
    origin: Point
    destinations: list[Point] = Field(min_length=1, max_length=25)
    mode: Literal["DRIVE", "WALK", "TRANSIT"] = "DRIVE"
