"""Pick fuel stops along a route."""
from dataclasses import dataclass
import math
import numpy as np

from .routing import Route

EPS = 1e-6
_MI_PER_DEG_LAT = 69.0

class NoFeasiblePlan(RuntimeError):
    pass

@dataclass
class Candidate:
    index: int  # index into the StationIndex arrays
    mile: float  # position along the route
    price: float
    detour: float  # miles from the route

@dataclass
class Stop:
    candidate: Candidate
    miles_bought: float  # range purchased, in miles of driving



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


def plan_stops(cands, total_miles, range_miles, start_range_miles, mpg=10.0, stop_penalty=0.0):
    """Cheapest plan (list of Stop); raises NoFeasiblePlan when the tank range can't bridge the gaps."""
    _check_feasible(cands, total_miles, range_miles, start_range_miles)
    goal = math.ceil(total_miles - EPS)  # state index = total miles drivable with fuel bought so far
    start = min(int(start_range_miles + EPS), goal)
    dp = np.full(goal + 1, np.inf)
    dp[start] = 0.0
    saved = []  # per station: (lo, dp window before buying)
    for c in cands:
        lo = max(int(math.ceil(c.mile - EPS)), 0)
        if lo > goal:
            saved.append(None)
            continue
        dp[:lo] = np.inf  # must be able to reach this station
        hi = min(int(math.floor(c.mile + range_miles + EPS)), goal)
        w = dp[lo : hi + 1].copy()
        saved.append((lo, w))
        if len(w) > 1:
            per_mile = c.price / mpg
            q = np.arange(lo, hi + 1)
            run = np.minimum.accumulate(w - per_mile * q)
            buy = run[:-1] + per_mile * q[1:] + stop_penalty
            dp[lo + 1 : hi + 1] = np.minimum(w[1:], buy)

    if not np.isfinite(dp[goal]):
        raise NoFeasiblePlan("no combination of stations covers the route")

    stops, q = [], goal
    for c, s in zip(reversed(cands), reversed(saved)):
        if s is None:
            continue
        lo, w = s
        i = q - lo
        if i <= 0 or q < lo or q >= lo + len(w):
            continue
        per_mile = c.price / mpg
        qs = np.arange(lo, q)
        options = w[:i] + per_mile * (q - qs) + stop_penalty
        k = int(options.argmin())
        if options[k] < w[i] - 1e-9:  # buying here beats arriving already holding this much range
            stops.append(Stop(c, float(q - qs[k])))
            q = int(qs[k])
    
    stops.reverse()
    if stops:
        stops[-1].miles_bought -= goal - total_miles
    return stops


def _check_feasible(cands, total_miles, range_miles, start_range_miles):
    prev, limit = 0.0, start_range_miles
    for c in cands:
        if c.mile - prev > limit + EPS:
            raise NoFeasiblePlan(f"no fuel station within reach around mile {prev:.0f} (gap of {c.mile - prev:.0f} mi)")
        prev, limit = c.mile, range_miles
    if total_miles - prev > limit + EPS:
        raise NoFeasiblePlan(f"no fuel station within reach of the destination (last stop at mile {prev:.0f})")
