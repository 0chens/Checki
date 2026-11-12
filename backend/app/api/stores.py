from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from integrations.distance_matrix import travel_times
from integrations.google_places import nearby_grocery_stores

router = APIRouter()


class Point(BaseModel):
    lat: float
    lng: float


class StoreSearch(BaseModel):
    lat: float
    lng: float
    radius: int = Field(2000, ge=1, le=50000)  # metres
    mode: Literal["DRIVE", "WALK", "TRANSIT"] = "DRIVE"
    origin: Point | None = None  # the user's location, for travel times


@router.post("/stores")
def find_stores(search: StoreSearch):
    try:
        stores = nearby_grocery_stores(search.lat, search.lng, search.radius)
        if search.origin:
            times = travel_times(
                (search.origin.lat, search.origin.lng),
                [(s["lat"], s["lng"]) for s in stores],
                search.mode,
            )
            for store, time in zip(stores, times):
                store["travel"] = time
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    except httpx.HTTPStatusError as e:
        raise HTTPException(502, f"Google API error: {e.response.text}")
    return stores
