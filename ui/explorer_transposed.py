# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""
Attribute Explorer Transposed View (View > Transposed View).

The table turned on its side: the fields run down the left, each with its
filter box, and each record is a column with its tick box and number at the
top.  It is built from Table View's own parts (the view class with its style
sheet, '#' corner, grid and keys; the cell painter and editors; the row
header's tick box and number) and reads the table's own record model, so the
records, order, values, colours, filters, selection and edits are the
table's.  Its current cell and scroll position are kept in step with the
table's, so Copy, Find, editing and the table's placing of records after a
filter or sort work here unchanged.

Qt keeps the total width of all columns in one number; past about 2,147
million pixels it freezes.  The record columns narrow for very many records
and, past a readable width, the view asks for a filter instead of drawing
them (see :func:`column_width`).
"""

from qgis.PyQt.QtCore import (
    QAbstractTableModel, QModelIndex, QPoint, QRect, QSize, Qt, QTimer, pyqtSignal,
)
from qgis.PyQt.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QTransform
from qgis.PyQt.QtWidgets import QAbstractItemView, QHeaderView, QStyleOptionViewItem

from ..core import fields as F
from . import icons
from . import widgets as W
from .explorer_header import FilterCell
from .explorer_table import ExplorerTableView, RowDelegate, RowHeader

COLUMN_W = 140                 # a record's column, while the records fit
MIN_COLUMN_W = 60              # narrower than this, the values cannot be read
WIDTH_LIMIT = 2_000_000_000    # px: under Qt's 2,147,483,647, with room to spare


def column_width(records):
    """The record columns' width for *records* records: COLUMN_W while the
    total stays under WIDTH_LIMIT, narrower after; None when even
    MIN_COLUMN_W would pass it (too many records to show side by side)."""
    if records <= 0:
        return COLUMN_W
    width = min(COLUMN_W, WIDTH_LIMIT // records)
    return width if width >= MIN_COLUMN_W else None


def max_records():
    """The most records the view shows side by side."""
    return WIDTH_LIMIT // MIN_COLUMN_W


def transposed_icon():
    """Table View's icon turned a quarter: the header runs down the left."""
    base = icons.native(icons.TABLE)
    out = QIcon()
    for size in (16, 24, 32):
        pm = base.pixmap(size, size)
        if not pm.isNull():
            out.addPixmap(pm.transformed(QTransform().rotate(90)))
    return out if not out.isNull() else base


# ============================================================================
# MODEL
# ============================================================================

class TransposedModel(QAbstractTableModel):
    """The table's records model turned: (field row, record column) is the
    table's (record row, field column).  The rows are the fields the table
    shows, in its order; hidden columns are left out."""

    columnsComing = pyqtSignal(int)          # records to show, before a reset ends

    def __init__(self, src, header, parent=None):
        super().__init__(parent)
        self.src = src                       # FeatureTableModel
        self.header = header                 # the table's ExplorerHeader
        self.order = []                      # field (logical) of each row
        self._row = {}                       # logical -> row
        self.capped = False                  # too many records to draw
        self._compute()
        src.modelAboutToBeReset.connect(self.beginResetModel)
        src.modelReset.connect(self._end_reset)
        src.layoutAboutToBeChanged.connect(self._begin_layout)
        src.layoutChanged.connect(self._end_layout)
        src.dataChanged.connect(self._changed)

    # ---- what the table's row header reads, by record ---------------------
    @property
    def fids(self):
        return self.src.fids

    @property
    def selected(self):
        return self.src.selected

    # ---- the order of the fields ------------------------------------------
    def _shown_fields(self):
        h, n = self.header, len(self.src.fields)
        if h is None or h.count() != n:
            return list(range(n))
        out = []
        for visual in range(h.count()):
            logical = h.logicalIndex(visual)
            if 0 <= logical < n and not h.isSectionHidden(logical):
                out.append(logical)
        return out

    def _compute(self):
        self.order = self._shown_fields()
        self._row = {logical: row for row, logical in enumerate(self.order)}
        self.capped = column_width(len(self.src.fids)) is None

    def refresh_order(self):
        """Follow the table's columns (moved, hidden or shown again)."""
        if self._shown_fields() == self.order:
            return False
        self.beginResetModel()
        self._compute()
        self.columnsComing.emit(self.columnCount())
        self.endResetModel()
        return True

    def _end_reset(self):
        self._compute()
        self.columnsComing.emit(self.columnCount())
        self.endResetModel()

    def _begin_layout(self, *_args):
        self.beginResetModel()

    def _end_layout(self, *_args):
        self._end_reset()

    def logical(self, row):
        return self.order[row] if 0 <= row < len(self.order) else -1

    def row_of(self, logical):
        return self._row.get(logical, -1)

    def source(self, index):
        """The table's cell of a cell of this view."""
        if not index.isValid():
            return QModelIndex()
        logical = self.logical(index.row())
        if logical < 0:
            return QModelIndex()
        return self.src.index(index.column(), logical)

    def from_source(self, sindex):
        """This view's cell of a table cell (invalid for a hidden field)."""
        if not sindex.isValid() or self.capped:
            return QModelIndex()
        row = self.row_of(sindex.column())
        if row < 0 or not 0 <= sindex.row() < self.columnCount():
            return QModelIndex()
        return self.index(row, sindex.row())

    def _changed(self, tl, br, roles=()):
        if not (tl.isValid() and br.isValid()) or self.capped or not self.order:
            return
        rows = [self._row[c] for c in range(tl.column(), br.column() + 1) if c in self._row]
        if not rows:
            return
        last = self.columnCount() - 1
        c0, c1 = max(0, tl.row()), min(last, br.row())
        if c0 > c1:
            return
        self.dataChanged.emit(self.index(min(rows), c0), self.index(max(rows), c1))

    # ---- QAbstractTableModel ----------------------------------------------
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.order)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() or self.capped else len(self.src.fids)

    def flags(self, index):
        sindex = self.source(index)
        return self.src.flags(sindex) if sindex.isValid() else Qt.ItemFlag.NoItemFlags

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        sindex = self.source(index)
        return self.src.data(sindex, role) if sindex.isValid() else None

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        sindex = self.source(index)
        return self.src.setData(sindex, value, role) if sindex.isValid() else False

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Vertical:
            logical = self.logical(section)
            if logical < 0:
                return None
            if role == Qt.ItemDataRole.ToolTipRole:
                fld = self.src.fields[logical]
                try:
                    kind = fld.displayType(True)
                except Exception:  # noqa: BLE001
                    kind = fld.typeName()
                tip = f"<b>{fld.name()}</b><br>{kind}"
                if fld.alias():
                    tip += f"<br><i>Alias: {fld.alias()}</i>"
                return tip + ("<br><br>Click to select · double-click to sort · "
                              "right-click for more")
            return self.src.headerData(logical, Qt.Orientation.Horizontal, role)
        return self.src.headerData(section, Qt.Orientation.Vertical, role)


# ============================================================================
# HEADERS
# ============================================================================

class RecordHeader(RowHeader):
    """The table's left column turned sideways: each record's tick box and
    number (click, Ctrl+click, Shift+click and drag select as there),
    painted by the table's own row header."""

    def __init__(self, theme, height, parent=None):
        QHeaderView.__init__(self, Qt.Orientation.Horizontal, parent)
        self.theme = theme
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.setDefaultSectionSize(COLUMN_W)
        self.setMinimumSectionSize(MIN_COLUMN_W)
        self._height = height
        self._dim = QColor(theme.text_dim)
        self._text = QColor(theme.text)
        self._border = QColor(theme.text_faint)
        self._accent = QColor(theme.accent)
        self._bg = QColor(theme.base)
        self._alt = QColor(theme.base_alt)
        self._line = QColor(theme.border_soft)
        self._drag_row = -1

    def sizeHint(self):
        return QSize(QHeaderView.sizeHint(self).width(), self._height)

    def paintSection(self, painter, rect, logical):
        super().paintSection(painter, rect, logical)
        painter.save()                           # the line under the numbers
        painter.setPen(QPen(QColor(self.theme.border), 1))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        painter.restore()

    def relayout(self):                          # Table View's header has one
        pass


class FieldHeader(QHeaderView):
    """The fields down the left: each name in the look of the table's column
    names (click selects the field, Ctrl+click and Shift+click add, a
    double-click sorts, right-click for the field's menu), then its filter
    box, linked to the table's."""

    PAD = 8
    ARROW = 22                                   # room for the sort arrow
    FILTER_W = 150                               # the filter boxes' column

    def __init__(self, panel, parent=None):
        super().__init__(Qt.Orientation.Vertical, parent)
        self.panel = panel
        t = panel.theme
        self.theme = t
        self.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.setHighlightSections(False)
        self.setSectionsClickable(False)
        self._bg = QColor(t.header)
        self._text = QColor(t.text_strong)
        self._line = QColor(t.border)
        self._sel_bg = QColor(t.selected)
        self._sel_text = QColor(t.selected_text)
        self._accent = QColor(t.accent)
        self._empty = QColor(t.base)
        self._bold = QFont(self.font())
        self._bold.setBold(True)
        self.name_w = 120
        self.cells = {}                          # logical -> FilterCell
        self._syncing = False

    # ---- the filter boxes -------------------------------------------------
    def rebuild_cells(self):
        """A filter box per field, as the table's (the layer's fields changed)."""
        for cell in self.cells.values():
            cell.deleteLater()
        self.cells = {}
        panel = self.panel
        vp = self.viewport()
        for logical, (fld, kind) in enumerate(zip(panel.model.fields, panel.model.kinds)):
            cell = FilterCell(logical, fld.name(), kind, self.theme, panel.metrics, vp)
            cell.shown = panel.model.shown.get(logical)
            cell.values_provider = panel.header._provide_values
            if kind == F.BOOL:
                panel.header._make_bool_menu(cell)
            cell.changed.connect(self._on_cell_changed)
            cell.hide()
            self.cells[logical] = cell
        self.sync_cells()
        self.relayout()

    def _on_cell_changed(self, logical, immediate):
        """A filter typed here is the table's filter: the table's box takes
        it and the Explorer filters as from there."""
        if self._syncing:
            return
        cell = self.cells.get(logical)
        table_cell = self.panel.header.cells.get(logical)
        if cell is None or table_cell is None:
            return
        flt = cell.current_filter() if cell.kind == F.BOOL else cell.column_filter()
        table_cell.set_filter(flt)
        self.panel.header.filterChanged.emit(logical, immediate)

    def sync_cells(self, only=None):
        """Show the table's filters (all, or field *only*); a box being
        typed in keeps its text."""
        table_cells = self.panel.header.cells
        self._syncing = True
        try:
            for logical, cell in self.cells.items():
                if only is not None and logical != only:
                    continue
                source = table_cells.get(logical)
                if source is None:
                    continue
                if not (cell.edit.hasFocus() or cell.edit2.hasFocus()):
                    flt = source.current_filter() if source.kind == F.BOOL \
                        else source.column_filter()
                    mine = cell.current_filter() if cell.kind == F.BOOL \
                        else cell.column_filter()
                    if _filter_key(flt) != _filter_key(mine):
                        cell.set_filter(flt)
                cell.set_error(getattr(source, "_error", ""))
        finally:
            self._syncing = False

    # ---- layout ------------------------------------------------------------
    def update_width(self):
        model = self.model()
        fm = QFontMetrics(self._bold)
        names = [str(model.headerData(r, Qt.Orientation.Vertical) or "")
                 for r in range(model.rowCount())] if model is not None else []
        widest = max([fm.horizontalAdvance(n) for n in names] + [60])
        self.name_w = min(widest + 2 * self.PAD + self.ARROW, 280)
        self.updateGeometry()

    def sizeHint(self):
        return QSize(self.name_w + self.FILTER_W, super().sizeHint().height())

    def relayout(self):
        model = self.model()
        if model is None:
            return
        vp = self.viewport()
        height = vp.height()
        shown = set()
        for row in range(model.rowCount()):
            logical = model.logical(row)
            cell = self.cells.get(logical)
            if cell is None:
                continue
            y = self.sectionViewportPosition(row)
            h = self.sectionSize(row)
            if y + h <= 0 or y >= height:
                continue
            if cell.parent() is not vp:
                cell.setParent(vp)
            cell.setGeometry(self.name_w + 3, y + 2, self.FILTER_W - 6, max(10, h - 4))
            cell.show()
            shown.add(logical)
        for logical, cell in self.cells.items():
            if logical not in shown:
                cell.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.relayout()

    def showEvent(self, event):
        super().showEvent(event)
        self.relayout()

    def updateGeometries(self):
        super().updateGeometries()
        self.relayout()

    # ---- painting ----------------------------------------------------------
    def paintEvent(self, event):
        super().paintEvent(event)
        count = self.count()
        bottom = (self.sectionViewportPosition(count - 1) + self.sectionSize(count - 1)) \
            if count else 0
        rect = self.viewport().rect()
        if bottom < rect.bottom():               # under the last field: the table's ground
            p = QPainter(self.viewport())
            p.fillRect(QRect(0, max(0, bottom), rect.width(), rect.height() - max(0, bottom)),
                       self._empty)
            p.end()

    def paintSection(self, painter, rect, logical_row):
        if not rect.isValid():
            return
        model = self.model()
        logical = model.logical(logical_row) if model is not None else -1
        selected = logical in self.panel.model.selected_cols
        name_rect = QRect(rect.left(), rect.top(), self.name_w, rect.height())
        band = QRect(rect.left() + self.name_w, rect.top(),
                     rect.width() - self.name_w, rect.height())
        painter.save()
        painter.fillRect(name_rect, self._sel_bg if selected else self._bg)
        painter.fillRect(band, self._bg)
        painter.setPen(QPen(self._line, 1))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        painter.drawLine(name_rect.topRight(), name_rect.bottomRight())
        painter.drawLine(rect.topRight(), rect.bottomRight())
        if selected:                             # as the table's selected column name
            painter.fillRect(QRect(name_rect.right() - 1, name_rect.top(), 2,
                                   name_rect.height()), self._accent)
        painter.setFont(self._bold)
        painter.setPen(self._sel_text if selected else self._text)
        text_rect = name_rect.adjusted(self.PAD, 0, -self.ARROW, 0)
        name = str(model.headerData(logical_row, Qt.Orientation.Vertical) or "") \
            if model is not None else ""
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         QFontMetrics(self._bold).elidedText(
                             name, Qt.TextElideMode.ElideRight, text_rect.width()))
        painter.restore()
        if logical >= 0:
            W.paint_sort_arrow(self.panel.header, painter, name_rect, logical,
                               self.theme.text_dim)

    # ---- mouse ---------------------------------------------------------------
    def _at(self, event):
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        row = self.logicalIndexAt(pos.y())
        if row < 0 or pos.x() >= self.name_w:
            return -1, pos
        return self.model().logical(row), pos

    def mousePressEvent(self, event):
        logical, _pos = self._at(event)
        if logical >= 0 and event.button() == Qt.MouseButton.LeftButton:
            self.panel._on_header_clicked(logical, event.modifiers())
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()

    def mouseMoveEvent(self, event):
        event.accept()

    def mouseDoubleClickEvent(self, event):
        logical, _pos = self._at(event)
        if logical >= 0 and event.button() == Qt.MouseButton.LeftButton:
            self.panel._on_sort_clicked(logical)
        event.accept()

    def contextMenuEvent(self, event):
        row = self.logicalIndexAt(event.pos().y())
        logical = self.model().logical(row) if row >= 0 else -1
        if logical >= 0 and event.pos().x() < self.name_w:
            self.panel._field_menu(logical, event.globalPos(), columns=False)
        event.accept()


def _filter_key(flt):
    if flt is None:
        return None
    return (flt.op, str(flt.value), str(flt.value2), tuple(str(v) for v in flt.values))


# ============================================================================
# DELEGATE
# ============================================================================

class TransposedDelegate(RowDelegate):
    """Table View's cell painter and editors on the table's own cell: each
    record a stripe, as each row is in the table."""

    def paint(self, painter, option, index):
        model = index.model()
        sindex = model.source(index)
        if not sindex.isValid():
            return
        opt = QStyleOptionViewItem(option)
        alt = QStyleOptionViewItem.ViewItemFeature.Alternate
        if index.column() % 2:
            opt.features |= alt
        else:
            opt.features &= ~alt
        super().paint(painter, opt, sindex)

    def createEditor(self, parent, option, index):
        return super().createEditor(parent, option, index.model().source(index))

    def setEditorData(self, editor, index):
        super().setEditorData(editor, index.model().source(index))

    def setModelData(self, editor, model, index):
        super().setModelData(editor, model.src, model.source(index))


# ============================================================================
# VIEW
# ============================================================================

class TransposedView(ExplorerTableView):
    """Table View turned on its side (see the module).  It sends the table's
    record and field numbers, so the Explorer handles its clicks, keys and
    menus as the table's."""

    def __init__(self, panel):
        theme, metrics = panel.theme, panel.metrics
        height = getattr(panel.header, "name_h", metrics.font_h + 12)
        self.records = RecordHeader(theme, height)
        super().__init__(theme, metrics, self.records, panel)
        self.setObjectName("gtsTable")
        self.panel = panel
        self.table = panel.view
        self.fields_header = FieldHeader(panel, self)
        self.setVerticalHeader(self.fields_header)
        self.fields_header.setDefaultSectionSize(max(metrics.font_h + 9, metrics.compact_h + 4))
        self.setItemDelegate(TransposedDelegate(theme, self))
        self.setAlternatingRowColors(False)     # the delegate stripes each record
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerItem)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tmodel = TransposedModel(panel.model, panel.header, self)
        self.tmodel.columnsComing.connect(self._set_width)
        self._set_width(self.tmodel.columnCount())
        self.setModel(self.tmodel)
        self.tmodel.modelReset.connect(self._after_reset)
        self.fields_header.rebuild_cells()
        self.fields_header.update_width()
        self.verticalScrollBar().valueChanged.connect(self.fields_header.relayout)
        self._sync_current = False
        self._sync_scroll = False
        self._repaint_timer = QTimer(self)
        self._repaint_timer.setSingleShot(True)
        self._repaint_timer.setInterval(0)
        self._repaint_timer.timeout.connect(self._repaint)
        # in step with the table: its current cell and its first record
        self.selectionModel().currentChanged.connect(self._to_table_current)
        self.table.selectionModel().currentChanged.connect(self._from_table_current)
        self.horizontalScrollBar().valueChanged.connect(self._to_table_scroll)
        self.table.verticalScrollBar().valueChanged.connect(self._from_table_scroll)
        panel.header.filterChanged.connect(
            lambda logical, _i: self.fields_header.sync_cells(logical))
        self._columns_timer = QTimer(self)      # after Qt has hidden or moved them
        self._columns_timer.setSingleShot(True)
        self._columns_timer.setInterval(0)
        self._columns_timer.timeout.connect(self.follow_columns)
        panel.header.layoutChanged.connect(self._columns_timer.start)
        panel.header.sectionMoved.connect(self._columns_timer.start)
        panel.header.geometriesChanged.connect(self._columns_timer.start)
        panel.header.sortIndicatorChanged.connect(
            lambda *_a: self.fields_header.viewport().update())

    # ---- width -----------------------------------------------------------------
    def _set_width(self, records):
        width = column_width(records) or MIN_COLUMN_W
        if self.records.defaultSectionSize() != width:
            self.records.setDefaultSectionSize(width)

    def _after_reset(self):
        """New records or fields: the filter boxes and the place follow the table."""
        if self.fields_header.cells and len(self.fields_header.cells) != len(self.panel.model.fields):
            self.fields_header.rebuild_cells()
        else:
            self.fields_header.sync_cells()
        self.fields_header.update_width()
        self.fields_header.relayout()
        if self.isVisible():
            QTimer.singleShot(0, self.follow_table)

    # ---- in step with the table ---------------------------------------------------
    def follow_columns(self):
        """The table's columns moved, were hidden or shown again."""
        if self.tmodel.refresh_order():
            self.fields_header.update_width()
            self.follow_table()

    @staticmethod
    def _in_step(own, other):
        """True when the scroll bar *own* already starts where *other* does:
        on the same record, or past the last place *other* can reach.  The
        two views show different numbers of records at a time, so near the
        end one scrolls further than the other; following the other there
        would pull it back (after a Save, by a screen of records)."""
        return other.value() == min(own.value(), other.maximum())

    def follow_table(self):
        """Show the table's first record and frame its current cell."""
        if not self.isVisible():
            return
        self._sync_scroll = True
        try:
            bar, table_bar = self.horizontalScrollBar(), self.table.verticalScrollBar()
            if not self._in_step(bar, table_bar):
                bar.setValue(table_bar.value())
        finally:
            self._sync_scroll = False
        index = self.tmodel.from_source(self.table.currentIndex())
        if index.isValid() and index != self.currentIndex():
            self._sync_current = True
            try:
                self.selectionModel().setCurrentIndex(
                    index, self.selectionModel().SelectionFlag.NoUpdate)
            finally:
                self._sync_current = False
        self.fields_header.relayout()
        self._repaint()

    def _to_table_current(self, current, _previous):
        if self._sync_current:
            return
        sindex = self.tmodel.source(current)
        if not sindex.isValid():
            return
        self._sync_current = True
        try:
            self.table.selectionModel().setCurrentIndex(
                sindex, self.table.selectionModel().SelectionFlag.NoUpdate)
        finally:
            self._sync_current = False

    def _from_table_current(self, current, _previous):
        if self._sync_current or not self.isVisible():
            return
        index = self.tmodel.from_source(current)
        if not index.isValid():
            return
        self._sync_current = True
        try:
            self.selectionModel().setCurrentIndex(
                index, self.selectionModel().SelectionFlag.NoUpdate)
            self.scrollTo(index)
        finally:
            self._sync_current = False

    def _to_table_scroll(self, value):
        if self._sync_scroll:
            return
        self._sync_scroll = True
        try:
            table_bar = self.table.verticalScrollBar()
            if not self._in_step(table_bar, self.horizontalScrollBar()):
                table_bar.setValue(value)
        finally:
            self._sync_scroll = False

    def _from_table_scroll(self, value):
        if self._sync_scroll or not self.isVisible():
            return
        self._sync_scroll = True
        try:
            bar = self.horizontalScrollBar()
            if not self._in_step(bar, self.table.verticalScrollBar()):
                bar.setValue(value)
        finally:
            self._sync_scroll = False

    def refresh(self):
        """Paint again soon (the selection, selected fields or edit marks
        changed)."""
        if self.isVisible():
            self._repaint_timer.start()

    def _repaint(self):
        self.viewport().update()
        self.records.viewport().update()
        self.fields_header.viewport().update()

    # ---- the Explorer's record and field numbers ----------------------------------
    def go_to_field(self, logical):
        row = self.tmodel.row_of(logical)
        if row < 0:
            return
        column = self.currentIndex().column() if self.currentIndex().isValid() \
            else max(self.columnAt(0), 0)
        if self.tmodel.columnCount():
            index = self.tmodel.index(row, column)
            self.setCurrentIndex(index)
            self.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)
        else:
            self.verticalScrollBar().setValue(self.fields_header.sectionPosition(row))
        self.setFocus()

    def _context(self, pos):
        idx = self.indexAt(pos)
        sindex = self.tmodel.source(idx)
        self.contextRequested.emit(self.viewport().mapToGlobal(pos),
                                   sindex.row() if sindex.isValid() else -1,
                                   sindex.column() if sindex.isValid() else -1)

    def mouseDoubleClickEvent(self, event):
        if self.editing:
            QAbstractItemView.mouseDoubleClickEvent(self, event)   # opens the editor
            return
        idx = self.indexAt(self._pos(event))
        if idx.isValid():
            self.rowActivated.emit(idx.column())

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space and self.currentIndex().isValid() \
                and not self.editing:
            self.toggleRequested.emit(self.currentIndex().column())
            return
        super().keyPressEvent(event)

    def moveCursor(self, action, modifiers):
        """Tab / Shift+Tab, editing: the next editable field of the record,
        then the next record."""
        if not self.editing or action not in (
                QAbstractItemView.CursorAction.MoveNext,
                QAbstractItemView.CursorAction.MovePrevious):
            return super(ExplorerTableView, self).moveCursor(action, modifiers)
        current = self.currentIndex()
        model = self.tmodel
        if not current.isValid():
            return current
        rows = [r for r in range(model.rowCount())
                if model.logical(r) in model.src.editable_cols]
        if not rows:
            return current
        step = 1 if action == QAbstractItemView.CursorAction.MoveNext else -1
        col = current.column()
        pos = rows.index(current.row()) if current.row() in rows else -1
        pos += step
        if pos >= len(rows):
            pos, col = 0, col + 1
        elif pos < 0:
            pos, col = len(rows) - 1, col - 1
        if not 0 <= col < model.columnCount():
            return current
        return model.index(rows[pos], col)

    def scrollTo(self, index, hint=QAbstractItemView.ScrollHint.EnsureVisible):
        return super(ExplorerTableView, self).scrollTo(index, hint)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.tmodel.capped:
            return
        p = QPainter(self.viewport())
        p.setPen(QColor(self.panel.theme.text_dim))
        n = len(self.tmodel.src.fids)
        p.drawText(self.viewport().rect().adjusted(24, 0, -24, 0),
                   Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                   f"{n:,} records are too many to show side by side (at most "
                   f"{max_records():,}). Filter them, or show the selected records "
                   "only, to see them here; Table View shows them all.")
        p.end()
