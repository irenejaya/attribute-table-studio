# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""
Attribute Explorer dialogs, built on native QGIS widgets (expression
builder, attribute forms, conditional format panel) inside the suite's
look.
"""

from qgis.PyQt.QtCore import QMetaType, Qt
from qgis.PyQt.QtGui import QGuiApplication
from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QRadioButton, QScrollArea,
    QSpinBox, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)
from qgis.core import (
    Qgis, QgsExpression, QgsFeature, QgsFeatureRequest, QgsField,
    QgsStoredExpression,
)
from qgis.gui import (
    QgsAttributeEditorContext, QgsAttributeForm, QgsExpressionBuilderWidget,
    QgsFieldConditionalFormatWidget, QgsFieldExpressionWidget,
)

from ..core import fields as F
from ..core.compat import NO_GEOMETRY
from . import explorer_edit as E
from . import explorer_ops as OPS
from . import icons
from . import widgets as W
from .theme import stylesheet

_MT = getattr(QMetaType, "Type", QMetaType)
VIRTUAL_TYPES = (("Whole number (integer)", _MT.Int, "integer"),
                 ("Large whole number", _MT.LongLong, "int8"),
                 ("Decimal number (double)", _MT.Double, "double"),
                 ("Text (string)", _MT.QString, "string"),
                 ("Date", _MT.QDate, "date"),
                 ("Date and time", _MT.QDateTime, "datetime"),
                 ("Boolean", _MT.Bool, "boolean"))
_SEARCH = QgsAttributeEditorContext.Mode.SearchMode
_MULTI = QgsAttributeEditorContext.Mode.MultiEditMode
_SINGLE = QgsAttributeEditorContext.Mode.SingleEditMode
_EMBED = QgsAttributeEditorContext.FormMode.Embed
_FILTER_TYPE = QgsAttributeForm.FilterType


def form_context(panel):
    """Attribute form context with the map canvas and vector layer tools."""
    ctx = QgsAttributeEditorContext()
    try:
        ctx.setMapCanvas(panel.iface.mapCanvas())
    except (AttributeError, RuntimeError, TypeError):
        pass                             # no map canvas
    tools = getattr(panel.iface, "vectorLayerTools", None)
    if callable(tools):
        try:
            t = tools()
            if t is not None:
                ctx.setVectorLayerTools(t)
        except (AttributeError, RuntimeError, TypeError):
            pass                         # no vector layer tools
    ctx.setFormMode(_EMBED)
    return ctx


class _Dialog(QDialog):
    """Suite-styled dialog base."""

    def __init__(self, panel, title, icon_name=None):
        super().__init__(panel)
        self.panel = panel
        self.metrics = panel.metrics
        self.theme = panel.theme
        self.setWindowTitle(title)
        if icon_name:
            self.setWindowIcon(icons.native(icon_name))
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.setStyleSheet(stylesheet(panel.theme, panel.metrics))
        self.lay = QVBoxLayout(self)
        m = panel.metrics.margin + 2
        self.lay.setContentsMargins(m, m, m, m)
        self.lay.setSpacing(8)

    def note(self, text, role="dim"):
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setObjectName("gts" + role.capitalize())
        self.lay.addWidget(lbl)
        return lbl

    def fit_form(self, scroll, form, least=(560, 420)):
        """Open wide enough for the whole form (no sideways scrolling) and
        as tall as it needs, within the screen."""
        self.lay.activate()
        screen = self.screen() if hasattr(self, "screen") else None
        avail = (screen or QGuiApplication.primaryScreen()).availableGeometry()
        hint = form.sizeHint()
        frame = 2 * scroll.frameWidth()
        margins = self.lay.contentsMargins()
        width = (hint.width() + frame + scroll.verticalScrollBar().sizeHint().width()
                 + margins.left() + margins.right())
        other = self.sizeHint().height() - scroll.sizeHint().height()   # note, buttons
        height = hint.height() + frame + other
        self.resize(max(least[0], min(width, int(avail.width() * 0.9))),
                    max(least[1], min(height, int(avail.height() * 0.85))))


def _expression_builder(layer, text=""):
    builder = QgsExpressionBuilderWidget()
    builder.setLayer(layer)
    builder.setExpressionContext(layer.createExpressionContext())
    builder.loadFieldNames()
    if text:
        builder.setExpressionText(text)
    return builder


# ============================================================================
# NEW / DELETE FIELD
# ============================================================================

class NewFieldDialog(_Dialog):
    """A stored field (provider types, length, precision) or a virtual
    field calculated by an expression."""

    def __init__(self, panel):
        super().__init__(panel, f"New field — {panel.layer.name()}", icons.NEW_FIELD)
        self.resize(520, 360)
        layer = panel.layer
        m = self.metrics
        self.physical = QRadioButton("Stored field (written to the data source on save)")
        self.virtual = QRadioButton("Virtual field (calculated by an expression, kept in the project)")
        self.lay.addWidget(self.physical)
        self.lay.addWidget(self.virtual)
        can_add = panel.edit.editing and panel.edit.capable(E.CAP_ADD_FIELD)
        self.physical.setEnabled(can_add)
        if not can_add:
            self.physical.setToolTip("Start editing a layer whose data source can add fields")
        (self.physical if can_add else self.virtual).setChecked(True)
        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.comment_edit = QLineEdit()
        self.type_combo = QComboBox()
        self.length_spin = QSpinBox()
        self.length_spin.setRange(0, 100000)
        self.length_spin.setValue(50)
        self.prec_spin = QSpinBox()
        self.prec_spin.setRange(0, 30)
        self.expr = QgsFieldExpressionWidget()
        self.expr.setLayer(layer)
        for w in (self.name_edit, self.comment_edit, self.type_combo,
                  self.length_spin, self.prec_spin, self.expr):
            w.setFixedHeight(m.control_h)
        form.addRow("Name", self.name_edit)
        form.addRow("Comment", self.comment_edit)
        form.addRow("Type", self.type_combo)
        form.addRow("Length", self.length_spin)
        form.addRow("Precision", self.prec_spin)
        form.addRow("Expression", self.expr)
        self.lay.addLayout(form)
        self.info = self.note("")
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self._apply)
        box.rejected.connect(self.reject)
        self.lay.addWidget(box)
        self.physical.toggled.connect(self._on_kind)
        self.type_combo.currentIndexChanged.connect(self._on_type)
        self._on_kind()

    def _on_kind(self, *_args):
        physical = self.physical.isChecked()
        self.type_combo.clear()
        if physical:
            for nt in self.panel.layer.dataProvider().nativeTypes():
                self.type_combo.addItem(nt.mTypeDesc, (nt.mType, nt.mTypeName, nt.mMinLen,
                                                       nt.mMaxLen, nt.mMinPrec, nt.mMaxPrec))
        else:
            for text, mtype, tname in VIRTUAL_TYPES:
                self.type_combo.addItem(text, (mtype, tname, 0, 0, 0, 0))
        self.expr.setEnabled(not physical)
        self.info.setText(
            "Added to the edit buffer; Save edits writes it to the data source."
            if physical else
            "A virtual field definition is a layer setting kept in the project, not in "
            "the data source — save the project to keep it.")
        self._on_type()

    def _on_type(self, *_args):
        data = self.type_combo.currentData()
        if not data:
            return
        _t, _n, min_len, max_len, min_prec, max_prec = data
        self.length_spin.setEnabled(bool(max_len) and self.physical.isChecked())
        self.prec_spin.setEnabled(bool(max_prec) and self.physical.isChecked())
        if max_len:
            self.length_spin.setRange(max(min_len, 0), max_len)
        if max_prec:
            self.prec_spin.setRange(max(min_prec, 0), max_prec)

    def _apply(self):
        layer = self.panel.layer
        name = self.name_edit.text().strip()
        problem = ""
        if not name:
            problem = "Enter a field name"
        elif layer.fields().indexFromName(name) >= 0:
            problem = f"{name} already exists"
        data = self.type_combo.currentData()
        if not problem and data is None:
            problem = "Choose a type"
        if not problem and not self.physical.isChecked() \
                and not W.field_expression_valid(self.expr):
            problem = "Enter a valid expression for the virtual field"
        if problem:
            E.ask(self, "New field", problem, [("ok", "OK", "accept")], icon="warning")
            return
        mtype, tname, _a, max_len, _b, max_prec = data
        fld = QgsField(name, mtype, tname,
                       self.length_spin.value() if max_len else 0,
                       self.prec_spin.value() if max_prec else 0,
                       self.comment_edit.text())
        if self.physical.isChecked():
            if not layer.addAttribute(fld):
                E.ask(self, "New field", f"{name} could not be added to the layer.",
                      [("ok", "OK", "accept")], icon="warning")
                return
            if not layer.displayExpression():      # as QGIS's New field does
                layer.setDisplayExpression(QgsExpression.quotedColumnRef(name))
            self.panel.status.set_status(f"Field {name} added (unsaved — Save edits writes it)",
                                         "success")
        else:
            # quoted when a field is chosen (a name may start with a digit)
            layer.addExpressionField(self.expr.asExpression(), fld)
            self.panel.status.set_status(
                f"Virtual field {name} added — save the project to keep it", "success")
        self.accept()


class DeleteFieldDialog(_Dialog):
    """Delete stored fields (the whole layer, on save) or virtual fields;
    hiding a column instead is only a view setting (Columns)."""

    def __init__(self, panel, preselect=None):
        super().__init__(panel, f"Delete field — {panel.layer.name()}", icons.DELETE_FIELD)
        self.resize(480, 460)
        layer = panel.layer
        self.note("Deleting a stored field removes it from <b>every record of the layer</b> "
                  "when the edits are saved. To only hide a column in this view, use "
                  "<b>Columns</b> instead.")
        self.list = QListWidget()
        fields = layer.fields()
        can_delete = panel.edit.editing and panel.edit.capable(E.CAP_DELETE_FIELD)
        for i in range(fields.count()):
            fld = fields.at(i)
            origin = fields.fieldOrigin(i)
            item = QListWidgetItem(icons.field_for(fld, panel.theme), fld.name())
            item.setData(Qt.ItemDataRole.UserRole, i)
            enabled, why = True, ""
            if origin == Qgis.FieldOrigin.Expression:
                item.setText(f"{fld.name()}   (virtual)")
            elif origin == Qgis.FieldOrigin.Join:
                enabled, why = False, "Joined field: remove it in the layer's join settings"
            elif not can_delete:
                enabled, why = False, ("Start editing a layer whose data source can "
                                       "delete fields")
            flags = item.flags() | Qt.ItemFlag.ItemIsUserCheckable
            if not enabled:
                flags &= ~Qt.ItemFlag.ItemIsEnabled
                item.setToolTip(why)
            item.setFlags(flags)
            item.setCheckState(Qt.CheckState.Checked if fld.name() == preselect and enabled
                               else Qt.CheckState.Unchecked)
            self.list.addItem(item)
        self.lay.addWidget(self.list, 1)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.delete_btn = box.addButton("Delete", QDialogButtonBox.ButtonRole.DestructiveRole)
        self.delete_btn.clicked.connect(self._apply)
        box.rejected.connect(self.reject)
        self.lay.addWidget(box)

    def chosen(self):
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.CheckState.Checked]

    def _apply(self):
        layer = self.panel.layer
        idxs = self.chosen()
        if not idxs:
            return
        fields = layer.fields()
        names = [fields.at(i).name() for i in idxs]
        deps = []
        for name in names:
            deps += [d for d in OPS.field_dependents(layer, name)
                     if d.split(" (")[0] not in names]
        text = (f"Delete the field{'s' if len(names) > 1 else ''} "
                f"<b>{', '.join(names)}</b> from <b>{layer.name()}</b>?")
        if deps:
            text += ("<br><br>These refer to it and may stop working:<br>"
                     + "<br>".join(deps))
        if E.ask(self, "Delete field", text,
                 [("delete", "Delete", "destructive"), ("cancel", "Cancel", "reject")],
                 default="cancel", icon="warning") != "delete":
            return
        virtual = [i for i in idxs if fields.fieldOrigin(i) == Qgis.FieldOrigin.Expression]
        stored = [i for i in idxs if i not in virtual]
        # as QGIS's Delete field: a display expression that is one of these
        # fields becomes the first field left
        shown = QgsExpression.expressionToLayerFieldIndex(layer.displayExpression(), layer)
        display_goes = shown in idxs
        for i in sorted(virtual, reverse=True):
            layer.removeExpressionField(i)
        if stored:
            stored = [layer.fields().indexFromName(fields.at(i).name()) for i in stored]
            layer.beginEditCommand(f"Attribute Explorer: delete field(s) {', '.join(names)}")
            if layer.deleteAttributes(stored):
                layer.endEditCommand()
            else:
                layer.destroyEditCommand()
                E.ask(self, "Delete field", "The data source refused to delete the field(s).",
                      [("ok", "OK", "accept")], icon="warning")
                return
        if display_goes:
            left = layer.fields()
            layer.setDisplayExpression(QgsExpression.quotedColumnRef(left.at(0).name())
                                       if left.count() else "")
        self.panel.status.set_status(
            f"Deleted {', '.join(names)}" + (" (unsaved — Save edits writes it)"
                                              if stored else ""), "success")
        self.accept()


# ============================================================================
# EXPRESSIONS
# ============================================================================

class ExpressionDialog(_Dialog):
    """The QGIS expression builder with the sort direction (Sort by
    expression; the filter expression is edited in its own bar)."""

    def __init__(self, panel, title, text="", order=True):
        super().__init__(panel, title, icons.EXPRESSION)
        self.resize(760, 560)
        self.builder = _expression_builder(panel.layer, text)
        self.lay.addWidget(self.builder, 1)
        row = QHBoxLayout()
        self.descending = QCheckBox("Descending")
        self.descending.setVisible(order)
        row.addWidget(self.descending)
        row.addStretch()
        self.lay.addLayout(row)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self._ok)
        box.rejected.connect(self.reject)
        self.lay.addWidget(box)

    def _ok(self):
        if not self.builder.expressionText().strip() or not self.builder.isExpressionValid():
            E.ask(self, self.windowTitle(), "Enter a valid expression.",
                  [("ok", "OK", "accept")], icon="warning")
            return
        self.accept()

    def expression(self):
        return self.builder.expressionText().strip()


class CustomOrderDialog(_Dialog):
    """Visualize Statistics › Sort › Custom order…: the values of a field in
    the order their bars should follow.  Drag them, or use the buttons;
    Other and NULL bars always come last."""

    def __init__(self, panel, field, entries):
        super().__init__(panel, f"Custom order — {field}", icons.SORT)
        self.resize(420, 520)
        self.entries = list(entries)
        self.note("Drag the values into the order of their bars, or select one and "
                  "move it with the buttons. Values not in the top 10 or 25 stay "
                  "in Other.")
        row = QHBoxLayout()
        row.setSpacing(self.metrics.gap)
        self.list = QListWidget()
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self._fill(self.entries)
        row.addWidget(self.list, 1)
        side = QVBoxLayout()
        side.setSpacing(self.metrics.gap)
        m = self.metrics
        for text, glyph, tip, step in (
                ("Top", "arrow_up", "Move to the top", "top"),
                ("Up", "arrow_up", "Move up one place", -1),
                ("Down", "arrow_down", "Move down one place", 1),
                ("Bottom", "arrow_down", "Move to the bottom", "bottom")):
            btn = W.button(m, text, icons.glyph(glyph, self.theme.text), tip)
            btn.clicked.connect(lambda _c=False, st=step: self._move(st))
            side.addWidget(btn)
        side.addSpacing(m.group_gap)
        reset = W.button(m, "Reset", icons.sort_icon("count", self.theme, True),
                         "Most records first again")
        reset.clicked.connect(self._reset)
        side.addWidget(reset)
        side.addStretch(1)
        row.addLayout(side)
        self.lay.addLayout(row, 1)
        # OK and Cancel alike, as in the Join table window
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_btn = W.button(m, "Cancel")
        self.ok_btn = W.button(m, "OK", None, "Sort the bars in this order")
        self.cancel_btn.clicked.connect(self.reject)
        self.ok_btn.clicked.connect(self.accept)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.ok_btn)
        self.lay.addLayout(buttons)
        for btn in (self.cancel_btn, self.ok_btn):
            btn.ensurePolished()
        width = max(self.cancel_btn.sizeHint().width(), self.ok_btn.sizeHint().width())
        for btn in (self.cancel_btn, self.ok_btn):
            btn.setMinimumWidth(width)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _fill(self, entries):
        self.list.clear()
        for label, n in entries:
            item = QListWidgetItem(f"{label}    ({n:,})")
            item.setData(Qt.ItemDataRole.UserRole, label)
            self.list.addItem(item)

    def _move(self, step):
        row = self.list.currentRow()
        if row < 0:
            return
        last = self.list.count() - 1
        target = 0 if step == "top" else last if step == "bottom" else row + step
        target = max(0, min(last, target))
        if target == row:
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)

    def _reset(self):
        self._fill(sorted(self.entries, key=lambda e: -e[1]))
        self.list.setCurrentRow(0)

    def order(self):
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.list.count())]


def _name_limit(layer):
    """(longest field name, the format's name) where the format limits it."""
    provider = layer.dataProvider()
    if provider is None:
        return None, ""
    if provider.name() == "ogr" and provider.storageType() == "ESRI Shapefile":
        return 10, "A shapefile"
    if provider.name() == "postgres":
        return 63, "PostgreSQL"
    return None, ""


class RenameFieldDialog(_Dialog):
    """A new name for one field, checked as you type: empty, already used by
    another field (letter case ignored, as most formats do), too long for
    the format."""

    def __init__(self, panel, index, virtual=False):
        layer = panel.layer
        self.fields = layer.fields()
        self.index = index
        self.old = self.fields.at(index).name()
        super().__init__(panel, f"Rename Field — {self.old}")
        self.limit, self.format = _name_limit(layer)
        form = QFormLayout()
        self.edit = QLineEdit(self.old)
        self.edit.setFixedHeight(self.metrics.control_h)
        self.edit.selectAll()
        form.addRow("New name", self.edit)
        self.lay.addLayout(form)
        self.problem = QLabel("")
        self.problem.setStyleSheet(f"color: {self.theme.danger};")
        self.lay.addWidget(self.problem)
        self.note("A virtual field: renamed in the project at once." if virtual else
                  "Written to the data source by Save edits; Ctrl+Z undoes it. "
                  "Expressions that use the old name are not changed.")
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
        self.ok_btn = box.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_btn.setText("Rename")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        self.lay.addWidget(box)
        self.setMinimumWidth(420)
        self.edit.textChanged.connect(self._check)
        self._check()

    def name(self):
        return self.edit.text().strip()

    def _check(self, *_args):
        new = self.name()
        other = self.fields.lookupField(new) if new else -1
        if not new:
            problem = "Enter a name"
        elif other >= 0 and other != self.index:
            problem = f"Another field is already named {self.fields.at(other).name()}"
        elif self.limit and len(new) > self.limit:
            problem = f"{self.format} keeps at most {self.limit} characters in a field name"
        else:
            problem = ""
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self.ok_btn.setEnabled(not problem and new != self.old)


class StoredExpressionsDialog(_Dialog):
    """The layer's stored filter expressions: apply, save, rename, delete."""

    def __init__(self, panel):
        super().__init__(panel, f"Stored Filter Expressions — {panel.layer.name()}",
                         icons.STORED_FILTER)
        self.resize(620, 420)
        self.manager = panel.layer.storedExpressionManager()
        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setHeaderLabels(["Name", "Expression"])
        self.list.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.apply_btn = W.button(self.metrics, "Apply as filter", icons.native(icons.FILTER))
        self.save_btn = W.button(self.metrics, "Save current filter…", icons.native(icons.SAVE))
        self.rename_btn = W.button(self.metrics, "Rename…")
        self.delete_btn = W.button(self.metrics, "Delete", icons.native(icons.DELETE))
        for b in (self.apply_btn, self.save_btn, self.rename_btn, self.delete_btn):
            row.addWidget(b)
        row.addStretch()
        close = W.button(self.metrics, "Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        self.lay.addLayout(row)
        self.applied = None
        self.apply_btn.clicked.connect(self._apply)
        self.save_btn.clicked.connect(self._save)
        self.rename_btn.clicked.connect(self._rename)
        self.delete_btn.clicked.connect(self._delete)
        self.list.itemDoubleClicked.connect(lambda *_: self._apply())
        self.save_btn.setEnabled(bool(panel.expr_filter))
        self.save_btn.setToolTip(panel.expr_filter or "Set an expression filter first "
                                 "(View > Advanced Filter (Expression))")
        self._fill()

    def _fill(self):
        self.list.clear()
        for se in self.manager.storedExpressions():
            item = QTreeWidgetItem([se.name, se.expression])
            item.setData(0, Qt.ItemDataRole.UserRole, se.id)
            self.list.addTopLevelItem(item)
        has = self.list.topLevelItemCount() > 0
        for b in (self.apply_btn, self.rename_btn, self.delete_btn):
            b.setEnabled(has)

    def _current(self):
        item = self.list.currentItem() or self.list.topLevelItem(0)
        return item

    def _apply(self):
        item = self._current()
        if item is not None:
            self.applied = item.text(1)
            self.accept()

    def _save(self):
        text = self.panel.expr_filter
        if not text:
            return
        name, ok = QInputDialog.getText(self, "Save expression", "Name", text=text[:40])
        if ok and name.strip():
            self.manager.addStoredExpression(name.strip(), text,
                                             QgsStoredExpression.Category.FilterExpression)
            self._fill()

    def _rename(self):
        item = self._current()
        if item is None:
            return
        name, ok = QInputDialog.getText(self, "Rename expression", "Name", text=item.text(0))
        if ok and name.strip():
            self.manager.updateStoredExpression(item.data(0, Qt.ItemDataRole.UserRole),
                                                name.strip(), item.text(1),
                                                QgsStoredExpression.Category.FilterExpression)
            self._fill()

    def _delete(self):
        item = self._current()
        if item is not None:
            self.manager.removeStoredExpression(item.data(0, Qt.ItemDataRole.UserRole))
            self._fill()


class FormSearchDialog(_Dialog):
    """The layer's configured form in search mode: filter the table or
    select features by value (with flash / zoom)."""

    def __init__(self, panel, select=False):
        title = "Select by value" if select else "Filter by form"
        super().__init__(panel, f"{title} — {panel.layer.name()}", icons.FORM_SELECT)
        self.note("Fill in values (operators next to each field), then use the "
                  "buttons below the form to filter the table or change the map "
                  "selection.")
        self.form = QgsAttributeForm(panel.layer, QgsFeature(), form_context(panel), self)
        self.form.setMode(_SEARCH)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.form)
        self.lay.addWidget(scroll, 1)
        self.fit_form(scroll, self.form)
        self.form.filterExpressionSet.connect(self._on_filter)
        self.form.closed.connect(self.accept)
        if hasattr(self.form, "flashFeatures"):
            self.form.flashFeatures.connect(lambda e: panel.flash_expression(e))
        if hasattr(self.form, "zoomToFeatures"):
            self.form.zoomToFeatures.connect(lambda e: panel.zoom_expression(e))

    def _on_filter(self, expression, filter_type):
        mode = "replace"
        if filter_type == _FILTER_TYPE.FilterAnd:
            mode = "and"
        elif filter_type == _FILTER_TYPE.FilterOr:
            mode = "or"
        self.panel.set_expression_filter(expression, mode)


class MultiEditDialog(_Dialog):
    """The configured form in multi edit mode for a captured set of
    features; only fields you change are applied."""

    def __init__(self, panel, fids):
        super().__init__(panel, f"Multi edit — {len(fids):,} features of "
                                f"{panel.layer.name()}", icons.MULTI_EDIT)
        self.fids = list(fids)
        self.note(f"Change the fields to set on all <b>{len(fids):,}</b> captured features. "
                  "Fields showing mixed values are left as they are unless you change them. "
                  "Apply writes one undo step to the edit buffer (Save edits stores it).")
        self.form = QgsAttributeForm(panel.layer, QgsFeature(), form_context(panel), self)
        self.form.setMode(_MULTI)
        self.form.setMultiEditFeatureIds(self.fids)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.form)
        self.lay.addWidget(scroll, 1)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.apply_btn = box.addButton(f"Apply to {len(fids):,} features",
                                       QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_btn.clicked.connect(self._apply)
        box.rejected.connect(self.reject)
        self.lay.addWidget(box)
        self.fit_form(scroll, self.form, least=(600, 420))

    def _apply(self):
        if self.form.save():
            self.panel.status.set_status(
                f"Multi edit applied to {len(self.fids):,} features (unsaved)", "success")
            self.accept()
        else:
            E.ask(self, "Multi edit", "The values were not accepted (check the "
                  "constraint messages in the form).", [("ok", "OK", "accept")],
                  icon="warning")


class ConditionalFormatDialog(_Dialog):
    """The layer's conditional formatting rules (QGIS's own panel); the
    table paints them over the type colours."""

    def __init__(self, panel):
        super().__init__(panel, f"Conditional formatting — {panel.layer.name()}",
                         icons.CONDITIONAL)
        self.resize(460, 600)
        self.widget = QgsFieldConditionalFormatWidget(self)
        self.widget.setLayer(panel.layer)
        self.lay.addWidget(self.widget, 1)
        self.note("Rules are a layer setting saved with the project. Selection and "
                  "unsaved markers stay visible on top of them.")
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.accept)
        box.accepted.connect(self.accept)
        self.lay.addWidget(box)


class ReviewChangesDialog(_Dialog):
    """Every unsaved change of the layer, as stored in its edit buffer."""

    LIMIT = 2000

    def __init__(self, panel):
        super().__init__(panel, f"Unsaved changes — {panel.layer.name()}", icons.HISTORY)
        self.resize(720, 520)
        layer = panel.layer
        buf = layer.editBuffer() if layer.isEditable() else None
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Change", "Feature", "Field", "Saved value", "Unsaved value"])
        self.tree.setRootIsDecorated(True)
        self.lay.addWidget(self.tree, 1)
        if buf is None:
            self.note("The layer is not being edited, so there are no unsaved changes.")
        else:
            fields = layer.fields()
            changed = buf.changedAttributeValues()
            saved = {}
            ids = sorted(changed.keys())[:self.LIMIT]
            if ids and layer.dataProvider() is not None:
                req = QgsFeatureRequest().setFilterFids([f for f in ids if f >= 0])
                req.setFlags(NO_GEOMETRY)
                for feat in layer.dataProvider().getFeatures(req):
                    saved[feat.id()] = feat.attributes()
            top = QTreeWidgetItem([f"Changed values ({sum(len(v) for v in changed.values()):,})"])
            for fid in ids:
                for idx, value in changed[fid].items():
                    old = saved.get(fid)
                    old = old[idx] if old is not None and idx < len(old) else None
                    name = fields.at(idx).name() if 0 <= idx < fields.count() else str(idx)
                    top.addChild(QTreeWidgetItem([
                        "Value", str(fid), name,
                        "NULL" if F.is_null(old) else F.display_value(old),
                        "NULL" if F.is_null(value) else F.display_value(value)]))
            self.tree.addTopLevelItem(top)
            added = buf.addedFeatures()
            top = QTreeWidgetItem([f"Added records ({len(added):,})"])
            for fid in sorted(added.keys())[:self.LIMIT]:
                top.addChild(QTreeWidgetItem(["Added", str(fid), "", "", "new record"]))
            self.tree.addTopLevelItem(top)
            deleted = buf.deletedFeatureIds()
            top = QTreeWidgetItem([f"Deleted records ({len(deleted):,})"])
            for fid in sorted(deleted)[:self.LIMIT]:
                top.addChild(QTreeWidgetItem(["Deleted", str(fid), "", "", ""]))
            self.tree.addTopLevelItem(top)
            geoms = buf.changedGeometries()
            top = QTreeWidgetItem([f"Geometry changes ({len(geoms):,})"])
            for fid in sorted(geoms.keys())[:self.LIMIT]:
                top.addChild(QTreeWidgetItem(["Geometry", str(fid), "", "", "changed"]))
            self.tree.addTopLevelItem(top)
            schema = [f"added {f.name()}" for f in buf.addedAttributes()]
            schema += [f"deleted field #{i}" for i in buf.deletedAttributeIds()]
            renamed = getattr(buf, "renamedAttributes", None)
            if callable(renamed):
                schema += [f"renamed field #{i} to {n}" for i, n in renamed().items()]
            top = QTreeWidgetItem([f"Field changes ({len(schema):,})"])
            for text in schema:
                top.addChild(QTreeWidgetItem(["Field", "", text, "", ""]))
            self.tree.addTopLevelItem(top)
            self.tree.expandToDepth(0)
            self.note("Save edits writes all of these (including records hidden by "
                      "filters); Discard reverts all of them.")
        for c in range(5):
            self.tree.resizeColumnToContents(c)
        row = QHBoxLayout()
        self.show_btn = W.button(self.metrics, "Show edited and new",
                                 icons.native(icons.FILTER))
        self.show_btn.clicked.connect(lambda: (panel.set_view_scope("edited"), self.accept()))
        self.show_btn.setEnabled(buf is not None)
        row.addWidget(self.show_btn)
        row.addStretch()
        close = W.button(self.metrics, "Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        self.lay.addLayout(row)
