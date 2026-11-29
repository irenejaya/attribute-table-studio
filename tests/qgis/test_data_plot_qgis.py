# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Data Plot in a headless QGIS, on made-up parcels.

Every plot's numbers are checked against values read straight from the
layer; then the records choices, live updates, two-way selection, saving in
the project and to files, export, the plot list, a second window, Help and
docking.

    python tests/qgis/test_data_plot_qgis.py
"""

import csv
import json
import math
import os
import statistics
import sys
import tempfile
import unittest
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402

APP = H.start_qgis()
PKG = H.plugin_package()

from qgis.PyQt.QtCore import QPoint, QPointF, Qt  # noqa: E402
from qgis.PyQt.QtWidgets import QAbstractButton, QMessageBox  # noqa: E402
from qgis.core import (  # noqa: E402
    QgsCategorizedSymbolRenderer, QgsProject, QgsRectangle, QgsRendererCategory,
    QgsSymbol,
)
from qgis.PyQt.QtGui import QColor  # noqa: E402

from attribute_table_studio import classFactory  # noqa: E402
from attribute_table_studio.core import fields as F  # noqa: E402
from attribute_table_studio.core import plots as P  # noqa: E402
from attribute_table_studio.ui import data_plot as DP  # noqa: E402

COLOURS = {"RESIDENTIAL": "#4c9be8", "COMMERCIAL": "#e8833a", "INDUSTRIAL": "#7b5ea7",
           "RURAL": "#3aa76d"}


def ready(panel):
    return (panel.data is not None and not panel.reader.busy and not panel.builder.busy
            and not panel.selector.busy)


class DataPlotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layer = H.demo_layer(n=2000, seed=21, name="Plot parcels")
        cats = []
        for value, colour in COLOURS.items():
            sym = QgsSymbol.defaultSymbol(cls.layer.geometryType())
            sym.setColor(QColor(colour))
            cats.append(QgsRendererCategory(value, sym, value.title()))
        cls.layer.setRenderer(QgsCategorizedSymbolRenderer("LAND_USE", cats))
        cls.iface = H.FakeIface()
        cls.iface.setActiveLayer(cls.layer)
        cls.plugin = classFactory(cls.iface)
        cls.plugin.initGui()
        cls.feats = list(cls.layer.getFeatures())

    @classmethod
    def tearDownClass(cls):
        cls.plugin.unload()

    def panel(self):
        panel = self.plugin.open_data_plot(self.layer)
        panel.window().resize(1300, 760)
        H.settle(0.2)
        return panel

    def make(self, panel, kind, **data):
        panel.new_plot(kind)
        plot = panel.current_plot()
        plot["data"].update(data)
        panel._write(plot)
        panel._show_plot(plot["id"])
        self.assertTrue(H.wait_for(lambda: ready(panel), 60))
        H.settle(0.2)
        return panel.current_plot()

    def values(self, name, rows=None):
        out = []
        for ft in self.feats if rows is None else rows:
            v = ft[name]
            out.append(None if v is None or F.is_null(v) else v)
        return out

    # ------------------------------------------------------------------
    def test_01_toolbar_and_window(self):
        texts = [a.text() for a in self.plugin.toolbar.actions()]
        self.assertEqual(texts[2], "Data Plot")
        panel = self.panel()
        self.assertIs(panel.layer, self.layer)
        self.assertEqual(panel.window_title(), "Data Plot")
        self.assertIs(self.plugin.open_data_plot(), panel)          # one main window
        # a new plot asks for its fields first, as ArcGIS Pro does
        panel.new_plot("scatter")
        H.settle(0.2)
        self.assertIn("Choose", panel.status.message.fullText())
        self.assertEqual(panel.plot_list.count(), 1)
        acts = panel.new_menu.actions()                 # all 12 types, as ArcGIS Pro lists them
        self.assertEqual(len(acts), len(P.TYPES))
        self.assertEqual(sum(a.isEnabled() for a in acts), len(P.BUILT))

    def test_02_scatter_numbers_trend_and_colours(self):
        panel = self.panel()
        self.make(panel, "scatter", x="SCORE_MAX", y="SCORE_5Y", trend=True)
        data = panel.data
        pairs = [(a, b) for a, b in zip(self.values("SCORE_MAX"), self.values("SCORE_5Y"))
                 if a is not None and b is not None]
        self.assertEqual(len(data), len(pairs))
        self.assertEqual(data.missing, len(self.feats) - len(pairs))
        xs = [a for a, _b in pairs]
        ys = [b for _a, b in pairs]
        r = statistics.correlation(xs, ys)
        self.assertAlmostEqual(data.trend.r2, r * r, places=9)
        # the layer's categorised colours, one legend class per category
        table = panel.table
        self.assertEqual(table.class_labels, [v.title() for v in COLOURS])
        self.assertEqual(table.class_colours, list(COLOURS.values()))
        fids = table.np(None)
        by_fid = {ft.id(): ft["LAND_USE"] for ft in self.feats}
        for k in range(0, len(fids), 97):
            cls_ = table.classes[k]
            expected = list(COLOURS).index(by_fid[int(fids[k])]) \
                if by_fid[int(fids[k])] in COLOURS else -1
            self.assertEqual(cls_, expected)
        legend = panel.view._legend_entries()
        self.assertIn("Residential", [e[2] for e in legend])
        self.assertIn("Linear trend", [e[2] for e in legend])
        # one colour instead
        plot = panel.current_plot()
        plot["data"]["colour"] = "single"
        plot["format"]["colour"] = "#ff0000"
        panel._write(plot)
        panel.load()
        self.assertTrue(H.wait_for(lambda: ready(panel)))
        self.assertEqual(panel.model.single.name(), "#ff0000")
        # a log axis leaves out the values of 0 or less (SCORE_5Y has zeros)
        plot = panel.current_plot()
        plot["axes"]["y_log"] = True
        panel._write(plot)
        panel.props.set_plot(dict(plot), self.layer.fields())
        panel._on_edited(False)
        self.assertTrue(H.wait_for(lambda: ready(panel)))
        zeros = sum(1 for _a, b in pairs if b <= 0)
        self.assertGreater(zeros, 0)
        self.assertEqual(panel.data.not_positive, zeros)

    def test_02b_scatter_several_y_fields_and_trend_settings(self):
        """Several Y fields: a colour, a legend entry and trend settings each;
        forecast, set intercept and the equation and R² in the legend."""
        panel = self.panel()
        self.make(panel, "scatter", x="SCORE_MAX", y="SCORE_MIN")
        props = panel.props
        add = next(b for b in props.widget().findChildren(QAbstractButton)
                   if b.text().strip() == "Add Y field")
        add.click()                                   # a second Y field, as in the Line chart
        self.assertTrue(H.wait_for(lambda: ready(panel)))
        d = panel.current_plot()["data"]
        self.assertEqual(len(P.scatter_fields(d)), 2)
        d["fields"] = ["SCORE_MIN", "SCORE_2Y"]
        d["trends"] = {"SCORE_MIN": {"on": True, "type": "linear", "forward": 50,
                                     "backward": 0},
                       "SCORE_2Y": {"on": True, "type": "linear", "set_intercept": True,
                                    "intercept": 3.0, "equation": True, "r2": False}}
        plot = panel.current_plot()
        plot["data"] = d
        panel._write(plot)
        panel._show_plot(plot["id"])
        self.assertTrue(H.wait_for(lambda: ready(panel)))
        data = panel.data
        self.assertEqual(data.names, ["SCORE_MIN", "SCORE_2Y"])
        expected = sum(1 for a, b in zip(self.values("SCORE_MAX"), self.values("SCORE_MIN"))
                       if a is not None and b is not None) + \
            sum(1 for a, b in zip(self.values("SCORE_MAX"), self.values("SCORE_2Y"))
                if a is not None and b is not None)
        self.assertEqual(len(data), expected)
        # the second trend goes through (0, 3), its slope fitted to y - 3
        xs, ys = [], []
        for a, b in zip(self.values("SCORE_MAX"), self.values("SCORE_2Y")):
            if a is not None and b is not None:
                xs.append(a)
                ys.append(b - 3.0)
        slope = sum(x * y for x, y in zip(xs, ys)) / sum(x * x for x in xs)
        tr = data.trends[1]
        self.assertAlmostEqual(tr.coef[0], 3.0)
        self.assertAlmostEqual(tr.coef[1], slope, places=9)
        # the first trend is drawn 50 X units beyond the largest X: the axis follows
        self.assertAlmostEqual(data.trends[0].hi, max(self.values("SCORE_MAX") or [0],
                                                      key=lambda v: v or 0) + 50)
        H.settle(0.3)
        self.assertGreaterEqual(panel.view._geo["x"].hi, data.trends[0].hi)
        # one colour per Y field, each in the legend with its trend; R² hidden for one
        model = panel.model
        self.assertEqual(len(model.colours), 2)
        texts = [e[2] for e in panel.view._legend_entries()]
        for text in ("SCORE_MIN", "SCORE_2Y", "Linear trend (SCORE_MIN)",
                     "Linear trend (SCORE_2Y)", tr.equation):
            self.assertIn(text, texts)
        r2_lines = [i for i, text in enumerate(texts) if text.startswith("R² =")]
        self.assertEqual(len(r2_lines), 1)            # SCORE_2Y's R² is hidden
        self.assertLess(r2_lines[0], texts.index("Linear trend (SCORE_2Y)"))
        # the card: a trend section per Y field, closed, its header a summary;
        # the Points row gone
        from qgis.PyQt.QtWidgets import QPushButton, QToolButton
        labels = [lbl.text() for lbl in panel.props._labels]
        self.assertEqual(labels.count("Forward"), 2)
        self.assertNotIn("Points", labels)
        self.assertEqual(panel._colour_names(plot, data), ["SCORE_MIN", "SCORE_2Y"])
        heads = [b for b in panel.props.widget().findChildren(QPushButton)
                 if b.objectName() == "gtsDisclosure"]
        self.assertEqual([h.toolTip().split("\n")[0] for h in heads],   # (text: elided)
                         ["SCORE_MIN · Linear trend (forecast)",
                          "SCORE_2Y · Linear trend (intercept)"])
        forwards = [w for w in panel.props._labels if w.text() == "Forward"]
        # SCORE_MIN's section was open while it was the only Y field; the new one is closed
        self.assertEqual([w.isVisible() for w in forwards], [True, False])
        heads[0].click()
        heads[1].click()
        H.settle(0.1)
        self.assertEqual([w.isVisible() for w in forwards], [False, True])
        # a point shape per Y field, beside its colour; the legend shows it
        shape_btns = [b for b in panel.props.widget().findChildren(QToolButton)
                      if b.toolTip().startswith("Point shape of")]
        self.assertEqual(len(shape_btns), 2)
        triangle = next(a for a in shape_btns[1].menu().actions() if a.text() == "Triangle")
        triangle.trigger()
        self.assertTrue(H.wait_for(lambda: ready(panel)))
        self.assertEqual(panel.current_plot()["format"]["shapes"]["SCORE_2Y"], "triangle")
        self.assertEqual(panel.model.shapes, ["circle", "triangle"])
        kinds = {e[2]: e[0] for e in panel.view._legend_entries()}
        self.assertEqual((kinds["SCORE_MIN"], kinds["SCORE_2Y"]),
                         ("marker:circle", "marker:triangle"))
        with tempfile.TemporaryDirectory() as tmp:     # SVG: the shapes as vectors
            path = os.path.join(tmp, "plot.svg")
            panel.export_image("svg", path)
            with open(path, encoding="utf-8") as f:
                self.assertIn("<svg", f.read())
        panel.props._rebuild()                        # a rebuilt card keeps what is open
        H.settle(0.1)
        heads = [b for b in panel.props.widget().findChildren(QPushButton)
                 if b.objectName() == "gtsDisclosure"]
        self.assertEqual(len(heads), 2)
        forwards = [w for w in panel.props._labels if w.text() == "Forward"]
        self.assertEqual([w.isVisible() for w in forwards], [False, True])
        # a record of both fields counts once in the selection and the CSV
        both = [i for i, (a, b, c) in enumerate(zip(self.values("SCORE_MAX"),
                                                    self.values("SCORE_MIN"),
                                                    self.values("SCORE_2Y")))
                if a is not None and b is not None and c is not None]
        fid = self.feats[both[0]].id()
        self.layer.selectByIds([fid])
        self.assertTrue(H.wait_for(lambda: ready(panel) and panel.model.sel_count == 1))
        header, rows = panel.csv_rows(panel.current_plot(), panel.data)
        self.assertEqual(header, ["Feature id", "SCORE_MAX", "SCORE_MIN", "SCORE_2Y",
                                  "Selected"])
        self.assertEqual(len({r[0] for r in rows}), len(rows))
        self.assertEqual(sum(1 for r in rows if r[-1] == "Yes"), 1)
        self.layer.removeSelection()

    def test_02c_trend_controls_in_the_card(self):
        """The card's trend controls, as a spreadsheet's: Trend line, Forward,
        Set intercept, Equation and R²; logarithmic trends have no intercept."""
        from qgis.PyQt.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QLineEdit
        panel = self.panel()
        self.make(panel, "scatter", x="SCORE_MAX", y="SCORE_MIN")

        def tick(text):
            return next(w for w in panel.props.widget().findChildren(QCheckBox)
                        if w.text() == text)
        tick("Trend line").click()
        self.assertTrue(H.wait_for(lambda: ready(panel) and panel.data.trend is not None))
        forward = panel.props.widget().findChildren(QDoubleSpinBox)[0]
        forward.setValue(25)
        self.assertTrue(H.wait_for(lambda: ready(panel)))
        tick("Set intercept").click()
        edit = next(w for w in panel.props.widget().findChildren(QLineEdit)
                    if w.toolTip() == "The trend's value at X = 0")
        edit.setText("2.5")
        edit.editingFinished.emit()
        self.assertTrue(H.wait_for(lambda: ready(panel) and panel.data.trend is not None
                                   and panel.data.trend.intercept == 2.5))
        o = panel.current_plot()["data"]["trends"]["SCORE_MIN"]
        self.assertEqual((o["on"], o["forward"], o["set_intercept"], o["intercept"]),
                         (True, 25.0, True, 2.5))
        self.assertTrue(panel.data.trend.equation.endswith("+ 2.5"))
        tick("R²").click()
        self.assertTrue(H.wait_for(lambda: ready(panel)))
        texts = [e[2] for e in panel.view._legend_entries()]
        self.assertIn(panel.data.trend.equation, texts)
        self.assertFalse(any(t.startswith("R² =") for t in texts))
        kind = next(w for w in panel.props.widget().findChildren(QComboBox)
                    if w.findData("logarithmic") >= 0)
        kind.setCurrentIndex(kind.findData("logarithmic"))
        self.assertTrue(H.wait_for(lambda: ready(panel)))
        self.assertFalse(tick("Set intercept").isEnabled())
        self.assertIsNone(panel.data.trend.intercept)
        # one Y field: its trend section is open, one Shape row for all points
        shape = next(w for w in panel.props.widget().findChildren(QComboBox)
                     if w.findData("cross") >= 0)
        shape.setCurrentIndex(shape.findData("cross"))
        self.assertTrue(H.wait_for(lambda: ready(panel)))
        self.assertEqual(panel.model.shape, "cross")
        self.assertIn("marker:cross", [e[0] for e in panel.view._legend_entries()])

    def test_02d_choosing_fields_rebuilds_the_card_safely(self):
        """Choosing, adding, changing and removing Y fields lays the card out
        again after the box's own signal (deleting a box while its signal
        runs froze or crashed QGIS 3)."""
        from qgis.PyQt.QtWidgets import QComboBox, QToolButton
        panel = self.panel()

        def combos(label):
            out = []
            for lbl in panel.props._labels:
                try:
                    if lbl.text() == label and lbl.isVisible():
                        out.append(next(iter(lbl.parentWidget().findChildren(QComboBox))))
                except (RuntimeError, StopIteration):
                    continue
            return out

        def pick(box, name):
            box.setCurrentIndex(next(k for k in range(box.count()) if name in box.itemText(k)))
            H.settle(0.3)

        def button(text):
            return next(b for b in panel.props.widget().findChildren(QAbstractButton)
                        if b.text().strip() == text)

        panel.new_plot("scatter")                         # Y before X
        H.settle(0.2)
        pick(combos("Y-axis")[0], "SCORE_MIN")
        pick(combos("X-axis")[0], "SCORE_MAX")
        button("Add Y field").click()
        H.settle(0.3)
        self.assertEqual(len(combos("Y-axis")), 2)
        pick(combos("Y-axis")[1], "SCORE_2Y")
        self.assertEqual(P.scatter_fields(panel.current_plot()["data"]),
                         ["SCORE_MIN", "SCORE_2Y"])
        remove = [b for b in panel.props.widget().findChildren(QToolButton)
                  if b.toolTip() == "Remove this field"]
        remove[0].click()
        H.settle(0.3)
        self.assertEqual(P.scatter_fields(panel.current_plot()["data"]), ["SCORE_MIN"])
        self.assertTrue(H.wait_for(lambda: ready(panel)))
        panel.new_plot("line")                            # back to Choose a field…
        H.settle(0.2)
        pick(combos("Y-axis")[0], "SCORE_MAX")
        combos("Y-axis")[0].setCurrentIndex(0)
        H.settle(0.3)
        self.assertEqual(panel.current_plot()["data"]["fields"], [])
        self.assertEqual(len(combos("Y-axis")), 1)

    def test_03_line_by_month(self):
        panel = self.panel()
        self.make(panel, "line", x="SURVEY_DATE", agg="mean", fields=["SCORE_MAX"],
                  unit="months", align="reference", reference="2023-01-01")
        data = panel.data
        groups = defaultdict(list)
        for ft in self.feats:
            d, v = ft["SURVEY_DATE"], ft["SCORE_MAX"]
            if d is None or F.is_null(d):
                continue
            groups[(d.year(), d.month())].append(v)
        self.assertEqual(len(data), len(groups))
        for i, label in enumerate(data.labels):
            y, m = int(label[:4]), int(label[5:7])
            self.assertAlmostEqual(data.values[0][i], statistics.fmean(groups[(y, m)]),
                                   places=9)
        self.assertEqual(data.labels[0], "2023-01-01")
        self.assertEqual(data.excluded, sum(1 for ft in self.feats
                                            if F.is_null(ft["SURVEY_DATE"])))

    def test_04_bar_split_and_sort(self):
        panel = self.panel()
        self.make(panel, "bar", x="LAND_USE", agg="sum", fields=["SCORE_MIN"],
                  split="IS_VACANT", sort="value_desc")
        data = panel.data
        sums = defaultdict(float)
        totals = defaultdict(float)
        for ft in self.feats:
            v = ft["IS_VACANT"]
            key = F.NULL_TEXT if v is None or F.is_null(v) else ("true" if v else "false")
            sums[(ft["LAND_USE"], key)] += ft["SCORE_MIN"]
            totals[ft["LAND_USE"]] += ft["SCORE_MIN"]
        self.assertEqual(sorted(data.series), sorted({k for _l, k in sums}))
        self.assertEqual(data.labels, sorted(totals, key=lambda k: -totals[k]))
        for i, lu in enumerate(data.labels):
            for s, key in enumerate(data.series):
                got = data.values[s][i]
                want = sums.get((lu, key))
                if want is None:
                    self.assertTrue(math.isnan(got))
                else:
                    self.assertAlmostEqual(got, want, places=6)
        # dates as categories, by year
        self.make(panel, "bar", x="SURVEY_DATE", agg="count", unit="years",
                  align="reference", reference="2023-01-01")
        years = Counter(ft["SURVEY_DATE"].year() for ft in self.feats
                        if not F.is_null(ft["SURVEY_DATE"]))
        self.assertEqual(panel.data.values[0], [years[y] for y in sorted(years)])

    def test_05_records_choices(self):
        panel = self.panel()
        self.make(panel, "bar", x="LAND_USE", agg="count")
        self.assertEqual(sum(panel.data.records), len(self.feats))
        # selected records
        ids = [ft.id() for ft in self.feats[:300]]
        self.layer.selectByIds(ids)
        panel.set_scope("selected")
        self.assertTrue(H.wait_for(lambda: ready(panel) and len(panel.table) == 300))
        self.assertEqual(sum(panel.data.records), 300)
        self.layer.selectByIds(ids[:50])
        self.assertTrue(H.wait_for(lambda: ready(panel) and len(panel.table) == 50, 10))
        self.layer.removeSelection()
        # visible map extent: the parcels of the first rows of the grid
        canvas = self.iface.mapCanvas()
        canvas.setDestinationCrs(self.layer.crs())
        canvas.setExtent(QgsRectangle(10000, 10000, 13000, 10200))
        panel.set_scope("extent")
        inside = sum(1 for ft in self.feats
                     if ft.geometry().boundingBox().intersects(canvas.extent()))
        self.assertTrue(H.wait_for(lambda: ready(panel) and len(panel.table) == inside, 20))
        self.assertLess(inside, len(self.feats))
        # Attribute Explorer filtered records
        from attribute_table_studio.core import filters as FL
        exp = self.plugin.open_explorer(self.layer)
        self.assertTrue(H.wait_for(lambda: exp._has_result and not exp.runner.busy))
        lu = self.layer.fields().indexOf("LAND_USE")
        exp.header.cells[lu].set_filter(FL.ColumnFilter("LAND_USE", F.TEXT, "eq",
                                                        "RESIDENTIAL"))
        exp.refresh()
        self.assertTrue(H.wait_for(lambda: exp._has_result and not exp.runner.busy))
        panel.set_scope("explorer")
        n = sum(1 for ft in self.feats if ft["LAND_USE"] == "RESIDENTIAL")
        self.assertTrue(H.wait_for(lambda: ready(panel) and len(panel.table) == n, 20))
        self.assertEqual(panel.data.labels, ["RESIDENTIAL"])
        # the explorer closes: back to all records
        self.plugin.explorers[self.layer.id()].close()
        self.assertTrue(H.wait_for(lambda: panel.scope == "all" and ready(panel)
                                   and len(panel.table) == len(self.feats), 20))

    def test_06_live_edits(self):
        panel = self.panel()
        self.make(panel, "bar", x="LAND_USE", agg="max", fields=["SCORE_MAX"])
        before = dict(zip(panel.data.labels, panel.data.values[0]))
        target = self.feats[5]
        self.layer.startEditing()
        try:
            idx = self.layer.fields().indexOf("SCORE_MAX")
            self.layer.changeAttributeValue(target.id(), idx, 1234.5)
            self.assertTrue(H.wait_for(
                lambda: ready(panel) and max(panel.data.values[0]) == 1234.5, 20))
            after = dict(zip(panel.data.labels, panel.data.values[0]))
            self.assertEqual(after[target["LAND_USE"]], 1234.5)
        finally:
            self.layer.rollBack()
        self.assertTrue(H.wait_for(
            lambda: ready(panel) and dict(zip(panel.data.labels, panel.data.values[0]))
            == before, 20))

    def test_07_two_way_selection(self):
        from qgis.PyQt.QtTest import QTest
        panel = self.panel()
        self.make(panel, "bar", x="LAND_USE", agg="count")
        view = panel.view
        view.resize(900, 600)
        view.repaint()
        H.settle(0.2)
        no, ctrl = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ControlModifier

        def centre(i):
            rect = [r for r, j, _s in view._geo["items"] if j == i][0]
            return rect.center().toPoint()

        labels = panel.data.labels
        of = lambda lu: {ft.id() for ft in self.feats if ft["LAND_USE"] == lu}  # noqa: E731
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, no, centre(0))
        H.settle(0.3)
        self.assertEqual(set(self.layer.selectedFeatureIds()), of(labels[0]))
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, ctrl, centre(2))
        H.settle(0.3)
        self.assertEqual(set(self.layer.selectedFeatureIds()), of(labels[0]) | of(labels[2]))
        # the selection shows in the plot: Count bars show their selected part
        self.assertTrue(H.wait_for(lambda: ready(panel) and panel.model.sel_count ==
                                   len(of(labels[0]) | of(labels[2]))))
        self.assertEqual(panel.model.sel_per[0], len(of(labels[0])))
        # the legend's Selected swatch is filled with the selection colour
        img = view.render_image(1.0)
        centre_pt = view._geo["sel_swatch"].center().toPoint()
        want = QgsProject.instance().selectionColor()
        got = QColor(img.pixel(centre_pt))
        self.assertEqual((got.red(), got.green(), got.blue()),
                         (want.red(), want.green(), want.blue()))
        self.assertEqual(panel.model.sel_part[0][2], len(of(labels[2])))
        # a drag across bars selects the range
        QTest.mousePress(view, Qt.MouseButton.LeftButton, no, centre(1))
        QTest.mouseMove(view, centre(2))
        QTest.mouseMove(view, centre(3))
        QTest.mouseRelease(view, Qt.MouseButton.LeftButton, no, centre(3))
        H.settle(0.3)
        self.assertEqual(set(self.layer.selectedFeatureIds()),
                         of(labels[1]) | of(labels[2]) | of(labels[3]))
        # scatter: a box selects the points inside it
        self.make(panel, "scatter", x="SCORE_MAX", y="SCORE_MIN", colour="single")
        view.repaint()
        H.settle(0.2)
        xa, ya = view._geo["x"], view._geo["y"]
        lo, hi = 50.0, 70.0
        a = QPoint(int(xa.map(lo)), int(ya.map(hi)))
        b = QPoint(int(xa.map(hi)), int(ya.map(lo)))
        QTest.mousePress(view, Qt.MouseButton.LeftButton, no, a)
        QTest.mouseMove(view, QPoint((a.x() + b.x()) // 2, (a.y() + b.y()) // 2))
        QTest.mouseMove(view, b)
        QTest.mouseRelease(view, Qt.MouseButton.LeftButton, no, b)
        H.settle(0.3)
        x0, x1 = sorted((xa.value_at(a.x()), xa.value_at(b.x())))
        y0, y1 = sorted((ya.value_at(a.y()), ya.value_at(b.y())))
        want = {ft.id() for ft in self.feats
                if x0 <= ft["SCORE_MAX"] <= x1 and y0 <= ft["SCORE_MIN"] <= y1}
        self.assertGreater(len(want), 10)
        self.assertEqual(set(self.layer.selectedFeatureIds()), want)
        # a click on one point selects its record
        k = int(panel.data.rows[0])
        fid = int(panel.table.fids[k])
        pt = QPoint(int(round(xa.map(float(panel.data.x[0])))),
                    int(round(ya.map(float(panel.data.y[0])))))
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, no, pt)
        H.settle(0.3)
        self.assertIn(fid, self.layer.selectedFeatureIds())
        self.layer.removeSelection()

    def test_08_project_and_files(self):
        panel = self.panel()
        self.make(panel, "line", x="SURVEY_DATE", agg="count", unit="weeks")
        plot = panel.current_plot()
        plot["general"]["title"] = "Surveys per week"
        plot["guides"].append({"axis": "horizontal", "value": "5", "to": None,
                               "label": "Five"})
        panel._write(plot)
        names = [p["name"] for p in panel.store.plots(self.layer.id())]
        text, _ok = QgsProject.instance().readEntry(DP.PROJECT_SCOPE, DP.PROJECT_PLOTS, "")
        stored = json.loads(text)["plots"]                 # one list, each plot with its layer
        self.assertEqual([p["name"] for p in stored if p["layer"] == self.layer.id()], names)
        folder = tempfile.mkdtemp(prefix="gts_plots_")
        path = os.path.join(folder, "plots.qgz")
        self.assertTrue(QgsProject.instance().write(path))
        layer_id = self.layer.id()
        # the stored plots come back when the project is read again
        panel.store._data = None
        again = panel.store.plots(layer_id)
        self.assertEqual([p["name"] for p in again], names)
        self.assertEqual(panel.store.get(plot["id"])["general"]["title"],
                         "Surveys per week")
        # save to and load from a file
        file_path = os.path.join(folder, "plot.json")
        from qgis.PyQt.QtWidgets import QFileDialog
        orig = QFileDialog.getSaveFileName
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (file_path, ""))
        try:
            panel.save_to_file()
        finally:
            QFileDialog.getSaveFileName = orig
        with open(file_path, encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertIn(DP.FILE_TAG, saved)
        self.assertNotIn("id", saved["plot"])
        self.assertNotIn("layer", saved["plot"])            # made again on any layer
        count = len(panel.store.plots(layer_id))
        panel.load_from_file(file_path)
        self.assertEqual(len(panel.store.plots(layer_id)), count + 1)
        self.assertEqual(panel.current_plot()["general"]["title"], "Surveys per week")
        # exports
        self.assertTrue(H.wait_for(lambda: ready(panel)))
        png, svg, csv_path = (os.path.join(folder, n) for n in ("p.png", "p.svg", "p.csv"))
        panel.export_image("png", png)
        panel.export_image("svg", svg)
        panel.export_csv(csv_path)
        self.assertGreater(os.path.getsize(png), 5000)
        self.assertGreater(os.path.getsize(svg), 2000)
        with open(csv_path, encoding="utf-8-sig") as fh:
            rows = list(csv.reader(fh))
        header = next(r for r in rows if r and r[0] == "SURVEY_DATE")
        self.assertEqual(header[:4], ["SURVEY_DATE", "From", "To", "Count"])
        body = rows[rows.index(header) + 1:]
        self.assertEqual(sum(int(r[4]) for r in body if r and r[4]),
                         sum(1 for ft in self.feats if not F.is_null(ft["SURVEY_DATE"])))

    def test_09_plot_list(self):
        panel = self.panel()
        start = len(panel.store.plots(self.layer.id()))
        self.make(panel, "bar", x="LAND_USE", agg="count")
        pid = panel.plot_id
        panel.duplicate_plot()
        self.assertEqual(len(panel.store.plots(self.layer.id())), start + 2)
        self.assertTrue(panel.current_plot()["name"].endswith("(copy)"))
        copy_id = panel.plot_id
        panel._move(-1)
        ids = [p["id"] for p in panel.store.plots(self.layer.id())]
        self.assertLess(ids.index(copy_id), ids.index(pid))
        orig = QMessageBox.question
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
        try:
            panel.delete_plot()
        finally:
            QMessageBox.question = orig
        self.assertNotIn(copy_id, [p["id"] for p in panel.store.plots(self.layer.id())])
        # another window shows a plot beside this one, and sees list changes
        panel._fill_list(pid)
        panel.open_in_new_window()
        H.settle(0.3)
        self.assertEqual(len(self.plugin.plot_hosts), 2)
        second = self.plugin.plot_hosts[1].panel
        self.assertEqual(second.plot_id, pid)
        self.assertTrue(H.wait_for(lambda: ready(second)))
        panel.new_plot("line")
        H.settle(0.2)
        self.assertEqual(second.plot_list.count(), panel.plot_list.count())
        self.plugin.plot_hosts[1].close()
        H.settle(0.3)
        self.assertEqual(len(self.plugin.plot_hosts), 1)

    def test_09b_plots_button(self):
        """The Plots button hides the Plots card for a wider plot; every window
        opens with the card shown, New plot and the list's buttons above the list."""
        panel = self.panel()
        H.settle(0.2)
        card, view = panel.list_card, panel.view
        self.assertTrue(panel.plots_btn.isCheckable())
        self.assertTrue(panel.plots_btn.isChecked())
        self.assertTrue(card.isVisible())
        def top(w):
            return w.mapTo(card, w.rect().topLeft()).y()
        list_top = top(panel.plot_list)
        for b in (panel.new_btn, panel.dup_btn, panel.del_btn, panel.up_btn,
                  panel.down_btn, panel.window_btn, panel.more_btn):
            self.assertLess(top(b) + b.height(), list_top + 1)
        split = view.parentWidget()
        before = split.sizes()                       # card, plot, settings
        self.assertGreater(before[0], 0)
        panel.plots_btn.click()
        H.settle(0.2)
        self.assertFalse(card.isVisible())
        hidden = split.sizes()
        self.assertEqual(hidden[0], 0)               # the plot takes the card's width
        self.assertGreaterEqual(hidden[1], before[1] + before[0])
        self.assertEqual(hidden[2], before[2])
        panel.plots_btn.click()
        H.settle(0.2)
        self.assertTrue(card.isVisible())
        self.assertEqual(split.sizes(), before)      # back as it was
        # hidden in one window: the next window still opens with the card shown
        panel.plots_btn.click()
        panel.open_in_new_window()
        H.settle(0.3)
        second = self.plugin.plot_hosts[-1].panel
        self.assertIsNot(second, panel)
        self.assertTrue(second.plots_btn.isChecked())
        self.assertTrue(second.list_card.isVisible())
        self.plugin.plot_hosts[-1].close()
        H.settle(0.3)
        panel.plots_btn.click()

    def test_09c_colour_rows(self):
        """A series' colour row: its name in the label column, the colour button
        beside it (never under it)."""
        from qgis.PyQt.QtWidgets import QWidget
        panel = self.panel()
        self.make(panel, "pie", category="LAND_USE")
        H.settle(0.3)
        lay = panel.props.colour_lay
        self.assertGreater(lay.count(), 2)
        for i in range(lay.count()):
            holder = lay.itemAt(i).widget()
            label, button = [w for w in holder.children() if isinstance(w, QWidget)][:2]
            self.assertEqual(label.width(), panel.props._label_width)
            self.assertGreaterEqual(button.x(), label.x() + label.width())

    def test_09d_plots_keep_their_layer(self):
        """Every plot of the project in one list, each on its own layer, with
        its own records; the layer is chosen per plot in Data."""
        from qgis.core import QgsFeature, QgsVectorLayer
        panel = self.panel()
        self.make(panel, "bar", x="LAND_USE", fields=["SCORE_MAX"], agg="sum")
        first = panel.plot_id
        other = H.demo_layer(n=120, seed=8, name="Other parcels")
        panel.new_plot("histogram", layer=other)
        second = panel.plot_id
        self.assertIs(panel.layer, other)
        rows = {panel.plot_list.item(i).data(Qt.ItemDataRole.UserRole):
                panel.plot_list.item(i).data(DP.LAYER_ROLE)
                for i in range(panel.plot_list.count())}
        self.assertEqual((rows[first], rows[second]), ("Plot parcels", "Other parcels"))
        self.assertEqual(panel.window_title(), "Data Plot")
        # records per plot
        panel._fill_list(first)
        self.assertIs(panel.layer, self.layer)
        panel.set_scope("selected")
        self.assertEqual(panel.current_plot()["scope"], "selected")
        panel._fill_list(second)
        self.assertEqual(panel.scope, "all")
        panel._fill_list(first)
        self.assertEqual(panel.scope, "selected")
        self.assertIn("selected records", panel.scope_btn.toolTip())
        panel.set_scope("all")
        # the Layer row of Data moves the plot; fields of the same names stay
        self.assertIs(panel.props.layer_combo.currentLayer(), self.layer)
        scores = QgsVectorLayer("None?field=SCORE_MAX:double", "Scores only", "memory")
        feats = []
        for v in (1.5, 2.5, 4.0):
            ft = QgsFeature(scores.fields())
            ft["SCORE_MAX"] = v
            feats.append(ft)
        scores.dataProvider().addFeatures(feats)
        QgsProject.instance().addMapLayer(scores)
        combo = panel.props.layer_combo                  # as when you pick it
        combo.setLayer(scores)
        combo.activated.emit(combo.currentIndex())
        self.assertTrue(H.wait_for(lambda: panel.layer is scores))
        d = panel.current_plot()["data"]
        self.assertIsNone(d["x"])                        # LAND_USE: not on that layer
        self.assertEqual(d["fields"], ["SCORE_MAX"])
        self.assertIn("LAND_USE", panel.status.message.fullText())
        self.assertEqual(panel.plot_list.currentItem().data(DP.LAYER_ROLE), "Scores only")
        # projects saved before kept a list per layer: read into the one list
        store = panel.store
        old = {self.layer.id(): [{"id": "old1", "type": "bar", "name": "Older plot",
                                  "data": {}}]}
        QgsProject.instance().writeEntry(DP.PROJECT_SCOPE, DP.PROJECT_PLOTS, json.dumps(old))
        store._data = None
        self.assertEqual([(p["name"], p["layer"]) for p in store.plots()],
                         [("Older plot", self.layer.id())])
        store._save()                                     # back to a list of every plot
        store._data = None
        QgsProject.instance().removeMapLayer(scores.id())
        QgsProject.instance().removeMapLayer(other.id())
        H.settle(0.3)

    def test_10_help_dock_and_layer_removal(self):
        panel = self.panel()
        panel.help_btn.click()
        dlg = panel._help_dialog
        self.assertTrue(dlg.isVisible())
        self.assertEqual(dlg.windowTitle(), "Data Plot — Help")
        self.assertIn("Scatter Plot", dlg.details.toPlainText())
        # Overview and one tab per plot type, each with its numbered picture
        from attribute_table_studio.ui.help_pages import PAGES
        tabs = PAGES["plot"]
        self.assertEqual(len(tabs), 2 + len(P.TYPES))      # Overview, Edit plot, the types
        self.assertEqual(dlg.tabs.count(), len(tabs) + 1)
        self.assertEqual(dlg.tabs.tabText(len(tabs)), "More details")
        bar = dlg.tabs.tabBar()
        if bar.font().pointSizeF() <= 10:             # the usual font: one row, no arrows
            self.assertLessEqual(bar.sizeHint().width(), dlg.tabs.width())
        for i, tab in enumerate(tabs):
            self.assertFalse(dlg.pages[i].picture.missing, tab.key)
            text = dlg.pages[i].text.toPlainText()
            for item in tab.items:
                self.assertIn(item.title, text)
        dlg.close()
        host = self.plugin.plot_hosts[0]
        panel.dock_btn.click()
        H.settle(0.3)
        self.assertTrue(host.is_docked)
        panel.dock_btn.click()
        H.settle(0.3)
        self.assertFalse(host.is_docked)
        # a plot of a layer that leaves the project stays in the list, marked;
        # choosing a layer in Data brings it back
        other = H.demo_layer(n=50, seed=4, name="Short-lived parcels")
        panel.new_plot("bar", layer=other)
        pid, other_id = panel.plot_id, other.id()
        self.assertIs(panel.layer, other)
        QgsProject.instance().removeMapLayer(other.id())
        H.settle(0.3)
        self.assertIsNone(panel.layer)
        self.assertEqual(panel.plot_id, pid)
        item = panel.plot_list.currentItem()
        self.assertIn("not in the project", item.data(DP.LAYER_ROLE))
        self.assertIn("not in the project", panel.view.message)
        self.assertEqual(panel.current_plot()["layer"], other_id)   # not moved by itself
        panel._change_layer(self.layer)
        H.settle(0.3)
        self.assertIs(panel.layer, self.layer)
        self.assertEqual(panel.current_plot()["layer"], self.layer.id())

    def test_11_from_attribute_explorer(self):
        # the Data Plot button of Attribute Explorer's top bar, between
        # Visualize Statistics and Pivot Table: its menu lists the plot types
        exp = self.plugin.open_explorer(self.layer)
        self.assertTrue(H.wait_for(lambda: exp._has_result and not exp.runner.busy))
        exp.plot_btn.menu().aboutToShow.emit()            # filled when it first opens
        items = [a for a in exp.plot_btn.menu().actions() if not a.isSeparator()]
        self.assertEqual([a.text().split("  (")[0] for a in items[:len(P.TYPES)]],
                         [label for _k, label in P.TYPES])
        self.assertEqual([a.isEnabled() for a in items[:len(P.TYPES)]],
                         [k in P.BUILT for k, _l in P.TYPES])
        self.assertEqual(items[-1].text(), "Open Data Plot")
        before = len(DP.PlotStore.instance().plots(self.layer.id()))
        line = next(a for a in items if a.text() == "Line Chart")
        line.trigger()
        H.settle(0.3)
        panel = self.plugin.plot_hosts[0].panel
        self.assertIs(panel.layer, self.layer)
        self.assertEqual(panel.scope, "explorer")
        self.assertEqual(panel.current_plot()["type"], "line")
        self.assertEqual(len(panel.store.plots(self.layer.id())), before + 1)
        self.plugin.explorers[self.layer.id()].close()
        H.settle(0.3)

    def click(self, view, point):
        from qgis.PyQt.QtTest import QTest
        view.repaint()
        H.settle(0.1)
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         point)
        H.settle(0.3)

    def test_12_combo(self):
        panel = self.panel()
        self.make(panel, "combo", x="LAND_USE", series=[
            {"field": None, "agg": "count", "kind": "bar", "axis": "left"},
            {"field": "SCORE_MAX", "agg": "mean", "kind": "line", "axis": "right"}])
        data = panel.data
        groups = defaultdict(list)
        for ft in self.feats:
            groups[ft["LAND_USE"]].append(ft["SCORE_MAX"])
        self.assertEqual(data.labels, sorted(groups))
        self.assertEqual(data.values[0], [len(groups[k]) for k in data.labels])
        for i, k in enumerate(data.labels):
            self.assertAlmostEqual(data.values[1][i], statistics.fmean(groups[k]), places=9)
        view = panel.view
        view.repaint()
        self.assertIsNotNone(view._geo.get("y2"))          # the right axis
        rect = [r for r, i, s in view._geo["items"] if i == 1 and s == 0][0]
        self.click(view, rect.center().toPoint())
        self.assertEqual(set(self.layer.selectedFeatureIds()),
                         {ft.id() for ft in self.feats if ft["LAND_USE"] == data.labels[1]})
        self.layer.removeSelection()

    def test_13_pie(self):
        panel = self.panel()
        self.make(panel, "pie", mode="category", category="LAND_USE", threshold=3)
        data = panel.data
        counts = Counter(ft["LAND_USE"] for ft in self.feats)
        total = sum(counts.values())
        big = sorted((k for k, n in counts.items() if 100.0 * n / total >= 3),
                     key=lambda k: -counts[k])
        self.assertEqual(data.labels[:len(big)], big)
        small = [k for k in counts if k not in big]
        if small:
            self.assertEqual(data.labels[-1], P.OTHER)
            self.assertEqual(data.values[-1], sum(counts[k] for k in small))
        view = panel.view
        view.repaint()
        path = view._geo["wedges"][0][0]
        self.click(view, path.boundingRect().center().toPoint()
                   if path.contains(path.boundingRect().center())
                   else path.pointAtPercent(0.5).toPoint())
        self.assertEqual(set(self.layer.selectedFeatureIds()),
                         {ft.id() for ft in self.feats if ft["LAND_USE"] == data.labels[0]})
        self.assertTrue(H.wait_for(lambda: ready(panel) and panel.model.sel_per[0]
                                   == counts[data.labels[0]]))
        self.layer.removeSelection()
        # number fields as slices, summed
        self.make(panel, "pie", mode="fields", fields=["SCORE_MIN", "SCORE_MAX"], agg="sum")
        sums = {f: sum(ft[f] for ft in self.feats) for f in ("SCORE_MIN", "SCORE_MAX")}
        got = dict(zip(panel.data.labels, panel.data.values))
        self.assertEqual(set(got), set(sums))
        for k, v in sums.items():
            self.assertAlmostEqual(got[k], v, places=6)

    def test_14_histogram(self):
        panel = self.panel()
        self.make(panel, "histogram", x="SCORE_MAX", bins=10, std=True, normal=True)
        data = panel.data
        vals = [ft["SCORE_MAX"] for ft in self.feats]
        lo, hi = min(vals), max(vals)
        width = (hi - lo) / 10
        expect = [0] * 10
        for v in vals:
            expect[min(9, int((v - lo) / width))] += 1
        self.assertEqual(sum(data.counts), len(vals))
        # bin edges are the same; a value on an inner edge may round either way
        self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(data.counts, expect)))
        self.assertAlmostEqual(data.stats["mean"], statistics.fmean(vals), places=9)
        self.assertAlmostEqual(data.stats["std"], statistics.pstdev(vals), places=9)
        self.assertEqual(P.default_hist_bins(len(vals)), min(64, math.ceil(len(vals) ** .5)))
        view = panel.view
        view.repaint()
        k = max(range(10), key=lambda i: data.counts[i])
        rect = [r for r, i, s in view._geo["items"] if i == k][0]
        self.click(view, rect.center().toPoint())
        picked = set(self.layer.selectedFeatureIds())
        self.assertEqual(len(picked), data.counts[k])
        self.layer.removeSelection()
        # split: one small histogram per category, the counts add up
        self.make(panel, "histogram", x="SCORE_MAX", bins=10, split="ZONE_CODE")
        zones = Counter(ft["ZONE_CODE"] for ft in self.feats)
        self.assertEqual(sorted(sum(c) for c in panel.data.series_counts),
                         sorted(zones.values()))

    def test_15_box(self):
        panel = self.panel()
        self.make(panel, "box", fields=["SCORE_MAX"], split="LAND_USE", outliers=True)
        data = panel.data
        groups = defaultdict(list)
        for ft in self.feats:
            groups[ft["LAND_USE"]].append(ft["SCORE_MAX"])
        self.assertEqual(data.categories, sorted(groups))
        import numpy as np
        for b in data.boxes:
            q1, med, q3 = np.percentile(groups[b.label], [25, 50, 75])
            self.assertAlmostEqual(b.median, med, places=9)
            self.assertAlmostEqual(b.q1, q1, places=9)
            self.assertAlmostEqual(b.q3, q3, places=9)
            iqr = q3 - q1
            outs = [v for v in groups[b.label] if v < q1 - 1.5 * iqr or v > q3 + 1.5 * iqr]
            self.assertEqual(len(b.out_values), len(outs))
        view = panel.view
        view.repaint()
        rect = [r for r, i, s in view._geo["items"] if i == 0 and s is None][0]
        self.click(view, rect.center().toPoint())
        self.assertEqual(set(self.layer.selectedFeatureIds()),
                         {ft.id() for ft in self.feats if ft["LAND_USE"] == data.categories[0]})
        self.layer.removeSelection()
        # CSV of the boxes
        path = os.path.join(tempfile.mkdtemp(prefix="gts_box_"), "box.csv")
        panel.export_csv(path)
        with open(path, encoding="utf-8-sig") as fh:
            rows = list(csv.reader(fh))
        header = next(r for r in rows if r and r[0] == "Category")
        self.assertIn("Median", header)
        self.assertEqual(len(rows) - rows.index(header) - 1, len(data.boxes))

    def test_16_matrix_and_qq(self):
        panel = self.panel()
        self.make(panel, "matrix", fields=["SCORE_MAX", "SCORE_MIN", "SCORE_5Y"],
                  upper="preview")
        data = panel.data
        a = [ft["SCORE_MAX"] for ft in self.feats]
        b = [ft["SCORE_5Y"] for ft in self.feats]
        r = statistics.correlation(a, b)
        self.assertAlmostEqual(data.r2[0, 2], r * r, places=9)
        view = panel.view
        view.repaint()
        cell = next(c for c in view._geo["cells"] if c[3] == "r2" and (c[1], c[2]) == (2, 0))
        self.click(view, cell[0].center().toPoint())          # shows the pair in the preview
        self.assertEqual(panel.current_plot()["data"]["preview_pair"], [2, 0])
        # QQ against the normal distribution: every record a point, sorted
        self.make(panel, "qq", x="SCORE_MAX")
        self.assertEqual(panel.data.y.tolist(), sorted(a))
        self.assertIsNotNone(panel.data.ref)
        lowest = min(self.feats, key=lambda ft: ft["SCORE_MAX"])
        self.assertIn(int(panel.table.fids[panel.data.rows[0]]),
                      {ft.id() for ft in self.feats if ft["SCORE_MAX"] == lowest["SCORE_MAX"]})

    def test_17_matrix_heat(self):
        panel = self.panel()
        self.make(panel, "heat", x="ZONE_CODE", y="LAND_USE", field="SCORE_MAX", agg="mean",
                  classify="quantile", classes=4)
        data = panel.data
        cells = defaultdict(list)
        for ft in self.feats:
            cells[(ft["LAND_USE"], str(ft["ZONE_CODE"]))].append(ft["SCORE_MAX"])
        self.assertEqual(data.rows, sorted({k[0] for k in cells}))
        self.assertEqual(data.columns, sorted({k[1] for k in cells}, key=int))
        nc = len(data.columns)
        for (lu, zone), vals in cells.items():
            k = data.rows.index(lu) * nc + data.columns.index(zone)
            self.assertAlmostEqual(float(data.values[k]), statistics.fmean(vals), places=9)
        self.assertEqual(len(panel.model.breaks), len(panel.model.class_colours))
        view = panel.view
        view.repaint()
        rect, k, _s = view._geo["items"][0]
        self.click(view, rect.center().toPoint())
        r, c = divmod(k, nc)
        self.assertEqual(set(self.layer.selectedFeatureIds()),
                         {ft.id() for ft in self.feats if ft["LAND_USE"] == data.rows[r]
                          and str(ft["ZONE_CODE"]) == data.columns[c]})
        self.layer.removeSelection()

    def test_18_calendar_and_clock(self):
        panel = self.panel()
        self.make(panel, "calendar", x="SURVEY_DATE", calendar="year")
        data = panel.data
        days = Counter((ft["SURVEY_DATE"].month(), ft["SURVEY_DATE"].day())
                       for ft in self.feats if not F.is_null(ft["SURVEY_DATE"]))
        for (month, dom), n in days.items():
            self.assertEqual(int(data.records[(month - 1) * 31 + dom - 1]), n)
        self.make(panel, "clock", x="SURVEY_DATE", rings="years_months")
        data = panel.data
        months = Counter((ft["SURVEY_DATE"].year(), ft["SURVEY_DATE"].month())
                         for ft in self.feats if not F.is_null(ft["SURVEY_DATE"]))
        years = sorted({y for y, _m in months})
        self.assertEqual(data.rows, [str(y) for y in years])
        for (y, mo), n in months.items():
            self.assertEqual(int(data.records[years.index(y) * 12 + mo - 1]), n)
        view = panel.view
        view.repaint()
        path, k, _a, _s = view._geo["wedges"][0]
        point = path.pointAtPercent(0.25)
        centre = path.boundingRect().center()
        inside = next((QPointF(point.x() + (centre.x() - point.x()) * f,
                               point.y() + (centre.y() - point.y()) * f)
                       for f in (0.1, 0.2, 0.3, 0.4, 0.5)
                       if path.contains(QPointF(point.x() + (centre.x() - point.x()) * f,
                                                point.y() + (centre.y() - point.y()) * f))),
                      centre)
        self.click(view, inside.toPoint())
        self.assertEqual(len(self.layer.selectedFeatureIds()), int(data.records[k]))
        self.layer.removeSelection()


    # ------------------------------------------------------------------
    # Edit plot
    # ------------------------------------------------------------------
    def _click(self, view, x, y):
        from qgis.PyQt.QtTest import QTest
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(int(x), int(y)))
        H.settle(0.1)

    def _drag(self, view, a, b):
        from qgis.PyQt.QtTest import QTest
        QTest.mousePress(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(int(a[0]), int(a[1])))
        QTest.mouseMove(view, QPoint(int(b[0]), int(b[1])))
        QTest.mouseRelease(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                           QPoint(int(b[0]), int(b[1])))
        H.settle(0.1)

    def test_19_edit_plot_mode_and_look(self):
        """The top row: Plots | Edit plot, Save edits, Undo, Redo | Add, no
        records line; Edit plot freezes the plot and its settings, picks
        parts of the canvas and changes their look; undo, redo, save."""
        from qgis.PyQt.QtWidgets import QDoubleSpinBox, QFrame, QSpinBox
        panel = self.panel()
        self.make(panel, "bar", x="LAND_USE", fields=["SCORE_MAX"], agg="sum")
        self.assertFalse(hasattr(panel, "scope_label"))
        x = lambda w: w.mapTo(panel, QPoint(0, 0)).x()
        order = [panel.plots_btn, panel.edit_btn, panel.save_edits_btn, panel.undo_btn,
                 panel.redo_btn, panel.add_btn, panel.scope_btn]
        self.assertEqual(sorted(order, key=x), order)
        seps = [w for w in panel.findChildren(QFrame) if w.objectName() == "gtsVSep"
                and x(panel.plots_btn) < x(w) < x(panel.add_btn)]
        self.assertEqual(len(seps), 2)                       # Plots | edit group | Add
        self.assertTrue(x(seps[0]) < x(panel.edit_btn) and x(panel.redo_btn) < x(seps[1]))
        for b in (panel.save_edits_btn, panel.undo_btn, panel.redo_btn, panel.add_btn):
            self.assertFalse(b.isEnabled())
        self.assertTrue(panel.edit_btn.isEnabled())
        # on: frozen
        panel.edit_btn.click()
        self.assertTrue(panel._editing)
        for w in (panel.plot_list, panel.new_btn, panel.scope_btn):
            self.assertFalse(w.isEnabled())
        self.assertTrue(panel.add_btn.isEnabled())
        self.assertIsNone(panel.props.plot)                  # the usual settings: frozen
        before = panel.model.sel_count
        self.layer.selectByIds([f.id() for f in self.feats[:40]])
        H.settle(0.5)
        self.assertTrue(panel._stale)
        self.assertEqual(panel.model.sel_count, before)      # the plot does not follow
        # pick the horizontal grid lines; their width, colour
        view = panel.view
        y, a, b = view._geo["grid_h"][1]
        self._click(view, (a + b) / 2, y)
        self.assertEqual(view.selected["kind"], "grid_h")
        width = panel.props.widget().findChildren(QDoubleSpinBox)[0]
        width.setValue(3.0)
        self.assertEqual(panel._edit_plot["canvas"]["style"]["grid_h"]["width"], 3.0)
        self.assertNotIn("canvas", panel.current_plot())    # not saved yet
        self.assertTrue(panel.undo_btn.isEnabled() and panel.save_edits_btn.isEnabled())
        # a bar: transparency of that series, bar width of all
        rect, _i, s = view._geo["items"][0]
        self._click(view, rect.center().x(), rect.center().y())
        self.assertEqual(view.selected["kind"], "series")
        self.assertEqual(view.selected["what"], "bar")
        spins = panel.props.widget().findChildren(QSpinBox)
        spins[0].setValue(40)                                 # Transparency
        spins[1].setValue(60)                                 # Bar width
        style = panel._edit_plot["canvas"]["style"]
        self.assertEqual(style[view.selected["key"]]["alpha"], 60)
        self.assertEqual(style["bars"]["bar_width"], 60)
        # the canvas
        plot = view._geo["plot"]
        self._click(view, plot.right() - 4, plot.top() + 4)
        self.assertEqual(view.selected["kind"], "background")
        # undo and redo (Ctrl+Z, Ctrl+Y in the plot)
        from qgis.PyQt.QtTest import QTest
        steps = panel._hist_i
        self.assertGreaterEqual(steps, 3)
        view.setFocus()
        QTest.keyClick(view, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(panel._hist_i, steps - 1)
        self.assertNotIn("bars", panel._edit_plot["canvas"]["style"])
        QTest.keyClick(view, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(panel._edit_plot["canvas"]["style"]["bars"]["bar_width"], 60)
        # save, then leave: the plot keeps its look and follows its records again
        panel.save_edits_btn.click()
        self.assertEqual(panel.current_plot()["canvas"]["style"]["grid_h"]["width"], 3.0)
        self.assertFalse(panel.save_edits_btn.isEnabled())
        panel.edit_btn.click()
        self.assertFalse(panel._editing)
        self.assertTrue(H.wait_for(lambda: ready(panel) and panel.model.sel_count == 40))
        self.assertIsNotNone(panel.props.plot)
        self.layer.removeSelection()
        # unsaved edits: Discard leaves the plot as it was, Cancel keeps editing
        panel.edit_btn.click()
        y, a, b = view._geo["grid_h"][1]
        self._click(view, (a + b) / 2, y)
        panel.props.widget().findChildren(QDoubleSpinBox)[0].setValue(5.0)
        orig = QMessageBox.question
        try:
            QMessageBox.question = staticmethod(
                lambda *a, **k: QMessageBox.StandardButton.Cancel)
            self.assertFalse(panel.confirm_close())          # closing the window asks too
            self.assertTrue(panel._editing)
            QMessageBox.question = staticmethod(
                lambda *a, **k: QMessageBox.StandardButton.Discard)
            panel.edit_btn.click()
        finally:
            QMessageBox.question = orig
        self.assertFalse(panel._editing)
        self.assertEqual(panel.current_plot()["canvas"]["style"]["grid_h"]["width"], 3.0)

    def test_20_edit_plot_objects_and_files(self):
        """Text box, horizontal and vertical lines, arrow and picture: placed,
        set in the card, moved, deleted; drawn in exports, kept in plot files."""
        from qgis.PyQt.QtGui import QImage
        from qgis.PyQt.QtTest import QTest
        from qgis.PyQt.QtWidgets import QDoubleSpinBox, QFileDialog, QPlainTextEdit
        panel = self.panel()
        self.make(panel, "scatter", x="SCORE_MAX", y="SCORE_MIN")
        panel.edit_btn.click()
        view = panel.view
        plot = view._geo["plot"]
        at = lambda fx, fy: (plot.left() + plot.width() * fx, plot.top() + plot.height() * fy)
        objects = lambda: panel._edit_plot["canvas"]["objects"]
        # a text box where you click, its text from the card
        panel.add_object("text")
        self._click(view, *at(0.3, 0.2))
        self.assertEqual([o["kind"] for o in objects()], ["text"])
        text = objects()[0]
        self.assertAlmostEqual(text["x"], 0.3, places=2)
        self.assertEqual(view.selected["id"], text["id"])
        panel.props.widget().findChildren(QPlainTextEdit)[0].setPlainText("Two groups")
        self.assertEqual(text["text"], "Two groups")
        self.assertIn("Transparency", [l.text() for l in panel.props._labels])
        card = panel.props
        self.assertLessEqual(card.widget().minimumSizeHint().width(),
                             card.viewport().width())          # the card does not overflow
        # moved by a drag, nudged by the arrow keys
        r = view._geo["objects"][0][1]
        self._drag(view, (r.center().x(), r.center().y()),
                   (r.center().x() + plot.width() * 0.2, r.center().y()))
        self.assertAlmostEqual(text["x"], 0.5, places=2)
        x0 = text["x"]
        view.setFocus()
        QTest.keyClick(view, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
        self.assertAlmostEqual(text["x"], x0 - 10 / plot.width(), places=4)
        # lines across the whole canvas, an arrow by a drag
        panel.add_object("hline")
        self._click(view, *at(0.5, 0.75))
        panel.add_object("vline")
        self._click(view, *at(0.8, 0.5))
        panel.add_object("arrow")
        self._drag(view, at(0.2, 0.5), at(0.6, 0.3))
        kinds = [o["kind"] for o in objects()]
        self.assertEqual(kinds, ["text", "hline", "vline", "arrow"])
        hline, vline, arrow = objects()[1:]
        self.assertAlmostEqual(hline["y"], 0.75, places=2)
        self.assertAlmostEqual(vline["x"], 0.8, places=2)
        self.assertAlmostEqual(arrow["x2"], 0.6, places=2)
        # a picture from a file, kept inside the plot
        folder = tempfile.mkdtemp(prefix="gts_pic_")
        pic = os.path.join(folder, "mark.png")
        img = QImage(40, 20, QImage.Format.Format_ARGB32)
        img.fill(QColor("#3aa76d"))
        img.save(pic)
        orig = QFileDialog.getOpenFileName
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (pic, ""))
        try:
            panel.add_object("picture")
        finally:
            QFileDialog.getOpenFileName = orig
        self._click(view, *at(0.05, 0.05))
        picture = objects()[-1]
        self.assertEqual(picture["kind"], "picture")
        self.assertAlmostEqual(picture["ratio"], 0.5)
        self.assertTrue(picture["data"])
        # the arrow's width from the card; Delete removes the vertical line
        rect = next(r for oid, r in view._geo["objects"] if oid == vline["id"])
        self._click(view, rect.center().x(), plot.top() + plot.height() * 0.9)
        self.assertEqual(view.selected["id"], vline["id"])
        view.setFocus()
        QTest.keyClick(view, Qt.Key.Key_Delete)
        self.assertNotIn(vline["id"], [o["id"] for o in objects()])
        # objects stay inside the canvas
        hline_obj = next(o for o in objects() if o["kind"] == "hline")
        from attribute_table_studio.ui import plot_edit as PE
        PE.move_object(hline_obj, 0, 5)
        self.assertEqual(hline_obj["y"], 1.0)
        panel.save_edits()
        panel.edit_btn.click()
        saved = panel.current_plot()["canvas"]["objects"]
        self.assertEqual([o["kind"] for o in saved], ["text", "hline", "arrow", "picture"])
        # exports draw them; plot files keep them
        svg = os.path.join(folder, "plot.svg")
        panel.export_image("svg", svg)
        with open(svg, encoding="utf-8") as fh:
            self.assertIn("Two groups", fh.read())
        file_path = os.path.join(folder, "plot.json")
        orig = QFileDialog.getSaveFileName
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (file_path, ""))
        try:
            panel.save_to_file()
        finally:
            QFileDialog.getSaveFileName = orig
        panel.load_from_file(file_path)
        again = panel.current_plot()["canvas"]
        self.assertEqual([o["kind"] for o in again["objects"]],
                         ["text", "hline", "arrow", "picture"])
        self.assertEqual(again["objects"][3]["data"], saved[3]["data"])

    def test_21_every_control_used_as_a_person_would(self):
        """Every box, tick, number box, text box and button of the settings
        card, and of Edit plot's card for the canvas, a series, a line and
        each object, for every plot type: no error, no freeze, the card
        always there (the card is read again after each control, as one may
        lay it out again)."""
        import traceback
        from qgis.PyQt.QtCore import QCoreApplication
        from qgis.PyQt.QtTest import QTest
        from qgis.PyQt.QtWidgets import (QAbstractSpinBox, QCheckBox, QComboBox, QLineEdit,
                                         QPlainTextEdit, QWidget)
        from qgis.gui import QgsColorButton, QgsMapLayerComboBox
        errors = []
        old_hook = sys.excepthook
        sys.excepthook = lambda t, v, tb: errors.append(
            "".join(traceback.format_exception(t, v, tb)))
        setup = {"scatter": dict(x="SCORE_MAX", y="SCORE_MIN"),
                 "line": dict(x="SURVEY_DATE", fields=["SCORE_MAX"], agg="mean"),
                 "bar": dict(x="LAND_USE"), "combo": dict(x="SURVEY_DATE"),
                 "pie": dict(category="LAND_USE"), "histogram": dict(x="SCORE_MAX"),
                 "box": dict(fields=["SCORE_MAX"], split="LAND_USE"),
                 "matrix": dict(fields=["SCORE_MAX", "SCORE_MIN", "SCORE_2Y"]),
                 "qq": dict(x="SCORE_MAX"), "heat": dict(x="LAND_USE", y="SURVEY_DATE"),
                 "calendar": dict(x="SURVEY_DATE"), "clock": dict(x="SURVEY_DATE")}
        kinds = (QAbstractButton, QComboBox, QAbstractSpinBox, QLineEdit, QPlainTextEdit)

        def pump():
            for _ in range(3):
                QCoreApplication.processEvents()

        def alive(w):
            try:
                return w.isVisible() and w.isEnabled()
            except RuntimeError:
                return False

        def act(w):
            if isinstance(w, QgsMapLayerComboBox):
                return
            if isinstance(w, QgsColorButton):
                w.setColor(QColor("#8844aa"))
            elif isinstance(w, QComboBox):
                for i in sorted({1 % max(w.count(), 1), w.count() - 1, 0}):
                    if alive(w) and 0 <= i < w.count():
                        w.setCurrentIndex(i)
                        pump()
            elif isinstance(w, QCheckBox):
                w.click()
                pump()
                if alive(w):
                    w.click()
            elif isinstance(w, QAbstractSpinBox):
                w.stepUp()
                pump()
                if alive(w):
                    w.stepDown()
            elif isinstance(w, QLineEdit):
                if not isinstance(w.parent(), (QAbstractSpinBox, QComboBox)):
                    w.setText("5")
                    w.editingFinished.emit()
            elif isinstance(w, QPlainTextEdit):
                w.setPlainText("Every control")
            elif isinstance(w, QAbstractButton):
                if w.menu() is None and not w.text().strip().endswith("…"):
                    w.click()
            pump()

        def sweep():
            i = 0
            while i < 400:
                card = panel.props.widget()
                self.assertIsNotNone(card)
                found = [w for w in card.findChildren(QWidget) if isinstance(w, kinds)]
                if i >= len(found):
                    break
                w = found[i]
                i += 1
                if alive(w):
                    try:
                        act(w)
                    except RuntimeError:                  # laid out again meanwhile
                        pass
                    H.settle(0.02)
            H.settle(0.1)
            self.assertTrue(H.wait_for(lambda: ready(panel), 60))

        def click(view, x, y):
            QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                             QPoint(int(x), int(y)))
            H.settle(0.03)

        panel = self.panel()
        orig_question = QMessageBox.question
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard)
        try:
            for kind, _label in P.TYPES:
                self.make(panel, kind, **setup[kind])
                sweep()
                panel.edit_btn.click()
                H.settle(0.1)
                view, geo = panel.view, panel.view._geo
                plot = geo["plot"]
                spots = [(plot.right() - 3, plot.top() + 3)]
                spots += [((a + b) / 2, y) for y, a, b in geo.get("grid_h", [])[:1]]
                spots += [(r.center().x(), r.center().y()) for r, _i, _s in geo["items"][:1]]
                for path, _k, _l, _t in geo.get("lines", [])[:1]:
                    pt = path.pointAtPercent(0.5)
                    spots.append((pt.x(), pt.y()))
                for x, y in spots:
                    click(view, x, y)
                    sweep()
                for obj in ("text", "hline", "vline", "arrow"):
                    panel.add_object(obj)
                    click(view, plot.center().x(), plot.center().y())
                    sweep()
                for _u in range(panel._hist_i):
                    panel.undo_edit()
                panel.edit_btn.click()                    # unsaved: Discard
                self.assertFalse(panel._editing)
                self.assertTrue(H.wait_for(lambda: ready(panel), 60))
        finally:
            QMessageBox.question = orig_question
            sys.excepthook = old_hook
        self.assertEqual(errors, [], "\n".join(errors[:3]))

    def test_22_legend_places_and_box_transparency(self):
        """The legend goes where Appearance says (inside a top or the bottom
        right corner, right of, above or under the plot); its box can be
        see-through; Add to plot names the edit group's Add button."""
        from qgis.PyQt.QtCore import QRectF
        from qgis.PyQt.QtGui import QFontMetrics, QImage, QPainter
        from qgis.PyQt.QtWidgets import QComboBox, QSpinBox
        panel = self.panel()
        self.assertEqual(panel.add_btn.text().strip(), "Add to plot")
        self.make(panel, "scatter", x="SCORE_MAX", y="SCORE_MIN",
                  fields=["SCORE_MIN", "SCORE_2Y"])

        def card_widget(kind, label):
            for w in panel.props.findChildren(kind):
                if w.isVisibleTo(panel.props) and label(w):
                    return w
            return None

        legend = card_widget(QComboBox, lambda w: any(
            w.itemData(i) == "top_right" for i in range(w.count())))
        self.assertIsNotNone(legend)
        self.assertEqual([legend.itemData(i) for i in range(legend.count())],
                         ["auto", "top_right", "top_left", "bottom_right", "right", "top",
                          "bottom", "off"])
        see = card_widget(QSpinBox, lambda w: w.suffix() == " %"
                          and w.parentWidget().toolTip().startswith("The legend box"))
        self.assertIsNotNone(see)

        def place(key):
            legend = card_widget(QComboBox, lambda w: any(
                w.itemData(i) == "top_right" for i in range(w.count())))
            legend.setCurrentIndex(legend.findData(key))
            H.settle(0.3)
            panel.view.repaint()
            if panel.view._legend_job is None:
                return None
            box, _entries, flow = panel.view._legend_job
            return box, flow, panel.view._geo["plot"]

        box, flow, plot = place("top_right")
        self.assertFalse(flow)
        self.assertAlmostEqual(box.right(), plot.right() - 8, delta=1)
        self.assertAlmostEqual(box.top(), plot.top() + 6, delta=1)
        box, _f, plot = place("top_left")
        self.assertAlmostEqual(box.left(), plot.left() + 8, delta=1)
        self.assertAlmostEqual(box.top(), plot.top() + 6, delta=1)
        box, _f, plot = place("bottom_right")
        self.assertAlmostEqual(box.right(), plot.right() - 8, delta=1)
        self.assertAlmostEqual(box.bottom(), plot.bottom() - 6, delta=1)
        box, _f, plot = place("right")
        self.assertGreater(box.left(), plot.right())
        box, flow, plot = place("top")
        self.assertTrue(flow)
        self.assertLess(box.bottom(), plot.top())
        box, flow, plot = place("bottom")
        self.assertTrue(flow)
        self.assertGreater(box.top(), plot.bottom())
        self.assertEqual(panel.current_plot()["general"]["legend_pos"], "bottom")
        # no box above or under the plot, nor hidden: nothing to see through
        see = card_widget(QSpinBox, lambda w: w.parentWidget().toolTip().startswith(
            "The legend box"))
        self.assertFalse(see.isEnabled())
        self.assertIsNone(place("off"))
        see = card_widget(QSpinBox, lambda w: w.parentWidget().toolTip().startswith(
            "The legend box"))
        self.assertFalse(see.isEnabled())
        self.assertFalse(panel.current_plot()["general"]["legend"])
        place("top_left")
        see = card_widget(QSpinBox, lambda w: w.parentWidget().toolTip().startswith(
            "The legend box"))
        self.assertTrue(see.isEnabled())
        see.setValue(60)
        H.settle(0.3)
        self.assertEqual(panel.current_plot()["general"]["legend_transparency"], 60)
        self.assertEqual(panel.store.get(panel.plot_id)["general"]["legend_transparency"], 60)

        # the box lets what is under it show through; its entries stay solid
        view = panel.view
        entries = view._legend_entries()
        fm = QFontMetrics(view.font())
        base = QColor(view.theme.base)

        def box_pixel(transparency):
            view.model.plot["general"]["legend_transparency"] = transparency
            img = QImage(400, 300, QImage.Format.Format_ARGB32)
            img.fill(QColor(255, 0, 0))
            p = QPainter(img)
            box = QRectF(10.5, 10.5, 200, 0)
            view._paint_legend(p, box, entries, fm, False)
            p.end()
            return img.pixelColor(int(box.center().x()), int(box.top() + 2))

        solid = box_pixel(0)
        self.assertEqual((solid.red(), solid.green(), solid.blue()),
                         (base.red(), base.green(), base.blue()))
        half = box_pixel(60)
        self.assertAlmostEqual(half.green(), round(base.green() * 0.4), delta=3)
        self.assertAlmostEqual(half.red(), round(base.red() * 0.4 + 255 * 0.6), delta=3)
        clear = box_pixel(100)
        self.assertEqual((clear.red(), clear.green(), clear.blue()), (255, 0, 0))
        view.model.plot["general"]["legend_transparency"] = 60
        # plot files keep it
        from qgis.PyQt.QtWidgets import QFileDialog
        path = os.path.join(tempfile.mkdtemp(), "legend.json")
        orig = QFileDialog.getSaveFileName
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (path, ""))
        try:
            panel.save_to_file()
        finally:
            QFileDialog.getSaveFileName = orig
        with open(path, encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["plot"]["general"]["legend_transparency"], 60)
        # an older plot without the setting draws a solid box
        self.assertEqual(DP.legend_transparency({}), 0)
        self.assertEqual(DP.legend_transparency({"legend_transparency": "x"}), 0)
        self.assertEqual(DP.legend_transparency({"legend_transparency": 250}), 100)

    def test_23_project_closed_without_saving(self):
        """A plot is kept in the project: making one marks the project as
        changed (QGIS asks to save it), and closing the project without
        saving takes its plots away, without an error even though the
        layer last made active is gone."""
        import traceback
        errors = []
        old_hook = sys.excepthook
        sys.excepthook = lambda t, v, tb: errors.append(
            "".join(traceback.format_exception(t, v, tb)))
        try:
            panel = self.panel()
            project = QgsProject.instance()
            project.setDirty(False)
            panel.new_plot("histogram")
            H.settle(0.2)
            self.assertTrue(project.isDirty())
            self.assertGreater(len(panel.store.plots()), 0)
            project.clear()                      # closed without saving
            H.settle(0.5)
            self.assertEqual(panel.store.plots(), [])
            self.assertEqual(panel.plot_list.count(), 0)
            self.assertIsNone(panel.layer)
        finally:
            sys.excepthook = old_hook
        self.assertEqual(errors, [], "\n".join(errors[:3]))


if __name__ == "__main__":
    H.run_tests(APP)
