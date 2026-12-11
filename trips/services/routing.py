"""Driving route via the free public OSRM API."""
import hashlib
from dataclasses import dataclass

import numpy as np
import requests
from django.conf import settings
from django.core.cache import cache


METERS_PER_MILE = 1609.344
EARTH_RADIUS_MILES = 3958.7613
POINT_SPACING_MILES = 0.5


class RoutingError(RuntimeError):
    pass


@dataclass
class Route:
    lats: np.ndarray
    lons: np.ndarray
    cum_miles: np.ndarray  # distance from the start at each point
    distance_miles: float
    duration_hours: float


def decode_polyline(encoded: str, precision: int = 5):
    """Google encoded-polyline -> (lats, lons) arrays."""
    factor = 10.0**precision
    lats, lons = [], []
    i = lat = lon = 0
    n = len(encoded)
    while i < n:
        for is_lat in (True, False):
            shift = result = 0
            while True:
                b = ord(encoded[i]) - 63
                i += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lat:
                lat += delta
                lats.append(lat / factor)
            else:
                lon += delta
                lons.append(lon / factor)
    return np.array(lats), np.array(lons)


def haversine_miles(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a))


def _build_route(encoded: str, distance_m: float, duration_s: float) -> Route:
    lats, lons = decode_polyline(encoded)
    seg = haversine_miles(lats[:-1], lons[:-1], lats[1:], lons[1:])
    cum = np.concatenate([[0.0], np.cumsum(seg)])
        total_haversine = cum[-1]
    distance_miles = distance_m / METERS_PER_MILE
    if total_haversine > 0:  # make positions agree with the distance OSRM reports
        cum *= distance_miles / total_haversine
    
    # Thin the polyline to ~one point per half mile: plenty for matching stations, much cheaper.
    targets = np.arange(0.0, distance_miles, POINT_SPACING_MILES)
    keep = np.unique(np.concatenate([np.searchsorted(cum, targets), [len(cum) - 1]]).clip(0, len(cum) - 1))
    return Route(lats[keep], lons[keep], cum[keep], distance_miles, duration_s / 3600.0)




def fetch_route(start, finish) -> Route:
    """start/finish are (lat, lon). Cached so repeated requests never re-hit the API."""
    key = "route:" + hashlib.md5(f"{start[0]:.5f},{start[1]:.5f};{finish[0]:.5f},{finish[1]:.5f}".encode()).hexdigest()
    route = cache.get(key)
    if route is not None:
        return route

    
    url = f"{settings.OSRM_URL}/route/v1/driving/{start[1]:.6f},{start[0]:.6f};{finish[1]:.6f},{finish[0]:.6f}"
    try:
        resp = requests.get(
            url,
            params={"overview": "full", "geometries": "polyline", "steps": "false"},
            headers={"User-Agent": settings.HTTP_USER_AGENT},
            timeout=settings.ROUTING_TIMEOUT_SECONDS,
        )
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise RoutingError(f"routing service unavailable: {exc}") from exc
    if data.get("code") != "Ok" or not data.get("routes"):
        raise RoutingError(f"no drivable route found ({data.get('code')}: {data.get('message', '')})")
    r = data["routes"][0]

    route = _build_route(r["geometry"], r["distance"], r["duration"])
    cache.set(key, route, 6 * 3600)
    return route

