"""Find fuel stations near a route."""
from dataclasses import dataclass

import numpy as np

from .routing import Route

_MI_PER_DEG_LAT = 69.0


@dataclass
class Candidate:
    index: int  # index into the StationIndex arrays
    mile: float  # position along the route
    price: float
    detour: float  # miles from the route


def find_candidates(route: Route, st_lat, st_lon, st_price, max_detour: float):
    margin = max_detour / _MI_PER_DEG_LAT + 0.05
    mask = (
        (st_lat >= route.lats.min() - margin)
        & (st_lat <= route.lats.max() + margin)
        & (st_lon >= route.lons.min() - margin * 1.6)
        & (st_lon <= route.lons.max() + margin * 1.6)
    )
    idx = np.flatnonzero(mask)
    out = []
    for lo in range(0, len(idx), 256):  # chunk to bound memory: chunk x route points matrix
        chunk = idx[lo : lo + 256]
        dy = (st_lat[chunk, None] - route.lats[None, :]) * _MI_PER_DEG_LAT
        dx = (st_lon[chunk, None] - route.lons[None, :]) * (_MI_PER_DEG_LAT * np.cos(np.radians(st_lat[chunk, None])))
        d2 = dx * dx + dy * dy
        nearest = d2.argmin(axis=1)
        dist = np.sqrt(d2[np.arange(len(chunk)), nearest])
        for k in np.flatnonzero(dist <= max_detour):
            i = int(chunk[k])
            out.append(Candidate(i, float(route.cum_miles[nearest[k]]), float(st_price[i]), float(dist[k])))
    out.sort(key=lambda c: (c.mile, c.price))
    return out
