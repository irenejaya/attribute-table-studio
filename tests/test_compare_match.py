# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Unit tests for core/compare_match.py (pairing by location), on made-up
geometries.  Needs QGIS's Python (qgis.core); skipped without it.

    python -m unittest tests.test_compare_match
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from qgis.core import QgsGeometry
    from core import compare_match as M
except ImportError:                      # pragma: no cover  (no QGIS)
    QgsGeometry = None


def g(wkt):
    return QgsGeometry.fromWkt(wkt)


def square(x, y, size=10):
    return g(f"POLYGON(({x} {y}, {x + size} {y}, {x + size} {y + size}, "
             f"{x} {y + size}, {x} {y}))")


@unittest.skipIf(QgsGeometry is None, "needs QGIS")
class MatchTests(unittest.TestCase):
    def test_points_nearest_within_distance(self):
        old = {1: g("POINT(0 0)"), 2: g("POINT(100 0)"), 3: g("POINT(500 500)")}
        new = {10: g("POINT(0.4 0)"), 11: g("POINT(1.5 0)"), 12: g("POINT(100.9 0)"),
               13: g("POINT(900 900)")}
        r = M.match(old, new, M.POINT, 1.0)
        self.assertEqual(r.pairs[1][0], 10)
        self.assertEqual(r.pairs[1][1], M.NEAR)
        self.assertAlmostEqual(r.pairs[1][2], 0.4)
        self.assertEqual(r.pairs[2][0], 12)
        self.assertEqual(r.old_left, [3])              # nothing within 1
        self.assertEqual(r.new_left, [11, 13])         # 11 is 1.5 from 1
        self.assertEqual(r.flags, {})

    def test_each_feature_once_best_first(self):
        # NEW 10 is nearest to both; OLD 2 is nearer, so it gets 10
        old = {1: g("POINT(0 0)"), 2: g("POINT(0.9 0)")}
        new = {10: g("POINT(0.8 0)"), 11: g("POINT(-0.5 0)")}
        r = M.match(old, new, M.POINT, 1.0)
        self.assertEqual(r.pairs, {2: (10, M.NEAR, r.pairs[2][2]), 1: (11, M.NEAR, 0.5)})

    def test_tie_is_ambiguous_lower_id_paired(self):
        old = {1: g("POINT(0 0)")}
        new = {20: g("POINT(1 0)"), 10: g("POINT(-1 0)")}
        r = M.match(old, new, M.POINT, 2.0)
        self.assertEqual(r.pairs[1][0], 10)
        self.assertEqual(r.new_left, [20])
        self.assertEqual(r.flags_of(1, 10), {M.AMBIGUOUS: ([], [20])})
        self.assertEqual(r.flags_of(None, 20), {M.AMBIGUOUS: ([1], [])})

    def test_polygons_by_overlap(self):
        old = {1: square(0, 0), 2: square(20, 0)}
        new = {10: square(1, 0), 11: square(21, 1), 12: square(60, 0)}
        r = M.match(old, new, M.POLYGON, 0.0)
        self.assertEqual(r.pairs[1][:2], (10, M.OVERLAP))
        self.assertAlmostEqual(r.pairs[1][2], 90 / 110)   # shared / both together
        self.assertEqual(r.pairs[2][0], 11)
        self.assertEqual(r.new_left, [12])

    def test_polygons_near_when_not_overlapping(self):
        old = {1: square(0, 0)}
        new = {10: square(10.5, 0), 11: square(13, 0)}
        self.assertEqual(M.match(old, new, M.POLYGON, 0.2).pairs, {})
        r = M.match(old, new, M.POLYGON, 1.0)
        self.assertEqual(r.pairs[1][:2], (10, M.NEAR))
        self.assertAlmostEqual(r.pairs[1][2], 0.5)
        # an overlap beats a nearer neighbour
        r = M.match({1: square(0, 0)}, {10: square(10, 0), 11: square(9.5, 0)},
                    M.POLYGON, 1.0)
        self.assertEqual(r.pairs[1][0], 11)

    def test_split_and_merge(self):
        # OLD 1 split into NEW 10 (left 6 m) and NEW 11 (right 4 m)
        old = {1: square(0, 0), 2: g("POLYGON((30 0, 36 0, 36 10, 30 10, 30 0))"),
               3: g("POLYGON((36 0, 40 0, 40 10, 36 10, 36 0))")}
        new = {10: g("POLYGON((0 0, 6 0, 6 10, 0 10, 0 0))"),
               11: g("POLYGON((6 0, 10 0, 10 10, 6 10, 6 0))"),
               12: square(30, 0)}               # OLD 2 and 3 merged into NEW 12
        r = M.match(old, new, M.POLYGON, 0.0)
        self.assertEqual(r.pairs[1][0], 10)
        self.assertEqual(r.pairs[2][0], 12)
        self.assertEqual(r.new_left, [11])
        self.assertEqual(r.old_left, [3])
        self.assertEqual(r.flags_of(1, 10), {M.SPLIT: ([], [11])})
        self.assertEqual(r.flags_of(None, 11), {M.SPLIT: ([1], [])})
        self.assertEqual(r.flags_of(2, 12), {M.MERGED: ([3], [])})
        self.assertEqual(r.flags_of(3, None), {M.MERGED: ([], [12])})

    def test_a_neighbour_sliver_is_not_a_split(self):
        old = {1: square(0, 0)}
        new = {10: square(0, 0), 11: square(9.9, 0)}    # 1% of 11 lies in OLD 1
        r = M.match(old, new, M.POLYGON, 0.0)
        self.assertEqual(r.pairs[1][0], 10)
        self.assertEqual(r.new_left, [11])
        self.assertEqual(r.flags, {})

    def test_lines(self):
        old = {1: g("LINESTRING(0 0, 100 0)"), 2: g("LINESTRING(0 50, 100 50)")}
        new = {10: g("LINESTRING(0 0.3, 100 0.3)"),       # moved 0.3
               11: g("LINESTRING(0 50, 60 50)"),          # shortened
               12: g("LINESTRING(60 50, 100 50)"),        # the rest of OLD 2: a split
               13: g("LINESTRING(0 80, 100 80)")}
        r = M.match(old, new, M.LINE, 0.5)
        self.assertEqual(r.pairs[1][:2], (10, M.OVERLAP))
        self.assertAlmostEqual(r.pairs[1][2], 1.0)
        self.assertEqual(r.pairs[2][0], 11)
        self.assertEqual(r.flags_of(2, 11), {M.SPLIT: ([], [12])})
        self.assertEqual(r.new_left, [12, 13])
        # with no distance, shared stretches still pair
        r = M.match({1: g("LINESTRING(0 0, 10 0)")}, {5: g("LINESTRING(5 0, 15 0)")},
                    M.LINE, 0.0)
        self.assertEqual(r.pairs[1][:2], (5, M.OVERLAP))
        self.assertAlmostEqual(r.pairs[1][2], 0.5)

    def test_features_without_geometry_are_left(self):
        old = {1: g("POINT(0 0)"), 2: QgsGeometry(), 3: None}
        new = {10: g("POINT(0 0)"), 11: QgsGeometry()}
        r = M.match(old, new, M.POINT, 1.0)
        self.assertEqual(r.pairs[1][0], 10)
        self.assertEqual(r.old_left, [2, 3])
        self.assertEqual(r.new_left, [11])

    def test_same_result_every_run(self):
        old = {i: g(f"POINT({i % 7} {i // 7})") for i in range(1, 50)}
        new = {i + 100: g(f"POINT({i % 7} {i // 7})") for i in range(1, 50)}
        new.update({i + 200: g(f"POINT({i % 7} {i // 7})") for i in range(1, 50, 5)})
        first = M.match(old, new, M.POINT, 0.5)
        for _ in range(3):
            again = M.match(dict(reversed(list(old.items()))),
                            dict(reversed(list(new.items()))), M.POINT, 0.5)
            self.assertEqual(again.pairs, first.pairs)
            self.assertEqual(again.flags, first.flags)


if __name__ == "__main__":
    unittest.main()
