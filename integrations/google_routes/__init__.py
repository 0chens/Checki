"""A shopping trip's route: from the user, through every stop, and back (Google Routes API).

Uses computeRoutes with ``optimizeWaypointOrder``, so Google picks the order of
the stops. It bills as a "Routes: Compute Routes Pro" request (waypoint
optimization), one per trip shown. Same key as the route matrix:
GOOGLE_DISTANCE_MATRIX_API_KEY with the Routes API enabled.
"""

from __future__ import annotations

import os

import httpx

URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
FIELDS = ",".join([
    "routes.distanceMeters",
    "routes.duration",
    "routes.polyline.encodedPolyline",
    "routes.optimizedIntermediateWaypointIndex",
    "routes.legs.distanceMeters",
    "routes.legs.duration",
])


class NoRoute(RuntimeError):
    """Google found no way to make this trip (e.g. walking across water)."""


def _waypoint(point):
    lat, lng = point
    return {"location": {"latLng": {"latitude": lat, "longitude": lng}}}


def _seconds(duration: str | None) -> int:
    return int(float((duration or "0s").rstrip("s")))


def decode_polyline(encoded: str) -> list[list[float]]:
    """Google's encoded polyline -> [[lng, lat], ...] (GeoJSON order)."""
    points, index, lat, lng = [], 0, 0, 0
    while index < len(encoded):
        for axis in (0, 1):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if axis == 0:
                lat += delta
            else:
                lng += delta
        points.append([round(lng / 1e5, 5), round(lat / 1e5, 5)])
    return points


def trip_route(origin, stops, mode="DRIVE"):
    """The round trip origin -> every stop (in the best order) -> origin.

    ``origin`` and ``stops`` are (lat, lng). Returns {"order": stop indexes in
    visiting order, "seconds", "meters", "legs": [{"seconds", "meters"}, ...]
    (one per leg, the last one back home), "path": [[lng, lat], ...]}.
    ``mode`` is DRIVE or WALK (transit can't route through stops).
    """
    key = os.environ.get("GOOGLE_DISTANCE_MATRIX_API_KEY")
    if not key:
        raise RuntimeError("Set GOOGLE_DISTANCE_MATRIX_API_KEY in .env")

    body = {
        "origin": _waypoint(origin),
        "destination": _waypoint(origin),
        "intermediates": [_waypoint(stop) for stop in stops],
        "travelMode": mode,
        "optimizeWaypointOrder": len(stops) > 1,
    }
    if mode == "DRIVE":
        body["routingPreference"] = "TRAFFIC_AWARE"
    response = httpx.post(URL, headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS}, json=body, timeout=15)
    response.raise_for_status()

    routes = response.json().get("routes") or []
    if not routes:
        raise NoRoute("Google Maps found no route for this trip.")
    route = routes[0]
    order = route.get("optimizedIntermediateWaypointIndex") or []
    if sorted(order) != list(range(len(stops))):
        order = list(range(len(stops)))  # not optimized (one stop) or not reported: the order sent
    return {
        "order": order,
        "seconds": _seconds(route.get("duration")),
        "meters": route.get("distanceMeters", 0),
        "legs": [
            {"seconds": _seconds(leg.get("duration")), "meters": leg.get("distanceMeters", 0)}
            for leg in route.get("legs", [])
        ],
        "path": decode_polyline(route.get("polyline", {}).get("encodedPolyline", "")),
    }
