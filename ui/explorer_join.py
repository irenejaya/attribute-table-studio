# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""
Join Table (Attribute Explorer): add a QGIS layer join, as Layer
Properties › Joins does, from one window.

- The join layer is picked in the box, or a file (CSV, Excel, GeoPackage,
  shapefile) is dropped on the window from the file manager; a file becomes
  a layer of the project when the join is added.
- The two match fields are guessed (a field name both layers share); the
  window counts in the background how many records will match, with the
  same rules as QGIS (core/joins.py).
- The fields to add and the names already in the layer (QGIS leaves those
  out) are shown before the join is made.  The name prefix is QGIS's default
  (the join layer's name and _) unless *Custom field name prefix* is ticked,
  as in QGIS's own Add Vector Join window.
- The join layer box searches the layers and their Layers panel groups;
  the button beside it uses the layer selected in the Layers panel.
- The joins already on the layer are listed, each with Remove.  As in
  Layer Properties › Joins, nothing changes until OK: OK removes the joins
  marked (each can be kept again with Undo) and adds the new join, if a
  join layer is chosen; Cancel leaves the layer as it was.
"""

import os
import time

from qgis.PyQt.QtCore import QMimeData, QSize, Qt, QTimer, QUrl, QUrlQuery
from qgis.PyQt.QtGui import QFont
from qgis.PyQt.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMenu, QVBoxLayout, QWidget,
)
from qgis.core import (
    Qgis, QgsFields, QgsMimeDataUtils, QgsProject, QgsProviderRegistry,
    QgsVectorLayer, QgsVectorLayerFeatureSource, QgsVectorLayerJoinInfo,
)
from qgis.gui import QgsCollapsibleGroupBox

from ..core import fields as F
from ..core import joins as J
from ..core.compat import VECTOR_LAYER_FILTER
from ..core.jobs import JobRunner
from . import icons
from . import widgets as W
from .explorer_dialogs import _Dialog

_VECTOR = Qgis.LayerType.Vector


# ----------------------------------------------------------------------------
# Layers from a drop
# ----------------------------------------------------------------------------

def _same_source(layer, provider, uri):
    return layer.providerType() == provider and layer.source() == uri


def _project_layer(provider, uri):
    for layer in QgsProject.instance().mapLayers().values():
        if layer.type() == _VECTOR and _same_source(layer, provider, uri):
            return layer
    return None


def file_choices(path):
    """[(name, uri, provider)] of the tables in a file (a CSV is read with
    its column types detected)."""
    base = os.path.splitext(os.path.basename(path))[0]
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".tsv"):
        url = QUrl.fromLocalFile(path)
        query = QUrlQuery()
        query.addQueryItem("type", "csv")
        if ext == ".tsv":
            query.addQueryItem("delimiter", "\\t")
        query.addQueryItem("detectTypes", "yes")
        query.addQueryItem("geomType", "none")
        url.setQuery(query)
        return [(base, url.toString(), "delimitedtext")]
    out, seen = [], set()
    for d in QgsProviderRegistry.instance().querySublayers(path):
        if d.type() != _VECTOR or (d.providerKey(), d.uri()) in seen:
            continue
        seen.add((d.providerKey(), d.uri()))
        out.append((d.name() or base, d.uri(), d.providerKey()))
    return out


def mime_choices(mime):
    """What a drop offers: [(name, uri, provider, project layer or None)]."""
    out = []
    if QgsMimeDataUtils.isUriList(mime):
        for uri in QgsMimeDataUtils.decodeUriList(mime):
            if uri.layerType != "vector":
                continue
            layer = uri.mapLayer() if uri.layerId else None
            if layer is None:
                layer = _project_layer(uri.providerKey, uri.uri)
            out.append((uri.name, uri.uri, uri.providerKey, layer))
    elif mime.hasUrls():
        for url in mime.urls():
            if url.isLocalFile() and os.path.isfile(url.toLocalFile()):
                for name, uri, provider in file_choices(url.toLocalFile()):
                    out.append((name, uri, provider, _project_layer(provider, uri)))
    return out


# ----------------------------------------------------------------------------
# The window
# ----------------------------------------------------------------------------

class JoinTableDialog(_Dialog):
    """Add a layer join to the panel's layer; list and remove its joins."""

    def __init__(self, panel):
        self.layer = panel.layer
        super().__init__(panel, f"Join Table — {self.layer.name()}", icons.JOIN)
        m, t = self.metrics, self.theme
        self.runner = JobRunner(self)
        self.counts = None               # the last match count (core/joins)
        self._pending = []               # layers from files, not in the project
        self._removing = []              # join layer ids to remove with OK
        self._count_timer = QTimer(self)
        self._count_timer.setSingleShot(True)
        self._count_timer.setInterval(200)
        self._count_timer.timeout.connect(self._count_matches)
        self.setAcceptDrops(True)
        self.setMinimumWidth(560)
        self.setStyleSheet(self.styleSheet() + f"""
            QLabel#gtsJoinProblem {{ color: {t.danger}; }}
            QLabel#gtsJoinClash {{ color: {t.warning}; }}
        """)

        # ---- join layer (a file dropped from the file manager works too) ----
        pick = QHBoxLayout()
        pick.setSpacing(m.gap)
        pick.addWidget(W.label("Join layer", "title"))
        self.layer_combo = W.SearchLayerCombo(m, t)
        self.layer_combo.setFilters(VECTOR_LAYER_FILTER)
        self.layer_combo.setExceptedLayerList([self.layer])
        self.layer_combo.setAllowEmptyLayer(True, "Choose a layer or table")
        self.layer_combo.setLayer(None)
        pick.addWidget(self.layer_combo, 1)
        # the layer selected in the Layers panel, as the Explorer's Layer box
        self.active_btn = W.square_button(m, icons.native(icons.REFRESH),
                                          "Use active layer")
        pick.addWidget(self.active_btn)
        self.lay.addLayout(pick)
        self.drop_problem = QLabel("")
        self.drop_problem.setObjectName("gtsJoinProblem")
        self.drop_problem.setWordWrap(True)
        self.drop_problem.setVisible(False)
        self.lay.addWidget(self.drop_problem)

        # ---- field match ----
        self.lay.addWidget(W.section_header("Field match"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(m.gap)
        grid.setVerticalSpacing(4)
        self.target_caption = W.ElideLabel(self.layer.name())
        self.target_caption.setObjectName("gtsDim")
        self.join_caption = W.ElideLabel("Join layer")
        self.join_caption.setObjectName("gtsDim")
        self.target_combo = W.FieldCombo(m, t)
        self.target_combo.set_fields(self.layer.fields())
        self.join_combo = W.FieldCombo(m, t)
        equals = QLabel("=")
        equals.setAlignment(Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(self.target_caption, 0, 0)
        grid.addWidget(self.join_caption, 0, 2)
        grid.addWidget(self.target_combo, 1, 0)
        grid.addWidget(equals, 1, 1)
        grid.addWidget(self.join_combo, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(2, 1)
        self.lay.addLayout(grid)
        self.match_box = QFrame()
        self.match_box.setObjectName("gtsStatus")
        mb = QVBoxLayout(self.match_box)
        mb.setContentsMargins(10, 5, 8, 5)
        mb.setSpacing(2)
        self.match_head = QLabel("")
        self.match_head.setObjectName("gtsTitle")
        self.match_detail = QLabel("")
        self.match_detail.setObjectName("gtsDim")
        self.match_detail.setWordWrap(True)
        mb.addWidget(self.match_head)
        mb.addWidget(self.match_detail)
        self.lay.addWidget(self.match_box)

        # ---- fields to add ----
        head = QHBoxLayout()
        head.setSpacing(m.gap)
        head.addWidget(W.section_header("Fields to add"), 1)
        # filter box (as in the Columns window), then All / None for the
        # fields shown
        self.field_search = QLineEdit()
        self.field_search.setPlaceholderText("Search / Filter fields")
        self.field_search.setClearButtonEnabled(True)
        self.field_search.setFixedHeight(m.control_h)
        self.field_search.setFixedWidth(180)
        head.addWidget(self.field_search)
        self.all_link = W.flat_link(m, "All", "Tick every field shown")
        self.none_link = W.flat_link(m, "None", "Untick every field shown")
        head.addWidget(self.all_link)
        head.addWidget(self.none_link)
        self.lay.addLayout(head)
        self.field_list = QListWidget()
        self.field_list.setIconSize(QSize(m.icon, m.icon))
        self.field_list.setMinimumHeight(120)
        self.lay.addWidget(self.field_list, 1)
        # QGIS's own box: unticked, the prefix is QGIS's default (greyed);
        # ticking it opens it and the prefix can be changed
        self.prefix_group = QgsCollapsibleGroupBox("Custom field name prefix")
        self.prefix_group.setCheckable(True)
        self.prefix_group.setChecked(False)
        self.prefix_group.setCollapsed(True)
        # just the prefix box, across the window, as in QGIS's own Joins dialog
        prefix_col = QVBoxLayout(self.prefix_group)
        self.prefix_edit = QLineEdit()
        self.prefix_edit.setFixedHeight(m.control_h)
        self.prefix_edit.setToolTip("Put before the name of every joined field "
                                    "(empty: the names as they are)")
        prefix_col.addWidget(self.prefix_edit)
        self.lay.addWidget(self.prefix_group)
        self.clash_label = QLabel("")
        self.clash_label.setObjectName("gtsJoinClash")
        self.clash_label.setWordWrap(True)
        self.clash_label.setVisible(False)
        self.lay.addWidget(self.clash_label)

        # ---- joins already on the layer ----
        self.lay.addWidget(W.section_header("Joins on this layer"))
        self.joins_box = QWidget()
        self.joins_layout = QVBoxLayout(self.joins_box)
        self.joins_layout.setContentsMargins(0, 0, 0, 0)
        self.joins_layout.setSpacing(4)
        self.lay.addWidget(self.joins_box)

        # ---- buttons ----
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_btn = W.button(m, "Cancel", None, "Close without changing the layer")
        self.ok_btn = W.button(m, "OK")
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.ok_btn)
        self.lay.addLayout(buttons)
        # OK looks like Cancel: same style, same size (measured styled)
        for btn in (self.cancel_btn, self.ok_btn):
            btn.ensurePolished()
        width = max(self.cancel_btn.sizeHint().width(), self.ok_btn.sizeHint().width())
        for btn in (self.cancel_btn, self.ok_btn):
            btn.setMinimumWidth(width)

        self.layer_combo.layerChanged.connect(self._on_join_layer)
        self.target_combo.currentIndexChanged.connect(self._on_match_fields)
        self.join_combo.currentIndexChanged.connect(self._on_join_field)
        self.field_list.itemChanged.connect(lambda *_: self._update_names())
        self.field_search.textChanged.connect(lambda *_: self._filter_fields())
        self.all_link.clicked.connect(lambda: self._tick_all(True))
        self.none_link.clicked.connect(lambda: self._tick_all(False))
        self.prefix_edit.textEdited.connect(lambda *_: self._update_names())
        self.prefix_group.toggled.connect(self._on_custom_prefix)
        self.cancel_btn.clicked.connect(self.reject)
        self.ok_btn.clicked.connect(lambda: self.apply())
        self.active_btn.clicked.connect(self.use_active_layer)
        self._iface = getattr(panel, "iface", None)
        if self._iface is not None:
            self._iface.currentLayerChanged.connect(self._update_active_btn)

        self._fill_joins()
        self._on_join_layer(None)

    # ------------------------------------------------------------------
    # join layer
    # ------------------------------------------------------------------
    def join_layer(self):
        return self.layer_combo.currentLayer()

    def _on_join_layer(self, _layer=None):
        layer = self.join_layer()
        self.join_caption.setText(layer.name() if layer else "Join layer")
        self.join_combo.set_fields(layer.fields() if layer else QgsFields(),
                                   keep=False)
        if layer is not None:
            target, join = J.default_match(self._staying_fields(), layer.fields())
            if target:
                self.target_combo.set_current_name(target)
            if join:
                self.join_combo.set_current_name(join)
            if not self.prefix_group.isChecked():
                self.prefix_edit.setText(J.default_prefix(layer.name()))
        self._fill_fields()
        self._on_match_fields()
        self._update_active_btn()

    def use_active_layer(self):
        """The button beside Join layer: the layer selected in the Layers
        panel, as if picked in the box."""
        layer = self._iface.activeLayer() if self._iface is not None else None
        if isinstance(layer, QgsVectorLayer) and layer.id() != self.layer.id():
            self.layer_combo.setLayer(layer)

    def _update_active_btn(self, *_args):
        """Greyed out, saying why, when there is nothing to use."""
        layer = self._iface.activeLayer() if self._iface is not None else None
        if layer is None:
            why = "Select a layer in the Layers panel first"
        elif not isinstance(layer, QgsVectorLayer):
            why = f"'{layer.name()}' is not a vector layer or table"
        elif layer.id() == self.layer.id():
            why = f"'{layer.name()}' is this layer: a layer cannot be joined to itself"
        elif layer is self.join_layer():
            why = f"'{layer.name()}' is already the join layer"
        else:
            why = None
        self.active_btn.setEnabled(why is None)
        self.active_btn.setToolTip(
            "Use active layer\n" + (why or f"Join '{layer.name()}', the layer "
                                     "selected in the Layers panel"))

    def set_join_layer(self, layer):
        """Use *layer* (a project layer, or one opened from a file)."""
        if QgsProject.instance().mapLayer(layer.id()) is None \
                and layer not in self._pending:
            self._pending.append(layer)
            self.layer_combo.setAdditionalLayers(self._pending)
        self.drop_problem.setVisible(False)
        self.layer_combo.setLayer(layer)

    def _open(self, name, uri, provider):
        layer = QgsVectorLayer(uri, name, provider)
        if not layer.isValid():
            self._problem(f"Could not open {name} as a table")
            return None
        return layer

    def _problem(self, text):
        self.drop_problem.setText(text)
        self.drop_problem.setVisible(True)

    def accept_mime(self, mime, pos=None):
        """Take the join layer from dropped data; with several tables (a
        GeoPackage or a workbook) a menu asks which one."""
        choices = [c for c in mime_choices(mime)
                   if c[3] is None or c[3].id() != self.layer.id()]
        if not choices:
            self._problem("Drop a vector layer, a table or a file such as CSV, "
                          "Excel, GeoPackage or shapefile (this layer itself "
                          "cannot be joined to itself)")
            return None
        choice = choices[0]
        if len(choices) > 1:
            menu = QMenu(self)
            for c in choices:
                menu.addAction(c[0]).setData(c)
            act = menu.exec(self.mapToGlobal(pos) if pos is not None
                            else self.layer_combo.mapToGlobal(self.layer_combo.rect().bottomLeft()))
            if act is None:
                return None
            choice = act.data()
        name, uri, provider, layer = choice
        if layer is None:
            layer = self._open(name, uri, provider)
            if layer is None:
                return None
        self.set_join_layer(layer)
        return layer

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if QgsMimeDataUtils.isUriList(mime) or mime.hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        event.acceptProposedAction()

    def dropEvent(self, event):
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        event.acceptProposedAction()
        # the menu (several tables) must not open inside the drop itself
        mime = event.mimeData()
        data = QMimeData()
        for fmt in mime.formats():
            data.setData(fmt, mime.data(fmt))
        if mime.hasUrls():
            data.setUrls(mime.urls())
        QTimer.singleShot(0, lambda: self.accept_mime(data, pos))

    # ------------------------------------------------------------------
    # match fields and preview
    # ------------------------------------------------------------------
    def _on_join_field(self, *_args):
        self._fill_fields()
        self._on_match_fields()

    def _on_match_fields(self, *_args):
        self.counts = None
        self.runner.new_generation()
        layer = self.join_layer()
        target, join = self.target_combo.current_name(), self.join_combo.current_name()
        if layer is None:
            self._show_match("Choose the layer or table to join", "", "info")
        elif not target or not join:
            self._show_match("Choose the fields to match", "", "warning")
        else:
            self._show_match("Counting the records that match…", "", "busy")
            self._count_timer.start()
        self._update_names()

    def _count_matches(self):
        layer = self.join_layer()
        target, join = self.target_combo.current_name(), self.join_combo.current_name()
        if layer is None or not target or not join:
            return
        t_idx = self.layer.fields().indexFromName(target)
        j_idx = layer.fields().indexFromName(join)
        if t_idx < 0 or j_idx < 0:
            return
        t_src = QgsVectorLayerFeatureSource(self.layer)
        j_src = QgsVectorLayerFeatureSource(layer)
        kinds = (F.field_kind(self.layer.fields().at(t_idx)),
                 F.field_kind(layer.fields().at(j_idx)))

        def run(job):
            return J.match_counts(t_src, t_idx, j_src, j_idx, job)

        def done(job):
            if not self.runner.is_current(job):
                return
            if job.error:
                last = job.error.strip().splitlines()[-1]
                self._show_match("Could not count the matches", last, "error")
                return
            self.counts = job.result
            head, detail, level = J.summary(job.result)
            if kinds[0] != kinds[1]:
                note = (f"{F.KIND_LABELS[kinds[0]]} = {F.KIND_LABELS[kinds[1]]}: "
                        "compared as text, as QGIS does")
                detail = f"{detail} · {note}" if detail else note
            self._show_match(head, detail, level)
            self._update_join_btn()

        self.runner.start("Counting join matches", run, done)

    def _show_match(self, head, detail, level):
        self.match_head.setText(head)
        self.match_detail.setText(detail)
        self.match_detail.setVisible(bool(detail))
        self.match_box.setProperty("level", level)
        self.match_box.style().unpolish(self.match_box)
        self.match_box.style().polish(self.match_box)

    # ------------------------------------------------------------------
    # fields to add
    # ------------------------------------------------------------------
    def _fill_fields(self):
        previous = {it.data(Qt.ItemDataRole.UserRole): it.checkState()
                    for it in self._field_items()}
        self.field_list.blockSignals(True)
        self.field_list.clear()
        layer = self.join_layer()
        join = self.join_combo.current_name()
        if layer is None:
            hint = QListWidgetItem("The fields of the layer to join appear here")
            hint.setFlags(Qt.ItemFlag.NoItemFlags)
            self.field_list.addItem(hint)
        else:
            for fld in layer.fields():
                if fld.name() == join:
                    continue             # QGIS never adds the join field
                item = QListWidgetItem(icons.field(F.field_kind(fld), self.theme),
                                       fld.name())
                item.setData(Qt.ItemDataRole.UserRole, fld.name())
                item.setToolTip(W.field_tooltip(fld))
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                # none ticked at first: the fields to add are picked
                item.setCheckState(previous.get(fld.name(), Qt.CheckState.Unchecked))
                self.field_list.addItem(item)
        self.field_list.blockSignals(False)
        self._filter_fields()
        self._update_names()

    def _filter_fields(self):
        """Show only the fields whose name (or alias) contains the filter
        text, letter case ignored."""
        text = self.field_search.text().strip().lower()
        layer = self.join_layer()
        fields = layer.fields() if layer is not None else QgsFields()
        for item in self._field_items():
            name = item.data(Qt.ItemDataRole.UserRole)
            idx = fields.indexFromName(name)
            alias = fields.at(idx).alias() if idx >= 0 else ""
            item.setHidden(bool(text) and text not in name.lower()
                           and text not in (alias or "").lower())

    def _field_items(self):
        items = (self.field_list.item(i) for i in range(self.field_list.count()))
        return [it for it in items if it.data(Qt.ItemDataRole.UserRole)]

    def chosen_fields(self):
        return [it.data(Qt.ItemDataRole.UserRole) for it in self._field_items()
                if it.checkState() == Qt.CheckState.Checked]

    def _tick_all(self, on):
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        self.field_list.blockSignals(True)
        for item in self._field_items():
            if not item.isHidden():      # with a filter: the fields shown
                item.setCheckState(state)
        self.field_list.blockSignals(False)
        self._update_names()

    def _on_custom_prefix(self, checked):
        layer = self.join_layer()
        if checked:
            self.prefix_group.setCollapsed(False)
            self.prefix_edit.setFocus()
            self.prefix_edit.selectAll()
        elif layer is not None:
            self.prefix_edit.setText(J.default_prefix(layer.name()))
        self._update_names()

    def custom_prefix(self):
        return self.prefix_group.isChecked()

    def prefix(self):
        """The prefix the joined fields get: the custom one when ticked,
        otherwise QGIS's default (the join layer's name and _)."""
        if self.custom_prefix():
            return self.prefix_edit.text()
        layer = self.join_layer()
        return J.default_prefix(layer.name()) if layer is not None else ""

    def _staying_fields(self):
        """The layer's fields once the joins marked for removal are gone:
        a new join is matched and checked against these."""
        fields = self.layer.fields()
        if not self._removing:
            return fields
        buffer = self.layer.joinBuffer()
        out = QgsFields()
        for i in range(fields.count()):
            info = buffer.joinForFieldIndex(i, fields)[0]
            if info is None or info.joinLayerId() not in self._removing:
                out.append(fields.at(i))
        return out

    def _update_names(self):
        clash = J.clashes(self._staying_fields(), self.chosen_fields(), self.prefix())
        if clash:
            self.clash_label.setText(
                f"Already in this layer, so QGIS leaves {'it' if len(clash) == 1 else 'them'} "
                f"out: {', '.join(clash)}. Change the prefix to add "
                f"{'it' if len(clash) == 1 else 'them'}.")
        self.clash_label.setVisible(bool(clash))
        self._update_join_btn()

    def _update_join_btn(self):
        """OK applies what the window holds: the joins marked for removal
        and the new join.  With a join layer chosen, the join must be
        complete (the tooltip says what is missing)."""
        layer = self.join_layer()
        chosen = self.chosen_fields()
        clash = set(J.clashes(self._staying_fields(), chosen, self.prefix()))
        removing = len(self._removing)
        if layer is None:
            why = ""
        elif not self.target_combo.current_name() or not self.join_combo.current_name():
            why = "Choose the fields to match"
        elif not chosen:
            why = "Tick at least one field to add"
        elif len(clash) == len(chosen):
            why = "Every field to add already exists in this layer: change the prefix"
        else:
            why = ""
        if why and removing:
            why += ("\n(or set Join layer to No layer to only remove the "
                    f"join{'s' if removing > 1 else ''} marked)")
        if why:
            tip = why
        elif layer is not None:
            tip = "Add the join" + (" and remove the joins marked" if removing else "")
        elif removing:
            tip = f"Remove the join{'s' if removing > 1 else ''} marked and close"
        else:
            tip = "Close (nothing to change)"
        self.ok_btn.setEnabled(not why)
        self.ok_btn.setToolTip(tip)

    # ------------------------------------------------------------------
    # adding and removing joins
    # ------------------------------------------------------------------
    def apply(self):
        """OK: remove the joins marked, then add the new join (when a join
        layer is chosen), then close.  False (the window stays) when OK is
        greyed out or QGIS refuses the new join."""
        if not self.ok_btn.isEnabled():
            return False
        removed = []
        for lid in self._removing:
            info = next((j for j in self.layer.vectorJoins()
                         if j.joinLayerId() == lid), None)
            name = self._join_text(info)[0] if info is not None else lid
            if self.layer.removeJoin(lid):
                removed.append(name)
        self._removing = []
        notes = [f"Removed the join to {', '.join(removed)}"] if removed else []
        layer = self.join_layer()
        if layer is not None:
            joined = self._add_join(layer)
            if joined is None:           # refused: the window stays, as it is now
                if removed:
                    self.layer.triggerRepaint()
                    self._tell(notes[0])
                self._fill_joins()
                self.target_combo.set_fields(self.layer.fields())
                self._update_names()
                return False
            notes.insert(0, joined)
        if removed or layer is not None:
            self.layer.triggerRepaint()
        if notes:
            self._tell(" · ".join(notes))
        self.accept()
        return True

    def _add_join(self, layer):
        """Add the join to *layer*; its status text, or None when QGIS
        refuses it."""
        if layer in self._pending:
            QgsProject.instance().addMapLayer(layer)
            self._pending.remove(layer)
        info = QgsVectorLayerJoinInfo()
        info.setJoinLayer(layer)
        info.setJoinFieldName(self.join_combo.current_name())
        info.setTargetFieldName(self.target_combo.current_name())
        info.setUsingMemoryCache(True)
        # unticked: no prefix stored, so QGIS uses its default (as its own
        # window does) and follows a renamed join layer
        info.setPrefix(self.prefix_edit.text() if self.custom_prefix() else None)
        chosen = self.chosen_fields()
        if len(chosen) < len(self._field_items()):
            info.setJoinFieldNamesSubset(chosen)
        before = {f.name() for f in self.layer.fields()}
        if not self.layer.addJoin(info):
            self._problem(f"QGIS could not join {layer.name()} to this layer "
                          f"(a layer cannot be joined in a circle)")
            return None
        added = [f.name() for f in self.layer.fields() if f.name() not in before]
        match = ""
        if self.counts:
            head, _detail, _level = J.summary(self.counts)
            match = f" — {head}"
        return f"Joined {layer.name()}: {len(added):,} field(s) added{match}"

    def _tell(self, text):
        # kept in the status bar through the refresh the new fields cause
        self.panel._status_note = (time.monotonic() + 8, text)
        self.panel.status.set_status(text, "success")

    def _join_text(self, info):
        layer = info.joinLayer()
        name = layer.name() if layer is not None else info.joinLayerId()
        subset = info.joinFieldNamesSubset()
        fields = (f"{len(subset)} field(s)" if subset is not None else "all fields")
        prefix = info.prefix()
        extra = f" · prefix {prefix}" if prefix else ""
        return name, f"{info.targetFieldName()} = {info.joinFieldName()} · {fields}{extra}"

    def _fill_joins(self):
        while self.joins_layout.count():
            item = self.joins_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        joins = list(self.layer.vectorJoins())
        if not joins:
            self.joins_layout.addWidget(W.label("No joins yet", "dim"))
            return
        for info in joins:
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(self.metrics.gap)
            mark = QLabel()
            mark.setPixmap(icons.native(icons.JOIN).pixmap(QSize(self.metrics.icon,
                                                                 self.metrics.icon)))
            rl.addWidget(mark)
            name, detail = self._join_text(info)
            lid = info.joinLayerId()
            marked = lid in self._removing
            title = W.label(name, "dim" if marked else "title")
            rl.addWidget(title)
            text = W.ElideLabel("Removed when you press OK" if marked else detail)
            text.setObjectName("gtsDim")
            rl.addWidget(text, 1)
            if marked:
                font = QFont(title.font())
                font.setStrikeOut(True)
                title.setFont(font)
                mark.setEnabled(False)
                keep = W.flat_link(self.metrics, "Undo", f"Keep the join to {name}")
                keep.clicked.connect(lambda _c=False, j=lid: self.keep_join(j))
                rl.addWidget(keep)
            else:
                remove = W.square_button(self.metrics, icons.native(icons.DELETE),
                                         f"Remove the join to {name} "
                                         "(when you press OK)")
                remove.clicked.connect(lambda _c=False, j=lid, n=name:
                                       self.remove_join(j, n))
                rl.addWidget(remove)
            self.joins_layout.addWidget(row)

    def remove_join(self, join_layer_id, name=""):
        """Mark a join for removal: it goes when OK is pressed."""
        if join_layer_id not in self._removing:
            self._removing.append(join_layer_id)
        self._joins_changed()

    def keep_join(self, join_layer_id):
        """Undo a removal mark."""
        if join_layer_id in self._removing:
            self._removing.remove(join_layer_id)
        self._joins_changed()

    def _joins_changed(self):
        self._fill_joins()
        self.target_combo.set_fields(self._staying_fields())
        self._on_match_fields()          # the match field may have gone

    # ------------------------------------------------------------------
    def done(self, result):
        self.runner.new_generation()
        self._count_timer.stop()
        self.layer_combo.popup.hide()
        if self._iface is not None:
            try:
                self._iface.currentLayerChanged.disconnect(self._update_active_btn)
            except (TypeError, RuntimeError):
                pass
            self._iface = None
        self.layer_combo.setAdditionalLayers([])
        self._pending = []               # files not joined stay out of the project
        super().done(result)

