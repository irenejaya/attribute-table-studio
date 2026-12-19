# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Every button and menu command clicked as a person clicks it, in real
QGIS (run with the QGIS Python: python tests/qgis/test_buttons_qgis.py).

A button sends 'checked' with its click and a menu command is triggered
from its menu, which calling a method in a test never does: the sweeps
below click every shown, enabled button of each tool and trigger every
command of its menus (the right-click menus too), in each state (read
only, editing, Transposed View, Form View), with every dialog closed as
it opens (a person pressing Esc).  None may raise an error.  The commands
that change data (Delete, Undo, Redo, Save, Discard, Add, Cut, Paste,
Select, Deselect, Zoom) are also checked for doing what QGIS's attribute
table does."""

import faulthandler
import os
import sys
import traceback
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402

APP = H.start_qgis()
H.plugin_package()
faulthandler.dump_traceback_later(2400, exit=True)       # a hang fails the run

from qgis.PyQt import sip  # noqa: E402
from qgis.PyQt.QtCore import QPoint, QTimer  # noqa: E402
from qgis.PyQt.QtWidgets import (QAbstractButton, QApplication, QDialog,  # noqa: E402
                                 QMenu, QMessageBox, QToolButton)
from qgis.core import QgsFeatureRequest, QgsProject  # noqa: E402

from attribute_table_studio import classFactory  # noqa: E402
from attribute_table_studio.core import settings  # noqa: E402
from attribute_table_studio.ui import explorer_edit as E  # noqa: E402

for _name in ("information", "warning", "critical"):
    setattr(QMessageBox, _name, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.No)


class Asker:
    """The Explorer's questions: a scripted answer, else the safe choice
    (Cancel where offered)."""

    def __init__(self):
        self.answers, self.asked = [], []

    def __call__(self, parent, title, text, choices, default=None, icon="question"):
        self.asked.append(title)
        keys = [c[0] for c in choices]
        if self.answers:
            return self.answers.pop(0)
        return "cancel" if "cancel" in keys else (default or keys[-1])


ASK = Asker()
E.ASK = ASK
E.ASK_CHECK = lambda parent, title, text, choices, check_text, default=None, icon="question": \
    (ASK(parent, title, text, choices, default, icon), False)

ERRORS = []


def _hook(kind, value, tb):
    ERRORS.append("".join(traceback.format_exception(kind, value, tb)))


sys.excepthook = _hook


class Closer:
    """Closes each dialog and pop-up menu soon after it opens, as a person
    pressing Esc (a dialog's own nested event loop runs this timer too)."""

    def __init__(self):
        self.closed = []
        self.timer = QTimer()
        self.timer.setInterval(30)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def tick(self):
        popup = QApplication.activePopupWidget()
        if popup is not None:
            self.closed.append(type(popup).__name__)
            popup.close()
        modal = QApplication.activeModalWidget()
        if modal is not None:
            self.closed.append(type(modal).__name__)
            if isinstance(modal, QDialog):
                modal.reject()
            else:
                modal.close()


CLOSER = Closer()


def first_line(text):
    return (text or "").split("\n")[0].strip()


def button_key(b):
    """What finds the same button again: not its whole tooltip, which
    changes with the state ("Undo: <the last edit>")."""
    words = first_line(b.toolTip()).split()
    return (type(b).__name__, b.objectName(), b.text().replace("&", ""),
            words[0].rstrip(":") if words else "")


def button_label(b):
    return " ".join(x for x in (b.text().replace("&", "").strip(),
                                first_line(b.toolTip())) if x) or b.objectName()


def flat_actions(menu, prefix=""):
    """(label, action) of a menu's commands, its submenus opened."""
    menu.aboutToShow.emit()
    out = []
    for act in menu.actions():
        if act.isSeparator() or not act.isVisible():
            continue
        label = prefix + act.text().replace("&", "")
        sub = act.menu()
        if sub is not None:
            out += flat_actions(sub, label + " > ")
        elif act.text():
            out.append((label, act))
    return out


class Exec:
    """QMenu.exec patched: the menu a right-click builds gives its
    commands (and runs the one asked for) instead of waiting for a click."""

    def __init__(self):
        self.real = QMenu.exec
        self.menus = []
        self.pick = None
        self.picked = None
        self.picked_enabled = False          # read now: a command may delete its menu

    def __enter__(self):
        def fake(menu, *args, **kwargs):
            items = flat_actions(menu)
            self.menus.append([label for label, _act in items])
            for label, act in items:
                if label == self.pick:
                    QMenu.exec = self.real          # nested menus open for real
                    self.picked = act
                    self.picked_enabled = act.isEnabled()
                    if act.isEnabled():
                        act.trigger()
                    return act
            return None
        QMenu.exec = fake
        return self

    def __exit__(self, *exc):
        QMenu.exec = self.real
        return False


class Sweep(unittest.TestCase):
    """Helpers shared by the sweeps."""

    def setUp(self):
        ERRORS.clear()
        ASK.answers, ASK.asked = [], []
        self.done = []

    def tearDown(self):
        self.close_windows(())
        if self.done:
            print(f"  {len(self.done)} commands clicked", file=sys.stderr)

    def check(self, what):
        H.settle(0.05)
        if ERRORS:
            message = ERRORS[0]
            ERRORS.clear()
            self.fail(f"{what}:\n{message}")

    @staticmethod
    def windows():
        return {w for w in QApplication.topLevelWidgets() if w.isVisible()}

    @staticmethod
    def close_windows(keep):
        for w in QApplication.topLevelWidgets():
            if w.isVisible() and w not in keep and not isinstance(w, QMenu):
                w.close()
        H.settle(0.05)

    def buttons(self, root):
        """Keys of the shown buttons of *root* (a key repeats for the
        filter boxes of each column: numbered)."""
        keys, seen = [], {}
        for b in root.findChildren(QAbstractButton):
            if not b.isVisibleTo(root):
                continue
            key = button_key(b)
            n = seen.get(key, 0)
            seen[key] = n + 1
            keys.append((key, n))
        return keys

    @staticmethod
    def find(root, key):
        (k, n) = key
        hits = [b for b in root.findChildren(QAbstractButton)
                if b.isVisibleTo(root) and button_key(b) == k]
        return hits[n] if n < len(hits) else None

    def sweep(self, root_fn, reset, skip=(), settle=None):
        """Click every shown, enabled button of root_fn() and trigger every
        command of each button's menu; reset() between clicks."""
        settle = settle or (lambda: H.settle(0.1))
        reset()
        keep = self.windows()
        keys = self.buttons(root_fn())
        for key in keys:
            reset()
            b = self.find(root_fn(), key)
            if b is None or not b.isEnabled():
                continue
            label = button_label(b)
            if label.startswith(tuple(skip)):
                continue
            menu = b.menu() if isinstance(b, QToolButton) else None
            instant = (menu is not None and b.popupMode()
                       == QToolButton.ToolButtonPopupMode.InstantPopup)
            if not instant:
                b.click()
                settle()
                self.check(f"click {label}")
                self.done.append(label)
                if not sip.isdeleted(b) and b.isCheckable() and b.isEnabled():
                    b.click()                       # back as it was
                    settle()
                    self.check(f"second click {label}")
                self.close_windows(keep)
            if menu is not None:
                for text, _act in flat_actions(menu):
                    reset()
                    b = self.find(root_fn(), key)
                    if b is None or b.menu() is None:
                        break
                    act = dict(flat_actions(b.menu())).get(text)
                    if act is None or not act.isEnabled():
                        continue
                    act.trigger()
                    settle()
                    self.check(f"{label} > {text}")
                    self.done.append(f"{label} > {text}")
                    self.close_windows(keep)
        reset()

    def sweep_exec_menu(self, open_menu, reset, settle=None, skip=()):
        """Every command of a menu opened with exec() (a right-click):
        *open_menu* builds and opens it."""
        settle = settle or (lambda: H.settle(0.1))
        reset()
        keep = self.windows()
        with Exec() as ex:
            open_menu()
        self.check("open the menu")
        self.assertTrue(ex.menus, "no menu opened")
        labels = ex.menus[0]
        for text in labels:
            if any(s in text for s in skip):
                continue
            reset()
            with Exec() as ex:
                ex.pick = text
                open_menu()
                settle()
            self.check(f"menu > {text}")
            if ex.picked is not None and ex.picked_enabled:
                self.done.append(f"menu > {text}")
            self.close_windows(keep)
        reset()
        return labels


def idle(panel):
    return panel._has_result and not panel.runner.busy and not panel._data_timer.isActive() \
        and not panel._mutation_timer.isActive()


def settle_panel(panel):
    if sip.isdeleted(panel):
        return
    H.wait_for(lambda: sip.isdeleted(panel) or idle(panel), 60)
    H.settle(0.05)


class ExplorerButtons(Sweep):
    @classmethod
    def setUpClass(cls):
        cls.iface = H.FakeIface()
        cls.plugin = classFactory(cls.iface)
        cls.plugin.initGui()

    @classmethod
    def tearDownClass(cls):
        cls.plugin.unload()

    def setUp(self):
        super().setUp()
        self.layer = H.demo_layer(n=300, seed=33, name=f"Button parcels {self.id()[-10:]}")
        self.iface.setActiveLayer(self.layer)
        self.panel = self.plugin.open_explorer(self.layer)
        self.panel.window().resize(1400, 800)
        settle_panel(self.panel)

    def tearDown(self):
        super().tearDown()
        if self.layer.isEditable():
            self.layer.rollBack()
        host = self.plugin.explorers.get(self.layer.id())
        if host is not None:
            host.close()
        H.settle(0.1)

    # ------------------------------------------------------------------
    def explorer(self):
        """The layer's Explorer (opened again if a command closed it)."""
        host = self.plugin.explorers.get(self.layer.id())
        if host is None or sip.isdeleted(self.panel):
            self.panel = self.plugin.open_explorer(self.layer)
            settle_panel(self.panel)
        return self.panel

    def reset_state(self, editing, view="table", select=2):
        def reset():
            p = self.explorer()
            if p.dock_btn.isChecked():
                p.dock_btn.click()
            if p.find_btn.isChecked():
                p.find_btn.click()
            p.clear_filters()
            if p.view_scope != "all":
                p.set_view_scope("all")
            p.sort, p.sort_expr = None, None
            if editing and not self.layer.isEditable():
                p.edit_bar.edit_btn.click()
            if editing:
                # something to undo, redo, save and discard: two cell edits
                # (new values each time: a saved value written again is no
                # edit), the second undone
                fl = self.layer.fields().indexOf("SCORE_MAX")
                settle_panel(p)
                self._value = getattr(self, "_value", 10.0) + 1.25
                p.model.setData(p.model.index(3, fl), self._value)
                p.model.setData(p.model.index(4, fl), self._value + 0.5)
                self.layer.undoStack().undo()
            if not editing and self.layer.isEditable():
                self.layer.rollBack()
            if p.view_mode() != view:
                p.set_view(view)
            settle_panel(p)
            if select:
                self.layer.selectByIds(list(p.model.fids[:select]))
            else:
                self.layer.removeSelection()
            H.settle(0.05)
        return reset

    def run_sweep(self, editing, view="table"):
        reset = self.reset_state(editing, view)
        skip = ("Dock into", "Edit ")
        self.sweep(lambda: self.explorer().window(), reset, skip=skip,
                   settle=lambda: settle_panel(self.explorer()))
        # the right-click menus: a cell, a column header, a record number
        p = self.explorer()

        def cell_menu():
            p = self.explorer()
            if p.view_mode() == "transposed":
                tv = p._transposed_view()
                rect = tv.visualRect(tv.model().index(2, 1))
                tv._context(rect.center())
            else:
                rect = p.view.visualRect(p.model.index(1, 2))
                p.view._context(rect.center())

        def header_menu():
            p = self.explorer()
            p._field_menu(2, p.mapToGlobal(QPoint(50, 50)))

        labels = self.sweep_exec_menu(cell_menu, reset, skip=("Dock",),
                                      settle=lambda: settle_panel(self.explorer()))
        self.assertTrue(labels)
        if p.view_mode() == "table":
            self.sweep_exec_menu(header_menu, reset,
                                 settle=lambda: settle_panel(self.explorer()))
        return labels

    # ------------------------------------------------------------------
    def test_01_read_only_every_button_and_menu(self):
        labels = self.run_sweep(editing=False)
        self.assertIn("Copy Cell Value", " | ".join(labels))
        self.assertGreater(len(self.done), 60, self.done)

    def test_02_editing_every_button_and_menu(self):
        labels = self.run_sweep(editing=True)
        joined = " | ".join(labels)
        self.assertIn("Delete Feature", joined)
        self.assertIn("Delete Selected Features", joined)
        for name in ("Undo", "Redo", "Delete 2 selected", "Cut 2 selected",
                     "Copy 2 selected", "Paste features", "Save all unsaved",
                     "Discard all unsaved"):
            self.assertTrue(any(name in d for d in self.done), (name, self.done))

    def test_03_transposed_view_every_button_and_menu(self):
        labels = self.run_sweep(editing=True, view="transposed")
        self.assertTrue(labels)

    def test_04_form_view_every_button(self):
        reset = self.reset_state(True, "form")
        self.sweep(lambda: self.explorer().window(), reset,
                   skip=("Dock into", "Edit "),
                   settle=lambda: settle_panel(self.explorer()))
        self.assertGreater(len(self.done), 30, self.done)

    def test_05_dock_and_back(self):
        p = self.explorer()
        p.dock_btn.click()
        settle_panel(p)
        self.check("dock")
        self.assertTrue(p.dock_btn.isChecked())
        p.dock_btn.click()
        settle_panel(p)
        self.check("undock")
        self.assertFalse(p.dock_btn.isChecked())
        self.assertEqual(p.model.rowCount(), self.layer.featureCount())

    def test_06_visualize_statistics_window(self):
        for field in ("SCORE_MAX", "LAND_USE", "SURVEY_DATE"):
            logical = self.layer.fields().indexOf(field)

            def root(logical=logical):
                p = self.explorer()
                chart = p.visualize_statistics(logical)
                chart.window().resize(1180, 700)
                return chart.window()

            self.sweep(root, lambda: (root(), settle_panel(self.explorer())), skip=("Dock",),
                       settle=lambda: H.settle(0.3))
        self.assertGreater(len(self.done), 10, self.done)

    def test_07_tab_row_and_menu(self):
        """With a second table open as a tab: every button of the tab row
        (the crosses, +) and every command of a tab's right-click menu."""
        other = H.demo_layer(n=40, seed=7, name=f"Button bores {self.id()[-10:]}")

        def reset():
            mine = self.plugin.explorers.get(self.layer.id())
            tab = self.plugin.explorers.get(other.id())
            if tab is not None and (mine is None or tab.host is not mine.host):
                tab.close()                          # moved or alone: back together
            self.explorer()
            self.plugin.open_explorer(self.layer)    # its window used last
            self.plugin.open_explorer(other)         # a tab in the same window
            self.plugin.open_explorer(self.layer)    # its tab shown
            settle_panel(self.explorer())

        def tabs():
            w = self.explorer().parentWidget()
            while not getattr(w, "is_explorer_tabs", False):
                w = w.parentWidget()
            return w

        def tab_menu():
            t = tabs()
            i = t.index_of(self.explorer())
            t._show_menu(i, t.bar.mapToGlobal(t.bar.tabRect(i).center()))

        self.sweep(lambda: tabs().row, reset, settle=lambda: settle_panel(self.explorer()))
        labels = self.sweep_exec_menu(tab_menu, reset,
                                      settle=lambda: settle_panel(self.explorer()))
        self.assertEqual(labels, ["Close", "Close Others", "Close All", "Move to New Window"])
        for name in ("Close tab", "Open another layer", "menu > Close Others",
                     "menu > Move to New Window"):
            self.assertTrue(any(name in d for d in self.done), (name, self.done))
        tab = self.plugin.explorers.get(other.id())
        if tab is not None:
            tab.close()
        QgsProject.instance().removeMapLayer(other.id())

    # ------------------------------------------------------------------
    # what the editing buttons do (as QGIS's attribute table)
    # ------------------------------------------------------------------
    def test_10_undo_redo_save_discard_buttons(self):
        p, b, layer = self.explorer(), self.panel.edit_bar, self.layer
        fl = layer.fields().indexOf("SCORE_MAX")
        b.edit_btn.click()
        settle_panel(p)
        self.assertTrue(layer.isEditable())
        fid = p.model.fid(0)
        before = layer.getFeature(fid)["SCORE_MAX"]
        p.model.setData(p.model.index(0, fl), 7.25)
        H.settle(0.15)
        self.assertTrue(b.undo_btn.isEnabled())
        self.assertFalse(b.redo_btn.isEnabled())
        b.undo_btn.click()
        self.assertEqual(layer.getFeature(fid)["SCORE_MAX"], before)
        H.settle(0.15)
        self.assertFalse(b.undo_btn.isEnabled())
        self.assertTrue(b.redo_btn.isEnabled())
        b.redo_btn.click()
        self.assertEqual(layer.getFeature(fid)["SCORE_MAX"], 7.25)
        settle_panel(p)
        self.assertEqual(p.model.raw_value(0, fl), 7.25)     # the table shows it
        # Save edits: written, still editing (as QGIS's Save Edits)
        b.save_btn.click()
        settle_panel(p)
        self.assertTrue(layer.isEditable())
        self.assertFalse(layer.isModified())
        saved = next(layer.dataProvider().getFeatures(QgsFeatureRequest().setFilterFid(fid)))
        self.assertEqual(saved["SCORE_MAX"], 7.25)
        self.assertFalse(b.save_btn.isEnabled())
        # Discard: asks, then every unsaved edit goes
        p.model.setData(p.model.index(0, fl), 3.5)
        H.settle(0.15)
        ASK.answers = ["discard"]
        b.discard_btn.click()
        settle_panel(p)
        self.assertEqual(layer.getFeature(fid)["SCORE_MAX"], 7.25)
        self.assertFalse(layer.isModified())
        self.assertEqual(p.model.raw_value(0, fl), 7.25)
        self.check("undo, redo, save, discard")

    def test_11_add_cut_copy_paste_buttons(self):
        p, b, layer = self.explorer(), self.panel.edit_bar, self.layer
        b.edit_btn.click()
        settle_panel(p)
        n = layer.featureCount()
        # the Add button adds as QGIS last added a feature (QGIS's setting)
        settings.set_last_add_method("attributeForm")
        p._update_add_tip()
        self.assertIn("form", b.add_btn.toolTip())
        settings.set_last_add_method("attributeTable")
        p._update_add_tip()
        self.assertIn("in the table", b.add_btn.toolTip())
        b.add_btn.click()
        settle_panel(p)
        self.assertEqual(layer.featureCount(), n + 1)
        self.assertEqual(p.model.rowCount(), n + 1)
        b.undo_btn.click()
        settle_panel(p)
        self.assertEqual(layer.featureCount(), n)
        self.assertEqual(p.model.rowCount(), n)
        layer.selectByIds(list(p.model.fids[:2]))
        H.settle(0.1)
        b.copy_btn.click()
        self.assertEqual(len(H.FakeIface.clipboard), 2)
        b.paste_btn.click()
        settle_panel(p)
        self.assertEqual(layer.featureCount(), n + 2)
        self.assertEqual(p.model.rowCount(), n + 2)
        cut = p.model.fids[5]
        layer.selectByIds([cut])
        H.settle(0.1)
        b.cut_btn.click()
        self.assertFalse(layer.getFeature(cut).isValid())
        self.assertIsNone(p.model.row_of(cut))               # gone at once
        H.settle(0.15)
        b.undo_btn.click()                                   # one undo step
        settle_panel(p)
        self.assertTrue(layer.getFeature(cut).isValid())
        self.assertIsNotNone(p.model.row_of(cut))
        self.check("add, cut, copy, paste")

    def test_12_select_deselect_zoom_buttons(self):
        p, layer = self.explorer(), self.layer
        layer.selectByIds(list(p.model.fids[:3]))
        H.settle(0.1)
        self.assertTrue(p.deselect_btn.isEnabled())
        canvas = self.iface.mapCanvas()
        before = canvas.extent()
        p.zoom_btn.click()
        H.settle(0.1)
        self.assertNotEqual(canvas.extent().toString(3), before.toString(3))
        p.selected_btn.click()                               # selected only
        settle_panel(p)
        self.assertEqual(p.model.rowCount(), 3)
        p.selected_btn.click()
        settle_panel(p)
        self.assertEqual(p.model.rowCount(), layer.featureCount())
        p.deselect_btn.click()
        H.settle(0.1)
        self.assertEqual(layer.selectedFeatureCount(), 0)
        self.assertFalse(p.deselect_btn.isEnabled())
        self.check("select, deselect, zoom")


class OtherToolButtons(Sweep):
    """Pivot Table, Data Plot and Compare: every button and menu."""

    @classmethod
    def setUpClass(cls):
        cls.iface = H.FakeIface()
        cls.plugin = classFactory(cls.iface)
        cls.plugin.initGui()
        cls.layer = H.demo_layer(n=300, seed=34, name="Tool parcels")
        cls.iface.setActiveLayer(cls.layer)

    @classmethod
    def tearDownClass(cls):
        cls.plugin.unload()

    def _host_window(self, opener):
        def root():
            if not hasattr(self, "_panel") or sip.isdeleted(self._panel) \
                    or not self._panel.window().isVisible():
                self._panel = opener()
                self._panel.window().resize(1300, 780)
                H.settle(0.5)
            return self._panel.window()
        return root

    def test_01_pivot_table(self):
        root = self._host_window(lambda: self.plugin.open_pivot(self.layer))
        self.sweep(root, lambda: (root(), H.settle(0.05)), skip=("Dock",),
                   settle=lambda: H.settle(0.4))
        self.assertGreater(len(self.done), 5, self.done)

    def test_02_data_plot(self):
        root = self._host_window(lambda: self.plugin.open_data_plot(self.layer))
        self.sweep(root, lambda: (root(), H.settle(0.05)), skip=("Dock",),
                   settle=lambda: H.settle(0.4))
        self.assertGreater(len(self.done), 5, self.done)

    def test_02b_pivot_chart(self):
        def root():
            if not hasattr(self, "_pivot") or sip.isdeleted(self._pivot) \
                    or not self._pivot.window().isVisible():
                self._pivot = self.plugin.open_pivot(self.layer)
                H.settle(0.5)
                self._pivot.build_btn.click()
                H.wait_for(lambda: self._pivot.chart_btn.isEnabled(), 30)
                H.settle(0.3)
            chart = self._pivot.open_chart()
            self.assertIsNotNone(chart, "the pivot chart did not open")
            chart.window().resize(1180, 700)
            return chart.window()
        self.sweep(root, lambda: (root(), H.settle(0.05)), skip=("Dock",),
                   settle=lambda: H.settle(0.3))
        self.assertGreater(len(self.done), 5, self.done)

    def test_03_compare(self):
        root = self._host_window(self.plugin.open_compare)
        self.sweep(root, lambda: (root(), H.settle(0.05)), skip=("Dock",),
                   settle=lambda: H.settle(0.4))
        self.assertGreater(len(self.done), 2, self.done)


if __name__ == "__main__":
    H.run_tests(APP)
