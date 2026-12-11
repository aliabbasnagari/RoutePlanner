import numpy as np
from django.test import SimpleTestCase

from .services import planner, routing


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
