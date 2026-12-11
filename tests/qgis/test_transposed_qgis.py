# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Attribute Explorer's Transposed View in real QGIS, on made-up parcels:
the same records and values as Table View, filters set from either view,
the fields following the table's columns, selection both ways, the current
cell in step, editing, Find, Go to field, the width limit, and switching
views and layers without an error.

    python tests/qgis/test_transposed_qgis.py
"""

import os
import sys
import traceback
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402

APP = H.start_qgis()
H.plugin_package()

from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtGui import QGuiApplication  # noqa: E402
from qgis.PyQt.QtWidgets import QAbstractItemView, QMenu, QMessageBox  # noqa: E402

from attribute_table_studio import classFactory  # noqa: E402
from attribute_table_studio.core import fields as F  # noqa: E402
from attribute_table_studio.core import filters as FL  # noqa: E402
from attribute_table_studio.ui import explorer_edit as E  # noqa: E402
from attribute_table_studio.ui import explorer_transposed as T  # noqa: E402

for _name in ("information", "warning", "critical"):
    setattr(QMessageBox, _name, staticmethod(lambda *a, **k: None))
E.ASK = lambda parent, title, text, choices, default=None, icon="question": \
    default or choices[-1][0]
E.ASK_CHECK = lambda parent, title, text, choices, check_text, default=None, icon="question": \
    (default or choices[-1][0], False)


def idle(panel):
    return (panel._has_result and not panel.runner.busy and not panel._data_timer.isActive()
            and not panel._mutation_timer.isActive() and not panel._refresh_timer.isActive())


def settle(panel):
    assert H.wait_for(lambda: idle(panel), 60)
    H.settle(0.05)
    assert H.wait_for(lambda: idle(panel), 60)


class TransposedTests(unittest.TestCase):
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
        self.layer = H.demo_layer(n=300, seed=31, name=f"Side parcels {self.id()[-10:]}")
        self.iface.setActiveLayer(self.layer)
        self.panel = self.plugin.open_explorer(self.layer)
        self.panel.window().resize(1300, 640)
        settle(self.panel)
        names = [f.name() for f in self.panel.model.fields]
        self.lu = names.index("LAND_USE")
        self.sm = names.index("SCORE_MAX")

    def tearDown(self):
        layer = self.layer
        if layer.isEditable():
            layer.rollBack()
        host = self.plugin.explorers.get(layer.id())
        if host is not None:
            host.close()
        H.settle(0.1)
        sys.excepthook = self._hook
        self.assertEqual(self.errors, [], "\n".join(self.errors[:3]))

    def show(self):
        p = self.panel
        p.set_view("transposed")
        H.settle(0.2)
        self.assertTrue(p.is_transposed_view())
        return p._transposed

    def same_cells(self, view):
        tm, src = view.tmodel, self.panel.model
        self.assertEqual(tm.columnCount(), len(src.fids))
        for row in range(tm.rowCount()):
            for col in range(0, tm.columnCount(), 7):
                self.assertEqual(tm.data(tm.index(row, col)),
                                 src.display_text(col, tm.logical(row)))

    # ------------------------------------------------------------------
    def test_01_views_menu_and_cells(self):
        p = self.panel
        self.assertIsNone(p._transposed)                 # made only when first shown
        p._fill_view_menu()
        texts = [a.text() for a in p.view_menu.actions() if a.isCheckable()][:3]
        self.assertEqual(texts, ["Table View", "Form View", "Transposed View"])
        view = self.show()
        self.assertIn("Transposed", p.view_btn.text())
        self.assertEqual(view.tmodel.rowCount(), len(p.model.fields))
        self.same_cells(view)
        self.assertEqual(view.records.defaultSectionSize(), T.COLUMN_W)
        # every way between the three views, the record kept
        view.setCurrentIndex(view.tmodel.index(self.lu, 12))
        p.set_view("form")
        H.settle(0.2)
        self.assertEqual(p.form_view.current, p.model.fids[12])
        p.set_view("transposed")
        H.settle(0.2)
        self.assertEqual(view.currentIndex().column(), 12)
        p.set_view("table")
        H.settle(0.2)
        self.assertEqual(p.view_mode(), "table")
        self.assertEqual(p.view.currentIndex().row(), 12)
        p.set_form_view(True)                            # Form View as before
        self.assertTrue(p.is_form_view())
        p.set_form_view(False)
        self.assertEqual(p.view_mode(), "table")

    def test_02_filters_from_either_view(self):
        p = self.panel
        view = self.show()
        boxes = view.fields_header.cells
        # set in the table: shown here, and the records are the table's
        p.header.cells[self.lu].set_filter(
            FL.ColumnFilter("LAND_USE", F.TEXT, "in", values=["RESIDENTIAL"]), emit=True)
        settle(p)
        H.settle(0.1)
        self.assertLess(len(p.model.fids), 300)
        self.assertEqual(boxes[self.lu].current_filter().values, ["RESIDENTIAL"])
        self.same_cells(view)
        # typed here: the table's box takes it and the table filters
        boxes[self.sm].set_filter(FL.ColumnFilter("SCORE_MAX", F.REAL, "gt", "50"), emit=True)
        settle(p)
        H.settle(0.1)
        self.assertEqual(p.header.cells[self.sm].current_filter().value, "50")
        expected = [f.id() for f in self.layer.getFeatures()
                    if f["LAND_USE"] == "RESIDENTIAL" and f["SCORE_MAX"] is not None
                    and not F.is_null(f["SCORE_MAX"]) and f["SCORE_MAX"] > 50]
        self.assertEqual(sorted(p.model.fids), sorted(expected))
        self.same_cells(view)
        # every operator of every kind of box, as a person would pick them
        for logical, box in boxes.items():
            for action in box.op_menu.actions():
                if action.isCheckable():
                    action.trigger()
                    H.settle(0.02)
        settle(p)
        # Clear filters empties both
        p.clear_filters()
        settle(p)
        H.settle(0.1)
        self.assertEqual(len(p.model.fids), 300)
        self.assertEqual([b for b in boxes.values() if b.current_filter() is not None], [])
        self.assertEqual([c for c in p.header.cells.values() if c.current_filter() is not None],
                         [])

    def test_03_fields_follow_the_table(self):
        p = self.panel
        view = self.show()
        tm = view.tmodel
        p._hide_column(self.lu)                           # Hide Column in the table
        H.settle(0.2)
        self.assertEqual(tm.row_of(self.lu), -1)
        self.assertEqual(tm.rowCount(), len(p.model.fields) - 1)
        p.header.setSectionHidden(self.lu, False)
        p.header.relayout()
        H.settle(0.2)
        view.follow_columns()
        self.assertGreaterEqual(tm.row_of(self.lu), 0)
        # a moved column moves its field
        p.header.moveSection(p.header.visualIndex(self.sm), 0)
        H.settle(0.2)
        self.assertEqual(tm.logical(0), self.sm)
        self.same_cells(view)
        # a click on a name selects the field, a double-click sorts by it
        fh = view.fields_header
        p._on_header_clicked(self.sm, Qt.KeyboardModifier.NoModifier)
        self.assertEqual(p.model.selected_cols, {self.sm})
        p._on_sort_clicked(self.sm)
        settle(p)
        values = [p.model.raw_value(r, self.sm) for r in range(len(p.model.fids))]
        numbers = [v for v in values if v is not None and not F.is_null(v)]
        self.assertEqual(numbers, sorted(numbers))
        self.assertEqual(fh.sizeHint().width(), fh.name_w + fh.FILTER_W)
        # the field's menu has no column widths or freezing here
        shown = []
        orig = QMenu.exec
        QMenu.exec = lambda menu, *a, **k: shown.extend(x.text() for x in menu.actions())
        try:
            p._field_menu(self.sm, view.mapToGlobal(view.rect().center()), columns=False)
        finally:
            QMenu.exec = orig
        self.assertIn("Hide Field", shown)
        self.assertFalse([s for s in shown if "Freeze" in s or "Autosize" in s or "Width" in s])

    def test_04_selection_both_ways(self):
        p = self.panel
        view = self.show()
        rec = view.records
        rec.rowPressed.emit(4, Qt.KeyboardModifier.NoModifier)
        H.settle(0.1)
        self.assertEqual(self.layer.selectedFeatureIds(), [p.model.fids[4]])
        rec.rowPressed.emit(9, Qt.KeyboardModifier.ShiftModifier)
        H.settle(0.1)
        self.assertEqual(sorted(self.layer.selectedFeatureIds()), sorted(p.model.fids[4:10]))
        rec.rowPressed.emit(20, Qt.KeyboardModifier.ControlModifier)
        H.settle(0.1)
        self.assertIn(p.model.fids[20], self.layer.selectedFeatureIds())
        # selected on the map: shown here
        self.layer.selectByIds([p.model.fids[30]])
        H.settle(0.1)
        self.assertEqual(p.model.selected, {p.model.fids[30]})
        # Space ticks the framed record
        view.setCurrentIndex(view.tmodel.index(0, 40))
        view.setFocus()
        QTest.keyClick(view, Qt.Key.Key_Space)
        H.settle(0.1)
        self.assertIn(p.model.fids[40], self.layer.selectedFeatureIds())

    def test_05_current_cell_scroll_copy_menu(self):
        p = self.panel
        view = self.show()
        tm = view.tmodel
        view.setCurrentIndex(tm.index(tm.row_of(self.sm), 25))
        self.assertEqual((p.view.currentIndex().row(), p.view.currentIndex().column()),
                         (25, self.sm))
        p.copy_current_cell()
        self.assertEqual(QGuiApplication.clipboard().text(), p.model.display_text(25, self.sm))
        # the first record shown is the table's
        view.horizontalScrollBar().setValue(60)
        self.assertEqual(p.view.verticalScrollBar().value(), 60)
        # the menu of a cell gets the table's record and field
        got, shown = [], []
        view.contextRequested.connect(lambda _g, r, c: got.append((r, c)))
        index = tm.index(tm.row_of(self.lu), 61)
        orig = QMenu.exec
        QMenu.exec = lambda menu, *a, **k: shown.extend(x.text() for x in menu.actions())
        try:
            view._context(view.visualRect(index).center())
        finally:
            QMenu.exec = orig
        self.assertEqual(got[-1], (61, self.lu))
        self.assertIn("Copy Cell Value", shown)          # the table's own cell menu
        # double-click (browsing) reports the record
        rows = []
        view.rowActivated.connect(rows.append)
        view.rowActivated.emit(61)
        self.assertEqual(rows, [61])

    def test_06_editing(self):
        p = self.panel
        view = self.show()
        tm = view.tmodel
        p.edit_bar.edit_btn.click()
        H.settle(0.2)
        self.assertTrue(self.layer.isEditable())
        self.assertTrue(view.editing)
        index = tm.index(tm.row_of(self.sm), 7)
        self.assertTrue(tm.flags(index) & Qt.ItemFlag.ItemIsEditable)
        # the field's own editor, in the cell
        view.setCurrentIndex(index)
        view.edit(index)
        H.settle(0.1)
        self.assertEqual(view.state(), QAbstractItemView.State.EditingState)
        self.assertTrue(p.cell_editing())
        editor = view.indexWidget(index) or view.focusWidget()
        self.assertIsNotNone(editor)
        p.flush_editors()                                  # as before a save
        H.settle(0.1)
        self.assertNotEqual(view.state(), QAbstractItemView.State.EditingState)
        # a value written here is in the edit buffer, marked, and undone
        fid = p.model.fids[7]
        self.assertTrue(tm.setData(index, 77.5, Qt.ItemDataRole.EditRole))
        H.settle(0.2)
        self.assertEqual(self.layer.getFeature(fid)["SCORE_MAX"], 77.5)
        self.assertEqual(tm.data(index), p.model.display_text(7, self.sm))
        self.assertTrue(p.model.is_dirty(fid, self.sm))
        p._on_edit_key("undo")
        H.settle(0.2)
        self.assertNotEqual(self.layer.getFeature(fid)["SCORE_MAX"], 77.5)
        # Tab: the next editable field of the record
        view.setCurrentIndex(index)
        nxt = view.moveCursor(QAbstractItemView.CursorAction.MoveNext,
                              Qt.KeyboardModifier.NoModifier)
        self.assertEqual(nxt.column(), 7)
        self.assertGreater(nxt.row(), index.row())
        self.assertIn(tm.logical(nxt.row()), p.model.editable_cols)

    def test_07_find_and_go_to_field(self):
        p = self.panel
        view = self.show()
        p.go_to_field(self.lu)
        H.settle(0.2)
        self.assertEqual(view.tmodel.logical(view.currentIndex().row()), self.lu)
        self.assertTrue(p.is_transposed_view())
        bar = p.find_bar
        bar.open()
        self.assertTrue(bar.isVisible())
        self.assertIs(bar.parent(), view)                 # the card floats over this view
        bar.find_box.edit.setText("P-1700")
        self.assertTrue(H.wait_for(lambda: not bar._timer.isActive()
                                   and not bar._runner.busy, 30))
        H.settle(0.3)
        self.assertGreater(len(bar.hits), 0)
        self.assertTrue(p.is_transposed_view())           # Find works here
        current = p.view.currentIndex()
        self.assertTrue(current.isValid())
        self.assertEqual(view.tmodel.source(view.currentIndex()), current)
        bar.next()
        H.settle(0.1)
        self.assertEqual(view.tmodel.source(view.currentIndex()), p.view.currentIndex())
        bar.dismiss()
        p.set_view("table")                               # the card goes back over the table
        self.assertIs(bar.parent(), p.view)

    def test_08_width_limit(self):
        self.assertEqual(T.column_width(1_000_000), T.COLUMN_W)
        self.assertEqual(T.column_width(10_000_000), T.COLUMN_W)
        self.assertEqual(T.column_width(20_000_000), 100)
        self.assertIsNone(T.column_width(40_000_000))
        self.assertLess(T.max_records() * T.MIN_COLUMN_W, 2_147_483_647)
        self.assertLess(T.COLUMN_W * (T.WIDTH_LIMIT // T.COLUMN_W), 2_147_483_647)
        # too many records: a message instead of the columns
        p = self.panel
        old = T.WIDTH_LIMIT
        T.WIDTH_LIMIT = 100 * T.MIN_COLUMN_W           # as if 300 records were millions
        try:
            view = self.show()
            p.refresh()
            settle(p)
            H.settle(0.1)
            self.assertTrue(view.tmodel.capped)
            self.assertEqual(view.tmodel.columnCount(), 0)
            view.grab()                                 # paints the message
        finally:
            T.WIDTH_LIMIT = old
        p.refresh()
        settle(p)
        H.settle(0.1)
        self.assertFalse(view.tmodel.capped)
        self.assertEqual(view.tmodel.columnCount(), len(p.model.fids))

    def test_09_layer_change_and_close(self):
        p = self.panel
        view = self.show()
        p.edit_bar.edit_btn.click()
        H.settle(0.2)
        index = view.tmodel.index(view.tmodel.row_of(self.sm), 3)
        view.setCurrentIndex(index)
        view.edit(index)                                  # an editor open
        H.settle(0.1)
        other = H.demo_layer(n=50, seed=32, name="Other parcels")
        p.set_layer(other)
        H.settle(0.3)
        self.assertEqual(p.view_mode(), "table")          # a new layer opens in the table
        p.set_view("transposed")
        settle(p)
        H.settle(0.2)
        self.assertEqual(view.tmodel.columnCount(), 50)
        self.same_cells(view)
        self.layer.rollBack()

    def test_10_save_keeps_place(self):
        """An edit and Save leave each view where it is.  At the last
        records Transposed View scrolls further than the hidden table (it
        shows fewer records at a time); following the table after a Save
        pulled it back by a screen of records."""
        p, layer = self.panel, self.layer
        p.window().resize(1300, 900)
        H.settle(0.2)
        p.edit_bar.edit_btn.click()
        H.settle(0.2)
        last = len(p.model.fids) - 1

        def type_in(view, index, text):
            view.setCurrentIndex(index)
            view.edit(index)
            H.settle(0.1)
            (view.indexWidget(index) or view.focusWidget()).setValue(text)

        # Table View, bottom right: the editor open, then Save
        table = p.view
        th, tv = table.horizontalScrollBar(), table.verticalScrollBar()
        th.setValue(th.maximum())
        tv.setValue(tv.maximum())
        H.settle(0.2)
        type_in(table, p.model.index(last, self.sm), "71.5")
        place = (th.value(), tv.value())                # with the cell in view
        p.save_edits()
        settle(p)
        self.assertEqual(layer.getFeature(p.model.fids[last])["SCORE_MAX"], 71.5)
        self.assertEqual((th.value(), tv.value()), place)
        # Transposed View, the last record: the editor open, then Save
        view = self.show()
        settle(p)
        tm, hbar = view.tmodel, view.horizontalScrollBar()
        hbar.setValue(hbar.maximum())
        H.settle(0.2)
        index = tm.index(tm.row_of(self.sm), last)
        type_in(view, index, "72.5")
        end = hbar.maximum()
        self.assertEqual(hbar.value(), end)
        self.assertGreater(end, tv.maximum())            # the table cannot get there
        p.save_edits()
        settle(p)
        H.settle(0.2)
        self.assertEqual(layer.getFeature(p.model.fids[last])["SCORE_MAX"], 72.5)
        self.assertEqual(hbar.value(), end)
        self.assertEqual(view.currentIndex(), index)
        # scrolling still moves the table; back in Table View the record shows
        hbar.setValue(40)
        self.assertEqual(tv.value(), 40)
        hbar.setValue(end)
        self.assertEqual(tv.value(), tv.maximum())
        p.set_view("table")
        H.settle(0.2)
        rect = table.visualRect(p.model.index(last, self.sm))
        self.assertTrue(table.viewport().rect().intersects(rect))


if __name__ == "__main__":
    H.run_tests(APP)
