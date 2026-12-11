import numpy as np
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .services import geo, planner, routing, stations


def _error(message, status):
    return JsonResponse({"error": message}, status=status)

def _number(request, name, default, lo, hi):
    raw = request.GET.get(name)
    if raw in (None, ""):
        return default
    try:
        val = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number")
    if not lo <= val <= hi:
        raise ValueError(f"{name} must be between {lo} and {hi}")
    return val


@require_GET
def route_plan(request):
    """GET /api/route/?start=...&finish=...
    
    start / finish: "lat,lon", "City, ST" or a free-form US address.
    Optional: start_fuel_pct (default 100), max_detour_miles, stop_penalty_usd (0 = pure cheapest fuel).
    """

    start_q, finish_q = request.GET.get("start"), request.GET.get("finish")
    if not start_q or not finish_q:
        return _error("Both 'start' and 'finish' are required.", 400)
    
    try:
        start_pct = _number(request, "start_fuel_pct", 100, 0, 100)
        max_detour = _number(request, "max_detour_miles", settings.MAX_DETOUR_MILES, 0, 50)
        stop_penalty = _number(request, "stop_penalty_usd", settings.STOP_PENALTY_USD, 0, 1000)
        start = geo.resolve_location(start_q)
        finish = geo.resolve_location(finish_q)
    except (ValueError, geo.LocationError) as exc:
        return _error(str(exc), 400)

    try:
        route = routing.fetch_route(start[:2], finish[:2])  # the single external routing call
    except routing.RoutingError as exc:
        return _error(str(exc), 502)

    full_range = settings.VEHICLE_RANGE_MILES
    mpg = settings.VEHICLE_MPG
    index = stations.get_index()
    cands = planner.find_candidates(route, index.lat, index.lon, index.price, max_detour)

    try:
        stops = planner.plan_stops(cands, route.distance_miles, full_range, full_range * start_pct / 100, mpg, stop_penalty)
    except planner.NoFeasiblePlan as exc:
        return _error(f"Cannot complete this trip within a {full_range}-mile range: {exc}", 422)

    fuel_stops, total_cost, total_gal = [], 0.0, 0.0
    for order, s in enumerate(stops, 1):
        st = index.rows[s.candidate.index]
        gallons = s.miles_bought / mpg
        cost = gallons * st.price
        total_cost += cost
        total_gal += gallons
        fuel_stops.append(
            {
                "order": order,
                "station_id": st.opis_id,
                "name": st.name,
                "address": st.address,
                "city": st.city,
                "state": st.state,
                "lat": st.lat,
                "lon": st.lon,
                "price_per_gallon": round(st.price, 3),
                "mile_marker": round(s.candidate.mile, 1),
                "distance_from_route_miles": round(s.candidate.detour, 1),
                "gallons_purchased": round(gallons, 2),
                "cost": round(cost, 2),
            }
        )


    body = {
        "start": {"query": start_q, "lat": start[0], "lon": start[1], "label": start[2]},
        "finish": {"query": finish_q, "lat": finish[0], "lon": finish[1], "label": finish[2]},
        "distance_miles": round(route.distance_miles, 1),
        "duration_hours": round(route.duration_hours, 2),
        "vehicle": {
            "max_range_miles": full_range,
            "mpg": mpg,
            "starting_fuel_gallons": round(full_range * start_pct / 100 / mpg, 1)
        },
        "fuel_stops": fuel_stops,
        "total_gallons_purchased": round(total_gal, 2),
        "total_fuel_cost": round(total_cost, 2),
        "route": {
            "type": "LineString",
            "coordinates": np.round(np.column_stack([route.lons, route.lats]), 5).tolist(),
        },
    }
    return JsonResponse(body)
