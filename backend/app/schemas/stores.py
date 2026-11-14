"""Nearby-store models for the map page. Field names are camelCase to match the frontend."""

from typing import Literal

from pydantic import BaseModel, Field


class Point(BaseModel):
    lat: float
    lng: float


class StoreSearch(BaseModel):
    lat: float
    lng: float
    radius: int = Field(2000, ge=1, le=50000)  # metres
    mode: Literal["DRIVE", "WALK", "TRANSIT"] = "DRIVE"
    origin: Point | None = None  # the user's location, for travel times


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
    travel: Travel | None = None
