# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""
Attribute Explorer - the attribute table with attached column statistics,
editing (shared with the layer's QGIS edit session), forms, calculations
and browsing tools.

Population rules (plan, "Column statistics and scope rules"):

    scope = records available through the layer (provider subset and
            unsaved edits included)
            AND the View scope (All / Selected / Visible on Map /
                Failing Constraints / Edited and New)
            AND every column filter (AND across columns, OR inside a list)
            AND the expression filter
            AND records handed over from a pivot cell (drill-through)

Every profile describes exactly the rows in that scope - including rows
outside the visible screen; sorting and hiding columns never change it.
Filtering never touches the map selection.

Work runs in background tasks: one scan finds the scope (and computes the
visible columns' profiles in the same pass for a small scope), then the
profiles follow, visible columns first.  The shown columns share one read:
numbers and dates are kept as 8-byte values within a memory budget (about
6 columns at 10 million records) and text is counted as it is read
(:mod:`..core.stats` builders), so a big layer is read once, not once per
column.  The record list itself is compact (8 bytes a record).  Every edit, filter or selection change starts a new generation, so
a stale result can never overwrite a newer one; an accepted edit marks the
statistics as updating at once and rescans after a short pause.

Editing commands live in :mod:`.explorer_editing`, browsing tools in
:mod:`.explorer_browse`.
"""

import json
import time
from contextlib import contextmanager

from qgis.PyQt.QtCore import QEvent, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QGuiApplication, QKeySequence
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QFileDialog, QHBoxLayout, QMenu, QMessageBox,
    QStackedWidget, QVBoxLayout, QWidget,
)
from qgis.core import (
    QgsExpression, QgsFeatureRequest, QgsMessageLog, QgsVectorLayer,
    QgsVectorLayerFeatureSource,
)

from ..core import export as X
from ..core import fields as F
from ..core import filters as FL
from ..core import settings
from ..core import constraints as CON
from ..core import compact as CP
from ..core import keep as K
from ..core import labels as LB
from ..core import settings as SETTINGS
from ..core import stats as S
from ..core import stats_tables as ST
from ..core import subset as SUB
from ..core.compat import (
    NO_GEOMETRY, SELECT_ADD, SELECT_REMOVE, SELECT_SET, TASK_VISIBLE,
    VECTOR_LAYER_FILTER,
)
from ..core.jobs import JobRunner
from ..core.scan import ScanSpec, scan
from . import explorer_ops as OPS
from . import icons
from . import widgets as W
from .explorer_browse import BrowseMixin
from .explorer_edit import CAP_DELETE
from .explorer_editing import EditingMixin
from .explorer_bars import ExpressionBar
from .explorer_find import FindBar
from .explorer_form import FormView
from .explorer_frozen import FrozenColumns
from .explorer_header import ExplorerHeader, ProfileDetails
from .explorer_table import COPY_ROWS_KEY, ExplorerTableView, FeatureTableModel
from .theme import Metrics, Theme, stylesheet

LOG_TAG = "Attribute Table Studio"
LAYOUT_PROPERTY = "attribute_table_studio/explorer_layout"
VALUE_LIST_LIMIT = 5000         # entries offered by the "is one of" picker
QUICK_ROWS_LIMIT = 50000        # above this, records show before profiles


def _fetcher(source, logical):
    """fid -> the value of field *logical* (the earliest / latest date of a
    part of the kept records), read in the background job."""
    def fetch(fid):
        req = QgsFeatureRequest(int(fid))
        req.setFlags(NO_GEOMETRY)
        req.setSubsetOfAttributes([logical])
        for feat in source.getFeatures(req):
            return feat.attribute(logical)
        return None
    return fetch


def _finish_profiles(job, logicals, builders):
    """({logical: profile}, [logicals to read again on their own]) from the
    builders of one read (in a background job, one column at a time so its
    values are freed before the next)."""
    profs, retry = {}, []
    for logical, b in zip(logicals, builders or ()):
        if b.dropped:
            retry.append(logical)
            continue
        job.check()
        profs[logical] = b.profile()
    return profs, retry


class ExplorerPanel(EditingMixin, BrowseMixin, QWidget):
    """Attribute Explorer for one layer."""

    openPivotRequested = pyqtSignal(object, object)     # layer, scope dict
    openPlotRequested = pyqtSignal(object, str)         # layer, plot type ("" to open)
    layerChangeRequested = pyqtSignal(object, object)   # panel, new layer
    scopeChanged = pyqtSignal()
    titleChanged = pyqtSignal()

    def __init__(self, iface, layer, shortcut_text="", parent=None):
        super().__init__(parent)
        self.setObjectName("gtsPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.iface = iface
        self.theme = Theme()
        self.metrics = Metrics(self.font())
        self.setStyleSheet(stylesheet(self.theme, self.metrics))
        self.shortcut_text = shortcut_text
        self.runner = JobRunner(self)

        self.layer = None
        self._layer_signals = []
        self._revision = 0               # bumps on every data / schema change
        self._selection_version = 0
        self._table_selecting = False       # selection made in this table
        self._scope_key = None           # profiles are valid for this key
        self._expr = None
        self._restrict = None
        self._spec = None
        self.chart_host = None           # Visualize Statistics window
        self.profiles = {}
        self._profile_queue = []
        self._alone = set()              # columns read on their own (big text)
        self._kept = None                # kept columns of the last read of all records
        self.scope_version = 0           # bumps when the scope result changes
        self.external = None             # {"fids": set, "label": str}
        self.view_scope = "all"          # see explorer_browse.SCOPES
        self.expr_filter = None          # expression component of the scope
        self.case_sensitive = False
        self.selected_top = False
        self.sort_expr = None            # (expression, descending)
        self._failing_counts = None
        self._pending_focus = None       # fid to focus after the next scan
        self._place = None               # next scan: "keep" the place or go to "start"
        self.sort = None                 # (logical, descending)
        self._anchor = None
        self._drag_behaviour = SELECT_SET
        self._has_result = False
        self._closing = False
        # map filter: while the explorer is open the layer's filter follows
        # the table filters; off or closed, the layer gets its own back
        self._map_filter = False
        self._base_subset = ""           # the layer's own filter before
        self._applied_subset = None      # the filter this explorer set
        self._written = set()            # every filter it set (stale copies are put back)
        self._subset_busy = False        # our own setSubsetString running
        self._available = 0              # records without our map filter

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.timeout.connect(self.refresh)
        self._data_timer = QTimer(self)
        self._data_timer.setSingleShot(True)
        self._data_timer.setInterval(600)
        self._data_timer.timeout.connect(self._on_data_settled)
        self._layout_timer = QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.setInterval(800)
        self._layout_timer.timeout.connect(self._save_layout)
        self._profile_timer = QTimer(self)
        self._profile_timer.setSingleShot(True)
        self._profile_timer.setInterval(150)
        self._profile_timer.timeout.connect(self._compute_missing_profiles)

        self._build_ui()
        self.set_layer(layer)

    # ====================================================================
    # UI
    # ====================================================================

    def _build_ui(self):
        m, t = self.metrics, self.theme
        root = QVBoxLayout(self)
        root.setContentsMargins(m.margin, m.margin, m.margin, m.margin)
        root.setSpacing(8)

        # ---- top row: layer, count, actions ----
        top = QHBoxLayout()
        top.setSpacing(m.gap)
        top.addWidget(W.label("Layer", "dim"))
        self.layer_combo = W.LayerCombo(m)
        self.layer_combo.setFilters(VECTOR_LAYER_FILTER)
        self.layer_combo.setAllowEmptyLayer(False)
        self.layer_combo.setMinimumWidth(200)
        self.layer_combo.setMaximumWidth(260)
        self.layer_combo.layerChanged.connect(self._on_combo_layer)
        top.addWidget(self.layer_combo)
        # the layer selected in the Layers panel, as if picked in the box
        self.active_btn = W.square_button(m, icons.native(icons.REFRESH),
                                          "Load active layer")
        self.active_btn.clicked.connect(self.load_active_layer)
        top.addWidget(self.active_btn)
        top.addSpacing(8)
        self.count_label = W.label("", "strong")
        top.addWidget(self.count_label)
        top.addSpacing(m.group_gap)

        # right aligned: View | Zoom | Selected only | Deselect | Select |
        # Go to field | Summary | Visualize Statistics | Data Plot | Pivot Table |
        # Clear filters | Columns |
        # Export, then query and dock
        row = W.ButtonRow(m)
        row.add_stretch()
        self._build_view_select(row)
        row.add(self.view_btn)
        self.zoom_btn = row.add(W.square_button(
            m, icons.native(icons.ZOOM_SELECTED), "Zoom to selection\n"
            "Zoom the map to the selected features"))
        self.selected_btn = row.add(W.square_button(
            m, icons.native(icons.SELECTED_ONLY), "Selected only\n"
            "Show only the features selected on the map (statistics follow "
            "the same records)", checkable=True))
        self.deselect_btn = row.add(W.square_button(
            m, icons.native(icons.DESELECT_LAYER), "Deselect features from the "
            "current layer\n(Select ▾ also deselects features from all layers)"))
        row.add(self.select_btn)
        self.field_box = row.add_widget(W.FieldFinder(t, m))
        self.field_box.fields_provider = self._field_entries
        self.field_box.fieldChosen.connect(self.go_to_field)
        self.summary_btn = row.add(W.button(
            m, "Summary: On", icons.native(icons.SUMMARY),
            "Show or hide the column statistics strip", checkable=True))
        self.chart_btn = row.add(W.square_button(
            m, icons.native(icons.CHART), "Visualize Statistics\nA full chart of the "
            "selected column (or of the column of the current cell)"))
        # filled when it first opens: the explorer never waits for, or
        # depends on, Data Plot's modules
        plot_menu = QMenu(self)
        plot_menu.aboutToShow.connect(self._fill_plot_menu)
        self.plot_btn = row.add(W.menu_square(
            m, icons.tool(icons.PLOT),
            "Data Plot\nPlot the filtered records: choose a plot type (it opens in "
            "Data Plot with the records of this table)", plot_menu))
        self.pivot_btn = row.add(W.button(
            m, "Pivot Table", icons.tool(icons.PIVOT),
            "Summarise the filtered records in a Pivot Table"))
        self.clear_btn = row.add(W.square_button(
            m, icons.with_badge(icons.FILTER, "x", t),
            "Clear filters\nClear every column filter"))
        self.columns_btn = row.add(W.square_button(
            m, icons.native(icons.COLUMNS), "Columns\nShow, hide and reorder columns"))
        export_menu = QMenu(self)
        self.export_xlsx = export_menu.addAction(icons.native(icons.XLSX), "Excel (.xlsx)…")
        self.export_csv = export_menu.addAction(icons.native(icons.CSV), "CSV (.csv)…")
        export_menu.addSeparator()
        self.copy_action = export_menu.addAction(
            icons.native(icons.COPY), "Copy Selected Rows")
        self.copy_action.setShortcut(COPY_ROWS_KEY)
        if not X.HAS_OPENPYXL:
            self.export_xlsx.setEnabled(False)
            self.export_xlsx.setToolTip("Excel export needs the 'openpyxl' package")
        self.export_btn = row.add(W.menu_square(
            m, icons.native(icons.EXPORT), "Export\nThe filtered records to Excel or "
            "CSV (with their scope recorded), or copy the selected rows", export_menu))
        top.addWidget(row, 1)
        top.addSpacing(m.gap)
        self.find_btn = W.square_button(
            m, icons.native(icons.SEARCH), "Find and Replace (Ctrl+F, Ctrl+H)\n"
            "Find a value in any cell shown; replace it while editing", checkable=True)
        top.addWidget(self.find_btn)
        self.query_btn = W.square_button(m, icons.native_for(icons.QUERY, t), "",
                                         checkable=True)
        top.addWidget(self.query_btn)
        self.dock_btn = W.dock_button(m)
        top.addWidget(self.dock_btn)
        root.addLayout(top)

        # ---- editing rows (row 2 always; row 3 = Quick update) ----
        self._build_edit_rows(root)

        # ---- left of the edit row: the expression filter, the Pivot chip
        # (the scope line is in the status bar) ----
        self.expr_bar = ExpressionBar(m, t)
        self.expr_bar.setVisible(False)
        self.expr_bar.applyRequested.connect(
            lambda text: self.set_expression_filter(text, keep_bar=True))
        self.expr_bar.closeRequested.connect(lambda: self.set_expression_filter(None))
        self.expr_bar.manageRequested.connect(self.stored_expressions)
        self.edit_bar.add_info(self.expr_bar, grow=True)
        self.external_chip = W.button(m, "", icons.glyph("cross", t.text_dim),
                                      "Remove the records handed over from "
                                      "the Pivot Table")
        self.external_chip.setFixedHeight(m.compact_h)
        self.external_chip.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.external_chip.setVisible(False)
        self.external_chip.clicked.connect(self.clear_external_scope)
        self.edit_bar.add_info(self.external_chip)
        self.edit_bar.end_info()

        # ---- table / form ----
        self.model = FeatureTableModel(self.theme, self)
        self.header = ExplorerHeader(self.theme, self.metrics)
        self.view = ExplorerTableView(self.theme, self.metrics, self.header, self)
        self.view.setModel(self.model)
        self.header.values_provider = self._values_for
        self.header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.header.customContextMenuRequested.connect(self._header_menu)
        self.form_view = FormView(self)
        self._transposed = None              # Transposed View, made when first shown
        self.pages = QStackedWidget()
        self.pages.addWidget(self.view)
        self.pages.addWidget(self.form_view)
        root.addWidget(self.pages, 1)

        # ---- status ----
        self.status = W.StatusStrip(m)
        self.status.cancelRequested.connect(self._cancel_jobs)
        root.addWidget(self.status)

        # ---- signals ----
        self.columns_btn.clicked.connect(self._choose_columns)
        self.zoom_btn.clicked.connect(self.zoom_to_selection)
        self.deselect_btn.clicked.connect(self.deselect_all)
        self.selected_btn.toggled.connect(self._on_selected_only)
        self.summary_btn.toggled.connect(self._on_summary_toggled)
        self.chart_btn.clicked.connect(self._chart_current_column)
        self.pivot_btn.clicked.connect(self._open_pivot)
        self.clear_btn.clicked.connect(self.clear_filters)
        self.query_btn.toggled.connect(self._toggle_map_filter)
        self.export_xlsx.triggered.connect(lambda: self.export("xlsx"))
        self.export_csv.triggered.connect(lambda: self.export("csv"))
        self.copy_action.triggered.connect(self.copy_selected_rows)
        self.header.filterChanged.connect(self._on_filter_changed)
        self.header.profileClicked.connect(self._show_profile_details)
        self.header.layoutChanged.connect(self._on_header_layout)
        # a click selects the column (Ctrl adds, Shift a range); a double
        # click sorts: ascending, descending, off
        self.header.sectionClicked.connect(self._on_header_clicked)
        self.header.sectionDoubleClicked.connect(self._on_sort_clicked)
        self.view.horizontalScrollBar().valueChanged.connect(
            lambda _v: self._profile_timer.start())
        self._wire_table(self.view)
        # frozen columns: a strip over the table's left edge, wired the same
        self.frozen = FrozenColumns(self)
        self._wire_table(self.frozen.view)
        strip = self.frozen.header
        strip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        strip.customContextMenuRequested.connect(
            lambda pos: self._header_menu(pos, self.frozen.header))
        strip.sectionClicked.connect(self._on_header_clicked)
        strip.sectionDoubleClicked.connect(self._on_sort_clicked)
        self.view.row_header.rowPressed.connect(self._on_tick_pressed)
        self.view.row_header.rowDragged.connect(self._on_row_dragged)
        self._wire_editing()
        self.find_bar = FindBar(self)
        self.find_btn.clicked.connect(self.find_bar.toggle)
        self.model.modelReset.connect(self.find_bar.rows_changed)
        self.header.sectionMoved.connect(self.find_bar.columns_changed)
        self.header.sectionResized.connect(self.find_bar.columns_changed)
        self.edit.changed.connect(self.find_bar.update_buttons)
        try:
            self.iface.mapCanvas().extentsChanged.connect(self._on_canvas_extent)
        except (AttributeError, RuntimeError, TypeError):
            pass                         # no map canvas (Visible on Map stays off)
        try:
            self.iface.currentLayerChanged.connect(self._update_active_btn)
        except (AttributeError, RuntimeError, TypeError):
            pass                         # Load active layer stays as it is

        visible = settings.value("explorer/summaryVisible")
        self.summary_btn.blockSignals(True)
        self.summary_btn.setChecked(visible)
        W.set_button_text(self.summary_btn, "Summary: On" if visible else "Summary: Off")
        self.summary_btn.blockSignals(False)
        self.header.set_profiles_visible(visible)

    # ====================================================================
    # LAYER
    # ====================================================================

    def window_title(self):
        name = self.layer.name() if self.layer is not None else ""
        return f"Attribute Explorer — {name}" if name else "Attribute Explorer"

    def set_layer(self, layer):
        if layer is self.layer:
            return
        from .explorer_chart import close_chart
        close_chart(self)
        if self.layer is not None:
            self.flush_editors()
            self._save_layout()
            self._restore_map_filter()
            self._disconnect_layer()
        self.runner.new_generation()
        self._pending_scan = None
        self._kept = None
        self.layer = layer
        self.external = None
        self.external_chip.setVisible(False)
        if self.is_form_view() or self.is_transposed_view():
            if self._transposed is not None:
                self._transposed.commit_editor(False)
                self.find_bar.set_host(self.view)
            self.pages.setCurrentIndex(0)
            W.set_button_text(self.view_btn, "View")
        self.profiles = {}
        self._scope_key = None
        self._spec = None
        self.sort = None
        self._anchor = None
        self._has_result = False
        self.model.set_layer(layer)
        self.header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.header.rebuild(self.model.fields, self.model.kinds, self.model.shown)
        for logical, card in self.header.cards.items():
            card.set_state("pending", message="Calculating…")
        self.layer_combo.blockSignals(True)
        self.layer_combo.setLayer(layer)
        self.layer_combo.blockSignals(False)
        self._update_active_btn()
        self._browse_layer_changed(layer)
        self._edit_layer_changed(layer)
        self.selected_btn.blockSignals(True)
        self.selected_btn.setChecked(False)
        self.selected_btn.blockSignals(False)
        if layer is None:
            return
        self._restore_layout()
        self._adopt_map_filter()
        self.model.selected = set(layer.selectedFeatureIds())
        self._connect_layer()
        self.zoom_btn.setEnabled(layer.isSpatial())
        self.zoom_btn.setToolTip(
            "Zoom the map to the selected features" if layer.isSpatial()
            else "This table has no geometry")
        self.titleChanged.emit()
        self.refresh()

    def _connect_layer(self):
        lyr = self.layer
        pairs = [
            (lyr.selectionChanged, self._on_layer_selection),
            (lyr.attributeValueChanged, self._on_attribute_changed),
            (lyr.geometryChanged, self._on_geometry_changed),
            (lyr.featureAdded, self._on_feature_added),
            (lyr.featuresDeleted, self._on_features_deleted),
            (lyr.dataChanged, self._on_features_changed),
            (lyr.afterRollBack, self._on_features_changed),
            (lyr.subsetStringChanged, self._on_subset_changed),
            (lyr.editingStarted, self._update_query_btn),
            (lyr.editingStopped, self._on_editing_stopped),
            (lyr.updatedFields, self._on_schema_changed),
            (lyr.nameChanged, self.titleChanged.emit),
        ]
        for sig, slot in pairs:
            sig.connect(slot)
        self._layer_signals = pairs

    def _disconnect_layer(self):
        for sig, slot in self._layer_signals:
            try:
                sig.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        self._layer_signals = []

    def _on_combo_layer(self, layer):
        if layer is None or layer is self.layer:
            return
        if not isinstance(layer, QgsVectorLayer):
            self.layer_combo.setLayer(self.layer)
            return
        self.layerChangeRequested.emit(self, layer)

    def revert_combo(self):
        self.layer_combo.blockSignals(True)
        self.layer_combo.setLayer(self.layer)
        self.layer_combo.blockSignals(False)

    def load_active_layer(self):
        """The button beside Layer: show the layer selected in the Layers
        panel, exactly as picking it in the Layer box (unsaved edits are
        asked about; a layer with its own explorer brings that one up)."""
        layer = self.iface.activeLayer()
        if isinstance(layer, QgsVectorLayer) and layer is not self.layer:
            self.layer_combo.setLayer(layer)

    def _update_active_btn(self, *_args):
        """Greyed out, saying why, when there is nothing to load."""
        layer = self.iface.activeLayer()
        if layer is None:
            why = "Select a layer in the Layers panel first"
        elif not isinstance(layer, QgsVectorLayer):
            why = f"'{layer.name()}' is not a vector layer or table"
        elif layer is self.layer:
            why = f"'{layer.name()}' is already shown"
        else:
            why = None
        self.active_btn.setEnabled(why is None)
        self.active_btn.setToolTip(
            "Load active layer\n" + (why or f"Show '{layer.name()}', the layer "
                                      "selected in the Layers panel"))

    def shutdown(self):
        self._closing = True
        from .explorer_chart import close_chart
        close_chart(self)
        self.find_bar.shutdown()
        self._refresh_timer.stop()
        self._data_timer.stop()
        self._profile_timer.stop()
        self._dirty_timer.stop()
        self._mutation_timer.stop()
        if self._layout_timer.isActive():
            self._layout_timer.stop()
        try:
            self._save_layout()
        except RuntimeError:
            pass
        self.runner.new_generation()
        try:
            self.flush_editors()
        except RuntimeError:
            pass
        try:
            self._restore_map_filter()
        except RuntimeError:             # layer already deleted
            pass
        self._disconnect_layer()
        self.edit.set_layer(None)
        try:
            self.iface.mapCanvas().extentsChanged.disconnect(self._on_canvas_extent)
        except (TypeError, RuntimeError, AttributeError):
            pass
        try:
            self.iface.currentLayerChanged.disconnect(self._update_active_btn)
        except (TypeError, RuntimeError, AttributeError):
            pass

    # ====================================================================
    # LAYER CHANGES
    # ====================================================================

    def _on_layer_selection(self, *_args):
        previous = self.model.selected
        self.model.selected = set(self.layer.selectedFeatureIds())
        if self.selected_top and not self.selected_only:
            self.model.set_fids(self._ordered(self.model.fids))
        if not self._table_selecting and not self.selected_only:
            # selected on the map (or elsewhere): bring the row into view
            self._scroll_to_features(self.model.selected - previous)
        self._selection_version += 1
        self.view.viewport().update()
        self.view.verticalHeader().viewport().update()
        if self._transposed is not None:
            self._transposed.refresh()
        self._update_selection_commands()
        self._update_status()
        if self.selected_only:
            self._schedule_refresh(250)

    def _on_attribute_changed(self, fid, _idx, _value):
        self._note_mutation([fid])

    def _on_geometry_changed(self, fid, *_args):
        if self.view_scope in ("map", "edited", "failing"):
            self._note_mutation([fid])

    def _on_features_changed(self, *_args):
        if self._subset_busy:            # our own map filter, not new data
            return
        self._note_mutation()

    def _on_features_deleted(self, fids):
        if self._subset_busy:            # our own map filter, not new data
            return
        self._drop_rows(fids)
        self._note_mutation()

    def _on_feature_added(self, fid):
        if self._subset_busy:            # our own map filter, not new data
            return
        self._returned.add(fid)          # put back with the next refresh
        self._note_mutation()

    def _drop_rows(self, fids):
        """Deleted features leave the table at once, as QGIS's attribute
        table drops their rows (the rescan that follows takes seconds on
        millions of records).  QGIS also takes them out of the layer's
        selection without its selection signal, so the selected count and
        the buttons follow here."""
        if not self.cell_editing():      # an open editor waits for the rescan
            self._keep_place(lambda: self.model.remove_fids(fids))
        if self.layer is not None and set(self.layer.selectedFeatureIds()) != self.model.selected:
            self._on_layer_selection()
        else:
            self._update_status()

    def _return_rows(self):
        """Features back in the layer (Undo of a delete, Redo of an undone
        delete) return to the table at once while it shows every record in
        feature id order, as QGIS's table shows them again.  A filtered,
        sorted or narrowed table waits for its rescan, which places them;
        so do new records (negative ids until saved)."""
        fids, self._returned = self._returned, set()
        fids = [f for f in fids if f >= 0]
        if not fids or self.cell_editing() or not self._in_id_order():
            return
        self._keep_place(lambda: self.model.insert_fids(fids))

    def _in_id_order(self):
        """Every record of the layer, in feature id order: no filter, sort,
        scope, drill-through, map filter or selected-first."""
        return (self.view_scope == "all" and self.external is None
                and not self.expr_filter and self.sort is None and not self.sort_expr
                and not self._map_filter and not (self.selected_top and self.model.selected)
                and not self._active_filters() and self.model.in_id_order())

    def _keep_place(self, change):
        """Rows taken out or put in by *change* (True when the rows
        changed): the framed cell stays on its feature (else its row) and
        the view stays where it is, never jumping."""
        view = self.view
        current = view.currentIndex()
        row = current.row() if current.isValid() else None
        col = current.column() if current.isValid() else max(view.columnAt(0), 0)
        fid = self.model.fid(row) if row is not None else None
        hbar, vbar = view.horizontalScrollBar(), view.verticalScrollBar()
        h_before, v_before = hbar.value(), vbar.value()
        if not change():
            return False
        target = self.model.row_of(fid) if fid is not None else None
        if target is None and row is not None and self.model.rowCount():
            target = min(row, self.model.rowCount() - 1)      # the next one
        if target is not None:
            view.setAutoScroll(False)     # no jump to the frame
            view.setCurrentIndex(self.model.index(target, col))
            view.setAutoScroll(True)
        hbar.setValue(h_before)
        vbar.setValue(v_before)
        self._anchor = None
        view.verticalHeader().updateGeometry()
        if self.is_form_view():
            self.form_view.set_fids(self.model.fids)
        self._update_labels()
        return True

    def _on_subset_changed(self):
        if self._subset_busy:
            return
        layer = self.layer
        if self._map_filter and layer is not None:
            text = layer.subsetString()
            current = (self._applied_subset if self._applied_subset is not None
                       else self._base_subset)
            if text == current:
                return                   # the same filter set again
            if text in self._written and text != self._base_subset:
                # an old copy of the map filter (e.g. Layer Properties applying
                # what its Query Builder showed when it opened), not a filter
                # of the layer's own: the current map filter goes back
                QTimer.singleShot(0, self._reapply_map_filter)
                return
            # the layer filter was changed elsewhere (e.g. the Query Builder):
            # that filter stays, and the map filter goes off
            self._map_filter = False
            self._applied_subset = None
            SUB.release(layer.id())
            self._set_query_checked(False)
            message = ("The layer filter was changed outside the explorer — "
                       "map filter turned off")
            self.status.set_status(message, "warning")
            # kept beside the record counts for a few seconds (the rescan
            # rewrites the status bar)
            self._status_note = (time.monotonic() + 8, message)
        self._on_features_changed()

    def _reapply_map_filter(self):
        layer = self.layer
        if (self._map_filter and layer is not None and not layer.isEditable()
                and self._applied_subset is not None
                and layer.subsetString() != self._applied_subset):
            self._set_subset(self._applied_subset)

    def _on_data_settled(self):
        if self.layer is None or self._closing:
            return
        self._revision += 1
        self._kept = None                # stale: the layer changed
        self.model.invalidate()
        self.refresh(keep_place=True)

    def _on_schema_changed(self):
        if self.layer is None or self._closing:
            return
        layer = self.layer
        # one field renamed (here, by undo or in QGIS): its filter, width,
        # place and sort follow it to the new name
        before = [f.name() for f in self.model.fields]
        after = [f.name() for f in layer.fields()]
        renamed = {}
        if len(before) == len(after):
            changed = [(a, b) for a, b in zip(before, after) if a != b]
            if len(changed) == 1:
                renamed = dict(changed)
        sorted_name = (self.model.fields[self.sort[0]].name()
                       if self.sort is not None and 0 <= self.sort[0] < len(self.model.fields)
                       else None)
        # keep filters of fields that still exist (by name)
        old = {}
        for cell in self.header.cells.values():
            flt = cell.current_filter()
            if flt is not None:
                flt.field = renamed.get(flt.field, flt.field)
            old[renamed.get(cell.name, cell.name)] = flt
        self._save_layout()
        if renamed:
            self._rename_in_layout(renamed)
        self.runner.new_generation()
        self._revision += 1
        self._kept = None
        self.model.set_layer(layer)
        self.header.rebuild(self.model.fields, self.model.kinds, self.model.shown)
        self._restore_layout()
        if self.chart_host is not None:
            self.chart_host.panel.on_schema_changed()
        dropped = []
        for logical, cell in self.header.cells.items():
            flt = old.pop(cell.name, None)
            if flt is not None and flt.kind == cell.kind:
                cell.set_filter(flt)
        dropped = [n for n, f in old.items() if f is not None]
        self.profiles = {}
        self._scope_key = None
        self.refresh(keep_place=True)
        notes = []
        if dropped:
            notes.append(f"removed the filter on {', '.join(dropped)}")
        if sorted_name is not None and self.sort is None:
            notes.append(f"the table is no longer sorted by {sorted_name}")
        if notes:
            text = f"Fields changed — {'; '.join(notes)}"
            self.status.set_status(text, "warning")
            self._status_note = (time.monotonic() + 10, text)     # stays a while

    # ====================================================================
    # SCOPE + SCANS
    # ====================================================================

    def _active_filters(self):
        out = []
        for cell in self.header.cells.values():
            flt = cell.current_filter()
            if flt is not None:
                out.append(flt)
        return out

    def _query_filters(self, filters):
        """*filters* as the layer is asked: typed text on a field that shows
        names (a Value Map ...) matches the names, as filters on the stored
        values (see labels.translate)."""
        shown = {self.model.fields[i].name(): s for i, s in self.model.shown.items()}
        out = []
        for flt in filters:
            done = LB.translate(flt, shown.get(flt.field), self.case_sensitive)
            out.extend([flt] if done is None else done)
        return out

    def _coded_numbers(self):
        """Number columns that show names: their cards count each value."""
        return {i for i in self.model.shown
                if self.model.kinds[i] in F.NUMERIC and self.model.shows_names(i)}

    def _schedule_refresh(self, delay=None):
        if delay is None:
            delay = settings.value("explorer/filterDelayMs")
        self._refresh_timer.start(max(0, int(delay)))

    def _on_filter_changed(self, logical, immediate):
        cell = self.header.cells.get(logical)
        if cell is not None:
            cell.set_error("")
        if immediate:
            self._refresh_timer.stop()
            self.refresh()
        else:
            self._schedule_refresh()

    def refresh(self, sort_only=False, keep_place=False):
        """Recompute the scope (and the profiles when the scope changed).
        After a sort, a filter or a scope change the table shows its start
        (the first selected feature, else the top); *keep_place* (a data
        refresh: an edit) keeps the framed cell's feature in view instead."""
        if self.layer is None or self._closing:
            return
        self._refresh_timer.stop()
        filters = self._active_filters()
        query = self._query_filters(filters)
        expr, errors = FL.combine(query, self.case_sensitive)
        for cell in self.header.cells.values():
            cell.set_error(errors.get(cell.name, ""))
        if errors:
            field, msg = next(iter(errors.items()))
            self.status.set_status(
                f"{field}: {msg} — showing the last valid result", "warning")
            return
        if self.expr_filter:
            parsed = QgsExpression(self.expr_filter)
            if parsed.hasParserError():
                self.status.set_status(
                    f"Expression filter: {parsed.parserErrorString()} — showing the "
                    "last valid result", "error")
                return
            expr = f"({expr}) AND ({self.expr_filter})" if expr else self.expr_filter

        restrict = None
        restrict_key = None
        rect = None
        scope = self.view_scope
        if scope == "selected":
            restrict = set(self.model.selected)
            restrict_key = ("sel", self._selection_version)
        elif scope == "edited":
            restrict = OPS.edited_fids(self.layer)
            restrict_key = ("edited", self._revision)
        elif scope == "map" and self.layer.isSpatial():
            rect = self._map_rect()
            restrict_key = ("map", rect.toString(6))
        elif scope == "failing":
            restrict_key = ("failing", self._revision)
        if self.external is not None:
            ext = self.external["fids"]
            restrict = set(ext) if restrict is None else (restrict & ext)
            restrict_key = (restrict_key, "ext", id(ext))
        self._expr = expr
        self._restrict = restrict
        cells = {c.name: c for c in self.header.cells.values()}
        self._filters_text = [f.describe(cells[f.field].name_of() if f.field in cells
                                         else None) for f in filters]
        if self.expr_filter:
            self._filters_text.append(f"Expression: {self.expr_filter}")

        scope_key = (self._revision, expr, restrict_key)
        new_scope = scope_key != self._scope_key
        if new_scope:
            self._scope_key = scope_key
            self.profiles = {}
        self.runner.new_generation()
        self._profile_queue = []
        if sort_only and not new_scope and self._sort_from_kept(
                restrict is not None or rect is not None or scope == "failing", keep_place):
            return
        with self._unfiltered():
            spec = ScanSpec(self.layer, expr, restrict, rect)
            self._available = max(self.layer.featureCount(), 0)
            # the map filter follows the filters only, so with a restricted
            # table (scope, drill-through) their records are counted apart
            restricted = restrict is not None or rect is not None or scope == "failing"
            map_spec = (ScanSpec(self.layer, expr, None)
                        if self._map_filter and restricted else None)
        fail_spec = CON.ConstraintSpec(self.layer) if scope == "failing" else None
        self._map_filters = query
        self._spec = spec
        order = self._profile_order() if self.header.profiles_visible else []
        order = [i for i in order if i not in self.profiles]
        self._alone = set()
        if spec.estimate > QUICK_ROWS_LIMIT:
            # large scope: show the records first, profiles follow
            first, self._profile_queue = [], order
        else:
            first, self._profile_queue = S.take_read(order, self.model.kinds,
                                                     max(spec.estimate, 1))
        for logical in order:
            self.header.cards[logical].set_state("pending", message="Calculating…")
        kinds = list(self.model.kinds)
        sort = self.sort
        sort_expr = self.sort_expr
        name = self.model.name_of(sort[0]) if sort is not None else None
        coded = self._coded_numbers()

        def work(job, spec=spec, first=first, kinds=kinds, sort=sort,
                 sort_expr=sort_expr, map_spec=map_spec, fail_spec=fail_spec, name=name,
                 coded=coded):
            failing = None
            if fail_spec is not None:
                failing = CON.failing(fail_spec, spec.source, job)
                ids = set(failing)
                spec.restrict = ids if spec.restrict is None else spec.restrict & ids
            builders = [S.builder(kinds[i], coded=i in coded) for i in first] \
                if first else None
            fids, _cols = scan(spec, job, first, True, sort, sort_expr, builders=builders,
                               sort_name=name)
            index = CP.RowIndex(fids).build()    # a sorted table: rows found without sorting
            profs, retry = _finish_profiles(job, first, builders)
            map_fids = scan(map_spec, job)[0] if map_spec is not None else None
            return fids, profs, map_fids, failing, retry, index

        self.status.set_status(
            "Sorting…" if sort_only else f"Filtering {self.layer.name()}…", "busy")
        self.status.set_busy(True)
        # a sort or filter still waiting to show wins over a data refresh
        if not keep_place:
            self._place = "start"
        elif self._place is None:
            self._place = "keep"
        self.runner.start(f"Attribute Explorer: {self.layer.name()}", work,
                          self._on_scan_done, tag="scan")

    def _on_scan_done(self, job):
        if self._closing:
            return
        if not self.runner.is_current(job):
            return
        if job.error:
            self._place = None
            self._job_failed(job, "Filtering failed")
            return
        if job.cancelled:
            self._place = None
            self._finish_busy("Cancelled — the previous result is still shown",
                              "warning")
            return
        if self.cell_editing():
            # a cell is being edited: apply when its editor closes
            self._pending_scan = job
            return
        fids, profs, map_fids, failing, retry, index = job.result
        if retry:                        # too big to share the read: on their own
            self._alone |= set(retry)
            self._profile_queue = retry + self._profile_queue
        if failing is not None:
            hard = sum(1 for v in failing.values() if v == "hard")
            self._failing_counts = (hard, len(failing) - hard)
        if self._map_filter:             # before the rows are read
            self._sync_map_filter(fids if map_fids is None else map_fids)
        # the framed cell stays on its feature.  After a data refresh (an
        # edit, Quick update, the field calculator) the view stays where you
        # are - never sideways - and only follows the framed record up or
        # down when it was on screen and has moved out of view (a sorted
        # column); a new record is scrolled to.  After a sort, a filter or a
        # scope change it shows the start: the first selected feature, else
        # the top
        current = self.view.currentIndex()
        pending = self._pending_focus
        focus_fid = pending if pending is not None \
            else (self.model.fid(current.row()) if current.isValid() else None)
        focus_col = current.column() if current.isValid() else max(self.view.columnAt(0), 0)
        self._pending_focus = None
        keep = self._place == "keep" or pending is not None
        self._place = None
        hbar, vbar = self.view.horizontalScrollBar(), self.view.verticalScrollBar()
        h_before, v_before = hbar.value(), vbar.value()
        port = self.view.viewport().rect()
        framed_shown = current.isValid() and port.intersects(self.view.visualRect(current))
        ordered = self._ordered(fids)
        self.model.set_fids(ordered, index if ordered is fids else None)
        target = None
        if focus_fid is not None:
            row = self.model.row_of(focus_fid)
            if row is not None:
                target = self.model.index(row, focus_col)
                self.view.setAutoScroll(False)     # no jump to the frame
                self.view.setCurrentIndex(target)
                self.view.setAutoScroll(True)
        if keep:
            hbar.setValue(h_before)
            vbar.setValue(v_before)
            if target is not None and (pending is not None or framed_shown):
                rect = self.view.visualRect(target)
                if rect.bottom() < 0 or rect.top() > port.height():
                    self._scroll_to_features([focus_fid])     # up or down only
        elif not self._scroll_to_features(self.model.selected):
            vbar.setValue(0)
        self._anchor = None
        self.view.verticalHeader().updateGeometry()
        self._has_result = True
        self.scope_version += 1
        self.profiles.update(profs)
        for logical, prof in profs.items():
            self.header.cards[logical].set_state("ready", prof)
        if self.is_form_view():
            self.form_view.set_fids(self.model.fids)
        self._update_labels()
        self._update_selection_commands()
        self.scopeChanged.emit()
        self._next_profile_chunk()

    def _profile_order(self):
        """Shown columns, those on screen first."""
        on_screen = self.header.logicals_in_view()
        rest = [i for i in self.header.visible_logicals() if i not in on_screen]
        return on_screen + rest

    def _next_profile_chunk(self):
        queue = [i for i in self._profile_queue if i not in self.profiles]
        if not queue or self._spec is None or not self.header.profiles_visible:
            self._profile_queue = []
            self._finish_busy()
            return
        on_screen = set(self.header.logicals_in_view())
        queue.sort(key=lambda i: 0 if i in on_screen else 1)
        spec = self._spec
        kinds = list(self.model.kinds)
        done = len(self.profiles)
        total = done + len(queue)
        store = self._usable_store()
        from_store = [i for i in queue if store is not None and i in store.columns]
        if from_store:
            # kept columns: this scope's statistics without reading the layer
            self._profile_queue = [i for i in queue if i not in store.columns]
            scope = self.model.fids
            source = spec.source
            coded = self._coded_numbers()

            def work(job, store=store, cols=from_store, scope=scope, source=source,
                     coded=coded):
                out = {}
                for logical in cols:
                    job.check()
                    out[logical] = store.profile(logical, scope, _fetcher(source, logical),
                                                 coded=logical in coded)
                return out, [], None

            self.status.set_status(
                f"Calculating column summaries… {done:,} of {total:,} columns", "busy")
            self.status.set_busy(True)
            self.runner.start(f"Attribute Explorer: summaries of {self.layer.name()}",
                              work, self._on_profiles_done, tag="profile")
            return
        records = max(spec.estimate, 1)
        # the shown columns share one read, numbers and dates within the
        # memory budget (8 bytes a value), text counted as it is read
        chunk, self._profile_queue = S.take_read(queue, kinds, records, self._alone)
        keep = self._columns_to_keep(spec, chunk, kinds, records, store)
        key = self._kept_key()
        coded = self._coded_numbers()

        def work(job, spec=spec, chunk=chunk, kinds=kinds, keep=keep, key=key, coded=coded):
            builders = [S.builder(kinds[i], keep=i in keep, coded=i in coded)
                        for i in chunk]
            fids, _cols = scan(spec, job, chunk, bool(keep), builders=builders,
                               raw_order=True)
            kept = {i: b.kept() for i, b in zip(chunk, builders)
                    if i in keep and not b.dropped}
            profs, retry = _finish_profiles(job, chunk, builders)
            return profs, retry, ((key, fids, kept) if keep else None)

        self.status.set_status(
            f"Calculating column summaries… {done:,} of {total:,} columns", "busy")
        self.status.set_busy(True)
        self.runner.start(f"Attribute Explorer: summaries of {self.layer.name()}",
                          work, self._on_profiles_done, tag="profile")

    def _sort_from_kept(self, restricted, keep_place):
        """Sort the same records by a kept column, without reading the layer
        (False when it cannot: then the layer is read sorted)."""
        store = self._usable_store()
        if (store is None or not self._has_result or self.sort is None
                or self.sort_expr is not None or self.sort[0] not in store.columns
                or self._spec is None or (self._map_filter and restricted)):
            return False
        logical, desc = self.sort
        scope_fids = self.model.fids
        spec = self._spec
        name = self.model.name_of(logical)

        def work(job, store=store, scope_fids=scope_fids, logical=logical, desc=desc,
                 spec=spec, name=name):
            fids = store.sorted_ids(logical, scope_fids, desc, name)
            if fids is None:                     # NaN and the like: read it sorted
                fids, _cols = scan(spec, job, [], True, (logical, desc), sort_name=name)
            return fids, {}, None, None, [], CP.RowIndex(fids).build()

        self.status.set_status("Sorting…", "busy")
        self.status.set_busy(True)
        if not keep_place:
            self._place = "start"
        elif self._place is None:
            self._place = "keep"
        self.runner.start(f"Attribute Explorer: {self.layer.name()}", work,
                          self._on_scan_done, tag="scan")
        return True

    # ---- kept columns (filters on big layers without reading again) -------
    def _kept_key(self):
        """The layer state kept columns belong to: any edit or field change
        makes them stale."""
        return (self.layer.id() if self.layer is not None else None, self._revision,
                tuple(f.name() for f in self.model.fields))

    def _usable_store(self):
        store = self._kept
        if store is not None and store.key != self._kept_key():
            self._kept = store = None         # the layer changed: read again
        return store

    def _columns_to_keep(self, spec, chunk, kinds, records, store):
        """Columns of a read of all records to keep, within the memory
        budget (Settings; automatic: about 10 % of the computer's memory)."""
        base = spec.expression is None and spec.restrict is None and spec.rect is None
        if not base or not K.available() or records <= QUICK_ROWS_LIMIT:
            return set()
        budget = K.budget(SETTINGS.value("explorer/keepMemoryMB"))
        used = store.nbytes if store is not None else 8 * records
        keep = set()
        for logical in chunk:
            cost = S.kept_bytes(kinds[logical], records)
            if used + cost <= budget:
                keep.add(logical)
                used += cost
        return keep

    def _store_kept(self, key, fids, kept):
        if key != self._kept_key() or not kept:
            return
        store = self._usable_store()
        if store is None or not store.same_records(fids):
            store = self._kept = K.Store(key, fids)
        for logical, column in kept.items():
            store.add(logical, column)

    def _on_profiles_done(self, job):
        if self._closing or not self.runner.is_current(job):
            return
        if job.error:
            self._job_failed(job, "Column summaries failed")
            return
        if job.cancelled:
            for logical, card in self.header.cards.items():
                if logical not in self.profiles:
                    card.set_state("cancelled",
                                   message="Not calculated — click to calculate")
            self._finish_busy("Column summaries cancelled", "warning")
            return
        profs, retry, kept = job.result
        if kept is not None:
            self._store_kept(*kept)
        self.profiles.update(profs)
        for logical, prof in profs.items():
            self.header.cards[logical].set_state("ready", prof)
        if retry:                        # too big to share the read: on their own
            self._alone |= set(retry)
            self._profile_queue = retry + self._profile_queue
        self._next_profile_chunk()

    def _compute_missing_profiles(self):
        """Profiles for columns that became visible (scroll, unhide)."""
        if not self._has_result or not self.header.profiles_visible \
                or self.runner.busy or self._spec is None:
            return
        missing = [i for i in self._profile_order() if i not in self.profiles]
        if not missing:
            return
        for logical in missing:
            self.header.cards[logical].set_state("pending", message="Calculating…")
        self._profile_queue = missing
        self._next_profile_chunk()

    def _cancel_jobs(self):
        self.runner.cancel_all()

    def _job_failed(self, job, title):
        QgsMessageLog.logMessage(f"{title}:\n{job.error}", LOG_TAG)
        last = job.error.strip().splitlines()[-1] if job.error else ""
        self._finish_busy(f"{title}: {last}", "error")

    def _finish_busy(self, text=None, level="info"):
        if self.runner.busy:
            return
        self.status.set_busy(False)
        if text:
            self.status.set_status(text, level)
        else:
            self._update_status()

    # ====================================================================
    # LABELS
    # ====================================================================

    def _update_labels(self):
        layer = self.layer
        if layer is None:
            return
        self._update_query_btn()
        shown = len(self.model.fids)
        available = self._available_count()
        self._scope_text = (
            f"{self.scope_name()}  •  Exact  •  {shown:,} of {max(available, 0):,}"
            f"  •  {self._filters_summary('active filter')}"
            + (f"  •  Sorted by {self.sort_expr[0]}" if self.sort_expr else "")
            + ("  •  Unsaved layer values" if self.edit.modified() else ""))
        self._update_status()

    def _filters_summary(self, noun="filter"):
        """'2 filters: LAND_USE, LAND_VALUE' (expression: 'Expression')."""
        filters = list(getattr(self, "_filters_text", []))
        if not filters:
            return f"No {noun}s"
        names = ", ".join(sorted({f.split(" ")[0].rstrip(":") for f in filters}))
        return f"{len(filters)} {noun}{'s' if len(filters) > 1 else ''}: {names}"

    def _update_status(self):
        if self.layer is None:
            return
        self._update_edit_status()
        if self.runner.busy:
            return
        self._update_quick_state()
        shown = len(self.model.fids)
        available = self._available_count()
        self._update_count(shown, available)
        sel = len(self.model.selected)
        hidden = self._selection_counts()[1] if sel else 0
        note = getattr(self, "_status_note", None)
        if note and time.monotonic() > note[0]:
            note = self._status_note = None
        note = note[1] if note else None
        # one line: what the table (and its statistics) shows, the
        # selection and the filters (listed on hover)
        parts = [self.scope_name(), f"{shown:,} of {max(available, 0):,}",
                 f"{sel:,} selected" + (f" ({hidden:,} hidden)" if hidden else ""),
                 self._filters_summary()]
        if self.sort_expr:
            parts.append(f"Sorted by {self.sort_expr[0]}")
        if self.header.profiles_visible:
            parts.append("Statistics exact")
        if note:
            parts.append(note)
        self.status.set_status("  •  ".join(parts))
        filters = list(getattr(self, "_filters_text", []))
        self.status.setToolTip("<br>".join(["<b>Active filters</b>"] + filters)
                               if filters else "")

    def _update_count(self, shown, available):
        """Top count: the layer's records, then the records shown in the
        table in brackets when that is fewer or more: 9,434 (484)."""
        if available < 0:
            self.count_label.setText("")
            self.count_label.setToolTip("")
            return
        if shown == available:
            self.count_label.setText(f"{available:,}")
            self.count_label.setToolTip(f"{available:,} records, all shown in the table")
        else:
            self.count_label.setText(f"{available:,} ({shown:,})")
            self.count_label.setToolTip(f"{available:,} records\n"
                                        f"{shown:,} shown in the table")

    def _update_edit_status(self):
        """Edit session state on the right of the status bar (orange while
        editing, red when a save failed)."""
        text, level = self.edit.status()
        parts = [text]
        if self._map_filter:
            parts.append("Map filter frozen" if self.edit.editing else "Map filter on")
        if self.edit.editing and level != "error":
            parts.append("Layer changes shared with QGIS")
        if self.shortcut_text:
            parts.append(self.shortcut_text)
        self.status.set_extra("  •  ".join(p for p in parts if p), level)

    def scope_description(self):
        """The scope as exports and the statistics popup record it."""
        return getattr(self, "_scope_text", self.scope_name())

    # ====================================================================
    # TOGGLES
    # ====================================================================

    def _on_summary_toggled(self, checked):
        W.set_button_text(self.summary_btn, "Summary: On" if checked else "Summary: Off")
        settings.set_value("explorer/summaryVisible", checked)
        self.header.set_profiles_visible(checked)
        self.frozen.refresh()
        if checked:
            self._profile_timer.start()
        self._layout_timer.start()

    def clear_filters(self):
        """Column filters, the expression filter and the drill-through go;
        the View scope and the map selection stay."""
        for cell in self.header.cells.values():
            cell.set_filter(None)
            cell.set_error("")
        self.external = None
        self.external_chip.setVisible(False)
        self.expr_filter = None
        self._show_expression(None)
        self.refresh()

    # ====================================================================
    # MAP FILTER (the layer's Query Builder filter follows the table)
    # ====================================================================

    def _map_on_layer(self):
        return self._applied_subset not in (None, self._base_subset)

    def _available_count(self):
        if self._map_on_layer():
            return self._available
        return max(self.layer.featureCount(), 0) if self.layer is not None else 0

    def _set_subset(self, text):
        self._subset_busy = True
        try:
            return self.layer.setSubsetString(text)
        finally:
            self._subset_busy = False

    @contextmanager
    def _unfiltered(self):
        """Read the layer without the map filter this explorer set (the
        table and its statistics always see every record).  The layer's
        signals are held meanwhile, so the map, the Layers panel and other
        tables never see the short swap."""
        layer = self.layer
        if layer is None or not self._map_on_layer() or layer.isEditable():
            yield
            return
        blocked = layer.blockSignals(True)
        try:
            self._set_subset(self._base_subset)
            try:
                yield
            finally:
                self._set_subset(self._applied_subset)
        finally:
            layer.blockSignals(blocked)

    def _set_query_checked(self, checked):
        self.query_btn.blockSignals(True)
        self.query_btn.setChecked(checked)
        self.query_btn.blockSignals(False)
        self._update_query_btn()

    def _update_query_btn(self, *_args):
        layer = self.layer
        editing = layer is not None and layer.isEditable()
        active = bool(self._active_filters())
        self.query_btn.setEnabled(layer is not None and not editing
                                  and (active or self._map_filter))
        if editing and self._map_filter:
            tip = ("Map filter frozen while editing: only the records on the map "
                   "can be edited.\nStop editing to change the map filter or turn "
                   "it off.")
        elif editing:
            tip = ("Map filter\nNot available while the layer is being edited.")
        elif self._map_filter:
            tip = ("Map filter on: the map shows only the filtered records.\n"
                   "Click to turn it off and show every feature again (the "
                   "table keeps its filters). Closing the explorer turns it "
                   "off too.")
        elif not active:
            tip = ("Map filter\nAdd a column filter first, then click to show "
                   "only the filtered records on the map.")
        else:
            tip = ("Map filter: show only the filtered records on the map while "
                   "the explorer is open.\nTurning it off or closing the "
                   "explorer shows every feature again.")
        self.query_btn.setToolTip(tip)
        if layer is not None and getattr(self, "edit", None) is not None \
                and getattr(self, "status", None) is not None:
            self._update_edit_status()       # "Map filter on" follows the button

    def _toggle_map_filter(self, on):
        layer = self.layer
        if not on:
            self._restore_map_filter()
            self.status.set_status(
                "Map filter off — the map shows every feature again "
                "(the table keeps its filters)")
            return
        problem = None
        if layer is None:
            problem = "No layer"
        elif layer.isEditable():
            problem = "The map filter is not available while the layer is edited"
        elif SUB.dialect(layer) is None:
            problem = (f"The map filter is not available for "
                       f"{layer.providerType()} layers")
        elif SUB.with_base(layer.subsetString(), "x") is None:
            problem = ("The layer's own filter is an SQL query, so the map "
                       "filter cannot be added to it")
        if problem:
            self._set_query_checked(False)
            self.status.set_status(problem, "warning")
            return
        self._map_filter = True
        self._base_subset = layer.subsetString()
        self._applied_subset = None
        self._written = set()
        SUB.hold(layer, self._base_subset)
        self._update_query_btn()
        self.refresh()

    def _sync_map_filter(self, column_fids):
        """Point the layer filter at the records of the column filters:
        readable SQL when the provider matches the table exactly, otherwise
        the list of their feature ids (checked by count either way)."""
        layer = self.layer
        if layer.isEditable():
            self.status.set_status("Map filter frozen while editing — only the records "
                                   "on the map can be edited", "warning")
            return
        filters = getattr(self, "_map_filters", [])
        candidates = [SUB.filters_sql(layer, filters, self.case_sensitive,
                                      self.expr_filter),
                      SUB.ids_subset(layer, column_fids)]
        for ours in candidates:
            if ours is None:
                continue
            text = SUB.with_base(self._base_subset, ours)
            if text is None or not self._set_subset(text):
                continue
            count = layer.featureCount()
            if ours == "" or count < 0 or count == len(column_fids):
                self._applied_subset = text
                self._written.add(text)
                SUB.note_applied(layer, text, self._map_state())
                return
        self._restore_map_filter()
        self.status.set_status(
            "The map filter could not be applied to this layer (too many "
            "records for an id list) — it was turned off", "warning")

    def _map_state(self):
        """The table filters behind the map filter (kept in memory, for an
        explorer reopened while the layer is still being edited)."""
        return {"filters": [f.to_dict() for f in getattr(self, "_map_filters", [])],
                "expr": self.expr_filter, "case": bool(self.case_sensitive)}

    def _adopt_map_filter(self):
        """Opening a layer that is still being edited after its explorer
        closed with the map filter on: QGIS kept the filter until editing
        stops, so the button is on again with the filters that made it."""
        layer = self.layer
        entry = SUB.adopt(layer)
        if entry is None:
            return
        state = entry.state or {}
        index = {f.name(): i for i, f in enumerate(self.model.fields)}
        for data in state.get("filters") or []:
            try:
                flt = FL.ColumnFilter.from_dict(data)
            except (KeyError, TypeError):
                continue
            logical = index.get(flt.field)
            if logical is not None and logical in self.header.cells:
                self.header.cells[logical].set_filter(flt)
        self.case_sensitive = bool(state.get("case"))
        expression = state.get("expr") or None
        self.expr_filter = expression
        self._show_expression(expression)
        self._map_filter = True
        self._base_subset = entry.base
        self._applied_subset = entry.applied
        self._written = {entry.applied}
        self._set_query_checked(True)
        # shown beside the record counts for a few seconds (scans rewrite them)
        self._status_note = (time.monotonic() + 8,
                             "Map filter still on — the layer is being edited, so "
                             "it can only go off once editing stops")

    def _restore_map_filter(self):
        """Map filter off (also when the explorer closes or changes layer):
        the layer gets its own filter back - once editing stops if it is
        being edited, since QGIS refuses filter changes then."""
        layer = self.layer
        if self._map_filter and layer is not None:
            try:
                if layer.isEditable() and self._map_on_layer():
                    SUB.restore_after_editing(layer)
                else:
                    if not layer.isEditable() and layer.subsetString() != self._base_subset:
                        self._set_subset(self._base_subset)
                    SUB.release(layer.id())
            except RuntimeError:         # layer already deleted
                pass
        self._map_filter = False
        self._applied_subset = None
        try:
            self._set_query_checked(False)
        except RuntimeError:
            pass

    def _on_editing_stopped(self):
        self._update_query_btn()
        if self._map_filter:
            self.refresh(keep_place=True)

    def set_external_scope(self, fids, label):
        """Show only *fids* (records handed over from a pivot cell)."""
        self.external = {"fids": set(fids), "label": label}
        self.external_chip.setText(f"  {label}")
        self.external_chip.setVisible(True)
        self.refresh()

    def clear_external_scope(self):
        self.external = None
        self.external_chip.setVisible(False)
        self.refresh()

    def set_column_filter(self, field_name, flt):
        for cell in self.header.cells.values():
            if cell.name == field_name:
                cell.set_filter(flt)
        self.refresh()

    # ====================================================================
    # SORT + LAYOUT
    # ====================================================================

    def _on_header_clicked(self, logical, mods=None):
        """Select the column (Ctrl+click adds or removes one, Shift+click a
        range of shown columns), as in ArcGIS's attribute table."""
        # Qt's header flips its sort arrow on every click; a click only
        # selects here, so the arrow goes back to the real sort
        self._sync_sort_indicator()
        if mods is None:
            mods = QGuiApplication.keyboardModifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        h = self.header
        cols = set(self.model.selected_cols)
        anchor = getattr(self, "_col_anchor", None)
        if shift and anchor is not None and 0 <= anchor < h.count():
            a, b = sorted((h.visualIndex(anchor), h.visualIndex(logical)))
            span = {h.logicalIndex(v) for v in range(a, b + 1)
                    if not h.isSectionHidden(h.logicalIndex(v))}
            cols = (cols | span) if ctrl else span
        elif ctrl:
            cols ^= {logical}
            self._col_anchor = logical
        else:
            cols = {logical}
            self._col_anchor = logical
        self.select_columns(cols)

    def select_columns(self, cols):
        """Highlight the columns *cols* (logical indexes); Ctrl+C copies them."""
        cols = set(cols)
        if cols == self.model.selected_cols:
            return
        self.model.selected_cols = cols
        self.header.selected_cols = cols
        if not cols:
            self._col_anchor = None
        self.header.viewport().update()
        self.view.viewport().update()
        self.frozen.refresh()
        if self._transposed is not None:
            self._transposed.refresh()

    def _on_sort_clicked(self, logical):
        self.sort_expr = None
        if self.sort is not None and self.sort[0] == logical:
            self.sort = (logical, True) if not self.sort[1] else None
        else:
            self.sort = (logical, False)
        self._sync_sort_indicator()
        self._layout_timer.start()
        self.refresh(sort_only=True)

    def _sync_sort_indicator(self):
        """The header's sort arrow shows the table's sort (none: no arrow)."""
        if self.sort is None:
            self.header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        else:
            self.header.setSortIndicator(
                self.sort[0], Qt.SortOrder.DescendingOrder if self.sort[1]
                else Qt.SortOrder.AscendingOrder)

    def _on_header_layout(self):
        self._layout_timer.start()
        self._profile_timer.start()

    def _layout_state(self):
        h = self.header
        cols = []
        for visual in range(h.count()):
            logical = h.logicalIndex(visual)
            cols.append({"name": self.model.fields[logical].name(),
                         "width": h.sectionSize(logical),
                         "hidden": h.isSectionHidden(logical)})
        sort = None
        if self.sort is not None and 0 <= self.sort[0] < len(self.model.fields):
            sort = [self.model.fields[self.sort[0]].name(), self.sort[1]]
        return {"version": 1, "columns": cols, "sort": sort,
                "frozen": list(self.frozen.names),
                "sort_expr": list(self.sort_expr) if self.sort_expr else None,
                "selected_top": self.selected_top}

    def _rename_in_layout(self, renamed):
        """The saved column layout after a field rename (old -> new name)."""
        try:
            state = json.loads(self.layer.customProperty(LAYOUT_PROPERTY) or "")
        except (TypeError, ValueError):
            return
        for col in state.get("columns", []):
            col["name"] = renamed.get(col.get("name"), col.get("name"))
        sort = state.get("sort")
        if sort:
            sort[0] = renamed.get(sort[0], sort[0])
        self.layer.setCustomProperty(LAYOUT_PROPERTY, json.dumps(state))

    def _save_layout(self):
        if self.layer is None or not self.model.fields:
            return
        try:
            text = json.dumps(self._layout_state())
        except (TypeError, ValueError):
            return
        if self.layer.customProperty(LAYOUT_PROPERTY) != text:
            self.layer.setCustomProperty(LAYOUT_PROPERTY, text)

    def _restore_layout(self):
        h = self.header
        text = self.layer.customProperty(LAYOUT_PROPERTY) if self.layer else None
        index = {f.name(): i for i, f in enumerate(self.model.fields)}
        for logical, fld in enumerate(self.model.fields):
            h.resizeSection(logical, self._default_width(logical))
        if not text:
            self.frozen.set_names([])        # nothing frozen on a new layer
            return
        try:
            state = json.loads(text)
        except (TypeError, ValueError):
            self.frozen.set_names([])
            return
        target = 0
        for col in state.get("columns", []):
            logical = index.get(col.get("name"))
            if logical is None:
                continue
            current = h.visualIndex(logical)
            if current != target:
                h.moveSection(current, target)
            target += 1
            width = int(col.get("width") or 0)
            if width >= h.minimumSectionSize():
                h.resizeSection(logical, width)
            h.setSectionHidden(logical, bool(col.get("hidden")))
        self.selected_top = bool(state.get("selected_top"))
        sort_expr = state.get("sort_expr")
        if sort_expr and sort_expr[0]:
            self.sort_expr = (sort_expr[0], bool(sort_expr[1]))
        sort = state.get("sort")
        if sort and sort[0] in index:
            self.sort = (index[sort[0]], bool(sort[1]))
            self.header.setSortIndicator(
                self.sort[0], Qt.SortOrder.DescendingOrder if self.sort[1]
                else Qt.SortOrder.AscendingOrder)
        elif self.sort is not None:
            # the sorted field is gone (a join or a field removed): no sort
            self.sort = None
            self.header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.frozen.set_names(state.get("frozen") or [])
        h.relayout()

    def _default_width(self, logical):
        fm = self.metrics.bold_fm
        name = self.model.fields[logical].name()
        # wide enough for the profile card's "Distinct 9,999 (100%)" row
        card = self.metrics.fm.horizontalAdvance("Distinct   99,999 (100%)") + 26
        if self.model.kinds[logical] in F.TEMPORAL:
            # the whole YYYY-MM-DD hint beside the operator and calendar buttons
            card = max(card, self.metrics.fm.horizontalAdvance("YYYY-MM-DD") + 96)
        return max(150, card, min(340, fm.horizontalAdvance(name) + 56))

    def _choose_columns(self):
        h = self.header
        entries = []
        for visual in range(h.count()):
            logical = h.logicalIndex(visual)
            fld = self.model.fields[logical]
            entries.append((fld.name(), icons.field(self.model.kinds[logical], self.theme),
                            "", not h.isSectionHidden(logical)))
        dlg = W.FieldChecklistDialog(
            entries, self.metrics, self.theme, "Columns",
            "Tick the columns to show; drag to change their order. "
            "Shift+click selects a range and Ctrl+click adds one, then Space or "
            "Toggle Selection ticks them together. Hidden columns are not "
            "filtered or summarised on screen, and never change the records "
            "in scope.", movable=True, parent=self, icon=icons.native(icons.COLUMNS))
        if dlg.exec() != dlg.DialogCode.Accepted:
            return
        shown = set(dlg.checked_names())
        index = {f.name(): i for i, f in enumerate(self.model.fields)}
        for target, name in enumerate(dlg.ordered_names()):
            logical = index[name]
            current = h.visualIndex(logical)
            if current != target:
                h.moveSection(current, target)
            h.setSectionHidden(logical, name not in shown)
        h.relayout()
        self._layout_timer.start()
        self._profile_timer.start()

    # ====================================================================
    # SELECTION
    # ====================================================================

    def _select(self, fids, behaviour):
        if self.layer is not None:
            self._table_selecting = True
            try:
                self.layer.selectByIds(list(fids), behaviour)
            finally:
                self._table_selecting = False

    def _scroll_to_features(self, fids):
        """Scroll (vertically only) so the first of *fids* in table order is
        in the middle of the view; False when none of them is shown."""
        rows = self.model.rows_of(fids)
        if not rows:
            return False
        bar = self.view.horizontalScrollBar()
        keep = bar.value()
        column = max(self.view.columnAt(0), 0)
        self.view.scrollTo(self.model.index(min(rows), column),
                           QAbstractItemView.ScrollHint.PositionAtCenter)
        bar.setValue(keep)
        return True

    def _on_row_pressed(self, row, mods):
        fid = self.model.fid(row)
        if fid is None:
            return
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        self._drag_behaviour = SELECT_ADD if ctrl else SELECT_SET
        if shift and self._anchor is not None:
            lo, hi = sorted((self._anchor, row))
            self._select(self.model.fids[lo:hi + 1],
                         SELECT_ADD if ctrl else SELECT_SET)
            return
        self._anchor = row
        if ctrl:
            self._select([fid], SELECT_REMOVE if fid in self.model.selected
                         else SELECT_ADD)
        else:
            self._select([fid], SELECT_SET)

    def _on_tick_pressed(self, row, mods):
        """A tick box selects like the row numbers of QGIS's attribute table,
        browsing or editing: a click selects only that feature, Ctrl+click
        adds or removes it, Shift+click or a drag selects a range (a click
        on a cell only frames it)."""
        self._on_row_pressed(row, mods)

    def _on_row_dragged(self, row):
        if self._anchor is None:
            return
        lo, hi = sorted((self._anchor, row))
        self._select(self.model.fids[lo:hi + 1], self._drag_behaviour)

    def select_all(self):
        self._select(self.model.fids, SELECT_SET)

    def invert_selection(self):
        sel = self.model.selected
        self._select([f for f in self.model.fids if f not in sel], SELECT_SET)

    def deselect_all(self):
        if self.layer is not None:
            self._table_selecting = True
            try:
                self.layer.removeSelection()
            finally:
                self._table_selecting = False

    # ====================================================================
    # MAP
    # ====================================================================

    def zoom_to_selection(self):
        layer = self.layer
        if layer is None or not layer.isSpatial():
            return
        ids = layer.selectedFeatureIds()
        if not ids:
            self.status.set_status("Select features first (click rows in the "
                                   "table)", "warning")
            return
        canvas = self.iface.mapCanvas()
        canvas.zoomToSelected(layer)
        canvas.flashFeatureIds(layer, ids[:500])

    def _pan_to_row(self, row):
        fid = self.model.fid(row)
        if self.layer is None or fid is None or not self.layer.isSpatial():
            return
        canvas = self.iface.mapCanvas()
        canvas.panToFeatureIds(self.layer, [fid])
        canvas.flashFeatureIds(self.layer, [fid])

    def _zoom_to_row(self, row):
        layer = self.layer
        fid = self.model.fid(row)
        if layer is None or fid is None or not layer.isSpatial():
            return
        canvas = self.iface.mapCanvas()
        canvas.zoomToFeatureIds(layer, [fid])
        canvas.flashFeatureIds(layer, [fid])

    # ====================================================================
    # CONTEXT MENU / COPY
    # ====================================================================

    def event(self, event):
        # Ctrl+S saves this layer's edits while the Explorer has focus and
        # the layer is being edited (never the project); Ctrl+F, Ctrl+H and
        # (with the find bar open) F3 belong to the Explorer, not to QGIS
        if event.type() == QEvent.Type.ShortcutOverride and (
                (self.edit.editing and event.matches(QKeySequence.StandardKey.Save))
                or self._find_key(event) or self._qgis_key(event)):
            event.accept()
            return True
        return super().event(event)

    def _qgis_key(self, event):
        """QGIS's attribute table shortcuts for the same commands here
        (QgsAttributeTableDialog): Ctrl+E editing, Ctrl+R invert selection,
        Ctrl+Shift+A deselect, Ctrl+J zoom and Ctrl+P pan to the selection,
        Ctrl+W new field, Ctrl+L delete field, Ctrl+I field calculator.  Docked,
        QGIS gives Ctrl+J, Ctrl+P and Ctrl+Shift+A back to its main window, and
        so does the Explorer."""
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        ctrl, shift = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
        if mods == ctrl:
            name = {Qt.Key.Key_E: "edit", Qt.Key.Key_R: "invert", Qt.Key.Key_W: "new_field",
                    Qt.Key.Key_L: "delete_field", Qt.Key.Key_I: "calculator",
                    Qt.Key.Key_J: "zoom", Qt.Key.Key_P: "pan"}.get(event.key())
        elif mods == ctrl | shift and event.key() == Qt.Key.Key_A:
            name = "deselect"
        else:
            return None
        if name is None or self.layer is None:
            return None
        docked = getattr(self, "dock_btn", None) is not None and self.dock_btn.isChecked()
        if docked and name in ("zoom", "pan", "deselect"):
            return None
        return name

    def _run_qgis_key(self, name):
        b = self.edit_bar
        buttons = {"edit": b.edit_btn, "new_field": b.new_field_btn,
                   "delete_field": b.delete_field_btn, "calculator": b.calc_btn}
        if name in buttons:                      # as the button: its state, its command
            if buttons[name].isEnabled():
                buttons[name].click()
        elif name == "invert":
            self.invert_layer_selection()
        elif name == "deselect":
            self.deselect_all()
        elif name == "zoom":
            self.zoom_to_selection()
        elif name == "pan":
            self.pan_to_selection()

    def _find_key(self, event):
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if mods == Qt.KeyboardModifier.ControlModifier:
            return {Qt.Key.Key_F: "find", Qt.Key.Key_H: "replace"}.get(event.key())
        if event.key() == Qt.Key.Key_F3 and self.find_bar.isVisible():
            return "previous" if mods & Qt.KeyboardModifier.ShiftModifier else "next"
        if event.key() == Qt.Key.Key_Escape and self.find_bar.isVisible() \
                and not mods and not self.cell_editing():
            return "close"
        return None

    def keyPressEvent(self, event):
        if self.edit.editing and event.matches(QKeySequence.StandardKey.Save):
            self.save_edits()
            return
        name = self._qgis_key(event)
        if name:
            self._run_qgis_key(name)
            return
        action = self._find_key(event)
        if action in ("find", "replace"):
            self.find_bar.open(replace=action == "replace")
            return
        if action == "next":
            self.find_bar.next()
            return
        if action == "previous":
            self.find_bar.previous()
            return
        if action == "close":
            self.find_bar.dismiss()
            return
        super().keyPressEvent(event)

    def _add_copy_raw(self, menu, row, col):
        """Copy Raw Value (as QGIS's attribute table) where the cell shows a
        name for its stored value."""
        if col not in self.model.shown:
            return
        raw = self.model.raw_value(row, col)
        text = "" if F.is_null(raw) else F.cell_text(self.model.fields[col], raw)
        act = menu.addAction(icons.native(icons.COPY), "Copy Raw Value")
        act.setToolTip("Copy the value stored in the layer, not the name shown")
        act.triggered.connect(lambda: QGuiApplication.clipboard().setText(text))

    def _context_menu(self, global_pos, row, col):
        menu = QMenu(self)
        n_sel = len(self.model.selected)
        fid = self.model.fid(row) if row >= 0 else None
        if fid is not None:
            menu.addAction(icons.native(icons.FORM_VIEW), "Open Form…").triggered.connect(
                lambda: self.open_feature_form(fid))
        if row >= 0 and col >= 0:
            value_text = self.model.display_text(row, col)
            act = menu.addAction(icons.native(icons.COPY), "Copy Cell Value")
            act.setShortcut(QKeySequence.StandardKey.Copy)
            act.triggered.connect(
                lambda: QGuiApplication.clipboard().setText(value_text))
            self._add_copy_raw(menu, row, col)
            if col in self.model.editable_cols:
                menu.addAction("Set Cell to NULL").triggered.connect(
                    lambda: self.set_cell_null(row, col))
        act = menu.addAction(icons.native(icons.COPY),
                             f"Copy Selected Rows ({n_sel:,})")
        act.setShortcut(COPY_ROWS_KEY)
        act.setEnabled(n_sel > 0)
        act.triggered.connect(self.copy_selected_rows)
        menu.addSeparator()
        menu.addAction(icons.native(icons.SELECT_ALL),
                       "Select All Features").triggered.connect(self.select_layer_all)
        menu.addAction(icons.native(icons.INVERT),
                       "Invert Selection").triggered.connect(
            self.invert_layer_selection)
        menu.addAction(icons.native(icons.DESELECT),
                       "Deselect All Features").triggered.connect(self.deselect_all)
        if self.layer is not None and self.layer.isSpatial():
            menu.addSeparator()
            if row >= 0:
                menu.addAction(icons.native(icons.ZOOM_TO),
                               "Zoom to Feature").triggered.connect(
                    lambda: self._zoom_to_row(row))
                menu.addAction(icons.native(icons.PAN_SELECTED),
                               "Pan to Feature").triggered.connect(
                    lambda: self._pan_to_row(row))
                menu.addAction(icons.native(icons.FLASH),
                               "Flash Feature").triggered.connect(
                    lambda: self.iface.mapCanvas().flashFeatureIds(self.layer, [fid]))
            act = menu.addAction(icons.native(icons.ZOOM_SELECTED),
                                 "Zoom to Selection")
            act.setEnabled(n_sel > 0)
            act.triggered.connect(self.zoom_to_selection)
        if row >= 0 and col >= 0:
            menu.addSeparator()
            name = self.model.fields[col].name()
            raw = self.model.raw_value(row, col)
            kind = self.model.kinds[col]
            act = menu.addAction(icons.native(icons.FILTER),
                                 "Filter to This Value")
            act.triggered.connect(lambda: self._filter_to_value(col, raw))
            act.setEnabled(kind != F.OTHER)
            menu.addAction("Hide Column").triggered.connect(
                lambda: self._hide_column(col))
            menu.addAction(icons.native(icons.SORT), "Sort Ascending").triggered.connect(
                lambda: self.sort_by(col, False))
            act = menu.addAction(icons.native(icons.CALCULATE), "Calculate Field")
            act.setEnabled(self.can_calculate(name))
            act.triggered.connect(lambda: self.open_calculator(name))
            menu.addAction(icons.native(icons.FIELD_PROPS), "Field Properties…"
                           ).triggered.connect(lambda: self.field_properties(name))
        if fid is not None:
            menu.addSeparator()
            self.add_actions_menu(menu, fid)
            if self.edit.editing and self.edit.capable(CAP_DELETE):
                # as QGIS's attribute table: this record only
                menu.addAction(icons.native(icons.DELETE_SELECTED), "Delete Feature"
                               ).triggered.connect(lambda: self.delete_feature(fid))
            if self.edit.editing and self.edit.capable(CAP_DELETE) and n_sel:
                menu.addAction(icons.native(icons.DELETE_SELECTED),
                               f"Delete Selected Features ({n_sel:,})…").triggered.connect(
                    self.delete_selected)
        menu.exec(global_pos)

    def _filter_to_value(self, logical, raw):
        cell = self.header.cells[logical]
        kind = cell.kind
        if F.is_null(raw):
            flt = FL.ColumnFilter(cell.name, kind, "null")
        elif kind == F.BOOL:
            flt = FL.ColumnFilter(cell.name, kind, "true" if raw else "false")
        elif kind in (F.DATE, F.DATETIME):
            text = F.display_value(raw)[:10]
            flt = FL.ColumnFilter(cell.name, kind, "eq", text)
        elif kind in F.NUMERIC or kind == F.TEXT:
            flt = FL.ColumnFilter(cell.name, kind, "in", values=[raw])
        else:
            flt = FL.ColumnFilter(cell.name, kind, "eq", F.display_value(raw))
        cell.set_filter(flt)
        self.refresh()

    def _field_entries(self):
        """Go to field: every field in table order, with its QGIS type
        and whether its column is hidden."""
        h = self.header
        out = []
        for visual in range(h.count()):
            logical = h.logicalIndex(visual)
            fld = self.model.fields[logical]
            out.append((logical, fld.name(), fld.typeName() or fld.friendlyTypeString(),
                        icons.field(self.model.kinds[logical], self.theme),
                        h.isSectionHidden(logical), fld.alias()))
        return out

    def go_to_field(self, logical):
        """Scroll the table so the field's column is in the middle (a
        hidden column is shown first) and flash its heading."""
        if self.layer is None or not 0 <= logical < len(self.model.fields):
            return
        if self.is_form_view():
            self.set_form_view(False)
        h = self.header
        if h.isSectionHidden(logical):
            h.setSectionHidden(logical, False)
            h.relayout()
            self._layout_timer.start()
            self._profile_timer.start()
        # after the layout has taken the column (and the scroll range) in
        QTimer.singleShot(0, lambda: self._scroll_to_column(logical))

    def _scroll_to_column(self, logical):
        h = self.header
        if self.layer is None or h.isSectionHidden(logical):
            return
        if self.is_transposed_view():            # the field's row, in the Transposed View
            self._transposed.follow_columns()
            self._transposed.go_to_field(logical)
            return
        if self.frozen.is_frozen(logical):       # always on screen
            self.frozen.header.flash(logical)
            self.frozen.view.setFocus()
            return
        # the table updates its scroll range on a timer of its own: bring it
        # up to date first, or a column just shown again is out of reach
        self.view.updateGeometries()
        bar = self.view.horizontalScrollBar()
        # the column in the middle of the table (one wider than the table at
        # its left edge); near either end, as close as the scroll goes
        width = self.view.viewport().width()
        left, size = h.sectionPosition(logical), h.sectionSize(logical)
        target = left if size >= width else left + (size - width) // 2
        bar.setValue(max(bar.minimum(), min(target, bar.maximum())))
        h.flash(logical)
        self.view.setFocus()

    def _hide_column(self, logical):
        self.header.setSectionHidden(logical, True)
        self.header.relayout()
        self._layout_timer.start()

    def _shown_columns(self):
        return self.header.visible_logicals()

    def copy_current_cell(self):
        """Ctrl+C: the selected columns, or the framed cell's value as the
        table shows it."""
        if self.model.selected_cols:
            self.copy_selected_columns()
            return
        index = self.view.currentIndex()
        if not index.isValid():
            self.status.set_status("Click a cell to copy its value", "warning")
            return
        QGuiApplication.clipboard().setText(
            self.model.display_text(index.row(), index.column()))
        name = self.model.fields[index.column()].name()
        self.status.set_status(f"Copied the {name} value to the clipboard",
                               "success")

    def copy_selected_columns(self):
        """Ctrl+C with columns selected: their values for the records shown,
        tab-separated with the field names first (pastes into Excel)."""
        h = self.header
        cols = [h.logicalIndex(v) for v in range(h.count())
                if h.logicalIndex(v) in self.model.selected_cols
                and not h.isSectionHidden(h.logicalIndex(v))]
        if not cols:
            self.status.set_status("Nothing selected to copy", "warning")
            return
        n = len(self.model.fids)
        if n > 100000:
            answer = QMessageBox.question(
                self, "Copy Columns", f"Copy the values of {n:,} rows to the clipboard?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        lines = ["\t".join(self.model.fields[c].name() for c in cols)]
        for r in range(n):
            lines.append("\t".join(
                X.export_value(self.model.raw_value(r, c)).replace("\t", " ")
                .replace("\n", " ") for c in cols))
        QGuiApplication.clipboard().setText("\n".join(lines))
        names = ", ".join(self.model.fields[c].name() for c in cols)
        self.status.set_status(f"Copied {len(cols):,} column(s) ({names}) — {n:,} "
                               f"row(s) — to the clipboard", "success")

    def copy_selected_rows(self):
        sel = self.model.selected
        if not sel:
            self.status.set_status("Nothing selected to copy", "warning")
            return
        rows = sorted(self.model.rows_of(sel))
        if not rows:
            self.status.set_status(
                "The selected features are not among the shown records", "warning")
            return
        if len(rows) > 100000:
            answer = QMessageBox.question(
                self, "Copy Selected Rows",
                f"Copy {len(rows):,} rows to the clipboard?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        cols = self._shown_columns()
        lines = ["\t".join(self.model.fields[c].name() for c in cols)]
        for r in rows:
            lines.append("\t".join(
                X.export_value(self.model.raw_value(r, c)).replace("\t", " ")
                .replace("\n", " ") for c in cols))
        QGuiApplication.clipboard().setText("\n".join(lines))
        self.status.set_status(f"Copied {len(rows):,} row(s) to the clipboard",
                               "success")

    # ====================================================================
    # EXPORT
    # ====================================================================

    def export(self, fmt):
        layer = self.layer
        if layer is None or not self._has_result:
            return
        n = len(self.model.fids)
        if n == 0:
            QMessageBox.information(self, "Export", "There are no records to export.")
            return
        if fmt == "xlsx" and n > X.XLSX_MAX_ROWS:
            QMessageBox.warning(
                self, "Export", f"{n:,} records exceed the Excel limit of "
                f"{X.XLSX_MAX_ROWS:,} rows. Use CSV instead.")
            return
        ext = ".xlsx" if fmt == "xlsx" else ".csv"
        flt = "Excel workbook (*.xlsx)" if fmt == "xlsx" else "CSV (*.csv)"
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_"
                       for ch in layer.name()) or "records"
        path, _sel = QFileDialog.getSaveFileName(
            self, "Export filtered records", f"{safe}_filtered{ext}", flt)
        if not path:
            return
        if not path.lower().endswith(ext):
            path += ext
        cols = self._shown_columns()
        header = [self.model.fields[c].name() for c in cols]
        fids = self.model.fids           # compact; replaced, never changed in place
        with self._unfiltered():
            source = QgsVectorLayerFeatureSource(layer)
        meta = {
            "Layer": layer.name(),
            "Source": layer.publicSource(),
            "Scope": self.scope_description(),
            "Filter expression": self._expr or "(none)",
            "Records exported": f"{n:,}",
            "Columns": ", ".join(header),
        }

        def rows(job):
            step = 2000
            for start in range(0, len(fids), step):
                job.check()
                job.report(100.0 * start / len(fids))
                chunk = list(fids[start:start + step])
                req = QgsFeatureRequest().setFilterFids(chunk)
                req.setFlags(NO_GEOMETRY)
                req.setSubsetOfAttributes(cols)
                got = {f.id(): f for f in source.getFeatures(req)}
                for fid in chunk:
                    feat = got.get(fid)
                    if feat is None:
                        continue
                    yield [feat.attribute(c) for c in cols]

        def work(job):
            if fmt == "xlsx":
                return X.write_xlsx(path, layer.name(), header, rows(job), meta)
            return X.write_csv(path, header, rows(job), meta)

        def done(job):
            if self._closing:
                return
            self.status.set_busy(False)
            if job.error:
                QgsMessageLog.logMessage(f"Export failed:\n{job.error}", LOG_TAG)
                last = job.error.strip().splitlines()[-1]
                self.status.set_status(f"Export failed: {last}", "error")
                QMessageBox.critical(self, "Export failed", last)
            elif job.cancelled:
                self.status.set_status("Export cancelled", "warning")
            else:
                extra = " (scope saved alongside)" if fmt == "csv" else ""
                self.status.set_status(
                    f"Exported {job.result:,} records to {path}{extra}", "success")

        self.status.set_status(f"Exporting {n:,} records…", "busy")
        self.status.set_busy(True)
        self.runner.start(f"Attribute Explorer: export {layer.name()}", work,
                          done, tag="export", flags=TASK_VISIBLE)

    # ====================================================================
    # PROFILE DETAILS / VALUE LISTS / PIVOT
    # ====================================================================

    def _show_profile_details(self, logical):
        prof = self.profiles.get(logical)
        if prof is None:
            self._compute_missing_profiles()
            return
        fld = self.model.fields[logical]
        kind = self.model.kinds[logical]
        meta = {"Layer": self.layer.name(),
                "Field": f"{fld.name()} ({F.KIND_LABELS.get(kind, fld.typeName())})",
                "Statistics for": self.scope_name(),
                "Active filters": "; ".join(getattr(self, "_filters_text", [])) or "None"}
        if self.expr_filter:
            meta["Expression filter"] = self.expr_filter
        meta["Records in scope"] = prof.count
        pop = ProfileDetails(logical, fld.name(), kind, prof,
                             self.scope_description(), self.theme, self.metrics,
                             self, meta, self.model.shown.get(logical))
        pop.setStyleSheet(pop.styleSheet() + stylesheet(self.theme, self.metrics))
        pop.fit()
        pop.filterRequested.connect(self._on_details_filter)
        pop.chartRequested.connect(
            lambda p=pop: (p.close(), self.visualize_statistics(logical)))
        pop.exportRequested.connect(
            lambda fmt, p=pop: self._start_stats_export(logical, fmt, p))
        card = self.header.cards[logical]
        pos = card.mapToGlobal(card.rect().bottomLeft())
        pop.adjustSize()
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            pos.setX(max(avail.left(), min(pos.x(), avail.right() - pop.width())))
            pos.setY(max(avail.top(), min(pos.y(), avail.bottom() - pop.height())))
        pop.move(pos)
        pop.show()

    def _start_stats_export(self, logical, fmt, pop):
        """The popup closes while the save dialog is open; it opens again
        afterwards, so the other file can be saved too."""
        data = pop.data()
        pop.close()
        QTimer.singleShot(0, lambda: self._export_stats(logical, fmt, data))

    def _export_stats(self, logical, fmt, data):
        if self._closing or self.layer is None:
            return
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_"
                       for ch in f"{self.layer.name()}_{data['name']}") or "statistics"
        name, flt, title = {
            "xlsx": (f"{safe}_statistics.xlsx", "Excel workbook (*.xlsx)", "Excel workbook"),
            "summary": (f"{safe}_summary.csv", "CSV (*.csv)", "summary"),
            "distribution": (f"{safe}_distribution.csv", "CSV (*.csv)", "distribution"),
        }[fmt]
        path, _sel = QFileDialog.getSaveFileName(
            self, f"Export statistics of {data['name']}", name, flt)
        if path:
            ext = ".xlsx" if fmt == "xlsx" else ".csv"
            if not path.lower().endswith(ext):
                path += ext
            try:
                if fmt == "xlsx":
                    X.write_stats_xlsx(path, data["meta"], data["summary"], data["dist"])
                elif fmt == "summary":
                    X.write_csv(path, ST.SUMMARY_HEADER,
                                [(k, v, s) for k, v, s, _t in data["summary"]])
                else:
                    X.write_csv(path, data["dist"].header, data["dist"].rows)
            except Exception as exc:        # disk full, file open in Excel ...
                self.status.set_status(f"Statistics export failed: {exc}", "error")
                QMessageBox.critical(self, "Export failed", str(exc))
            else:
                self.status.set_status(
                    f"Statistics of {data['name']} ({title}) exported to {path}", "success")
        if logical in self.profiles and logical in self.header.cards:
            self._show_profile_details(logical)

    def _on_details_filter(self, logical, text):
        cell = self.header.cells[logical]
        cell.set_filter(FL.ColumnFilter(cell.name, cell.kind, "in", values=[text]))
        self.refresh()

    def _values_for(self, logical):
        layer = self.layer
        if layer is None:
            return []
        kind = self.model.kinds[logical]
        prof = self.profiles.get(logical)
        counts = dict(prof.frequencies) if prof is not None and (
            kind in (F.TEXT, F.OTHER) or prof.frequencies) else {}
        shown = self.model.shown.get(logical)
        try:
            with self._unfiltered():
                raw = layer.uniqueValues(logical, VALUE_LIST_LIMIT)
        except Exception:
            raw = set()
        values = sorted((v for v in raw if not F.is_null(v)), key=F.sort_key)
        entries = [(None, F.NULL_TEXT, prof.missing if prof is not None else None)]
        fld = self.model.fields[logical]
        if shown is not None and shown.by_name:        # in the order of the names
            values.sort(key=lambda v: CP.name_key(shown.text, v))
        for v in values:
            try:
                text = shown.text(v) if shown is not None else fld.displayString(v)
            except Exception:
                text = F.display_value(v)
            entries.append((v, text if text != "" else "(empty string)",
                            counts.get(v) if counts else None))
        return entries

    def _open_pivot(self):
        if self.layer is None or not self._has_result:
            return
        self.openPivotRequested.emit(self.layer, self.current_scope())

    def _fill_plot_menu(self):
        """The Data Plot button's menu: the plot types, then Open Data Plot."""
        menu = self.plot_btn.menu()
        if menu is None or menu.actions():
            return
        try:
            from .plot_view import fill_type_menu
        except Exception as exc:                 # noqa: BLE001  (the explorer goes on)
            QgsMessageLog.logMessage(f"Data Plot could not be loaded:\n{exc}", LOG_TAG)
            menu.addAction("Data Plot could not be loaded").setEnabled(False)
            return
        fill_type_menu(menu, self._open_plot)
        menu.addSeparator()
        menu.addAction(icons.tool(icons.PLOT), "Open Data Plot").triggered.connect(
            lambda: self._open_plot(""))

    def _open_plot(self, ptype):
        """Data Plot on this layer, with the records of this table (and a
        new plot of *ptype*, unless it is "")."""
        if self.layer is not None:
            self.openPlotRequested.emit(self.layer, ptype)

    def _wire_table(self, view):
        """The table's (and the frozen strip's) clicks and keys."""
        view.pressed.connect(lambda *_: self.select_columns(set()))
        view.escapePressed.connect(lambda: self.select_columns(set()))
        view.rowActivated.connect(self._zoom_to_row)
        view.selectAllRequested.connect(self.select_layer_all)   # Ctrl+A, as in QGIS
        view.copyCellRequested.connect(self.copy_current_cell)
        view.copyRowsRequested.connect(self.copy_selected_rows)
        view.toggleRequested.connect(
            lambda r: self._on_row_pressed(r, Qt.KeyboardModifier.ControlModifier))
        view.contextRequested.connect(self._context_menu)

    def table_views(self):
        """The table, the frozen strip (when columns are frozen) and the
        Transposed View (once shown)."""
        frozen = getattr(self, "frozen", None)
        transposed = getattr(self, "_transposed", None)
        return [self.view] + ([frozen.view] if frozen is not None else []) \
            + ([transposed] if transposed is not None else [])

    def _transposed_view(self):
        """The Transposed View, made the first time it is shown; it reports
        the table's record and field numbers, so it is wired as the table."""
        if self._transposed is None:
            from .explorer_transposed import TransposedView
            view = TransposedView(self)
            self.pages.addWidget(view)
            self._wire_table(view)
            view.editKeyRequested.connect(self._on_edit_key)
            view.editorClosed.connect(self._apply_pending_scan)
            view.records.rowPressed.connect(self._on_tick_pressed)
            view.records.rowDragged.connect(self._on_row_dragged)
            view.set_editing(self.edit.editing)
            self._transposed = view
        return self._transposed

    def cell_editing(self):
        """A cell editor is open (in the table or the frozen strip)."""
        return any(v.state() == QAbstractItemView.State.EditingState
                   for v in self.table_views())

    def visualize_statistics(self, logical=None):
        """Open (or raise) the chart window on column *logical*."""
        if self.layer is None:
            return None
        from .explorer_chart import open_chart
        return open_chart(self, logical)

    def _chart_current_column(self):
        """Visualize Statistics button: the selected column (the leftmost
        when several), else the current cell's column, else the first one
        shown."""
        header = self.view.horizontalHeader()
        shown = self._shown_columns()
        picked = [i for i in self.model.selected_cols if not header.isSectionHidden(i)]
        if picked:
            logical = min(picked, key=header.visualIndex)
        elif self.view.currentIndex().isValid():
            logical = self.view.currentIndex().column()
        elif shown:
            logical = min(shown, key=header.visualIndex)
        else:
            logical = 0
        self.visualize_statistics(logical)

    def chart_spec(self, selected_only=False):
        """A fresh scan of the current scope for the chart window
        (*selected_only*: only its records selected on the layer)."""
        spec = self._spec
        if spec is None or self.layer is None:
            return None
        restrict = spec.restrict
        if selected_only:
            sel = set(self.model.selected)
            restrict = sel if restrict is None else (restrict & sel)
        with self._unfiltered():
            return ScanSpec(self.layer, spec.expression, restrict, spec.rect)

    def current_scope(self):
        """Scope hand-over for the Pivot Table (a snapshot of the ids)."""
        n = len(self.model.fids)
        return {"kind": "explorer", "fids": self.model.fids,
                "label": f"Explorer filtered records ({n:,})",
                "description": self.scope_description(),
                "explorer": self, "version": self.scope_version}
