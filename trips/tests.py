from unittest import mock

import numpy as np
from django.test import SimpleTestCase, TestCase

from .models import FuelStation
from .services import geo, planner, routing, stations



class PolylineTests(SimpleTestCase):
    def test_decode_reference(self):
        lats, lons = routing.decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
        np.testing.assert_allclose(lats, [38.5, 40.7, 43.252], atol=1e-5)
        np.testing.assert_allclose(lons, [-120.2, -120.95, -126.453], atol=1e-5)

def cand(i, mile, price, detour=0.0):
    return planner.Candidate(i, mile, price, detour)


class PlannerTests(SimpleTestCase):
    def test_short_trip_needs_no_stops(self):
        self.assertEqual(planner.plan_stops([cand(0, 100, 3.0)], 300, 500, 500), [])

    def test_buys_only_enough_before_a_cheaper_station(self):
        stops = planner.plan_stops([cand(0, 300, 4.0), cand(1, 400, 2.0)], 800, 500, 500, 10)
        self.assertEqual([s.candidate.index for s in stops], [1])
        self.assertAlmostEqual(stops[0].miles_bought, 300, places=3)

    def test_total_gallons_match_trip(self):
        cands = [cand(i, 450 * (i + 1), 3.0 + i * 0.1) for i in range(4)]
        stops = planner.plan_stops(cands, 2000, 500, 500, 10)
        self.assertAlmostEqual(sum(s.miles_bought for s in stops), 1500, places=3)

    def test_infeasible_gap(self):
        with self.assertRaises(planner.NoFeasiblePlan):
            planner.plan_stops([cand(0, 100, 3.0)], 1000, 500, 500)

    def test_stop_penalty_removes_tiny_stops(self):
        cands = [cand(0, 100, 3.0), cand(1, 200, 2.99)]
        with_pen = planner.plan_stops(cands, 600, 500, 500, 10, stop_penalty=10)
        self.assertEqual(len(with_pen), 1)
        no_pen = planner.plan_stops(cands, 600, 500, 500, 10, stop_penalty=0)
        self.assertLessEqual(
            sum(s.miles_bought * s.candidate.price for s in no_pen),
            sum(s.miles_bought * s.candidate.price for s in with_pen) + 1e-9,
        )




class GeoTests(SimpleTestCase):
    def test_coordinates(self):
        self.assertEqual(geo.resolve_location("41.88, -87.63")[:2], (41.88, -87.63))

    def test_city_state_offline(self):
        lat, lon, _ = geo.resolve_location("Chicago, IL")
        self.assertAlmostEqual(lat, 41.8, delta=0.3)

    def test_outside_usa(self):
        with self.assertRaises(geo.LocationError):
            geo.resolve_location("48.85, 2.35")


class ApiTests(TestCase):
    def setUp(self):
        stations.reset_index()
        # Stations along a straight east-west line at lat 40 from lon -100 to -90.
        for i, (lon, price) in enumerate([(-99, 3.5), (-96, 3.0), (-93, 3.4)]):
            FuelStation.objects.create(
                opis_id=i + 1, name=f"S{i}", address="x", city="c", state="KS", price=price, lat=40.0, lon=lon
            )
        self.addCleanup(stations.reset_index)

    def _route(self):
        lons = np.linspace(-100, -90, 400)
        lats = np.full_like(lons, 40.0)
        cum = np.linspace(0, 530, 400)  # 530 miles: one stop is required
        return routing.Route(lats, lons, cum, 530.0, 8.0)

    def test_route_endpoint(self):
        with mock.patch("trips.views.routing.fetch_route", return_value=self._route()) as m:
            r = self.client.get("/api/route/", {"start": "40,-100", "finish": "40,-90"})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(m.call_count, 1)  # one routing call
        self.assertEqual(len(body["fuel_stops"]), 1)
        self.assertEqual(body["fuel_stops"][0]["name"], "S1")  # the cheapest station
        self.assertAlmostEqual(body["total_gallons_purchased"], 3.0, places=1)
        self.assertEqual(body["route"]["type"], "LineString")

    def test_validation(self):
        self.assertEqual(self.client.get("/api/route/").status_code, 400)
        self.assertEqual(self.client.get("/api/route/", {"start": "48.85,2.35", "finish": "40,-90"}).status_code, 400)
