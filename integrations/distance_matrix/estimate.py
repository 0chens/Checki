"""Straight-line distance and a rough drive-time estimate.

The drive time on a store card is estimated from the store's distance, so
comparing stores costs no Google Routes requests.
"""

import math

EARTH_RADIUS_MILES = 3958.8


def haversine_miles(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two coordinates, in miles."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def estimate_drive_minutes(distance_miles: float) -> int:
    """About 3 min/mile for the first 5 city miles, highway speed (50 mph) after,
    plus time to park."""
    city = min(distance_miles, 5)
    highway = max(distance_miles - 5, 0)
    return max(1, round(1.5 + city * 3 + highway * 1.2))
