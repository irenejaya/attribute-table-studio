# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Geometry and Table Compare, the Map row, in real QGIS on made-up layers:
Link selection both ways (two layers, one layer compared with itself,
filters, a sorted table), the current row's highlight, Auto pan and Auto
zoom, Previous / Next change, the remembered switches and layers removed
while the window is open.

    python tests/qgis/test_compare_map_qgis.py
"""

import os
import sys
import traceback
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402

APP = H.start_qgis()
H.plugin_package()

from qgis.core import (QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry,  # noqa: E402
                       QgsProject, QgsRectangle, QgsVectorLayer)
from qgis.PyQt import sip  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtWidgets import QMessageBox, QTableWidgetSelectionRange  # noqa: E402

from attribute_table_studio import classFactory  # noqa: E402
from attribute_table_studio.core import settings as ST  # noqa: E402
from attribute_table_studio.ui import geotable_compare as GC  # noqa: E402

for _name in ("information", "warning", "critical"):
    setattr(QMessageBox, _name, staticmethod(lambda *a, **k: None))
USER = Qt.ItemDataRole.UserRole
CRS = "EPSG:28356"


def sq(x, y, w=10, h=10):
    return f"POLYGON(({x} {y},{x + w} {y},{x + w} {y + h},{x} {y + h},{x} {y}))"


def layer(name, rows):
    """A memory polygon layer of *rows*: (wkt, LOT_ID, HEIGHT)."""
    lyr = QgsVectorLayer(f"Polygon?crs={CRS}&field=LOT_ID:string(10)&field=HEIGHT:double",
                         name, "memory")
    feats = []
    for wkt, lot, height in rows:
        f = QgsFeature(lyr.fields())
        f.setGeometry(QgsGeometry.fromWkt(wkt))
        f.setAttributes([lot, height])
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(lyr)
    return lyr


def lots():
    """L1, L4, L6 unchanged; L2 moved and taller; L3 taller; L5 gone; L7
    new and far away."""
    old = layer("Lots before", [
        (sq(0, 0), "L1", 3.0), (sq(1000, 0), "L2", 5.0), (sq(2000, 0), "L3", 2.0),
        (sq(3000, 0), "L4", 2.0), (sq(4000, 0), "L5", 1.0), (sq(5000, 0), "L6", 4.0)])
    new = layer("Lots after", [
        (sq(0, 0), "L1", 3.0), (sq(1003, 0), "L2", 6.0), (sq(2000, 0), "L3", 2.5),
        (sq(3000, 0), "L4", 2.0), (sq(5000, 0), "L6", 4.0), (sq(50000, 0), "L7", 1.0)])
    return old, new


def fid_of(lyr, lot):
    return next(f.id() for f in lyr.getFeatures() if f["LOT_ID"] == lot)


class MapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.iface = H.FakeIface()
        cls.iface._main.show()           # the canvas gets its size
        cls.canvas = cls.iface.mapCanvas()
        cls.canvas.setDestinationCrs(QgsCoordinateReferenceSystem(CRS))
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
        for key in ("compare/linkSelection", "compare/highlightRow", "compare/followMap"):
            ST.set_value(key, ST.DEFAULTS[key])

    def tearDown(self):
        if self.plugin.compare_host is not None:
            self.plugin.compare_host.close()
            H.pump()
        sys.excepthook = self._hook
        for lyr in list(QgsProject.instance().mapLayers().values()):
            QgsProject.instance().removeMapLayer(lyr.id())
        self.assertEqual(self.errors, [], "\n".join(self.errors[:3]))

    # helpers ------------------------------------------------------------
    def compare(self, old, new, mode=GC.MATCH_ID, join="LOT_ID"):
        panel = self.plugin.open_compare()
        panel.old_table_combo.setLayer(old)
        panel.new_table_combo.setLayer(new)
        panel.match_combo.setCurrentIndex(panel.match_combo.findData(mode))
        if mode != GC.MATCH_LOCATION:
            panel.join_field_combo.setCurrentIndex(panel.join_field_combo.findText(join))
        panel.geom_compare_cb.setChecked(False)
        panel.columns_to_check = []
        panel.compare_tables()
        MapTests.idle(panel)
        return panel

    @staticmethod
    def row_of(panel, key):
        tbl = panel.results_table
        return next(r for r in range(tbl.rowCount()) if tbl.item(r, 0).data(USER) == key)

    @staticmethod
    def selected_keys(panel):
        """Keys of the wholly selected rows."""
        sm = panel.results_table.selectionModel()
        return {panel._row_key(i.row()) for i in sm.selectedRows()}

    @staticmethod
    def select_rows(panel, keys):
        tbl = panel.results_table
        tbl.clearSelection()
        for key in keys:
            row = MapTests.row_of(panel, key)
            tbl.setRangeSelected(
                QTableWidgetSelectionRange(row, 0, row, tbl.columnCount() - 1), True)
        MapTests.idle(panel)

    @staticmethod
    def idle(panel):
        """The Map row's timers have fired (a busy machine fires them late)."""
        H.pump()
        H.wait_for(lambda: not (panel._push_timer.isActive()
                                or panel._follow_timer.isActive()), 5)
        H.pump()

    def go_to(self, panel, key):
        panel.results_table.setCurrentCell(self.row_of(panel, key), 1)
        MapTests.idle(panel)

    def drawn(self, panel):
        """The highlight items on the map now."""
        scene = self.canvas.scene()
        return [h for h in panel._highlights if h.scene() is scene]

    # tests --------------------------------------------------------------
    def test_01_switches_and_memory(self):
        old, new = lots()
        panel = self.plugin.open_compare()
        self.assertTrue(panel.link_btn.isChecked())
        self.assertTrue(panel.highlight_btn.isChecked())
        self.assertFalse(panel.pan_btn.isChecked())
        self.assertFalse(panel.follow_zoom_btn.isChecked())
        for w in panel.map_widgets:          # the moves wait for results
            self.assertFalse(w.isEnabled())
        for w in (panel.link_btn, panel.highlight_btn, panel.pan_btn,
                  panel.follow_zoom_btn):
            self.assertTrue(w.isEnabled())
        panel.pan_btn.click()
        self.assertEqual(ST.value("compare/followMap"), "pan")
        panel.follow_zoom_btn.click()        # one or neither, as QGIS's form view
        self.assertFalse(panel.pan_btn.isChecked())
        self.assertEqual(ST.value("compare/followMap"), "zoom")
        panel.link_btn.click()
        panel.highlight_btn.click()
        self.assertFalse(ST.value("compare/linkSelection"))
        self.assertFalse(ST.value("compare/highlightRow"))
        self.plugin.compare_host.close()
        H.pump()
        panel = self.plugin.open_compare()   # a new window remembers them
        self.assertFalse(panel.link_btn.isChecked())
        self.assertFalse(panel.highlight_btn.isChecked())
        self.assertTrue(panel.follow_zoom_btn.isChecked())
        panel.follow_zoom_btn.click()
        self.assertEqual(ST.value("compare/followMap"), "none")
        panel = self.compare(old, new)
        for w in (panel.prev_change_btn, panel.next_change_btn, panel.zoom_btn):
            self.assertTrue(w.isEnabled())
        self.assertFalse(panel.map_btn.isEnabled())   # no geometry compared

    def test_02_rows_select_features(self):
        old, new = lots()
        panel = self.compare(old, new)
        tbl = panel.results_table
        self.assertEqual(tbl.rowCount(), 7)
        self.select_rows(panel, ["L2", "L5", "L7"])
        self.assertEqual(set(old.selectedFeatureIds()), {fid_of(old, "L2"), fid_of(old, "L5")})
        self.assertEqual(set(new.selectedFeatureIds()), {fid_of(new, "L2"), fid_of(new, "L7")})
        self.assertEqual(self.selected_keys(panel), {"L2", "L5", "L7"})   # rows kept
        # one cell is enough: its row's features
        tbl.clearSelection()
        tbl.setCurrentCell(self.row_of(panel, "L3"), 2)
        MapTests.idle(panel)
        self.assertEqual(old.selectedFeatureIds(), [fid_of(old, "L3")])
        self.assertEqual(new.selectedFeatureIds(), [fid_of(new, "L3")])
        # rows hidden by the filters are left out
        panel.filter_buttons["Unchanged"].setChecked(False)
        tbl.selectAll()
        MapTests.idle(panel)
        self.assertEqual(sorted(old.selectedFeatureIds()),
                         sorted(fid_of(old, k) for k in ("L2", "L3", "L5")))
        self.assertEqual(sorted(new.selectedFeatureIds()),
                         sorted(fid_of(new, k) for k in ("L2", "L3", "L7")))
        # off: selections stay as they are; on again: the rows' features
        panel.link_btn.click()
        self.select_rows(panel, ["L2"])
        self.assertEqual(len(old.selectedFeatureIds()), 3)
        panel.link_btn.click()
        MapTests.idle(panel)
        self.assertEqual(old.selectedFeatureIds(), [fid_of(old, "L2")])
        self.assertEqual(new.selectedFeatureIds(), [fid_of(new, "L2")])
        # the map does not move
        self.canvas.setExtent(QgsRectangle(-100, -100, 100, 100))
        before = self.canvas.extent()
        self.select_rows(panel, ["L7"])
        self.assertEqual(self.canvas.extent(), before)

    def test_03_features_select_rows(self):
        old, new = lots()
        panel = self.compare(old, new)
        tbl = panel.results_table
        tbl.setCurrentCell(self.row_of(panel, "L1"), 1)
        MapTests.idle(panel)
        new.selectByIds([fid_of(new, "L2"), fid_of(new, "L7")])
        H.pump()
        self.assertEqual(self.selected_keys(panel), {"L2", "L7"})
        self.assertEqual(old.selectedFeatureIds(), [fid_of(old, "L2")])   # the other side follows
        self.assertEqual(tbl.currentRow(), self.row_of(panel, "L1"))     # the current row stays
        self.assertIn("2 row(s) selected from the map", panel.status.message.fullText())
        old.selectByIds([fid_of(old, "L5")])
        H.pump()
        self.assertEqual(self.selected_keys(panel), {"L5"})
        self.assertEqual(new.selectedFeatureIds(), [])
        # a row hidden by the filters stays hidden; the status says so
        panel.filter_buttons["Added"].setChecked(False)
        new.selectByIds([fid_of(new, "L2"), fid_of(new, "L7")])
        H.pump()
        self.assertEqual(self.selected_keys(panel), {"L2"})
        self.assertTrue(tbl.isRowHidden(self.row_of(panel, "L7")))
        self.assertIn("1 selected feature(s) have no row showing", panel.status.message.fullText())
        panel.filter_buttons["Added"].setChecked(True)
        # after a sort the rows are found again
        tbl.sortItems(0, Qt.SortOrder.DescendingOrder)
        H.pump()
        new.selectByIds([fid_of(new, "L3")])
        H.pump()
        self.assertEqual(self.selected_keys(panel), {"L3"})
        # nothing selected on the map: no rows
        new.removeSelection()
        H.pump()
        self.assertEqual(self.selected_keys(panel), set())
        # Zoom to selection selects features without changing the rows
        self.select_rows(panel, ["L5", "L7"])
        panel.zoom_to_selection()
        H.pump()
        self.assertEqual(self.selected_keys(panel), {"L5", "L7"})

    def test_04_one_layer_with_itself(self):
        only = layer("Lots", [(sq(0, 0), "L1", 1.0), (sq(100, 0), "L2", 2.0),
                              (sq(200, 0), "L3", 3.0)])
        panel = self.compare(only, only, GC.MATCH_LOCATION)
        self.assertEqual(panel.results_table.rowCount(), 3)
        self.assertEqual(len(panel._selection_layers), 1)
        keys = [panel._row_key(r) for r in range(3)]
        self.select_rows(panel, keys[:2])
        self.assertEqual(len(only.selectedFeatureIds()), 2)
        only.selectByIds([fid_of(only, "L3")])
        H.pump()
        self.assertEqual(len(self.selected_keys(panel)), 1)
        row = next(iter(panel.results_table.selectionModel().selectedRows())).row()
        self.assertEqual(panel._fid_maps["new"][panel._row_key(row)], fid_of(only, "L3"))
        self.assertEqual(only.selectedFeatureIds(), [fid_of(only, "L3")])

    def test_05_highlight(self):
        old, new = lots()
        panel = self.compare(old, new)
        self.go_to(panel, "L2")
        both = self.drawn(panel)
        self.assertEqual(len(both), 2)                      # OLD and NEW
        self.go_to(panel, "L5")
        self.assertEqual(len(self.drawn(panel)), 1)         # OLD only
        self.assertTrue(all(sip.isdeleted(h) for h in both))
        panel.highlight_btn.click()                         # off: it goes
        self.assertEqual(panel._highlights, [])
        self.go_to(panel, "L2")
        self.assertEqual(self.drawn(panel), [])
        panel.highlight_btn.click()                         # on: the current row
        self.assertEqual(len(self.drawn(panel)), 2)
        panel.filter_buttons["Modified"].setChecked(False)  # its row hidden
        self.assertEqual(panel._highlights, [])
        panel.filter_buttons["Modified"].setChecked(True)
        self.assertEqual(len(self.drawn(panel)), 2)
        items = list(panel._highlights)
        panel.compare_tables()                              # Compare again
        MapTests.idle(panel)
        self.assertTrue(all(sip.isdeleted(h) for h in items))
        self.go_to(panel, "L3")
        items = self.drawn(panel)
        self.assertEqual(len(items), 2)
        self.plugin.compare_host.close()                    # closing the window
        H.pump()
        self.assertTrue(all(sip.isdeleted(h) for h in items))

    def test_06_auto_pan_and_zoom(self):
        old, new = lots()
        panel = self.compare(old, new)
        self.canvas.setExtent(QgsRectangle(-200, -200, 200, 200))
        start = self.canvas.extent()
        self.go_to(panel, "L7")                 # neither: the map stays
        self.assertEqual(self.canvas.extent(), start)
        panel.pan_btn.click()                   # at once, to the current row
        MapTests.idle(panel)
        ext = self.canvas.extent()
        self.assertTrue(ext.contains(QgsRectangle(50000, 0, 50010, 10)))
        self.assertAlmostEqual(ext.width(), start.width(), delta=1)   # same scale
        self.go_to(panel, "L1")
        moved = self.canvas.extent()
        self.assertTrue(moved.contains(QgsRectangle(0, 0, 10, 10)))
        self.go_to(panel, "L1")
        panel.results_table.setCurrentCell(self.row_of(panel, "L4"), 1)
        MapTests.idle(panel)
        self.assertTrue(self.canvas.extent().contains(QgsRectangle(3000, 0, 3010, 10)))
        here = self.canvas.extent()
        self.go_to(panel, "L4")                 # in view: no pan
        self.assertEqual(self.canvas.extent(), here)
        panel.follow_zoom_btn.click()
        self.assertFalse(panel.pan_btn.isChecked())
        self.go_to(panel, "L2")                 # OLD at 1000, NEW at 1003
        ext = self.canvas.extent()
        self.assertTrue(ext.contains(QgsRectangle(1000, 0, 1013, 10)))
        self.assertLess(ext.width(), 100)
        self.assertAlmostEqual(ext.center().x(), 1006.5, delta=1)

    def test_07_previous_next_change(self):
        rows = []
        for i in range(30):
            rows.append((sq(i * 100, 0), f"P{i:02d}", float(i)))
        old = layer("Plots before", rows)
        changed = [(w, lot, h + (1 if int(lot[1:]) % 4 == 0 else 0)) for w, lot, h in rows]
        new = layer("Plots after", changed[:-3] + [(sq(9000, 0), "P99", 1.0)])
        panel = self.compare(old, new)
        tbl = panel.results_table
        tbl.sortItems(1, Qt.SortOrder.DescendingOrder)
        panel.filter_buttons["Deleted"].setChecked(False)
        expected = [r for r in range(tbl.rowCount())
                    if not tbl.isRowHidden(r) and tbl.item(r, 0).text() != "Unchanged"]
        self.assertGreater(len(expected), 5)
        tbl.setCurrentCell(-1, -1)
        seen = []
        for _ in expected:
            panel.next_change_btn.click()
            seen.append(tbl.currentRow())
        self.assertEqual(seen, expected)
        MapTests.idle(panel)
        key = panel._row_key(expected[-1])
        self.assertEqual(self.selected_keys(panel), {key})      # the row is selected
        self.assertEqual(new.selectedFeatureIds(), [panel._fid_maps["new"][key]])
        panel.next_change_btn.click()
        self.assertEqual(tbl.currentRow(), expected[-1])
        self.assertIn("No change below", panel.status.message.fullText())
        back = []
        for _ in expected[:-1]:
            panel.prev_change_btn.click()
            back.append(tbl.currentRow())
        self.assertEqual(back, expected[-2::-1])
        panel.prev_change_btn.click()
        self.assertIn("No change above", panel.status.message.fullText())
        # the map follows with Auto zoom
        panel.follow_zoom_btn.click()
        panel.next_change_btn.click()
        MapTests.idle(panel)
        key = panel._row_key(tbl.currentRow())
        feat = new.getFeature(panel._fid_maps["new"][key])
        self.assertTrue(self.canvas.extent().contains(feat.geometry().boundingBox()))
        self.assertLess(self.canvas.extent().width(), 100)

    def test_08_layers_removed(self):
        old, new = lots()
        panel = self.compare(old, new)
        self.go_to(panel, "L2")
        self.assertEqual(len(self.drawn(panel)), 2)
        items = list(panel._highlights)
        QgsProject.instance().removeMapLayer(new.id())
        H.pump()
        self.assertTrue(all(sip.isdeleted(h) for h in items))
        self.assertEqual(len(panel._selection_layers), 1)
        self.go_to(panel, "L3")                     # OLD alone now
        self.assertEqual(len(self.drawn(panel)), 1)
        self.select_rows(panel, ["L5"])
        self.assertEqual(old.selectedFeatureIds(), [fid_of(old, "L5")])
        old.selectByIds([fid_of(old, "L2")])
        H.pump()
        self.assertEqual(self.selected_keys(panel), {"L2"})
        QgsProject.instance().removeMapLayer(old.id())
        H.pump()
        self.assertEqual(panel._highlights, [])
        self.assertEqual(panel._selection_layers, [])
        panel.pan_btn.click()
        self.go_to(panel, "L4")                     # nothing to show: no error
        panel.next_change_btn.click()
        self.select_rows(panel, ["L1", "L2"])
        self.assertEqual(panel._highlights, [])


if __name__ == "__main__":
    H.run_tests(APP)
