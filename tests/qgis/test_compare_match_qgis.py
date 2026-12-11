# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Geometry and Table Compare, matching by location, in real QGIS on
made-up layers: the Match box, pairing polygons, points and lines, splits,
merges and ties, By ID then location, Validate, decisions, Zoom to
selection and the three exports.  By ID field is checked byte for byte by
test_compare_regression.py.

    python tests/qgis/test_compare_match_qgis.py
"""

import csv
import os
import sys
import tempfile
import traceback
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402

APP = H.start_qgis()
H.plugin_package()

from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransform,  # noqa: E402
                       QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer)
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox  # noqa: E402

from attribute_table_studio import classFactory  # noqa: E402
from attribute_table_studio.ui import geotable_compare as GC  # noqa: E402

OUT = tempfile.mkdtemp(prefix="gts_match_")
_next_save = []
QFileDialog.getSaveFileName = staticmethod(
    lambda *a, **k: (_next_save.pop(0) if _next_save else os.path.join(OUT, "x.csv"), ""))
for _name in ("information", "warning", "critical"):
    setattr(QMessageBox, _name, staticmethod(lambda *a, **k: None))
USER = Qt.ItemDataRole.UserRole


def layer(name, kind, rows, crs="EPSG:28356", extra=""):
    """A memory layer of *rows*: (wkt, NAME, HEIGHT[, extra values])."""
    lyr = QgsVectorLayer(f"{kind}?crs={crs}&field=NAME:string(20)&field=HEIGHT:double{extra}",
                         name, "memory")
    feats = []
    for row in rows:
        f = QgsFeature(lyr.fields())
        if row[0]:
            f.setGeometry(QgsGeometry.fromWkt(row[0]))
        f.setAttributes(list(row[1:]))
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(lyr)
    return lyr


def sq(x, y, w=10, h=10):
    return f"POLYGON(({x} {y},{x + w} {y},{x + w} {y + h},{x} {y + h},{x} {y}))"


def blocks():
    """OLD and NEW blocks: A split (A, A2), B moved, C and D merged (CD), E
    gone, F new."""
    old = layer("Blocks before", "Polygon", [
        (sq(0, 0), "A", 3.0), (sq(20, 0), "B", 5.0), (sq(40, 0, 6), "C", 2.0),
        (sq(46, 0, 4), "D", 2.0), (sq(80, 0), "E", 1.0)])
    new = layer("Blocks after", "Polygon", [
        (sq(0, 0, 6), "A", 3.0), (sq(6, 0, 4), "A2", 3.0), (sq(20.5, 0), "B", 6.0),
        (sq(40, 0), "CD", 2.0), (sq(200, 0), "F", 1.0)])
    return old, new


class MatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.iface = H.FakeIface()
        cls.plugin = classFactory(cls.iface)
        cls.plugin.initGui()

    @classmethod
    def tearDownClass(cls):
        cls.plugin.unload()

    def setUp(self):
        self.errors = []
        self._hook = sys.excepthook
        sys.excepthook = lambda t, v, tb: self.errors.append(
            "".join(traceback.format_exception(t, v, tb)))

    def tearDown(self):
        sys.excepthook = self._hook
        self.assertEqual(self.errors, [], "\n".join(self.errors[:3]))

    def compare(self, old, new, mode, distance=1.0, join=None, geom=False):
        panel = self.plugin.open_compare()
        panel.old_table_combo.setLayer(old)
        panel.new_table_combo.setLayer(new)
        panel.match_combo.setCurrentIndex(panel.match_combo.findData(mode))
        panel.match_dist_spin.setValue(distance)
        if join:
            panel.join_field_combo.setCurrentIndex(panel.join_field_combo.findText(join))
        panel.geom_compare_cb.setChecked(geom)
        panel.columns_to_check = []
        panel.compare_tables()
        return panel

    @staticmethod
    def rows(panel):
        """{row key: {column name: text}} and the column names."""
        tbl = panel.results_table
        names = [tbl.horizontalHeaderItem(c).text() for c in range(tbl.columnCount())]
        out = {}
        for r in range(tbl.rowCount()):
            out[tbl.item(r, 0).data(USER)] = {
                n: tbl.item(r, c).text() if tbl.item(r, c) else "" for c, n in enumerate(names)}
        return out, names

    # ------------------------------------------------------------------
    def test_01_match_box(self):
        old, new = blocks()
        panel = self.plugin.open_compare()
        panel.old_table_combo.setLayer(old)
        panel.new_table_combo.setLayer(new)
        self.assertEqual(panel.match_combo.currentData(), GC.MATCH_ID)
        self.assertTrue(panel.join_box.isVisibleTo(panel))
        self.assertFalse(panel.match_dist_box.isVisibleTo(panel))
        panel.match_combo.setCurrentIndex(panel.match_combo.findData(GC.MATCH_LOCATION))
        self.assertFalse(panel.join_box.isVisibleTo(panel))
        self.assertTrue(panel.match_dist_box.isVisibleTo(panel))
        self.assertEqual(panel.match_dist_spin.suffix(), " m")
        self.assertTrue(panel.compare_button.isEnabled())
        panel.match_combo.setCurrentIndex(panel.match_combo.findData(GC.MATCH_ID_LOCATION))
        self.assertTrue(panel.join_box.isVisibleTo(panel))
        self.assertTrue(panel.match_dist_box.isVisibleTo(panel))
        # points against polygons cannot be paired by location
        pts = layer("Points", "Point", [("POINT(1 1)", "P", 1.0)])
        panel.match_combo.setCurrentIndex(panel.match_combo.findData(GC.MATCH_LOCATION))
        panel.new_table_combo.setLayer(pts)
        self.assertFalse(panel.compare_button.isEnabled())
        self.assertIn("same geometry type", panel.status.message.fullText())
        panel.match_combo.setCurrentIndex(panel.match_combo.findData(GC.MATCH_ID))
        self.assertTrue(panel.compare_button.isEnabled())
        # degrees: the tooltip says so
        geo = layer("Geographic", "Polygon", [(sq(150, -34, 0.1, 0.1), "G", 1.0)],
                    crs="EPSG:4326")
        panel.match_combo.setCurrentIndex(panel.match_combo.findData(GC.MATCH_LOCATION))
        panel.new_table_combo.setLayer(geo)
        self.assertEqual(panel.match_dist_spin.suffix(), " deg")
        self.assertIn("degrees", panel.match_dist_spin.toolTip())

    def test_02_polygons_split_and_merge(self):
        old, new = blocks()
        panel = self.compare(old, new, GC.MATCH_LOCATION, geom=True)
        rows, names = self.rows(panel)
        self.assertEqual(names[2:5], ["_match", "_old_fid", "_new_fid"])
        self.assertEqual(list(rows), ["OLD 1 / NEW 1", "NEW 2", "OLD 2 / NEW 3",
                                      "OLD 3 / NEW 4", "NEW 5", "OLD 4", "OLD 5"])
        a = rows["OLD 1 / NEW 1"]
        self.assertEqual((a["Change"], a["_match"], a["_old_fid"], a["_new_fid"]),
                         ("Modified", "Location, 60.0% in common, Split", "1", "1"))
        self.assertEqual(rows["NEW 2"]["Change"], "Added")
        self.assertEqual(rows["NEW 2"]["_match"], "Split")
        self.assertEqual(rows["OLD 2 / NEW 3"]["HEIGHT"], "5.0 → 6.0")
        self.assertEqual(rows["OLD 3 / NEW 4"]["_match"], "Location, 60.0% in common, Merged")
        self.assertEqual(rows["OLD 3 / NEW 4"]["NAME"], "C → CD")
        self.assertEqual((rows["OLD 4"]["Change"], rows["OLD 4"]["_match"]),
                         ("Deleted", "Merged"))
        self.assertEqual((rows["OLD 5"]["Change"], rows["OLD 5"]["_match"]), ("Deleted", ""))
        self.assertEqual((rows["NEW 5"]["Change"], rows["NEW 5"]["_match"]), ("Added", ""))
        self.assertEqual(panel.flag_summary_label.text(), "4 flagged")
        tip = panel.results_table.item(0, names.index("_match")).toolTip()
        self.assertIn("OLD feature 1 and NEW feature 1", tip)
        self.assertIn("Split: NEW 2 also came from OLD 1", tip)
        counts = panel._compare_info["counts"]
        self.assertEqual(counts, {"Added": 2, "Deleted": 2, "Modified": 3, "Unchanged": 0})
        self.assertEqual(panel._compare_info["match"], "By location (within 1 m)")
        # the geometry of each pair is compared (B moved half a metre)
        b = rows["OLD 2 / NEW 3"]
        self.assertEqual(b["_geom_status"], "Changed")
        # the value filter finds the flags
        panel.filter_field_combo.setCurrentIndex(panel.filter_field_combo.findText("_match"))
        panel.search_edit.setText("Merged")
        shown = [r for r in range(panel.results_table.rowCount())
                 if not panel.results_table.isRowHidden(r)]
        self.assertEqual(len(shown), 2)
        panel.search_edit.setText("")
        # Zoom to selection selects the pair's features in both layers
        panel.results_table.clearSelection()
        panel.results_table.selectRow(list(rows).index("OLD 3 / NEW 4"))
        panel.zoom_to_selection()
        self.assertEqual(old.selectedFeatureIds(), [3])
        self.assertEqual(new.selectedFeatureIds(), [4])

    def test_03_points_ties_and_crs(self):
        # OLD in degrees, NEW in metres: OLD is moved into NEW's CRS and the
        # distance is in metres
        to_geo = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:28356"),
                                        QgsCoordinateReferenceSystem("EPSG:4326"),
                                        QgsProject.instance())

        def geo(x, y):
            g = QgsGeometry.fromWkt(f"POINT({x} {y})")
            g.transform(to_geo)
            return g.asWkt(12)
        old = layer("Trees before", "Point", [
            (geo(300000, 6250000), "T1", 10.0), (geo(300100, 6250000), "T2", 12.0),
            (geo(300200, 6250000), "T3", 8.0), (None, "T4", 1.0)], crs="EPSG:4326")
        # T1 moved 0.4 m, two trees as near to T2 (0.5 m each side), T3 gone,
        # T9 new
        new = layer("Trees after", "Point", [
            ("POINT(300000.4 6250000)", "T1", 10.0), ("POINT(300100.5 6250000)", "T2b", 12.0),
            ("POINT(300099.5 6250000)", "T2a", 12.0), ("POINT(300500 6250000)", "T9", 4.0)])
        panel = self.compare(old, new, GC.MATCH_LOCATION, distance=1.0)
        rows, _names = self.rows(panel)
        t1 = rows["OLD 1 / NEW 1"]
        self.assertEqual(t1["_match"], "Location, 0.4 m apart")
        self.assertEqual(t1["Change"], "Unchanged")
        # T2b (NEW 2) and T2a (NEW 3) are as near to T2: a tie, the lower
        # feature ID is paired; both rows are flagged
        pair = rows["OLD 2 / NEW 2"]
        self.assertEqual(pair["_match"], "Location, 0.5 m apart, Ambiguous")
        self.assertEqual((rows["NEW 3"]["Change"], rows["NEW 3"]["_match"]),
                         ("Added", "Ambiguous"))
        self.assertIn("NEW 3 matched as well",
                      panel.results_table.item(list(rows).index("OLD 2 / NEW 2"),
                                               _names.index("_match")).toolTip())
        self.assertEqual(rows["NEW 4"]["Change"], "Added")       # T9: nothing near
        self.assertEqual(rows["OLD 3"]["Change"], "Deleted")     # T3
        self.assertEqual(rows["OLD 4"]["Change"], "Deleted")     # T4: no geometry
        # Validate says what would happen
        panel.validate_data()
        text = panel.validation_label.text()
        self.assertIn("By location: <b>2</b> pair(s)", text)
        self.assertIn("OLD: <b>1</b> record(s) without a geometry", text)
        self.assertIn("<b>2</b> Ambiguous", text)

    def test_04_lines(self):
        old = layer("Pipes before", "LineString", [
            ("LINESTRING(0 0, 100 0)", "P1", 1.0), ("LINESTRING(0 50, 100 50)", "P2", 1.0)])
        new = layer("Pipes after", "LineString", [
            ("LINESTRING(0 0.3, 100 0.3)", "P1", 1.0), ("LINESTRING(0 50, 60 50)", "P2", 1.0),
            ("LINESTRING(60 50, 100 50)", "P2b", 1.0)])
        panel = self.compare(old, new, GC.MATCH_LOCATION, distance=0.5)
        rows, _names = self.rows(panel)
        self.assertEqual(rows["OLD 1 / NEW 1"]["_match"], "Location, 100.0% in common")
        self.assertTrue(rows["OLD 2 / NEW 2"]["_match"].endswith("Split"))
        self.assertEqual(rows["NEW 3"]["_match"], "Split")

    def test_05_id_then_location(self):
        extra = "&field=BLOCK_ID:string(10)"
        old = layer("Lots before", "Polygon", [
            (sq(0, 0), "A", 1.0, "L1"), (sq(20, 0), "B", 1.0, "L2"),
            (sq(40, 0), "C", 1.0, None), (sq(60, 0), "D", 1.0, "L4")], extra=extra)
        new = layer("Lots after", "Polygon", [
            (sq(60, 0), "D", 1.0, "L4"), (sq(0, 0), "A", 2.0, "L1"),
            (sq(40, 0), "C", 1.0, "L3"), (sq(20.2, 0), "B", 1.0, "L2X")], extra=extra)
        panel = self.compare(old, new, GC.MATCH_ID_LOCATION, join="BLOCK_ID")
        rows, _names = self.rows(panel)
        # L1 and L4 pair by ID (their rows first), the rest by location
        self.assertEqual(list(rows)[:2], ["L1", "L4"])
        self.assertEqual(rows["L1"]["_match"], "ID")
        self.assertEqual(rows["L1"]["HEIGHT"], "1.0 → 2.0")
        self.assertEqual(rows["L4"]["Change"], "Unchanged")
        b = rows["OLD 2 / NEW 4"]
        self.assertTrue(b["_match"].startswith("Location, "), b["_match"])
        self.assertEqual(b["BLOCK_ID"], "L2 → L2X")
        c = rows["OLD 3 / NEW 3"]
        self.assertEqual(c["BLOCK_ID"], " → L3")
        self.assertEqual(panel._compare_info["match"],
                         "By ID (BLOCK_ID), then location (within 1 m)")
        panel.validate_data()
        text = panel.validation_label.text()
        self.assertIn("By ID: <b>2</b> pair(s)", text)
        self.assertIn("record(s) with NULL / empty join field: these are paired by location",
                      text)

    def test_06_decisions_and_exports(self):
        old, new = blocks()
        panel = self.compare(old, new, GC.MATCH_LOCATION)
        tbl = panel.results_table
        keys = [tbl.item(r, 0).data(USER) for r in range(tbl.rowCount())]
        panel._decide_rows([keys.index("OLD 2 / NEW 3")], "Rejected")
        panel._decide_rows([keys.index("NEW 2")], "Accepted")
        # CSV: the match columns after Change, as shown
        path = os.path.join(OUT, "match.csv")
        _next_save.append(path)
        panel.export_results()
        with open(path, encoding="utf-8") as f:
            table = list(csv.reader(f))
        self.assertEqual(table[0][:4], ["Change", "_match", "_old_fid", "_new_fid"])
        by_fids = {(r[2], r[3]): r for r in table[1:]}
        self.assertEqual(by_fids[("2", "3")][-1], "Rejected")
        self.assertEqual(by_fids[("2", "3")][table[0].index("HEIGHT")], "5.0")   # OLD kept
        self.assertEqual(by_fids[("", "2")][1], "Split")
        # GeoPackage: the same columns, typed
        gpkg = os.path.join(OUT, "match.gpkg")
        _next_save.append(gpkg)
        panel.export_features()
        added = QgsVectorLayer(f"{gpkg}|layername=added", "added", "ogr")
        self.assertTrue(added.isValid())
        names = [f.name() for f in added.fields()]
        for name in GC.MATCH_COLUMNS:
            self.assertIn(name, names)
        values = sorted((f["_new_fid"], f["_match"], f["DECISION"]) for f in added.getFeatures())
        self.assertEqual(values, [(2, "Split", "Accepted"), (5, "", "Pending")])
        self.assertTrue(added.fields().field("_new_fid").isNumeric())
        # Excel: the summary names the match
        if GC.HAS_OPENPYXL:
            from openpyxl import load_workbook
            xlsx = os.path.join(OUT, "match.xlsx")
            _next_save.append(xlsx)
            panel.export_xlsx()
            ws = load_workbook(xlsx)["Summary"]
            meta = {ws.cell(row=r, column=1).value: ws.cell(row=r, column=2).value
                    for r in range(1, ws.max_row + 1)}
            self.assertEqual(meta["Match"], "By location (within 1 m)")
            self.assertEqual(meta["Join field"], "—")
            self.assertTrue(meta["Rows flagged"].startswith("4 "))
        for lyr in list(QgsProject.instance().mapLayers().values()):
            if lyr.source().startswith(gpkg):
                QgsProject.instance().removeMapLayer(lyr.id())

    def test_07_by_id_field_unchanged(self):
        extra = "&field=BLOCK_ID:string(10)"
        old = layer("Ids before", "Polygon", [(sq(0, 0), "A", 1.0, "L1")], extra=extra)
        new = layer("Ids after", "Polygon", [(sq(50, 0), "A", 1.0, "L1")], extra=extra)
        panel = self.compare(old, new, GC.MATCH_ID, join="BLOCK_ID")
        rows, names = self.rows(panel)
        self.assertEqual(list(rows), ["L1"])
        for name in GC.MATCH_COLUMNS:
            self.assertNotIn(name, names)
        self.assertEqual(panel.flag_summary_label.text(), "")
        self.assertNotIn("match", panel._compare_info)


if __name__ == "__main__":
    unittest.main(verbosity=2)
