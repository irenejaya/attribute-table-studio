# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Coded values in Attribute Explorer, in real QGIS on made-up tables: a
field with a Value Map, Value Relation, Relation Reference or Date/Time
widget shows what QGIS's attribute table shows (checked against QGIS's own
field formatters), and its cards, value list, filters, Find and sorting
follow the names.

    python tests/qgis/test_coded_qgis.py
"""

import os
import sys
import traceback
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402

APP = H.start_qgis()
H.plugin_package()

from qgis.core import (QgsApplication, QgsEditorWidgetSetup, QgsFeature,  # noqa: E402
                       QgsProject, QgsRelation, QgsVectorLayer)
from qgis.PyQt.QtCore import QDate, QDateTime, QPoint, Qt, QTime  # noqa: E402
from qgis.PyQt.QtGui import QGuiApplication  # noqa: E402
from qgis.PyQt.QtWidgets import QApplication, QMenu, QMessageBox  # noqa: E402

from attribute_table_studio import classFactory  # noqa: E402
from attribute_table_studio.core import compact as CP  # noqa: E402
from attribute_table_studio.core import fields as F  # noqa: E402
from attribute_table_studio.core import filters as FL  # noqa: E402
from attribute_table_studio.core import labels as LB  # noqa: E402
from attribute_table_studio.core import stats as S  # noqa: E402
from attribute_table_studio.ui import attribute_explorer as AE  # noqa: E402
from attribute_table_studio.ui.explorer_header import ProfileDetails  # noqa: E402

for _name in ("information", "warning", "critical"):
    setattr(QMessageBox, _name, staticmethod(lambda *a, **k: None))

LAND_USE_MAP = {"map": [{"Residential": "RESIDENTIAL"}, {"Commercial": "COMMERCIAL"},
                        {"Rural": "RURAL"}, {"Other uses": "OTHER"}]}    # INDUSTRIAL: no name
ZONE_MAP = {"map": [{"Low density": "1"}, {"Medium density": "2"},
                    {"High density": "3"}, {"Centre": "4"}]}             # 5: no name


def idle(panel):
    return (panel._has_result and not panel.runner.busy and not panel._data_timer.isActive()
            and not panel._refresh_timer.isActive()
            and len(panel.profiles) >= len(panel.model.fields))


def settle(panel):
    assert H.wait_for(lambda: idle(panel), 60)
    H.settle(0.05)
    assert H.wait_for(lambda: idle(panel), 60)


def represent(layer, idx, value):
    """What QGIS's attribute table shows (its field formatter)."""
    setup = layer.editorWidgetSetup(idx)
    fmt = QgsApplication.fieldFormatterRegistry().fieldFormatter(setup.type())
    return fmt.representValue(layer, idx, setup.config(), None, value)


def menu_labels(build):
    """The commands of the menu *build* opens (QMenu.exec patched)."""
    real, seen = QMenu.exec, []

    def fake(menu, *args, **kwargs):
        seen.extend((a.text(), a) for a in menu.actions() if a.text())
        return None
    QMenu.exec = fake
    try:
        build()
    finally:
        QMenu.exec = real
    return dict(seen)


class CodedTests(unittest.TestCase):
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
        self.layers = []

    def tearDown(self):
        for layer in self.layers:
            host = self.plugin.explorers.get(layer.id())
            if host is not None:
                host.close()
        H.settle(0.1)
        sys.excepthook = self._hook
        self.assertEqual(self.errors, [], "\n".join(self.errors[:3]))

    def open(self, layer):
        self.layers.append(layer)
        self.iface.setActiveLayer(layer)
        panel = self.plugin.open_explorer(layer)
        panel.window().resize(1300, 640)
        settle(panel)
        return panel

    def parcels(self, name):
        layer = H.demo_layer(n=300, seed=41, name=name)
        idx = layer.fields().indexOf
        layer.setEditorWidgetSetup(idx("LAND_USE"), QgsEditorWidgetSetup("ValueMap",
                                                                         LAND_USE_MAP))
        layer.setEditorWidgetSetup(idx("ZONE_CODE"), QgsEditorWidgetSetup("ValueMap",
                                                                          ZONE_MAP))
        return layer

    def all_values(self, layer, idx):
        return [f.attribute(idx) for f in layer.getFeatures()]

    def filtered(self, panel, logical, flt):
        panel.header.cells[logical].set_filter(flt, emit=True)
        settle(panel)
        return set(panel.model.fids)

    # ------------------------------------------------------------------
    def test_01_value_map_text_field(self):
        layer = self.parcels("Coded parcels A")
        p = self.open(layer)
        lu = layer.fields().indexOf("LAND_USE")
        m = p.model
        # the cells show what QGIS's attribute table shows
        self.assertIn(lu, m.shown)
        for row in range(0, len(m.fids), 7):
            value = m.raw_value(row, lu)
            if not F.is_null(value):
                self.assertEqual(m.display_text(row, lu), represent(layer, lu, value))
        texts = {m.display_text(r, lu) for r in range(len(m.fids))}
        self.assertIn("Residential", texts)
        self.assertIn("(INDUSTRIAL)", texts)              # no name: as QGIS shows it
        row = next(r for r in range(len(m.fids)) if m.raw_value(r, lu) == "COMMERCIAL")
        tip = m.data(m.index(row, lu), Qt.ItemDataRole.ToolTipRole)
        self.assertIn("Commercial", tip)
        self.assertIn("Stored value: COMMERCIAL", tip)
        self.assertIn("Value Map widget", m.headerData(
            lu, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole))
        # card, value list and the full statistics list the names
        card = p.header.cards[lu]
        self.assertEqual(card.value_name("RESIDENTIAL"), "Residential")
        entries = p._values_for(lu)
        names = [e[1] for e in entries[1:]]
        self.assertEqual(names, sorted(names, key=lambda t: (t.lower(), t)))
        # the value list keeps that order (not the order of the stored codes)
        cell = p.header.cells[lu]
        cell._pick_values()
        picker = [w for w in QApplication.topLevelWidgets()
                  if w.isVisible() and w.objectName() == "gtsPopup"][-1]
        listed = [picker.tree.topLevelItem(i).text(0)
                  for i in range(picker.tree.topLevelItemCount())]
        self.assertEqual(listed[1:], names)
        picker.tree.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        self.assertEqual([picker.tree.topLevelItem(i).text(0) for i in range(1, len(listed))],
                         names[::-1])
        picker.close()
        counts = {e[0]: e[2] for e in entries}
        stored = self.all_values(layer, lu)
        self.assertEqual(counts["COMMERCIAL"], stored.count("COMMERCIAL"))
        pop = ProfileDetails(lu, "LAND_USE", m.kinds[lu], p.profiles[lu], "All", p.theme,
                             p.metrics, p, {}, m.shown[lu])
        self.assertIn("Residential", [r[0] for r in pop.dist.rows])
        self.assertIn("RESIDENTIAL", pop.dist.keys)
        pop.close()
        # typed filters match the names; the map filter gets the same records
        total = len(stored)
        want = {f.id() for f in layer.getFeatures()
                if f["LAND_USE"] in ("RESIDENTIAL",)}
        got = self.filtered(p, lu, FL.ColumnFilter("LAND_USE", F.TEXT, "contains", "resid"))
        self.assertEqual(got, want)
        got = self.filtered(p, lu, FL.ColumnFilter("LAND_USE", F.TEXT, "ncontains", "resid"))
        self.assertEqual(len(got), total - len(want))
        got = self.filtered(p, lu, FL.ColumnFilter("LAND_USE", F.TEXT, "eq", "Commercial"))
        self.assertEqual(len(got), stored.count("COMMERCIAL"))
        got = self.filtered(p, lu, FL.ColumnFilter("LAND_USE", F.TEXT, "starts", "o"))
        self.assertEqual(len(got), stored.count("OTHER"))
        got = self.filtered(p, lu, FL.ColumnFilter("LAND_USE", F.TEXT, "contains", "zzz"))
        self.assertEqual(got, set())
        got = self.filtered(p, lu, FL.ColumnFilter("LAND_USE", F.TEXT, "in",
                                                   values=["COMMERCIAL", "RURAL"]))
        self.assertEqual(len(got), stored.count("COMMERCIAL") + stored.count("RURAL"))
        self.assertIn("Commercial", p.header.cells[lu]._values_summary())
        self.assertIn("Commercial", "; ".join(p._filters_text))
        p.header.cells[lu].set_filter(None, emit=True)
        settle(p)
        # Find matches the names; Replace leaves this field alone
        bar = p.find_bar
        bar.open()
        bar.find_box.edit.setText("Residential")
        self.assertTrue(H.wait_for(lambda: not bar._timer.isActive()
                                   and not bar._runner.busy, 30))
        H.settle(0.2)
        cols = bar.cols
        hits_lu = [h for h in bar.hits if cols[h % len(cols)] == lu]
        self.assertEqual(len(hits_lu), stored.count("RESIDENTIAL"))
        self.assertFalse(bar._replaceable(lu))
        bar.dismiss()
        # Copy Cell Value copies the name, Copy Raw Value the stored value
        rect = p.view.visualRect(m.index(row, lu))
        acts = menu_labels(lambda: p._context_menu(p.view.viewport().mapToGlobal(
            rect.center()), row, lu))
        acts["Copy Raw Value"].trigger()
        self.assertEqual(QGuiApplication.clipboard().text(), "COMMERCIAL")
        acts["Copy Cell Value"].trigger()
        self.assertEqual(QGuiApplication.clipboard().text(), "Commercial")
        other = layer.fields().indexOf("PARCEL_ID")
        acts = menu_labels(lambda: p._context_menu(QPoint(10, 10), row, other))
        self.assertNotIn("Copy Raw Value", acts)          # only where a name shows
        # Visualize Statistics names its bars as the widget does
        chart = p.visualize_statistics(lu)
        self.assertTrue(H.wait_for(lambda: chart.col is not None and chart.col.name == "LAND_USE"
                                   and not chart.reader.busy and not p.runner.busy, 60))
        self.assertIn("Residential", chart.col.labels)
        self.assertIn("(INDUSTRIAL)", chart.col.labels)
        zc = layer.fields().indexOf("ZONE_CODE")
        chart = p.visualize_statistics(zc)
        self.assertTrue(H.wait_for(lambda: chart.col is not None and chart.col.name == "ZONE_CODE"
                                   and not chart.reader.busy and not p.runner.busy, 60))
        from attribute_table_studio.core import charts as C
        C.ensure_categories(chart.col)
        self.assertIn("High density", chart.col.labels)
        p.chart_host.close()

    def test_02_sorting_follows_the_names(self):
        def expected(layer, logical, desc, name):
            rows = [(f.id(), f.attribute(logical)) for f in layer.getFeatures()]
            nulls = [fid for fid, v in rows if F.is_null(v)]
            present = [(fid, v) for fid, v in rows if not F.is_null(v)]
            present.sort(key=lambda fv: CP.name_key(name, fv[1]), reverse=desc)
            order = [fid for fid, _v in present]
            return order + nulls if desc else nulls + order

        for kept in (False, True):
            old = AE.QUICK_ROWS_LIMIT
            if kept:                              # kept columns: sorted without reading
                AE.QUICK_ROWS_LIMIT = 50
            try:
                layer = self.parcels(f"Coded parcels B{int(kept)}")
                p = self.open(layer)
                m = p.model
                store = p._usable_store()
                for name in ("LAND_USE", "ZONE_CODE"):
                    logical = layer.fields().indexOf(name)
                    self.assertEqual(store is not None and logical in store.columns, kept)
                    for desc in (False, True):
                        p.sort = (logical, desc)
                        p.refresh(sort_only=True)
                        settle(p)
                        self.assertEqual(list(m.fids),
                                         expected(layer, logical, desc, m.name_of(logical)),
                                         (name, desc, kept))
                        shown = [m.display_text(r, logical) for r in range(len(m.fids))
                                 if not F.is_null(m.raw_value(r, logical))]
                        keys = [(t.lower(), t) for t in shown]
                        self.assertEqual(keys, sorted(keys, reverse=desc))
                p.sort = None
                p.refresh(sort_only=True)
                settle(p)
            finally:
                AE.QUICK_ROWS_LIMIT = old

    def test_03_number_codes_card_and_statistics(self):
        layer = self.parcels("Coded parcels C")
        p = self.open(layer)
        m = p.model
        zc = layer.fields().indexOf("ZONE_CODE")
        self.assertTrue(m.shows_names(zc))
        prof = p.profiles[zc]
        stored = self.all_values(layer, zc)
        self.assertEqual(dict(prof.frequencies), {v: stored.count(v) for v in set(stored)})
        card = p.header.cards[zc]
        self.assertEqual(card.value_name(3), "High density")
        self.assertEqual(card.value_name(5), "(5)")
        self.assertNotIn("Mean", card._tooltip())
        entries = {e[0]: (e[1], e[2]) for e in p._values_for(zc)}
        self.assertEqual(entries[2], ("Medium density", stored.count(2)))
        pop = ProfileDetails(zc, "ZONE_CODE", m.kinds[zc], prof, "All", p.theme,
                             p.metrics, p, {}, m.shown[zc])
        self.assertFalse(pop.dist.bins)
        self.assertNotIn("Mean", [r[0] for r in pop.summary])
        self.assertEqual(pop.dist.rows[0][0], "High density")      # 3: the most common
        pop.close()
        # the counts also come from kept columns and from plain builders
        b = S.builder(F.INTEGER, coded=True)
        for v in (3, 1, None, 3, 2):
            b.add(v)
        self.assertEqual(b.profile().frequencies, [(3, 2), (1, 1), (2, 1)])
        b = S.builder(F.INTEGER, keep=True, coded=True)
        for v in (3, 1, None, 3, 2):
            b.add(v)
        self.assertEqual(b.profile().frequencies, [(3, 2), (1, 1), (2, 1)])
        self.assertEqual(S.builder(F.INTEGER).profile().frequencies, [])
        # number filters still compare the stored codes
        got = self.filtered(p, zc, FL.ColumnFilter("ZONE_CODE", F.INTEGER, "ge", "4"))
        self.assertEqual(len(got), sum(1 for v in stored if v >= 4))
        p.header.cells[zc].set_filter(None, emit=True)
        settle(p)

    def test_04_value_relation_reference_and_dates_as_qgis(self):
        zones = QgsVectorLayer("None?field=zid:integer&field=zname:string(30)"
                               "&field=kind:string(5)", "Made-up zones", "memory")
        owners = QgsVectorLayer("None?field=oid:integer&field=oname:string(30)",
                                "Made-up owners", "memory")
        lots = QgsVectorLayer(
            "None?field=id:integer&field=zone_id:integer&field=zone_a:integer"
            "&field=zones:string(20)&field=owner_id:integer&field=surveyed:date"
            "&field=stamp:datetime&field=opens:time", "Made-up lots", "memory")
        for lyr, rows in ((zones, [(1, "Low density", "a"), (2, "High density", "b"),
                                   (3, "Mixed use", "a")]),
                          (owners, [(10, "Council"), (11, "Private"), (12, "State")])):
            feats = []
            for r in rows:
                f = QgsFeature(lyr.fields())
                f.setAttributes(list(r))
                feats.append(f)
            lyr.dataProvider().addFeatures(feats)
        rows = [(1, 2, 2, "{1,3}", 10, QDate(2026, 3, 1),
                 QDateTime(QDate(2026, 3, 1), QTime(8, 30)), QTime(13, 5)),
                (2, 1, 1, "{2}", 11, QDate(2025, 12, 24),
                 QDateTime(QDate(2025, 12, 24), QTime(17, 0)), QTime(7, 45)),
                (3, 9, 3, "[1,2]", 99, None, None, None),
                (4, None, None, "{}", None, QDate(2024, 1, 5),
                 QDateTime(QDate(2024, 1, 5), QTime(0, 0)), QTime(0, 0))]
        feats = []
        for r in rows:
            f = QgsFeature(lots.fields())
            f.setAttributes(list(r))
            feats.append(f)
        lots.dataProvider().addFeatures(feats)
        QgsProject.instance().addMapLayers([zones, owners, lots])
        rel = QgsRelation()
        rel.setReferencingLayer(lots.id())
        rel.setReferencedLayer(owners.id())
        rel.addFieldPair("owner_id", "oid")
        rel.setId("made_up_owner")
        rel.setName("made_up_owner")
        QgsProject.instance().relationManager().addRelation(rel)
        owners.setDisplayExpression('"oname" || \' (\' || "oid" || \')\'')
        idx = lots.fields().indexOf
        lots.setEditorWidgetSetup(idx("zone_id"), QgsEditorWidgetSetup("ValueRelation", {
            "Layer": zones.id(), "Key": "zid", "Value": "zname", "OrderByValue": True}))
        lots.setEditorWidgetSetup(idx("zone_a"), QgsEditorWidgetSetup("ValueRelation", {
            "Layer": zones.id(), "Key": "zid", "Value": "zname",
            "FilterExpression": "\"kind\" = 'a'"}))
        lots.setEditorWidgetSetup(idx("zones"), QgsEditorWidgetSetup("ValueRelation", {
            "Layer": zones.id(), "Key": "zid", "Value": "zname", "AllowMulti": True}))
        lots.setEditorWidgetSetup(idx("owner_id"), QgsEditorWidgetSetup(
            "RelationReference", {"Relation": "made_up_owner"}))
        lots.setEditorWidgetSetup(idx("surveyed"), QgsEditorWidgetSetup(
            "DateTime", {"display_format": "dd/MM/yyyy"}))
        lots.setEditorWidgetSetup(idx("stamp"), QgsEditorWidgetSetup(
            "DateTime", {"display_format": "d MMM yyyy HH:mm"}))
        lots.setEditorWidgetSetup(idx("opens"), QgsEditorWidgetSetup(
            "DateTime", {"display_format": "h:mm AP"}))
        try:
            p = self.open(lots)
            m = p.model
            for name in ("zone_id", "zone_a", "zones", "owner_id", "surveyed", "stamp",
                         "opens"):
                i = idx(name)
                self.assertIn(i, m.shown, name)
                for row in range(len(m.fids)):
                    value = m.raw_value(row, i)
                    if not F.is_null(value):
                        self.assertEqual(m.display_text(row, i), represent(lots, i, value),
                                         (name, value))
            texts = {m.display_text(r, idx("owner_id")) for r in range(len(m.fids))}
            self.assertIn("Council (10)", texts)
            self.assertIn("99", texts)                    # no parent: the stored value
            self.assertIn("Made-up owners", m.shown[idx("owner_id")].describe())
            self.assertFalse(m.shown[idx("zones")].by_name)        # multiple choice
            self.assertFalse(m.shown[idx("surveyed")].by_name)     # dates sort as dates
            # a field without a widget, and an other table too big to read
            self.assertNotIn(idx("id"), m.shown)
            old = LB.READ_LIMIT
            LB.READ_LIMIT = 2
            try:
                shown, note = LB.shown_for(lots, idx("zone_id"))
            finally:
                LB.READ_LIMIT = old
            self.assertIsNone(shown)
            self.assertIn("more than 2 records", note)
            # a widget change shows at once; removing it shows the stored values
            lots.setEditorWidgetSetup(idx("zone_a"), QgsEditorWidgetSetup())
            settle(p)
            self.assertNotIn(idx("zone_a"), p.model.shown)
            self.assertIsNone(p.header.cells[idx("zone_a")].shown)
            self.assertIsNotNone(p.header.cards[idx("zone_id")].shown)
        finally:
            QgsProject.instance().relationManager().removeRelation("made_up_owner")
            for lyr in (zones, owners):
                QgsProject.instance().removeMapLayer(lyr.id())

    def test_05_helpers(self):
        self.assertEqual(LB.key_text(2.0), "2")
        self.assertEqual(LB.key_text(0.5), "0.5")
        self.assertEqual(LB.key_text("R"), "R")
        self.assertEqual(LB.split_multi('{1,"3",x}'), ["1", "3", "x"])
        self.assertEqual(LB.split_multi("[1, 2]"), ["1", "2"])
        self.assertEqual(LB.split_multi(""), [])
        names = {1.0: "Zeta", 2.0: "alpha", 3.0: "Mid"}
        name = lambda v: names.get(float(v), f"({v})")     # noqa: E731
        vals = [3.0, 1.0, 2.0, 2.0, 9.0, 1.0]
        for desc in (False, True):
            a = list(CP.order_by_name(CP.np.asarray(vals), name, desc))
            b = CP.order_by_name(list(vals), name, desc)
            self.assertEqual(a, b)
        self.assertEqual(CP.order_by_name(list(vals), name), [4, 2, 3, 0, 1, 5])
        self.assertEqual(CP.order_by_name(list(vals), name, True), [1, 5, 0, 2, 3, 4])


if __name__ == "__main__":
    H.run_tests(APP)
