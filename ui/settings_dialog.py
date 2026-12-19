# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Attribute Table Studio settings (Plugins > Attribute Table Studio > Settings)."""

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QSpinBox, QVBoxLayout,
)

from ..core import settings
from . import icons
from . import widgets as W
from .theme import Metrics, Theme, stylesheet


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Attribute Table Studio — Settings")
        self.setWindowIcon(icons.native(icons.SETTINGS))
        self.setMinimumWidth(480)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        theme, m = Theme(), Metrics(self.font())
        self.setStyleSheet(stylesheet(theme, m))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(m.margin + 4, m.margin + 4, m.margin + 4, m.margin)
        lay.setSpacing(10)

        # ---- windows ----
        win = QGroupBox("Windows")
        wl = QVBoxLayout(win)
        note = QLabel("Every tool opens in its own window unless ticked below. "
                      "The Dock button in each tool switches at any time.")
        note.setObjectName("gtsDim")
        note.setWordWrap(True)
        wl.addWidget(note)
        self.dock = {}
        for key, text, icon in (
                ("explorer", "Open Attribute Explorer docked", icons.EXPLORER),
                ("pivot", "Open Pivot Table docked", icons.PIVOT),
                ("plot", "Open Data Plot docked", icons.PLOT),
                ("compare", "Open Geometry and Table Compare docked",
                 icons.COMPARE)):
            row = QHBoxLayout()
            lbl = QLabel()
            lbl.setPixmap(icons.tool(icon).pixmap(m.icon, m.icon))
            row.addWidget(lbl)
            cb = QCheckBox(text)
            row.addWidget(cb, 1)
            wl.addLayout(row)
            self.dock[key] = cb
        lay.addWidget(win)

        # ---- explorer ----
        exp = QGroupBox("Attribute Explorer")
        ef = QFormLayout(exp)
        self.open_in = QComboBox()
        self.open_in.addItem("A tab in one window", "tab")
        self.open_in.addItem("Its own window", "window")
        self.open_in.setFixedHeight(m.control_h)
        self.open_in.setToolTip(
            "A tab: each layer's table opens in a tab of the Explorer window used "
            "last, one tab per layer.\nIts own window: each layer's table opens in a "
            "window of its own, as before version 1.6.\nExplorer windows already open "
            "stay as they are.")
        ef.addRow("Open each layer's table in", self.open_in)
        self.summary_cb = QCheckBox("Show column statistics when opening")
        ef.addRow(self.summary_cb)
        self.delay = QSpinBox()
        self.delay.setRange(0, 3000)
        self.delay.setSingleStep(50)
        self.delay.setSuffix(" ms")
        self.delay.setFixedHeight(m.control_h)
        self.delay.setToolTip("How long to wait after typing before a filter "
                              "is applied (Enter applies at once)")
        ef.addRow("Filter delay while typing", self.delay)
        self.quick_cb = QCheckBox("Show Quick update when editing starts")
        self.quick_cb.setToolTip(
            "Starting editing opens the Quick update row, as QGIS's attribute table "
            "shows its field calculator bar.\nYou can still hide it with its button; "
            "it closes when editing stops.")
        ef.addRow(self.quick_cb)
        self.keys_cb = QCheckBox("Open Attribute Explorer with F6, Shift+F6 and Ctrl+F6")
        self.keys_cb.setToolTip(
            "F6 opens all records, Shift+F6 the selected records and Ctrl+F6 the "
            "records visible on the map.\nThe keys are taken from their current QGIS "
            "commands (the attribute table) and given back when you untick this or "
            "unload the plugin.\nThe native table stays available in the Layer menu "
            "and in Explorer's More menu.")
        ef.addRow(self.keys_cb)
        from ..core import keep as K
        auto_mb = K.auto_budget() // 2 ** 20
        self.keep_mb = QSpinBox()
        self.keep_mb.setRange(0, 65536)
        self.keep_mb.setSingleStep(256)
        self.keep_mb.setSuffix(" MB")
        self.keep_mb.setSpecialValueText(f"Automatic ({auto_mb:,} MB)")
        self.keep_mb.setFixedHeight(m.control_h)
        self.keep_mb.setToolTip(
            "Big layers: the values read for the column statistics are kept, so a "
            "filter, a View scope or a drill-through works out its statistics at once "
            "instead of reading the layer again.\nAutomatic uses about 10 % of this "
            "computer's memory; a smaller number keeps fewer columns (they are read "
            "again, slower).\nThe memory is given back when the explorer closes or "
            "the layer changes.")
        ef.addRow("Memory for fast filters", self.keep_mb)
        lay.addWidget(exp)

        # ---- pivot ----
        piv = QGroupBox("Pivot Table")
        pf = QFormLayout(piv)
        self.cell_limit = QSpinBox()
        self.cell_limit.setRange(1000, 10000000)
        self.cell_limit.setSingleStep(10000)
        self.cell_limit.setGroupSeparatorShown(True)
        self.cell_limit.setFixedHeight(m.control_h)
        self.cell_limit.setToolTip("Builds that would produce more cells stop "
                                   "and ask for fewer fields or a filter")
        pf.addRow("Result limit (cells)", self.cell_limit)
        self.decimals = QSpinBox()
        self.decimals.setRange(0, 10)
        self.decimals.setFixedHeight(m.control_h)
        self.decimals.setToolTip("Display rounding only; calculations and "
                                 "exports keep full precision")
        pf.addRow("Decimals shown", self.decimals)
        lay.addWidget(piv)

        # ---- buttons ----
        row = QHBoxLayout()
        self.shortcuts_btn = W.button(m, "Keyboard shortcuts…",
                                      icons.native(icons.SETTINGS),
                                      "Assign shortcuts to the three tools")
        self.shortcuts_btn.clicked.connect(self._shortcuts)
        row.addWidget(self.shortcuts_btn)
        row.addStretch()
        lay.addLayout(row)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel
                               | QDialogButtonBox.StandardButton.RestoreDefaults)
        box.accepted.connect(self._save)
        box.rejected.connect(self.reject)
        box.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(
            self._defaults)
        lay.addWidget(box)
        self._load()

    def _load(self, defaults=False):
        get = (lambda k: settings.DEFAULTS[k]) if defaults else settings.value
        for key, cb in self.dock.items():
            cb.setChecked(get(f"{key}/openDocked"))
        self.open_in.setCurrentIndex(max(0, self.open_in.findData(get("explorer/openIn"))))
        self.summary_cb.setChecked(get("explorer/summaryVisible"))
        self.delay.setValue(get("explorer/filterDelayMs"))
        self.quick_cb.setChecked(get("explorer/quickUpdateOnEdit"))
        self.keys_cb.setChecked(get("explorer/replaceTableKeys"))
        self.keep_mb.setValue(get("explorer/keepMemoryMB"))
        self.cell_limit.setValue(get("pivot/cellLimit"))
        self.decimals.setValue(get("pivot/decimals"))

    def _defaults(self):
        self._load(defaults=True)

    def _save(self):
        for key, cb in self.dock.items():
            settings.set_value(f"{key}/openDocked", cb.isChecked())
        settings.set_value("explorer/openIn", self.open_in.currentData())
        settings.set_value("explorer/summaryVisible", self.summary_cb.isChecked())
        settings.set_value("explorer/filterDelayMs", self.delay.value())
        settings.set_value("explorer/quickUpdateOnEdit", self.quick_cb.isChecked())
        settings.set_value("explorer/replaceTableKeys", self.keys_cb.isChecked())
        settings.set_value("explorer/keepMemoryMB", self.keep_mb.value())
        settings.set_value("pivot/cellLimit", self.cell_limit.value())
        settings.set_value("pivot/decimals", self.decimals.value())
        self.accept()

    def _shortcuts(self):
        try:
            from qgis.gui import QgsConfigureShortcutsDialog, QgsGui
            dlg = QgsConfigureShortcutsDialog(self, QgsGui.shortcutsManager())
            dlg.exec()
        except (ImportError, AttributeError, TypeError):   # pragma: no cover
            pass                         # no shortcut dialog in this build
