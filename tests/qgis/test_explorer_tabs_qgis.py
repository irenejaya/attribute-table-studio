# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Attribute Explorer tabs in real QGIS, on made-up layers: several layers
in one window, one tab per layer, each tab keeping its own filters, sort
and selection, the tab's look (pencil, spacing, tooltip), closing with
unsaved edits (a tab, several tabs, the window), the tab menu, Move to New
Window, + and the layer list, docking, the keys, the Layer box, a layer
removed, and the setting for a window per layer.

    python tests/qgis/test_explorer_tabs_qgis.py
"""

import os
import sys
import traceback
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402

APP = H.start_qgis()
H.plugin_package()

from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from qgis.PyQt.QtGui import QMouseEvent  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QApplication, QMenu, QMessageBox, QTabBar  # noqa: E402
from qgis.core import QgsProject, QgsVectorLayer  # noqa: E402
from qgis.gui import QgsDockWidget  # noqa: E402
from qgis.PyQt import sip  # noqa: E402

from attribute_table_studio import classFactory  # noqa: E402
from attribute_table_studio.core import fields as F  # noqa: E402
from attribute_table_studio.core import filters as FL  # noqa: E402
from attribute_table_studio.core import settings  # noqa: E402
from attribute_table_studio.ui import explorer_edit as E  # noqa: E402
from attribute_table_studio.ui import explorer_tabs as T  # noqa: E402

for _name in ("information", "warning", "critical"):
    setattr(QMessageBox, _name, staticmethod(lambda *a, **k: None))


class Asker:
    """Scripted answers for the prompts (records what was asked)."""

    def __init__(self):
        self.answers, self.asked = [], []

    def __call__(self, parent, title, text, choices, default=None, icon="question"):
        self.asked.append((title, text, [c[0] for c in choices]))
        if self.answers:
            return self.answers.pop(0)
        return default or choices[-1][0]


ASK = Asker()
E.ASK = ASK
E.ASK_CHECK = lambda parent, title, text, choices, check_text, default=None, icon="question": \
    (ASK(parent, title, text, choices, default, icon), False)


class Exec:
    """QMenu.exec patched: picks the command named (or none)."""

    def __init__(self, pick=None):
        self.real = QMenu.exec
        self.pick = pick
        self.items = []

    def __enter__(self):
        def fake(menu, *args, **kwargs):
            self.items = [(a.text(), a.isEnabled()) for a in menu.actions() if not a.isSeparator()]
            for act in menu.actions():
                if act.text() == self.pick and act.isEnabled():
                    return act
            return None
        QMenu.exec = fake
        return self

    def __exit__(self, *exc):
        QMenu.exec = self.real
        return False


def idle(panel):
    return (panel._has_result and not panel.runner.busy and not panel._data_timer.isActive()
            and not panel._mutation_timer.isActive() and not panel._refresh_timer.isActive())


def settle(panel):
    assert H.wait_for(lambda: idle(panel), 60)
    H.settle(0.05)
    assert H.wait_for(lambda: idle(panel), 60)


def col(panel, name):
    return [f.name() for f in panel.model.fields].index(name)


def memory_layer(uri, name, n):
    from qgis.core import QgsFeature, QgsGeometry, QgsPointXY
    layer = QgsVectorLayer(uri, name, "memory")
    feats = []
    for i in range(n):
        f = QgsFeature(layer.fields())
        if layer.isSpatial():
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(i * 10.0, (i % 17) * 10.0)))
        f.setAttributes([i + 1, ["Active", "Capped"][i % 2], float(i % 40)])
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(layer)
    return layer


class TabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.iface = H.FakeIface()
        cls.iface.mainWindow().show()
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
        ASK.answers, ASK.asked = [], []
        tag = self.id()[-8:]
        self.parcels = H.demo_layer(n=400, seed=41, name=f"Tab parcels {tag}")
        self.bores = memory_layer(
            "Point?crs=EPSG:3857&field=BORE_ID:integer&field=STATUS:string(10)"
            "&field=DEPTH_M:double", f"Tab bores {tag}", 120)
        self.readings = memory_layer(
            "None?field=READING_ID:integer&field=STATUS:string(10)&field=LEVEL_M:double",
            f"Tab readings {tag}", 250)
        self.layers = [self.parcels, self.bores, self.readings]
        self.iface.setActiveLayer(self.parcels)

    def tearDown(self):
        for layer in self.layers:
            try:
                if layer.isEditable():
                    layer.rollBack()
            except RuntimeError:
                pass
        self.plugin._close_all()
        H.settle(0.1)
        for layer in self.layers:
            try:
                QgsProject.instance().removeMapLayer(layer.id())
            except RuntimeError:
                pass
        settings.set_value("explorer/openIn", "tab")
        settings.set_value("explorer/openDocked", False)
        H.settle(0.1)
        sys.excepthook = self._hook
        self.assertEqual(self.errors, [], "\n".join(self.errors[:3]))

    # ------------------------------------------------------------------
    def open_all(self):
        panels = []
        for layer in self.layers:
            panels.append(self.plugin.open_explorer(layer))
        for p in panels:
            settle(p)
        host = self.plugin.explorers[self.parcels.id()].host
        host._window.resize(1400, 760)
        H.settle(0.2)
        return panels, host, host.panel

    def gap_after_name(self, tabs, index):
        """Pixels from the end of the tab's drawn name to its cross."""
        label = tabs.bar.tabButton(index, QTabBar.ButtonPosition.LeftSide)
        holder = tabs.bar.tabButton(index, QTabBar.ButtonPosition.RightSide)
        end = label.x() + label.width()
        cross = holder.x() + holder.findChild(T._TabClose).x() + (T.CLOSE_SIZE - 8) // 2
        return cross - end

    # ------------------------------------------------------------------
    def test_01_one_window_one_tab_per_layer(self):
        (pa, pb, pc), host, tabs = self.open_all()
        self.assertEqual(len(self.plugin.explorer_hosts), 1)
        self.assertEqual(tabs.count(), 3)
        self.assertTrue(tabs.row.isVisible())
        self.assertIs(tabs.current_panel(), pc)                 # the last opened shows
        self.assertTrue(pc.isVisible())
        self.assertFalse(pa.isVisible())
        self.assertIn(self.readings.name(), host._window.windowTitle())
        # opening a layer again goes to its tab
        self.assertIs(self.plugin.open_explorer(self.parcels), pa)
        self.assertEqual(tabs.count(), 3)
        self.assertIs(tabs.current_panel(), pa)
        self.assertIn(self.parcels.name(), host._window.windowTitle())
        # the tabs keep the order they were opened in, at the end of the row
        self.assertEqual([tabs.panel_at(i) for i in range(3)], [pa, pb, pc])
        tip = tabs.bar.tabToolTip(tabs.index_of(pb))
        self.assertIn(self.bores.name(), tip)
        self.assertIn("120 records", tip)
        self.assertIs(self.plugin.explorer_for(self.bores), pb)    # shown or not

    def test_02_each_tab_keeps_its_state(self):
        (pa, pb, pc), host, tabs = self.open_all()
        tabs.set_current(pa)
        lu = col(pa, "LAND_USE")
        pa.header.cells[lu].set_filter(FL.ColumnFilter("LAND_USE", F.TEXT, "eq", "INDUSTRIAL"))
        pa.refresh()
        settle(pa)
        fids_a = list(pa.model.fids)
        self.assertLess(len(fids_a), self.parcels.featureCount())
        self.parcels.selectByIds(fids_a[:3])
        tabs.set_current(pb)
        st = col(pb, "STATUS")
        pb.header.cells[st].set_filter(FL.ColumnFilter("STATUS", F.TEXT, "eq", "Capped"))
        pb.refresh()
        settle(pb)
        self.assertEqual(len(pb.model.fids), 60)
        pb.set_view("transposed")
        H.settle(0.2)
        tabs.set_current(pa)
        H.settle(0.2)
        self.assertEqual(list(pa.model.fids), fids_a)             # filter and order kept
        self.assertEqual(pa.model.selected, set(fids_a[:3]))
        self.assertFalse(pa.is_transposed_view() or pa.is_form_view())
        tabs.set_current(pb)
        H.settle(0.2)
        self.assertTrue(pb.is_transposed_view())
        self.assertEqual(len(pb.model.fids), 60)

    def test_03_tab_look(self):
        (pa, pb, pc), host, tabs = self.open_all()
        gaps = [self.gap_after_name(tabs, i) for i in range(3)]
        self.assertEqual(len(set(gaps)), 1, gaps)                 # the same on every tab
        self.assertEqual(gaps[0], T.LABEL_TO_CROSS)               # on Qt 5 and Qt 6
        for i in range(3):
            label = tabs.bar.tabButton(i, QTabBar.ButtonPosition.LeftSide)
            holder = tabs.bar.tabButton(i, QTabBar.ButtonPosition.RightSide)
            rect = tabs.bar.tabRect(i)
            left = label.x() + T.EDGE_LEFT - rect.x()             # tab edge to the icon
            close = holder.findChild(T._TabClose)
            right = rect.right() - (holder.x() + close.x() + T.CLOSE_SIZE - 5)   # cross to edge
            self.assertLessEqual(abs(left - right), 2, (left, right))
        current = tabs.bar.tabButton(tabs.bar.currentIndex(), QTabBar.ButtonPosition.LeftSide)
        self.assertTrue(current.current)
        self.assertTrue(current._font().bold())
        # the pencil while editing, the unsaved mark with unsaved edits
        label_b = tabs._parts[pb][0]
        width = label_b.width()
        self.assertIsNone(label_b.pencil)
        self.bores.startEditing()
        H.settle(0.2)
        self.assertIsNotNone(label_b.pencil)
        self.assertFalse(label_b.modified)
        self.assertEqual(label_b.width(), width + label_b.ICON + T.GAP)
        self.assertIn("Editing", tabs.bar.tabToolTip(tabs.index_of(pb)))
        self.bores.changeAttributeValue(next(self.bores.getFeatures()).id(), 2, 99.0)
        H.settle(0.3)
        self.assertTrue(label_b.modified)
        self.assertIn("unsaved", tabs.bar.tabToolTip(tabs.index_of(pb)))
        self.assertEqual(len({self.gap_after_name(tabs, i) for i in range(3)}), 1)
        self.bores.rollBack()
        H.settle(0.3)
        self.assertIsNone(label_b.pencil)
        # a renamed layer renames its tab
        self.readings.setName("Renamed readings")
        H.settle(0.1)
        self.assertEqual(tabs._parts[pc][0].text, "Renamed readings")
        self.assertIn("Renamed readings", host._window.windowTitle())

    def test_04_close_a_tab(self):
        (pa, pb, pc), host, tabs = self.open_all()
        self.bores.startEditing()
        self.bores.changeAttributeValue(next(self.bores.getFeatures()).id(), 2, 5.0)
        H.settle(0.2)
        close_b = tabs._parts[pb][1].findChild(T._TabClose)
        ASK.answers = ["cancel"]
        close_b.click()
        H.settle(0.2)
        self.assertEqual(len(ASK.asked), 1)
        self.assertIn(self.bores.name(), ASK.asked[0][1])
        self.assertEqual(tabs.count(), 3)
        self.assertIn(self.bores.id(), self.plugin.explorers)
        ASK.answers = ["keep"]
        close_b.click()
        H.settle(0.2)
        self.assertEqual(tabs.count(), 2)
        self.assertNotIn(self.bores.id(), self.plugin.explorers)
        self.assertTrue(self.bores.isEditable())
        self.assertTrue(self.bores.isModified())                  # nothing discarded
        # middle-click closes a tab (no edits: no question)
        index = tabs.index_of(pc)
        pos = QPointF(tabs.bar.tabRect(index).center())
        args = (QEvent.Type.MouseButtonRelease, pos, pos, Qt.MouseButton.MiddleButton,
                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        try:
            event = QMouseEvent(*args)
        except TypeError:                         # Qt 5
            event = QMouseEvent(args[0], pos, args[3], args[4], args[5])
        QApplication.sendEvent(tabs.bar, event)
        H.settle(0.2)
        self.assertEqual(tabs.count(), 1)
        self.assertNotIn(self.readings.id(), self.plugin.explorers)
        self.assertEqual(len(ASK.asked), 2)
        # the last tab closing closes the window
        win = host._window
        tabs.close_current()
        H.settle(0.3)
        self.assertEqual(self.plugin.explorer_hosts, [])
        self.assertEqual(self.plugin.explorers, {})
        self.assertTrue(sip.isdeleted(win) or not win.isVisible())

    def test_05_window_close_asks_once(self):
        (pa, pb, pc), host, tabs = self.open_all()
        for layer in (self.bores, self.readings):
            layer.startEditing()
            layer.changeAttributeValue(next(layer.getFeatures()).id(), 2, 7.0)
        H.settle(0.2)
        ASK.answers = ["cancel"]
        host._window.close()
        H.settle(0.2)
        self.assertEqual(len(ASK.asked), 1)                       # one question
        text = ASK.asked[0][1]
        self.assertIn(self.bores.name(), text)
        self.assertIn(self.readings.name(), text)
        self.assertNotIn(self.parcels.name(), text)
        self.assertEqual(ASK.asked[0][2], ["save", "keep", "cancel"])
        self.assertEqual(tabs.count(), 3)
        ASK.answers = ["save"]
        host._window.close()
        H.settle(0.4)
        self.assertEqual(self.plugin.explorers, {})
        for layer in (self.bores, self.readings):
            self.assertFalse(layer.isModified())                  # saved
            self.assertEqual(next(layer.getFeatures())[2], 7.0)

    def test_06_menu_close_others_close_all(self):
        (pa, pb, pc), host, tabs = self.open_all()
        with Exec() as ex:
            tabs._show_menu(tabs.index_of(pb), QPoint(10, 10))
        self.assertEqual([t for t, _e in ex.items],
                         ["Close", "Close Others", "Close All", "Move to New Window"])
        self.assertTrue(all(e for _t, e in ex.items))
        self.readings.startEditing()
        self.readings.changeAttributeValue(next(self.readings.getFeatures()).id(), 2, 1.0)
        H.settle(0.2)
        ASK.answers = ["cancel"]
        with Exec("Close Others"):
            tabs._show_menu(tabs.index_of(pb), QPoint(10, 10))
        H.settle(0.2)
        self.assertEqual(tabs.count(), 3)                         # Cancel keeps them all
        self.assertIn(self.readings.name(), ASK.asked[-1][1])
        ASK.answers = ["keep"]
        with Exec("Close Others"):
            tabs._show_menu(tabs.index_of(pb), QPoint(10, 10))
        H.settle(0.2)
        self.assertEqual(tabs.panels(), [pb])
        self.assertEqual(list(self.plugin.explorers), [self.bores.id()])
        with Exec() as ex:
            tabs._show_menu(0, QPoint(10, 10))
        self.assertEqual(dict(ex.items)["Move to New Window"], False)   # one tab
        self.assertEqual(dict(ex.items)["Close Others"], False)
        with Exec("Close All"):
            tabs._show_menu(0, QPoint(10, 10))
        H.settle(0.3)
        self.assertEqual(self.plugin.explorer_hosts, [])

    def test_07_move_to_new_window(self):
        (pa, pb, pc), host, tabs = self.open_all()
        tabs.set_current(pb)
        st = col(pb, "STATUS")
        pb.header.cells[st].set_filter(FL.ColumnFilter("STATUS", F.TEXT, "eq", "Active"))
        pb.refresh()
        settle(pb)
        self.bores.startEditing()
        self.bores.changeAttributeValue(next(self.bores.getFeatures()).id(), 2, 3.0)
        with Exec("Move to New Window"):
            tabs._show_menu(tabs.index_of(pb), QPoint(10, 10))
        H.settle(0.3)
        self.assertEqual(len(self.plugin.explorer_hosts), 2)
        new = self.plugin.explorers[self.bores.id()].host
        self.assertIsNot(new, host)
        self.assertIs(self.plugin.explorer_hosts[0], new)          # used last
        self.assertEqual(new.panel.panels(), [pb])
        self.assertEqual(tabs.panels(), [pa, pc])
        self.assertTrue(pb.isVisible())
        self.assertEqual(len(pb.model.fids), 60)                   # its filter kept
        self.assertTrue(self.bores.isModified())                   # and its edits
        self.assertIn(self.bores.name(), new._window.windowTitle())
        # a new table opens in the window used last, + in its own window
        extra = memory_layer("Point?crs=EPSG:3857&field=ID:integer&field=S:string&field=V:double",
                             f"Tab extra {self.id()[-8:]}", 5)
        self.layers.append(extra)
        pe = self.plugin.open_explorer(extra)
        self.assertIs(self.plugin.explorers[extra.id()].host, new)
        self.assertEqual(new.panel.count(), 2)
        settle(pe)
        tabs.close_panel(pa, ask=False)
        self.assertNotIn(self.parcels.id(), self.plugin.explorers)
        self.plugin.open_explorer(self.parcels, target=host)       # its + (the window used)
        self.assertIs(self.plugin.explorers[self.parcels.id()].host, host)
        self.assertEqual(tabs.count(), 2)
        settle(self.plugin.explorer_for(self.parcels))
        # closing one window leaves the other
        self.bores.rollBack()
        new._window.close()
        H.settle(0.3)
        self.assertEqual(self.plugin.explorer_hosts, [host])
        self.assertEqual(set(self.plugin.explorers), {self.parcels.id(), self.readings.id()})

    def test_08_plus_and_the_layer_list(self):
        (pa, pb, pc), host, tabs = self.open_all()
        tabs.close_panel(pb, ask=False)
        tabs.show_layer_list()
        popup = tabs._picker.popup
        H.settle(0.1)
        self.assertTrue(popup.isVisible())
        below = tabs.add_btn.mapToGlobal(QPoint(0, tabs.add_btn.height()))
        self.assertLessEqual(abs(popup.geometry().top() - below.y()), 2)   # under +
        item = popup.item_for(self.bores)
        self.assertIsNotNone(item)
        popup.pick(item)
        H.settle(0.2)
        self.assertFalse(popup.isVisible())
        self.assertEqual(tabs.count(), 3)
        pb = self.plugin.explorer_for(self.bores)
        self.assertIs(tabs.current_panel(), pb)
        self.assertEqual(tabs.panels()[-1], pb)                    # at the end
        settle(pb)
        # a layer that has a tab: picking it goes to the tab
        tabs.show_layer_list()
        popup.pick(popup.item_for(self.parcels))
        H.settle(0.2)
        self.assertEqual(tabs.count(), 3)
        self.assertIs(tabs.current_panel(), pa)
        self.assertIsNone(tabs._picker.currentLayer())             # ready for the next pick

    def test_09_docked_keeps_the_tabs(self):
        (pa, pb, pc), host, tabs = self.open_all()
        tabs.set_current(pb)
        pb.dock_btn.click()
        H.settle(0.3)
        self.assertTrue(host.is_docked)
        docks = self.iface.mainWindow().findChildren(QgsDockWidget)
        self.assertTrue(any(d.widget() is tabs for d in docks))
        self.assertEqual(tabs.count(), 3)
        self.assertIs(tabs.current_panel(), pb)
        self.assertTrue(all(p.dock_btn.isChecked() for p in (pa, pb, pc)))
        self.assertEqual(host.dock_widget.windowTitle(), pb.window_title())
        keys = {sc.key().toString(): sc.isEnabled() for sc, _d in tabs._keys}
        self.assertFalse(keys["Ctrl+Tab"])                        # QGIS's while docked
        self.assertTrue(keys["Ctrl+PgDown"])
        self.assertTrue(keys["Ctrl+F4"])
        tabs.set_current(pc)
        H.settle(0.1)
        self.assertEqual(host.dock_widget.windowTitle(), pc.window_title())
        pa.dock_btn.click()                                       # another tab's button
        H.settle(0.3)
        self.assertFalse(host.is_docked)
        self.assertTrue(host._window.isVisible())
        self.assertFalse(any(p.dock_btn.isChecked() for p in (pa, pb, pc)))
        self.assertTrue(all(sc.isEnabled() for sc, _d in tabs._keys))
        self.assertEqual(tabs.count(), 3)

    def test_10_keys(self):
        (pa, pb, pc), host, tabs = self.open_all()
        win = host._window
        win.activateWindow()
        QApplication.setActiveWindow(win) if hasattr(QApplication, "setActiveWindow") else None
        H.wait_for(lambda: win.isActiveWindow(), 5)
        tabs.set_current(pa)
        tabs.focus_panel(pa)
        H.settle(0.1)
        self.assertTrue(win.isActiveWindow())
        ctrl = Qt.KeyboardModifier.ControlModifier
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_PageDown, ctrl)
        H.settle(0.1)
        self.assertIs(tabs.current_panel(), pb)
        self.assertTrue(pb.isAncestorOf(QApplication.focusWidget()))    # focus follows
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab, ctrl)
        H.settle(0.1)
        self.assertIs(tabs.current_panel(), pc)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_PageDown, ctrl)
        H.settle(0.1)
        self.assertIs(tabs.current_panel(), pa)                   # round to the first
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_PageUp, ctrl)
        H.settle(0.1)
        self.assertIs(tabs.current_panel(), pc)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_F4, ctrl)
        H.settle(0.2)
        self.assertEqual(tabs.panels(), [pa, pb])
        self.assertNotIn(self.readings.id(), self.plugin.explorers)
        # Ctrl+W is still New field (as in QGIS's attribute table)
        self.assertEqual(pa._qgis_key(QTestKey(Qt.Key.Key_W, ctrl)), "new_field")

    def test_11_layer_box(self):
        (pa, pb, pc), host, tabs = self.open_all()
        tabs.set_current(pa)
        # a layer with a tab: its tab shows, the box goes back
        pa.layer_combo.setLayer(self.bores)
        H.settle(0.2)
        self.assertIs(tabs.current_panel(), pb)
        self.assertIs(pa.layer, self.parcels)
        self.assertIs(pa.layer_combo.currentLayer(), self.parcels)
        # a layer without a tab: the tab changes its layer
        tabs.close_panel(pc, ask=False)
        tabs.set_current(pa)
        pa.layer_combo.setLayer(self.readings)
        settle(pa)
        self.assertIs(pa.layer, self.readings)
        self.assertIs(self.plugin.explorers[self.readings.id()].panel, pa)
        self.assertNotIn(self.parcels.id(), self.plugin.explorers)
        self.assertEqual(tabs._parts[pa][0].text, self.readings.name())
        self.assertIn(self.readings.name(), tabs.bar.tabToolTip(tabs.index_of(pa)))
        self.assertIn(self.readings.name(), host._window.windowTitle())

    def test_12_layer_removed(self):
        (pa, pb, pc), host, tabs = self.open_all()
        bores_id = self.bores.id()
        QgsProject.instance().removeMapLayer(bores_id)
        H.settle(0.2)
        self.assertEqual(tabs.panels(), [pa, pc])
        self.assertNotIn(bores_id, self.plugin.explorers)
        for layer in (self.parcels, self.readings):
            QgsProject.instance().removeMapLayer(layer.id())
        H.settle(0.3)
        self.assertEqual(self.plugin.explorer_hosts, [])
        self.assertEqual(self.plugin.explorers, {})

    def test_13_own_window_setting(self):
        settings.set_value("explorer/openIn", "window")
        panels = [self.plugin.open_explorer(layer) for layer in self.layers]
        for p in panels:
            settle(p)
        self.assertEqual(len(self.plugin.explorer_hosts), 3)
        for host in self.plugin.explorer_hosts:
            self.assertEqual(host.panel.count(), 1)
            self.assertFalse(host.panel.row.isVisibleTo(host.panel))
        # back to tabs: open windows stay as they are; a new table opens in
        # a new tabbed window
        settings.set_value("explorer/openIn", "tab")
        extra = memory_layer("None?field=ID:integer&field=S:string&field=V:double",
                             f"Tab extra {self.id()[-8:]}", 3)
        self.layers.append(extra)
        pe = self.plugin.open_explorer(extra)
        settle(pe)
        self.assertEqual(len(self.plugin.explorer_hosts), 4)
        self.assertTrue(self.plugin.explorers[extra.id()].tabs.row.isVisibleTo(
            self.plugin.explorers[extra.id()].tabs))
        # the Layer box still goes to the layer's own window
        panels[0].layer_combo.setLayer(self.bores)
        H.settle(0.2)
        self.assertIs(panels[0].layer, self.parcels)

    def test_14_tools_follow_their_tab(self):
        (pa, pb, pc), host, tabs = self.open_all()
        tabs.set_current(pa)
        pivot = self.plugin.open_pivot(self.bores)
        H.settle(0.3)
        self.assertIs(self.plugin.explorer_for(self.bores), pb)       # hidden tab
        self.assertIs(pivot.layer, self.bores)
        tabs.set_current(pc)
        H.settle(0.2)
        self.assertIs(pivot.layer, self.bores)
        self.plugin.pivot_host.close()
        H.settle(0.1)


class QTestKey:
    """A key event for the Explorer's key lookups."""

    def __init__(self, key, mods):
        self._key, self._mods = key, mods

    def key(self):
        return self._key

    def modifiers(self):
        return self._mods


if __name__ == "__main__":
    H.run_tests(APP)
