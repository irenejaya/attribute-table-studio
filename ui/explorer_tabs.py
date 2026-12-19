# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""
Attribute Explorer tabs: several layers' tables in one Explorer window,
one tab per layer, as ArcGIS Pro's attribute table.

:class:`ExplorerTabs` is the panel a :class:`.tool_host.ToolHost` shows, as
a window or a dock panel: the tab row on top and a stack of
:class:`.attribute_explorer.ExplorerPanel`, one per tab.  Each tab is
today's Explorer unchanged; its filters, sort, selection, view and edit
session stay with it while another tab is shown.

- A tab: the pencil while the layer is being edited (with the unsaved-edits
  mark when it has unsaved edits, as the Layers panel shows), the layer's
  icon, its name (shortened when long; the tooltip has the full name, the
  layer's groups and its record count) and a thin close cross.  The tab
  lays out its own contents, so every tab has the same spacing: the cross
  as far from the right edge as the icon is from the left, a clear gap
  after the name.
- Click a tab to show it, middle-click or the cross to close it, drag it
  along the row to reorder.  Right-click: Close, Close Others, Close All,
  Move to New Window.  + after the last tab adds a tab (the searchable
  layer list with the Layers panel's groups, as Join Table's).
- Keys: Ctrl+PageDown / Ctrl+PageUp the next / previous tab, Ctrl+F4
  closes the tab (Ctrl+W stays New field, as in QGIS's attribute table).
  Ctrl+Tab / Ctrl+Shift+Tab too in the Explorer's own window; docked they
  stay QGIS's (Toggle Panel Visibility, Toggle Map Only).
- Closing a tab with unsaved edits asks as closing the window did; closing
  the window, or several tabs, asks once and lists the layers with unsaved
  edits.

A window made while Settings says "its own window" has no tab row: one
layer, as before version 1.6.

:class:`ExplorerTab` is what ``plugin.explorers`` holds for each layer: its
Explorer (``panel``) and the window it is in, which it shows, docks and
closes as a ToolHost does.
"""

import html

from qgis.PyQt.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPen
from qgis.PyQt.QtWidgets import (
    QApplication, QHBoxLayout, QMenu, QStackedWidget, QTabBar, QToolButton, QVBoxLayout,
    QWidget,
)
from qgis.core import QgsIconUtils, QgsProject

from ..core.compat import VECTOR_LAYER_FILTER, QShortcut
from . import explorer_edit as E
from . import icons
from . import widgets as W
from .theme import Metrics, Theme

TITLE = "Attribute Explorer"

# the tab's spacing (px), measured on the tab: tab edge to the first icon 10,
# icon to icon or name 6, name to the cross 18 to 20, cross to the tab edge 10.
# Qt draws a 1 px border and leaves a gap between a tab's two widgets that
# differs between Qt versions (about 12 px in Qt 6, 3 in Qt 5): the close
# holder's left padding makes up the rest, measured when the row is shown.
EDGE_LEFT, EDGE_RIGHT, GAP = 11, 6, 6
LABEL_TO_CROSS = 18           # the end of the name's room to the cross
NAME_MAX = 260                # longer names are shortened (full name in the tooltip)
CLOSE_SIZE = 18

# (key, what it does, also when docked)
TAB_KEYS = (("Ctrl+PgDown", "next", True), ("Ctrl+PgUp", "previous", True),
            ("Ctrl+F4", "close", True),
            ("Ctrl+Tab", "next", False), ("Ctrl+Shift+Tab", "previous", False))


class _DockSwitch(QObject):
    """The window's Dock button as ToolHost sees it: each tab's own Dock
    button toggles it, and it keeps them all in step."""

    toggled = pyqtSignal(bool)

    def __init__(self, tabs):
        super().__init__(tabs)
        self.tabs = tabs
        self._checked = False
        self._tip = ""

    def isChecked(self):
        return self._checked

    def setChecked(self, checked):
        checked = bool(checked)
        changed = checked != self._checked
        self._checked = checked
        for panel in self.tabs.panels():
            self.sync(panel)
        self.tabs.update_keys()
        if changed:
            self.toggled.emit(checked)

    def setToolTip(self, tip):
        self._tip = tip
        for panel in self.tabs.panels():
            panel.dock_btn.setToolTip(tip)

    def sync(self, panel):
        btn = panel.dock_btn
        btn.blockSignals(True)
        btn.setChecked(self._checked)
        btn.blockSignals(False)
        if self._tip:
            btn.setToolTip(self._tip)


class _TabClose(QToolButton):
    """The tab's close button: a thin cross that brightens on a rounded
    square under the pointer."""

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.setFixedSize(CLOSE_SIZE, CLOSE_SIZE)
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setToolTip("Close tab (Ctrl+F4)")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        hot = self.underMouse() or self.isDown()
        if hot:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.theme.border))
            p.drawRoundedRect(r, 4, 4)
        pen = QPen(QColor(self.theme.text_strong if hot else self.theme.text_dim), 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        c, d = r.center(), 3.5
        p.drawLine(QPointF(c.x() - d, c.y() - d), QPointF(c.x() + d, c.y() + d))
        p.drawLine(QPointF(c.x() - d, c.y() + d), QPointF(c.x() + d, c.y() - d))
        p.end()


class _TabLabel(QWidget):
    """The tab's left part, drawn: pencil (while editing), layer icon, name
    (bold on the current tab).  Its width is exact, as Qt sizes the tab from
    it, so every tab has the same gap between its name and its cross."""

    ICON = 16

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.pencil = None                      # pixmap while editing
        self.icon = None
        self.text = ""
        self.current = False
        self.editing = self.modified = False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def show_layer(self, layer, editing, modified, current):
        self.editing, self.modified = editing, modified
        self.pencil = (icons.native(icons.EDITS_UNSAVED if modified else icons.TOGGLE_EDIT)
                       .pixmap(self.ICON, self.ICON) if editing else None)
        icon = QgsIconUtils.iconForLayer(layer) if layer is not None else icons.native(icons.TABLE)
        self.icon = icon.pixmap(self.ICON, self.ICON)
        self.text = layer.name() if layer is not None else ""
        self.current = current
        self.setFixedSize(self._size())
        self.update()

    def _bold(self):
        font = QFont(self.font())
        font.setBold(True)
        return font

    def _font(self):
        return self._bold() if self.current else QFont(self.font())

    def _name_width(self):
        return min(QFontMetrics(self._font()).horizontalAdvance(self.text) + 2, NAME_MAX)

    def _size(self):
        width = EDGE_LEFT + self.ICON + GAP + self._name_width()
        if self.pencil is not None:
            width += self.ICON + GAP
        return QSize(width, max(self.ICON, QFontMetrics(self._bold()).height()))

    def sizeHint(self):
        return self._size()

    def set_current(self, current):
        """True when the tab's size changes (the name in bold or not)."""
        if current == self.current:
            return False
        self.current = current
        self.setFixedSize(self._size())
        self.update()
        return True

    def paintEvent(self, _event):
        p = QPainter(self)
        h = self.height()
        x = EDGE_LEFT
        y = (h - self.ICON) // 2
        if self.pencil is not None:
            p.drawPixmap(x, y, self.pencil)
            x += self.ICON + GAP
        if self.icon is not None:
            p.drawPixmap(x, y, self.icon)
        x += self.ICON + GAP
        font = self._font()
        p.setFont(font)
        p.setPen(QColor(self.theme.text_strong if self.current else self.theme.text_dim))
        width = self.width() - x
        text = QFontMetrics(font).elidedText(self.text, Qt.TextElideMode.ElideRight, width)
        p.drawText(QRectF(x, 0, width, h),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        p.end()


class _TabBar(QTabBar):
    """The row's tabs; middle-click and right-click say which tab."""

    closeRequested = pyqtSignal(int)
    menuRequested = pyqtSignal(int, object)      # index, global position

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            index = self.tabAt(pos)
            if index >= 0:
                self.closeRequested.emit(index)
                return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):
        index = self.tabAt(event.pos())
        if index >= 0:
            self.menuRequested.emit(index, event.globalPos())


class ExplorerTabs(QWidget):
    """The Explorer window's contents: the tab row and the Explorers."""

    is_explorer_tabs = True                     # found by the plugin's focus watch

    titleChanged = pyqtSignal()
    used = pyqtSignal()                         # a tab was shown or the window used
    tabClosed = pyqtSignal(object)              # an Explorer closed (its tab with it)
    emptied = pyqtSignal()                      # the last tab closed
    addRequested = pyqtSignal(object)           # a layer picked with +
    moveRequested = pyqtSignal(object)          # an Explorer to move to a new window

    def __init__(self, tabbed=True, parent=None):
        super().__init__(parent)
        self.setObjectName("atsExplorerTabs")
        self.tabbed = tabbed
        self.theme = t = Theme()
        self.metrics = Metrics(self.font())
        self._panels = []                       # in the order they were added
        self._parts = {}                        # panel -> (tab label, close holder)
        self._conns = {}                        # panel -> [(signal, slot)]
        self._closing = False
        self._pad = None                        # the close holder's left padding, once measured
        self.dock_btn = _DockSwitch(self)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.row = QWidget(self)
        self.row.setObjectName("atsTabRow")
        self.row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rl = QHBoxLayout(self.row)
        rl.setContentsMargins(8, 6, 8, 0)
        rl.setSpacing(4)
        self.bar = _TabBar(self.row)
        self.bar.setDocumentMode(True)
        self.bar.setMovable(True)
        self.bar.setExpanding(False)
        self.bar.setUsesScrollButtons(True)
        self.bar.setDrawBase(False)
        self.bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bar.setIconSize(QSize(16, 16))
        rl.addWidget(self.bar, 0)
        self.add_btn = QToolButton(self.row)
        self.add_btn.setIcon(icons.native(icons.NEW_TAB))
        self.add_btn.setAutoRaise(True)
        self.add_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.add_btn.setToolTip("Open another layer's table in a new tab")
        rl.addWidget(self.add_btn)
        rl.addStretch(1)
        self.row.setStyleSheet(f"""
            QWidget#atsTabRow {{ background: {t.panel}; }}
            QTabBar::tab {{ background: {t.card}; color: {t.text_dim};
                border: 1px solid {t.border}; border-bottom: none;
                border-top-left-radius: 4px; border-top-right-radius: 4px;
                padding: 6px 0px; margin-right: 2px; }}
            QTabBar::tab:selected {{ background: {t.base}; color: {t.text_strong};
                border-top: 2px solid {t.accent}; }}
            QTabBar::tab:hover:!selected {{ background: {t.card_hover}; }}
        """)
        self.row.setVisible(tabbed)
        lay.addWidget(self.row)
        self.stack = QStackedWidget(self)
        lay.addWidget(self.stack, 1)

        # the layer list of +: a hidden box whose list opens under +
        self._picker = W.SearchLayerCombo(self.metrics, t, self)
        self._picker.setFilters(VECTOR_LAYER_FILTER)
        self._picker.setAllowEmptyLayer(True)
        self._picker.setLayer(None)
        self._picker.hide()
        self._picker.popup.anchor = self.add_btn
        self._picker.layerChanged.connect(self._on_picked)
        self.add_btn.clicked.connect(self.show_layer_list)

        self.bar.currentChanged.connect(self._on_current_changed)
        self.bar.closeRequested.connect(lambda i: self.close_panel(self.panel_at(i)))
        self.bar.menuRequested.connect(self._show_menu)

        self._keys = []
        for seq, what, docked_too in TAB_KEYS:
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(getattr(self, {"next": "next_tab", "previous": "previous_tab",
                                                "close": "close_current"}[what]))
            self._keys.append((sc, docked_too))
        self.update_keys()

    # ------------------------------------------------------------------
    # the tabs
    # ------------------------------------------------------------------
    def panels(self):
        return list(self._panels)

    def count(self):
        return len(self._panels)

    def panel_at(self, index):
        if index < 0:
            return None
        # by the close holder: it stays on its tab (the label is taken off
        # while the tab is redrawn)
        holder = self.bar.tabButton(index, QTabBar.ButtonPosition.RightSide)
        for panel, (_label, hold) in self._parts.items():
            if hold is holder:
                return panel
        return None

    def index_of(self, panel):
        parts = self._parts.get(panel)
        if parts is None:
            return -1
        for i in range(self.bar.count()):
            if self.bar.tabButton(i, QTabBar.ButtonPosition.RightSide) is parts[1]:
                return i
        return -1

    def current_panel(self):
        return self.panel_at(self.bar.currentIndex())

    def set_current(self, panel):
        index = self.index_of(panel)
        if index >= 0:
            self.bar.setCurrentIndex(index)

    def add_panel(self, panel):
        """A new tab at the end of the row for *panel*, shown."""
        label = _TabLabel(self.theme)
        holder = QWidget()                      # the cross, EDGE_RIGHT from the edge
        close = _TabClose(self.theme, holder)
        self._pad_holder(holder, 1 if self._pad is None else self._pad)
        close.clicked.connect(lambda _c=False, p=panel: self.close_panel(p))
        self._panels.append(panel)
        self._parts[panel] = (label, holder)
        self.stack.addWidget(panel)
        conns = [(panel.titleChanged, lambda p=panel: self._on_panel_title(p)),
                 (panel.edit.changed, lambda p=panel: self.refresh_tab(p)),
                 (panel.dock_btn.toggled, self.dock_btn.setChecked)]
        for sig, slot in conns:
            sig.connect(slot)
        self._conns[panel] = conns
        self.dock_btn.sync(panel)
        self.bar.blockSignals(True)
        index = self.bar.addTab("")
        self.bar.setTabButton(index, QTabBar.ButtonPosition.RightSide, holder)
        self.bar.blockSignals(False)
        self.refresh_tab(panel)
        if self.bar.currentIndex() != index:
            self.bar.setCurrentIndex(index)
        else:
            self._on_current_changed(index)

    def refresh_tab(self, panel):
        """The tab's pencil, icon, name and tooltip from its layer."""
        parts = self._parts.get(panel)
        index = self.index_of(panel)
        if parts is None or index < 0:
            return
        label = parts[0]
        layer = panel.layer
        try:
            editing = layer is not None and layer.isEditable()
            modified = editing and layer.isModified()
        except RuntimeError:                     # the layer is being deleted
            return
        label.show_layer(layer, editing, modified, index == self.bar.currentIndex())
        self._resize_tab(index, label)
        self.bar.setTabToolTip(index, self._tooltip(layer, editing, modified))

    def _resize_tab(self, index, label):
        """Qt sizes a tab from its widgets' sizes when they are set."""
        self.bar.setTabButton(index, QTabBar.ButtonPosition.LeftSide, None)
        self.bar.setTabButton(index, QTabBar.ButtonPosition.LeftSide, label)

    @staticmethod
    def _pad_holder(holder, pad):
        holder.setFixedSize(pad + CLOSE_SIZE + EDGE_RIGHT, CLOSE_SIZE)
        holder.findChild(_TabClose).move(pad, 0)

    def showEvent(self, event):
        super().showEvent(event)
        if self._pad is None:
            QTimer.singleShot(0, self._fit_gap)

    def _fit_gap(self):
        """Measure the gap Qt leaves between a tab's two widgets and pad the
        close holders so the name to cross gap is LABEL_TO_CROSS."""
        if self._pad is not None or not self.bar.count() or not self.bar.isVisible():
            return
        label = self.bar.tabButton(0, QTabBar.ButtonPosition.LeftSide)
        holder = self.bar.tabButton(0, QTabBar.ButtonPosition.RightSide)
        if label is None or holder is None:
            return
        cross = (CLOSE_SIZE - 8) // 2                 # the cross's inset in its button
        now = holder.findChild(_TabClose).x()
        qt_gap = holder.x() - (label.x() + label.width())
        self._pad = max(0, LABEL_TO_CROSS - cross - qt_gap)
        if self._pad == now:
            return
        for i in range(self.bar.count()):
            hold = self.bar.tabButton(i, QTabBar.ButtonPosition.RightSide)
            self.bar.setTabButton(i, QTabBar.ButtonPosition.RightSide, None)
            self._pad_holder(hold, self._pad)
            self.bar.setTabButton(i, QTabBar.ButtonPosition.RightSide, hold)

    @staticmethod
    def _tooltip(layer, editing, modified):
        if layer is None:
            return ""
        lines = [layer.name()]
        root = QgsProject.instance().layerTreeRoot()
        node = root.findLayer(layer.id()) if root is not None else None
        groups = W.layer_groups(node, root) if node is not None else []
        if groups:
            lines.append(W.GROUP_SEP.join(groups))
        n = layer.featureCount()
        if n is not None and n >= 0:
            lines.append(f"{n:,} record{'s' if n != 1 else ''}")
        if editing:
            lines.append("Editing, with unsaved edits" if modified else "Editing")
        return "\n".join(lines)

    def _on_panel_title(self, panel):
        self.refresh_tab(panel)
        if panel is self.current_panel():
            self.titleChanged.emit()

    def _on_current_changed(self, index):
        panel = self.panel_at(index)
        for p, (label, _holder) in self._parts.items():
            if label.set_current(p is panel):
                i = self.index_of(p)
                if i >= 0:
                    self._resize_tab(i, label)
        if panel is None:
            return
        focus = QApplication.focusWidget()
        had_focus = focus is not None and self.isAncestorOf(focus)
        self.stack.setCurrentWidget(panel)
        if had_focus:
            self.focus_panel(panel)
        self.titleChanged.emit()
        self.used.emit()

    @staticmethod
    def focus_panel(panel):
        """Keyboard focus to the tab's table (or its Form / Transposed
        View), so its keys and the tab keys work at once."""
        page = panel.pages.currentWidget()
        (panel.view if page is None or page.isAncestorOf(panel.view) else page).setFocus()

    def take_panel(self, panel):
        """Remove *panel*'s tab without closing the Explorer (Move to New
        Window); returns the panel.  The last tab out empties the window."""
        index = self.index_of(panel)
        if index < 0:
            return None
        for sig, slot in self._conns.pop(panel, []):
            try:
                sig.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        label, holder = self._parts.pop(panel)
        self._panels.remove(panel)
        self.bar.removeTab(index)
        label.deleteLater()
        holder.deleteLater()
        self.stack.removeWidget(panel)
        panel.hide()
        if not self._panels and not self._closing:
            self.emptied.emit()
        return panel

    def close_panel(self, panel, ask=True):
        """Close *panel*'s tab; *ask* first about its unsaved edits (a close
        by the user).  True when it closed."""
        if panel is None or panel not in self._parts:
            return False
        if ask and not panel.confirm_close():
            return False
        try:
            panel.shutdown()
        finally:
            self.tabClosed.emit(panel)
            self.take_panel(panel)
            panel.setParent(None)
            panel.deleteLater()
        return True

    def close_current(self):
        self.close_panel(self.current_panel())

    def close_others(self, keep):
        others = [p for p in self._panels if p is not keep]
        if self.confirm_close(others, "these tabs"):
            for p in others:
                self.close_panel(p, ask=False)

    def close_all(self):
        panels = self.panels()
        if self.confirm_close(panels, "these tabs"):
            for p in panels:
                self.close_panel(p, ask=False)

    def next_tab(self, step=1):
        n = self.bar.count()
        if n > 1:
            self.bar.setCurrentIndex((self.bar.currentIndex() + step) % n)
            self.focus_panel(self.current_panel())

    def previous_tab(self):
        self.next_tab(-1)

    def update_keys(self):
        """Ctrl+Tab / Ctrl+Shift+Tab are QGIS's while docked."""
        docked = self.dock_btn.isChecked()
        for sc, docked_too in self._keys:
            sc.setEnabled(docked_too or not docked)

    # ------------------------------------------------------------------
    # the menu and +
    # ------------------------------------------------------------------
    def _show_menu(self, index, pos):
        panel = self.panel_at(index)
        if panel is None:
            return
        menu = QMenu(self)
        close = menu.addAction(icons.native(icons.CLOSE_TAB), "Close")
        close.setShortcut(QKeySequence("Ctrl+F4"))
        close.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)   # shown only
        others = menu.addAction("Close Others")
        others.setEnabled(self.count() > 1)
        everything = menu.addAction("Close All")
        menu.addSeparator()
        move = menu.addAction(icons.native(icons.NEW_WINDOW), "Move to New Window")
        move.setEnabled(self.count() > 1)
        move.setToolTip("Open this table in a window of its own, with its filters, "
                        "sort and edits")
        chosen = menu.exec(pos)
        menu.deleteLater()
        if chosen is close:
            self.close_panel(panel)
        elif chosen is others:
            self.close_others(panel)
        elif chosen is everything:
            self.close_all()
        elif chosen is move:
            self.moveRequested.emit(panel)

    def show_layer_list(self):
        self._picker.setLayer(None)
        self._picker.popup.open_below()

    def _on_picked(self, layer):
        if layer is None:
            return
        self._picker.blockSignals(True)
        self._picker.setLayer(None)
        self._picker.blockSignals(False)
        self.addRequested.emit(layer)

    # ------------------------------------------------------------------
    # the ToolHost panel contract
    # ------------------------------------------------------------------
    def window_title(self):
        panel = self.current_panel()
        return panel.window_title() if panel is not None else TITLE

    def confirm_close(self, panels=None, what="this window"):
        """Before closing *panels* (default: the window): one question for
        the layers with unsaved edits.  True when they may close."""
        panels = self.panels() if panels is None else panels
        for p in panels:
            p.flush_editors()
        edited = [p for p in panels if p.edit.modified()]
        if not edited:
            return True
        if len(edited) == 1:
            return edited[0].confirm_close()
        lines = "<br>".join(f"<b>{html.escape(p.layer.name())}</b>: {p.edit.summary()}"
                            for p in edited)
        choice = E.ask(
            self, "Unsaved edits",
            f"These layers have unsaved edits:<br>{lines}."
            f"<br><br>Closing {what} never saves or discards them on its own.",
            [("save", "Save all and close", "accept"),
             ("keep", "Close and keep layer edits", "destructive"),
             ("cancel", "Cancel", "reject")], default="save")
        if choice == "cancel":
            return False
        if choice == "save":
            results = [p.edit.save() for p in edited]
            return all(results)
        return True

    def shutdown(self):
        """The window closes: every Explorer stops its work."""
        self._closing = True
        for panel in self.panels():
            try:
                panel.shutdown()
            finally:
                self.take_panel(panel)


class ExplorerTab:
    """A layer's tab: its Explorer (``panel``) and the window it is in
    (``host``), shown, docked and closed as a ToolHost is."""

    def __init__(self, panel, host):
        self.panel = panel
        self.host = host

    @property
    def tabs(self):
        return self.host.panel

    @property
    def is_docked(self):
        return self.host.is_docked

    @property
    def dock_widget(self):
        return self.host.dock_widget

    @property
    def _window(self):
        return self.host._window

    def set_docked(self, docked):
        self.host.set_docked(docked)

    def refresh_title(self):
        self.host.refresh_title()

    def show_and_raise(self):
        self.tabs.set_current(self.panel)
        self.host.show_and_raise()

    def close(self):
        """Close the tab without asking (layer removed, plugin unload)."""
        self.tabs.close_panel(self.panel, ask=False)
