#!/usr/bin/env python3
"""Tests for the county map planner/validator."""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import plan_county as pc  # noqa: E402


def rectangle_coords(width_km: float, height_km: float) -> list[tuple[float, float]]:
    """Sample a UTM rectangle (zone 15N) as a lon/lat boundary."""
    e0, n0 = 262500.0, 3875000.0
    e1, n1 = e0 + width_km * 1000.0, n0 + height_km * 1000.0
    pts: list[tuple[float, float]] = []
    for i in range(51):
        t = i / 50.0
        for e, n in (
            (e0 + (e1 - e0) * t, n0),
            (e0 + (e1 - e0) * t, n1),
            (e0, n0 + (n1 - n0) * t),
            (e1, n0 + (n1 - n0) * t),
        ):
            pts.append(pc.utm_inverse(e, n, 15, True))
    return pts


class ProjectionTests(unittest.TestCase):
    def test_utm_roundtrip_choctaw_centre(self):
        lat, lon = 34.01678128893686, -95.57197853230235
        e, n = pc.utm_forward(lat, lon, 15, True)
        self.assertAlmostEqual(e, 262500.0, places=2)
        self.assertAlmostEqual(n, 3767000.0, places=2)
        lon2, lat2 = pc.utm_inverse(e, n, 15, True)
        self.assertAlmostEqual(lon2, lon, places=8)
        self.assertAlmostEqual(lat2, lat, places=8)

    def test_dms_roundtrip(self):
        label = pc.corner_label(34.16484101257539, -95.99941190056175)
        parsed = pc.parse_dms(label)
        self.assertIsNotNone(parsed)
        lat, lon = parsed
        self.assertLess(abs(lat - 34.16484101257539) * 3600, 0.06)
        self.assertLess(abs(lon + 95.99941190056175) * 3600, 0.06)


class PlanTests(unittest.TestCase):
    def test_single_plan_invariants_for_many_sizes(self):
        for width, height in ((15, 12), (40, 30), (77, 34), (100, 60)):
            with self.subTest(size=(width, height)):
                coords = rectangle_coords(width, height)
                plan = pc.plan_county(coords, name='Test', scale=100000.0,
                                      margin_km=0.5, mode='single')
                f = plan['frame']
                for edge in ('west', 'east', 'south', 'north'):
                    self.assertTrue(pc._half_km_aligned(f[edge]), edge)
                self.assertGreaterEqual(min(plan['margins_m'].values()), 499.0)
                self.assertGreaterEqual(plan['page']['width_mm'], 400.0)
                self.assertGreaterEqual(plan['recommended_dpi'], 150)
                # Every vertex must be inside the frame.
                xy = [pc.utm_forward(lat, lon, plan['zone'], plan['north']) for lon, lat in coords]
                self.assertGreaterEqual(min(x for x, _ in xy), f['west'] * 1000.0)
                self.assertLessEqual(max(x for x, _ in xy), f['east'] * 1000.0)
                self.assertGreaterEqual(min(y for _, y in xy), f['south'] * 1000.0)
                self.assertLessEqual(max(y for _, y in xy), f['north'] * 1000.0)

    def test_auto_planner_switches_to_covering_atlas_for_large_counties(self):
        for width, height in ((250, 150), (400, 300)):
            with self.subTest(size=(width, height)):
                coords = rectangle_coords(width, height)
                plan = pc.plan_county(coords, name='Big', scale=100000.0,
                                      margin_km=0.5, mode='auto')
                self.assertEqual(plan['mode'], 'atlas')
                xy = [pc.utm_forward(lat, lon, plan['zone'], plan['north']) for lon, lat in coords]
                xmin = min(x for x, _ in xy) / 1000.0
                xmax = max(x for x, _ in xy) / 1000.0
                ymin = min(y for _, y in xy) / 1000.0
                ymax = max(y for _, y in xy) / 1000.0
                g = plan['grid_bounds_km']
                self.assertLessEqual(g['west'], xmin - 0.49)
                self.assertGreaterEqual(g['east'], xmax + 0.49)
                self.assertLessEqual(g['south'], ymin - 0.49)
                self.assertGreaterEqual(g['north'], ymax + 0.49)
                for s in plan['sheets']:
                    for edge in ('west_km', 'east_km', 'south_km', 'north_km'):
                        self.assertTrue(pc._half_km_aligned(s[edge]))

    def test_choctaw_plan_reproduces_current_frame_at_020_margin(self):
        boundary = HERE.parents[2] / 'choctaw-county-map' / 'boundaries' / 'choctaw_county.geojson'
        # Boundary is optional for the unit test (it lives outside the repo).
        if not boundary.is_file():
            self.skipTest('Choctaw boundary file not present')
        coords = pc.load_boundary(boundary)
        plan = pc.plan_county(coords, name='Choctaw', scale=100000.0,
                              margin_km=0.2, mode='single')
        self.assertEqual((plan['frame']['width_km'], plan['frame']['height_km']), (78, 35))
        self.assertEqual((plan['frame']['center_e'], plan['frame']['center_n']),
                         (262500.0, 3767000.0))


if __name__ == '__main__':
    unittest.main()
