import numpy as np
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .services import geo, routing


def _error(message, status):
    return JsonResponse({"error": message}, status=status)


@require_GET
def route_plan(request):
    """GET /api/route/?start=...&finish=...   start/finish: "lat,lon", "City, ST" or a free-form US address."""
    start_q, finish_q = request.GET.get("start"), request.GET.get("finish")
    if not start_q or not finish_q:
        return _error("Both 'start' and 'finish' are required.", 400)
    try:
        start = geo.resolve_location(start_q)
        finish = geo.resolve_location(finish_q)
    except geo.LocationError as exc:
        return _error(str(exc), 400)

    try:
        route = routing.fetch_route(start[:2], finish[:2])  # the single external routing call
    except routing.RoutingError as exc:
        return _error(str(exc), 502)

    body = {
        "start": {"query": start_q, "lat": start[0], "lon": start[1], "label": start[2]},
        "finish": {"query": finish_q, "lat": finish[0], "lon": finish[1], "label": finish[2]},
        "distance_miles": round(route.distance_miles, 1),
        "duration_hours": round(route.duration_hours, 2),
        "route": {
            "type": "LineString",
            "coordinates": np.round(np.column_stack([route.lons, route.lats]), 5).tolist(),
        },
    }
    return JsonResponse(body)
