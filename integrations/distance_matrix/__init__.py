"""Travel times and distances from Google's route matrix.

The original Distance Matrix API can't be enabled on new Google Cloud projects,
so this uses its replacement: computeRouteMatrix in the Routes API.
"""
import os

import httpx

URL = "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix"
FIELDS = "originIndex,destinationIndex,duration,distanceMeters,condition"


def _waypoint(lat, lng):
    return {"waypoint": {"location": {"latLng": {"latitude": lat, "longitude": lng}}}}


def travel_times(origin, destinations, mode="DRIVE"):
    """Travel from origin (lat, lng) to each destination (lat, lng).

    Returns a list in the same order as `destinations`, holding
    {"seconds": ..., "meters": ...} or None when there's no route.
    `mode` is DRIVE, WALK or TRANSIT.
    """
    if not destinations:
        return []
    key = os.environ.get("GOOGLE_DISTANCE_MATRIX_API_KEY")
    if not key:
        raise RuntimeError("Set GOOGLE_DISTANCE_MATRIX_API_KEY in .env")

    resp = httpx.post(
        URL,
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS},
        json={
            "origins": [_waypoint(*origin)],
            "destinations": [_waypoint(*d) for d in destinations],
            "travelMode": mode,
        },
        timeout=10,
    )
    resp.raise_for_status()

    results = [None] * len(destinations)
    for element in resp.json():
        if element.get("condition") == "ROUTE_EXISTS":
            # Google leaves out indexes that are 0
            results[element.get("destinationIndex", 0)] = {
                "seconds": int(element["duration"].rstrip("s")),
                "meters": element.get("distanceMeters", 0),
            }
    return results
