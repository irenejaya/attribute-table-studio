# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""
Attribute Explorer column header: profile strip, column names and filters.

:class:`ExplorerHeader` is the table's horizontal header with three bands:

    ┌───────────────┬───────────────┐
    │ profile card  │ profile card  │   collapsible ("Summary: On / Off")
    ├───────────────┼───────────────┤
    │ NAME        ▲ │ NAME          │   click = sort, drag = move, edge = resize
    ├───────────────┼───────────────┤
    │ ≈ contains  ▾ │ = value     ▾ │   always-visible filter
    └───────────────┴───────────────┘

Cards and filter cells are children of the header viewport positioned from
``sectionViewportPosition`` / ``sectionSize``, so resizing, hiding,
reordering or horizontally scrolling a column moves its profile, heading and
filter together.
"""

import datetime

from qgis.PyQt.QtCore import (
    QDate, QEasingCurve, QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer,
    QVariantAnimation, pyqtSignal,
)
from qgis.PyQt.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QKeySequence, QPainter, QPen,
)
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QCalendarWidget, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMenu, QStyle, QStyleOptionHeader,
    QTableWidget, QTableWidgetItem, QToolButton, QToolTip, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..core import export as X
from ..core import fields as F
from ..core import filters as FL
from ..core import labels as LB
from ..core import stats as S
from ..core import stats_tables as ST
from ..core.compat import QAction, QActionGroup
from ..core.stats_tables import fmt_pct, fmt_value
from . import icons
from . import widgets as W




# ============================================================================
# PROFILE CARD
# ============================================================================

class ProfileCard(QWidget):
    """Compact statistics of one column, painted for crisp alignment."""

    clicked = pyqtSignal(int)

    PAD = 8
    shown = None                         # labels.Shown: the column shows names

    def names(self):
        """The column shows names for its stored values (a Value Map ...)."""
        return self.shown is not None and self.shown.kind != LB.DATE

    def value_name(self, value):
        """A category's text: its shown name, "(blank)" for an empty text."""
        if value == "":
            return "(blank)"
        return self.shown.text(value) if self.names() else value

    def __init__(self, logical, name, kind, theme, metrics, parent=None):
        super().__init__(parent)
        self.logical = logical
        self.name = name
        self.kind = kind
        self.theme = theme
        self.metrics = metrics
        self.profile = None
        self.state = "pending"
        self.message = ""
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._bars = []            # [(QRectF, bin index)]
        self._hover = -1
        base = QFont(self.font())
        self._title_font = QFont(base)
        self._title_font.setBold(True)
        self._small = QFont(base)
        size = base.pointSizeF() if base.pointSizeF() > 0 else 9.0
        self._small.setPointSizeF(max(7.0, size - 0.5))
        self._big = QFont(base)
        self._big.setPointSizeF(size * 2.1)
        self._big.setBold(False)
        self._caption = QFont(base)
        self._c = {k: QColor(getattr(theme, k)) for k in (
            "card", "border", "text", "text_strong", "text_dim", "text_faint", "bar",
            "bar_hover", "big_number", "warning", "danger", "accent")}

    @staticmethod
    def preferred_height(metrics):
        small = max(12, metrics.fm.height() - 1)
        title = metrics.bold_fm.height()
        return 8 + title + 4 + 2 * small + 6 + 4 * small + 8

    def set_state(self, state, profile=None, message=""):
        self.state = state
        self.profile = profile
        self.message = message
        self._hover = -1
        self.update()

    def _tooltip(self):
        p = self.profile
        if self.state != "ready" or p is None:
            return f"<b>{self.name}</b><br>{self.message or 'Calculating…'}"
        tip = (f"<b>{self.name}</b> · {F.KIND_LABELS.get(self.kind, '')}<br>"
               f"Records: {p.count:,}<br>Missing (NULL): {p.missing:,}"
               f"<br>Distinct (non-NULL): {p.distinct:,}")
        if self.kind in F.NUMERIC and p.valid and not self.names():
            tip += (f"<br>Mean: {F.format_number(p.mean)}"
                    f"<br>Median: {F.format_number(p.median)}")
        if p.invalid:
            tip += f"<br><span style='color:{self.theme.warning}'>"\
                   f"Invalid: {p.invalid:,}</span>"
        return tip + "<br><br><i>Click for full statistics</i>"

    # ------------------------------------------------------------------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self._c
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(c["border"], 1))
        p.setBrush(c["card"])
        p.drawRoundedRect(rect, 3, 3)

        pad = self.PAD
        w = self.width()
        tfm = QFontMetrics(self._title_font)
        sfm = QFontMetrics(self._small)
        y = pad
        icon = icons.field(self.kind, self.theme)
        p.drawPixmap(pad, y + (tfm.height() - 16) // 2, icon.pixmap(QSize(16, 16)))
        p.setFont(self._title_font)
        p.setPen(c["text_strong"])
        name_rect = QRect(pad + 21, y, w - 2 * pad - 21, tfm.height())
        p.drawText(name_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   tfm.elidedText(self.name, Qt.TextElideMode.ElideRight,
                                  name_rect.width()))
        y += tfm.height() + 4

        prof = self.profile
        ready = self.state == "ready" and prof is not None
        p.setFont(self._small)
        row_h = sfm.height()
        for label, value in (
                ("Missing", f"{prof.missing:,} ({fmt_pct(prof.missing, prof.count)})"
                 if ready else "…"),
                ("Distinct", f"{prof.distinct:,} ({fmt_pct(prof.distinct, prof.count)})"
                 if ready else "…")):
            r = QRect(pad, y, w - 2 * pad, row_h)
            vw = sfm.horizontalAdvance(value)
            p.setPen(c["text_dim"])
            label_w = r.width() - vw - 6
            if label_w > sfm.horizontalAdvance("M…"):
                p.drawText(QRect(r.left(), r.top(), label_w, r.height()),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           sfm.elidedText(label, Qt.TextElideMode.ElideRight, label_w))
            p.setPen(c["text_dim"] if not ready else c["text"])
            p.drawText(r, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       sfm.elidedText(value, Qt.TextElideMode.ElideLeft, r.width()))
            y += row_h
        y += 6
        body = QRect(pad, y, w - 2 * pad, self.height() - y - pad)
        self._bars = []
        self._rows = []                  # (rect, tooltip) of category / boolean rows
        if not ready:
            self._paint_message(p, body, self.message or "Calculating…")
        elif prof.count == 0:
            self._paint_message(p, body, "No records in scope")
        elif prof.non_null == 0:
            self._paint_big(p, body, "0", "All values missing")
        elif self.names() and prof.frequencies:
            self._paint_categories(p, body, prof)
        elif self.kind in F.NUMERIC:
            self._paint_numeric(p, body, prof)
        elif self.kind in F.TEMPORAL:
            self._paint_temporal(p, body, prof)
        elif self.kind == F.BOOL:
            self._paint_bool(p, body, prof)
        elif prof.is_categorical():
            self._paint_categories(p, body, prof)
        else:
            self._paint_big(p, body, f"{prof.distinct:,}", "Distinct values")
        p.end()

    def _paint_message(self, p, rect, text):
        p.setFont(self._small)
        p.setPen(self._c["text_faint"])
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, text)

    def _paint_big(self, p, rect, number, caption):
        sfm = QFontMetrics(self._small)
        bfm = QFontMetrics(self._big)
        total = bfm.height() + sfm.height()
        top = rect.top() + max(0, (rect.height() - total) // 2)
        p.setFont(self._big)
        p.setPen(self._c["big_number"])
        p.drawText(QRect(rect.left(), top, rect.width(), bfm.height()),
                   Qt.AlignmentFlag.AlignCenter,
                   bfm.elidedText(number, Qt.TextElideMode.ElideRight, rect.width()))
        p.setFont(self._small)
        p.setPen(self._c["text_dim"])
        p.drawText(QRect(rect.left(), top + bfm.height(), rect.width(), sfm.height()),
                   Qt.AlignmentFlag.AlignCenter, caption)

    def _paint_categories(self, p, rect, prof):
        sfm = QFontMetrics(self._small)
        row_h = sfm.height()
        rows = max(1, rect.height() // row_h)
        top = prof.top_categories(max(1, rows - 1))
        p.setFont(self._small)
        y = rect.top()
        for value, _count, share in top[:rows]:
            r = QRect(rect.left(), y, rect.width(), row_h)
            text = "Other classes" if value is None else self.value_name(value)
            p.setPen(self._c["text_dim"] if value is None else self._c["text"])
            pct = fmt_pct(_count, prof.non_null)
            pw = sfm.horizontalAdvance(pct) + 6
            p.drawText(r.adjusted(0, 0, -pw, 0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       sfm.elidedText(text, Qt.TextElideMode.ElideRight, r.width() - pw))
            p.setPen(self._c["text_dim"])
            p.drawText(r, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, pct)
            stored = (f"<br>Stored value: {F.display_value(value)}"
                      if self.names() and value is not None else "")
            self._rows.append((QRectF(r), f"<b>{text}</b>{stored}<br><b>{_count:,}</b> "
                                          f"records ({pct} of non-NULL)"))
            y += row_h

    def _paint_hist(self, p, rect, bins):
        if not bins:
            return
        top_count = max(b[2] for b in bins) or 1
        n = len(bins)
        gap = 2.0 if rect.width() / n > 6 else 1.0
        bw = max(1.0, (rect.width() - gap * (n - 1)) / n)
        p.setPen(Qt.PenStyle.NoPen)
        for i, (_lo, _hi, count) in enumerate(bins):
            h = (rect.height() - 1) * count / top_count
            if count and h < 2:
                h = 2
            x = rect.left() + i * (bw + gap)
            bar = QRectF(x, rect.bottom() - h + 1, bw, h)
            # the whole column (and the axis line) counts as the bar
            full = QRectF(x, rect.top(), bw + gap, rect.height() + 3)
            self._bars.append((full, i))
            p.setBrush(self._c["bar_hover"] if i == self._hover else self._c["bar"])
            p.drawRect(bar)
        p.setPen(QPen(self._c["border"], 1))
        p.drawLine(rect.left(), rect.bottom() + 1, rect.right(), rect.bottom() + 1)

    def _paint_numeric(self, p, rect, prof):
        if prof.valid == 0:
            self._paint_big(p, rect, f"{prof.invalid:,}", "No finite values")
            return
        if prof.constant:
            self._paint_big(p, rect, F.format_number(prof.minimum), "Constant value")
            return
        sfm = QFontMetrics(self._small)
        hist = QRect(rect.left(), rect.top(), rect.width(),
                     rect.height() - sfm.height() - 2)
        self._paint_hist(p, hist, prof.bins)
        self._paint_caption(p, rect, f"Min {F.format_number(prof.minimum)}",
                            f"Max {F.format_number(prof.maximum)}")

    def _paint_temporal(self, p, rect, prof):
        if prof.valid == 0:
            self._paint_message(p, rect, "No valid values")
            return
        if prof.constant:
            self._paint_big(p, rect, "1", fmt_value(prof.earliest, self.kind))
            return
        sfm = QFontMetrics(self._small)
        hist = QRect(rect.left(), rect.top(), rect.width(),
                     rect.height() - sfm.height() - 2)
        self._paint_hist(p, hist, prof.bins)
        lo = fmt_value(prof.earliest, self.kind)[:10 if self.kind != F.TIME else 8]
        hi = fmt_value(prof.latest, self.kind)[:10 if self.kind != F.TIME else 8]
        self._paint_caption(p, rect, lo, hi)

    def _paint_caption(self, p, rect, left, right):
        sfm = QFontMetrics(self._small)
        r = QRect(rect.left(), rect.bottom() - sfm.height() + 1, rect.width(),
                  sfm.height())
        p.setFont(self._small)
        p.setPen(self._c["text_dim"])
        half = r.width() // 2 - 2
        p.drawText(r, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   sfm.elidedText(left, Qt.TextElideMode.ElideRight, half))
        p.drawText(r, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   sfm.elidedText(right, Qt.TextElideMode.ElideLeft, half))

    def _paint_bool(self, p, rect, prof):
        sfm = QFontMetrics(self._small)
        row_h = sfm.height() + 2
        p.setFont(self._small)
        rows = [("true", prof.true_count), ("false", prof.false_count),
                ("NULL", prof.missing)]
        label_w = sfm.horizontalAdvance("false") + 8
        y = rect.top()
        for text, n in rows:
            pct = fmt_pct(n, prof.count)
            pw = sfm.horizontalAdvance("100%") + 6
            r = QRect(rect.left(), y, rect.width(), row_h)
            p.setPen(self._c["text"] if text != "NULL" else self._c["text_dim"])
            p.drawText(r, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
            bar_w = max(0, r.width() - label_w - pw)
            frac = n / prof.count if prof.count else 0
            bar = QRectF(r.left() + label_w, y + row_h * 0.25, bar_w * frac, row_h * 0.5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._c["bar"] if text != "NULL" else self._c["text_faint"])
            p.drawRoundedRect(bar, 2, 2)
            p.setPen(self._c["text_dim"])
            p.drawText(r, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, pct)
            self._rows.append((QRectF(r), f"<b>{text}</b><br><b>{n:,}</b> records ({pct})"))
            y += row_h

    # ------------------------------------------------------------------
    # tooltips: a bar shows its own count, the rest of the card the brief
    # statistics
    # ------------------------------------------------------------------
    def _bin_tip(self, i):
        lo, hi, count = self.profile.bins[i]
        last = i == len(self.profile.bins) - 1
        if self.kind in F.TEMPORAL:
            fmt = (lambda v: F.key_to_text(v, self.kind))
        else:
            fmt = F.format_number
        label = S.bin_label(lo, hi, last, self.profile.integer_bins, fmt)
        return f"{label}<br><b>{count:,}</b> records ({fmt_pct(count, self.profile.valid)})"

    def _hit(self, pos):
        """(tooltip, histogram bin or -1) under *pos*; no tooltip off the bars."""
        if self.profile is None or self.state != "ready":
            return None, -1
        for rect, i in getattr(self, "_bars", []):
            if rect.contains(pos):
                return self._bin_tip(i), i
        for rect, tip in getattr(self, "_rows", []):
            if rect.contains(pos):
                return tip, -1
        return None, -1

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            pos = QPointF(event.pos())
            tip, _bin = self._hit(pos)
            QToolTip.showText(event.globalPos(), tip or self._tooltip(), self)
            return True
        return super().event(event)

    def mouseMoveEvent(self, event):
        pos = event.position() if hasattr(event, "position") else QPointF(event.pos())
        tip, hit = self._hit(pos)
        if hit != self._hover:
            self._hover = hit
            self.update()
        if tip:
            gp = event.globalPosition().toPoint() if hasattr(event, "globalPosition") \
                else event.globalPos()
            QToolTip.showText(gp, tip, self)
        elif getattr(self, "_bar_tip", False):
            QToolTip.hideText()          # the brief statistics follow after the delay
        self._bar_tip = bool(tip)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover != -1:
            self._hover = -1
            self.update()
        self._bar_tip = False
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.logical)
        super().mouseReleaseEvent(event)


# ============================================================================
# FILTER CELL
# ============================================================================

class FilterCell(QFrame):
    """Operator button + value input (+ value list / calendar button)."""

    changed = pyqtSignal(int, bool)        # logical, apply immediately
    widthWanted = pyqtSignal(int, int)     # logical, section width

    def __init__(self, logical, name, kind, theme, metrics, parent=None):
        super().__init__(parent)
        self.setObjectName("gtsFilterCell")
        self.logical = logical
        self.name = name
        self.kind = kind
        self.theme = theme
        self.metrics = metrics
        self.op = FL.default_operator(kind)
        self.values = []
        self.values_provider = None        # callable(logical) -> [(raw, label, count)]
        self.shown = None                  # labels.Shown: the column shows names
        self._error = ""
        self._bool_set = False             # boolean cells: a value was chosen

        lay = QHBoxLayout(self)
        lay.setContentsMargins(1, 0, 1, 0)
        lay.setSpacing(0)

        self.op_btn = QToolButton(self)
        self.op_btn.setObjectName("gtsOp")
        self.op_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.op_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.op_menu = QMenu(self.op_btn)
        group = QActionGroup(self.op_menu)
        self._op_actions = {}
        for op_id, op_label in FL.operators(kind):
            act = QAction(icons.text_glyph(FL.OP_SYMBOLS.get(op_id, ""),
                                           theme.accent_text),
                          op_label, self.op_menu)
            act.setIconVisibleInMenu(True)
            act.setCheckable(True)
            act.setData(op_id)
            group.addAction(act)
            self.op_menu.addAction(act)
            self._op_actions[op_id] = act
        self.op_menu.addSeparator()
        clear = self.op_menu.addAction(icons.native(icons.DESELECT), "Clear This Filter")
        clear.triggered.connect(lambda: self.clear(emit=True))
        self.op_menu.triggered.connect(self._on_op_action)
        self.op_btn.setMenu(self.op_menu)
        lay.addWidget(self.op_btn)

        self.edit = QLineEdit(self)
        self.edit.setFrame(False)
        self.edit.setClearButtonEnabled(True)
        # the box is read-only for 'is one of'; Qt then disables its clear
        # button, so it is enabled again (_apply_op_ui) and also empties the
        # chosen values
        self._clear_action = self.edit.findChild(QAction, "_q_qlineeditclearaction")
        if self._clear_action is not None:
            self._clear_action.triggered.connect(self._on_clear_button)
        self.edit2 = QLineEdit(self)
        self.edit2.setFrame(False)
        self.edit2.setClearButtonEnabled(True)
        self.dash = QLabel("–", self)
        self.dash.setObjectName("gtsDim")
        for e in (self.edit, self.edit2):
            e.textEdited.connect(lambda _t: self._emit(False))
            e.returnPressed.connect(lambda: self._emit(True))
            e.textChanged.connect(self._on_text_changed)
            e.editingFinished.connect(lambda e=e: e.setCursorPosition(0))
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.dash)
        lay.addWidget(self.edit2, 1)

        self.aux_btn = QToolButton(self)
        self.aux_btn.setObjectName("gtsOp")
        self.aux_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if kind in (F.DATE, F.DATETIME):
            self.aux_btn.setIcon(icons.glyph("calendar", theme.text_dim))
            self.aux_btn.setToolTip("Pick a date")
            self.aux_btn.clicked.connect(self._pick_date)
        else:
            self.aux_btn.setIcon(icons.glyph("chevron", theme.text_dim))
            self.aux_btn.setToolTip("Choose from the values in this column")
            self.aux_btn.clicked.connect(self._pick_values)
        self.aux_btn.setIconSize(QSize(12, 12))
        lay.addWidget(self.aux_btn)
        self._apply_op_ui()

    # ------------------------------------------------------------------
    def _on_clear_button(self):
        if self.op in FL.LIST_OPS and self.values:
            self.values = []
            self.edit.clear()
            self._emit(True)

    def _on_op_action(self, action):
        op = action.data()
        if op is None:
            return
        self.set_op(op)
        if op in FL.LIST_OPS and not self.values:
            self._pick_values()
            return
        self._emit(True)

    def set_op(self, op):
        if op not in FL.LIST_OPS:                # is (not) one of keeps its values
            self.values = []
            if self.op in FL.LIST_OPS:
                self.edit.clear()
        self.op = op
        self._apply_op_ui()
        if op == "between" and self.kind in F.TEMPORAL:
            self.widthWanted.emit(self.logical, self._between_width())

    def _between_width(self):
        """Section width that shows both YYYY-MM-DD hints of 'between' in
        full (text margins and clear button included)."""
        box = self.edit.fontMetrics().horizontalAdvance(
            self.edit.placeholderText()) + 34
        return (self.op_btn.sizeHint().width() + self.aux_btn.sizeHint().width()
                + self.dash.sizeHint().width() + 2 * box + 12)

    def _apply_op_ui(self):
        op, kind = self.op, self.kind
        for op_id, act in self._op_actions.items():
            act.setChecked(op_id == op)
        symbol = FL.OP_SYMBOLS.get(op, "?")
        self.op_btn.setText(symbol)
        self.op_btn.setToolTip(f"Filter: {FL.operator_label(kind, op)}"
                               "\nClick to change the operator")
        no_value = op in FL.NO_VALUE_OPS
        between = op == "between"
        self.edit.setVisible(not no_value or kind != F.BOOL)
        self.edit.setEnabled(not no_value)
        self.edit.setReadOnly(op in FL.LIST_OPS)
        if self._clear_action is not None:
            self._clear_action.setEnabled(True)
        if kind == F.BOOL:
            self.edit.setVisible(False)
            labels = {"true": "true", "false": "false", "null": "NULL",
                      "notnull": "not NULL"}
            self.op_btn.setText(f"{symbol}  {labels.get(op, '')}" if self.is_active()
                                else "any")
            self.op_btn.setSizePolicy(self.edit.sizePolicy())
        hint, hint2 = FL.value_hints(kind, op)
        self.edit.setPlaceholderText(hint)
        self.edit2.setPlaceholderText(hint2)
        self.dash.setVisible(between)
        self.edit2.setVisible(between)
        self.aux_btn.setVisible(kind != F.BOOL and not no_value
                                and (op in ("in", "eq", "contains", "starts", "notin",
                                            "ne", "ncontains")
                                     or kind in (F.DATE, F.DATETIME)))
        if op in FL.LIST_OPS:
            self.edit.setText(self._values_summary())
        self._update_state()

    def _values_summary(self):
        if not self.values:
            return ""
        shown = ", ".join(self._value_text(v) for v in self.values[:3])
        more = f" +{len(self.values) - 3}" if len(self.values) > 3 else ""
        return shown + more

    def _value_text(self, v):
        if self.shown is not None and not F.is_null(v):
            return self.shown.text(v)
        return F.display_value(v)

    def name_of(self):
        """value -> shown text, for describing the filter, or None."""
        return self.shown.text if self.shown is not None else None

    def _on_text_changed(self, _text):
        self._update_state()

    def _emit(self, immediate):
        self._update_state()
        self.changed.emit(self.logical, immediate)

    def is_active(self):
        if self.kind == F.BOOL:
            return self._bool_set
        return self.column_filter().is_active()

    def column_filter(self):
        return FL.ColumnFilter(self.name, self.kind, self.op, self.edit.text(),
                               self.edit2.text(), self.values)

    def current_filter(self):
        """ColumnFilter when active, else None."""
        flt = self.column_filter()
        if self.kind == F.BOOL and not self._bool_set:
            return None
        return flt if flt.is_active() else None

    def set_filter(self, flt, emit=False):
        """Apply a ColumnFilter (or None to clear)."""
        self.blockSignals(True)
        if flt is None:
            self.op = FL.default_operator(self.kind)
            self.values = []
            self._bool_set = False
            self.edit.clear()
            self.edit2.clear()
        else:
            self.op = flt.op
            self.values = list(flt.values)
            self._bool_set = self.kind == F.BOOL
            if flt.op not in FL.LIST_OPS:
                self.edit.setText(str(flt.value))
            self.edit2.setText(str(flt.value2))
        self._apply_op_ui()
        for e in (self.edit, self.edit2):     # show values from their start
            if not e.hasFocus():
                e.setCursorPosition(0)
        self.blockSignals(False)
        if emit:
            self._emit(True)

    def clear(self, emit=False):
        changed = self.current_filter() is not None
        self.set_filter(None)
        if emit and changed:
            self._emit(True)

    def set_error(self, message):
        self._error = message or ""
        self._update_state()

    def _update_state(self):
        if self._error:
            state = "error"
            self.setToolTip(f"<b>{self.name}</b><br><span style='color:"
                            f"{self.theme.danger}'>{self._error}</span><br>"
                            "The last valid filter is still applied.")
        elif self.current_filter() is not None:
            state = "active"
            self.setToolTip(f"<b>Active filter</b><br>"
                            f"{self.column_filter().describe(self.name_of())}")
        else:
            state = ""
            self.setToolTip(f"Filter {self.name}")
        if self.property("state") != state:
            self.setProperty("state", state)
            self.style().unpolish(self)
            self.style().polish(self)

    # ------------------------------------------------------------------
    def _popup_pos(self, _popup):
        return self.mapToGlobal(QPoint(0, self.height() + 2))

    def _pick_values(self):
        if self.values_provider is None:
            return
        entries = self.values_provider(self.logical)
        picker = ValuePicker(self.name, entries, self.values, self.theme,
                             self.metrics, self, exclude=self._excluding(),
                             by_name=self.shown is not None and self.shown.by_name)
        picker.applied.connect(self._on_values_applied)
        picker.move(self._popup_pos(picker))
        picker.show()
        picker.search.setFocus()

    def _excluding(self):
        """Picking values from a "not" operator leaves them out."""
        return self.op in ("notin", "ne", "ncontains")

    def _on_values_applied(self, values):
        if values:
            self.op = "notin" if self._excluding() else "in"
            self.values = values
        elif self.op in FL.LIST_OPS:
            self.op = FL.default_operator(self.kind)
            self.values = []
            self.edit.clear()
        self._apply_op_ui()
        self._emit(True)

    def _pick_date(self):
        target = self.edit2 if (self.op == "between" and self.edit2.hasFocus()) \
            else self.edit
        popup = CalendarPopup(target.text(), self)
        popup.picked.connect(lambda d, t=target: self._on_date(t, d))
        popup.move(self._popup_pos(popup))
        popup.show()

    def _on_date(self, target, date):
        target.setText(date.isoformat())
        self._emit(True)

    def set_bool(self, op):
        """Boolean cells: 'any' (cleared) or a no-value operator."""
        if op is None:
            self._bool_set = False
            self.op = FL.default_operator(self.kind)
        else:
            self._bool_set = True
            self.op = op
        self._apply_op_ui()
        self._emit(True)


# ============================================================================
# POPUPS
# ============================================================================

class _ValueItem(QTreeWidgetItem):
    """A row of the value list.  Values sort by type (numbers as numbers),
    or in the order given (*order*: names of coded values), records as
    numbers; the NULL entry stays at the top either way."""

    def __init__(self, texts, raw, count, order=None):
        super().__init__(texts)
        self.is_null = raw is None
        value_key = ((0, order) if order is not None
                     else F.sort_key(F.group_value(raw)))
        self.keys = (value_key, (-1 if count is None else count, value_key))

    def __lt__(self, other):
        tree = self.treeWidget()
        ascending = (tree is None or tree.header().sortIndicatorOrder()
                     == Qt.SortOrder.AscendingOrder)
        if self.is_null != other.is_null:
            return self.is_null if ascending else other.is_null
        column = tree.sortColumn() if tree is not None else 0
        return self.keys[min(max(column, 0), 1)] < other.keys[min(max(column, 0), 1)]


class ValuePicker(QFrame):
    """Checklist of the column's values ('is one of'), with record counts."""

    applied = pyqtSignal(list)

    def __init__(self, name, entries, current, theme, metrics, parent=None,
                 exclude=False, by_name=False):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("gtsPopup")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMinimumWidth(300)
        self.setStyleSheet(
            f"QFrame#gtsPopup {{ background: {theme.card}; border: 1px solid "
            f"{theme.border}; border-radius: 4px; }}"
            # headings like every table of the suite, with room for the arrow
            f"QTreeWidget#gtsValueList QHeaderView::section {{ background: "
            f"{theme.header}; color: {theme.text_strong}; font-weight: 700; "
            f"border: none; border-right: 1px solid {theme.border}; "
            f"border-bottom: 1px solid {theme.border}; padding: 3px 22px 3px 6px; }}"
            "QTreeWidget#gtsValueList QHeaderView::up-arrow, "
            "QTreeWidget#gtsValueList QHeaderView::down-arrow "
            "{ image: none; width: 0px; height: 0px; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        title = QLabel(f"<b>{name}</b> — choose values to leave out" if exclude
                       else f"<b>{name}</b> — choose values (matched with OR)")
        lay.addWidget(title)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search values")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(metrics.control_h)
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setObjectName("gtsValueList")
        self.tree.setHeader(W.SortHeader(theme, self.tree))
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setHeaderLabels(["Value", "Records"])
        self.tree.header().setToolTip("Click a heading to sort")
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        current_keys = {F.group_value(v) for v in current}
        null_colour = QColor(theme.data_null)
        for pos, (raw, text, count) in enumerate(entries):
            item = _ValueItem([text, "" if count is None else f"{count:,}"],
                              raw, count, pos if by_name else None)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, Qt.CheckState.Checked
                               if F.group_value(raw) in current_keys
                               else Qt.CheckState.Unchecked)
            item.setData(0, Qt.ItemDataRole.UserRole, raw)
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight
                                  | Qt.AlignmentFlag.AlignVCenter)
            if raw is None:
                f = item.font(0)
                f.setItalic(True)
                item.setFont(0, f)
                item.setForeground(0, null_colour)
            self.tree.addTopLevelItem(item)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents)
        # the list arrives sorted by value (by name for coded values);
        # clicking a heading re-sorts it
        self.tree.header().setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        self.tree.header().setSortIndicatorShown(True)
        self.tree.setSortingEnabled(True)
        self.tree.itemDoubleClicked.connect(lambda *_: self._apply())
        # a fixed, compact list: about six and a half rows, then it scrolls
        self.tree.ensurePolished()
        row_h = (self.tree.sizeHintForRow(0) if self.tree.topLevelItemCount()
                 else metrics.control_h)
        self.tree.setFixedHeight(self.tree.header().sizeHint().height()
                                 + int(row_h * 6.5) + 2 * self.tree.frameWidth())
        lay.addWidget(self.tree)
        if len(entries) >= 5000:
            note = QLabel("Showing the first 5,000 values — search to narrow.")
            note.setObjectName("gtsDim")
            lay.addWidget(note)
        row = QHBoxLayout()
        row.setSpacing(metrics.gap)
        for text, fn in (("All", lambda: self._set_all(True)),
                         ("None", lambda: self._set_all(False))):
            b = W.button(metrics, text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        ok = W.primary_button(metrics, "Apply", theme)
        ok.setFixedHeight(metrics.control_h)     # as tall as All / None
        ok.setIcon(icons.native(icons.FILTER))
        ok.clicked.connect(self._apply)
        row.addWidget(ok)
        lay.addLayout(row)

    def _items(self):
        return [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]

    def _filter(self, text):
        text = text.lower()
        for item in self._items():
            item.setHidden(text not in item.text(0).lower())

    def _set_all(self, state):
        check = Qt.CheckState.Checked if state else Qt.CheckState.Unchecked
        for item in self._items():
            if not item.isHidden():
                item.setCheckState(0, check)

    def _apply(self):
        values = [i.data(0, Qt.ItemDataRole.UserRole) for i in self._items()
                  if i.checkState(0) == Qt.CheckState.Checked]
        self.applied.emit(values)
        self.close()


class CalendarPopup(QFrame):
    picked = pyqtSignal(object)            # datetime.date

    def __init__(self, text, parent=None):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.cal = QCalendarWidget()
        self.cal.setGridVisible(False)
        try:
            d = FL.parse_date(text)
            self.cal.setSelectedDate(QDate(d.year, d.month, d.day))
        except FL.FilterError:
            pass
        self.cal.clicked.connect(self._done)
        self.cal.activated.connect(self._done)
        lay.addWidget(self.cal)

    def _done(self, qdate):
        self.picked.emit(datetime.date(qdate.year(), qdate.month(), qdate.day()))
        self.close()


# ============================================================================
# HEADER
# ============================================================================

class _ColumnFlash(QWidget):
    """A fading tint over one column of the header, so the eye finds the
    column Go to field scrolled to."""

    def __init__(self, colour, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.colour = QColor(colour)
        self.logical = -1
        self.level = 0.0
        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(1.0)
        self.anim.setEndValue(0.0)
        self.anim.setDuration(1400)
        self.anim.setEasingCurve(QEasingCurve.Type.InQuad)
        self.anim.valueChanged.connect(self._on_value)
        self.anim.finished.connect(self.hide)
        self.hide()

    def _on_value(self, value):
        self.level = float(value)
        self.update()

    def start(self, logical):
        self.logical = logical
        self.anim.stop()
        self.level = 1.0
        self.raise_()
        self.show()
        self.anim.start()

    def paintEvent(self, _event):
        p = QPainter(self)
        fill = QColor(self.colour)
        fill.setAlphaF(0.35 * self.level)
        p.fillRect(self.rect(), fill)
        edge = QColor(self.colour)
        edge.setAlphaF(self.level)
        p.setPen(QPen(edge, 2))
        p.drawRect(self.rect().adjusted(1, 1, -1, -1))
        p.end()


class ExplorerHeader(QHeaderView):
    """Horizontal header with profile, name and filter bands."""

    filterChanged = pyqtSignal(int, bool)
    profileClicked = pyqtSignal(int)
    layoutChanged = pyqtSignal()

    def __init__(self, theme, metrics, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.theme = theme
        self.metrics = metrics
        self.profile_h = ProfileCard.preferred_height(metrics)
        self.name_h = metrics.font_h + 12
        self.filter_h = metrics.compact_h + 6      # 24 px cells, 3 px margins
        self.profiles_visible = True
        self.cards = {}
        self.cells = {}
        self._name_press = False
        self.values_provider = None
        self.selected_cols = set()        # names highlighted as selected
        self.frozen = set()               # frozen columns: shown by the strip
        self.setSectionsClickable(True)
        self.setSectionsMovable(True)
        self.setHighlightSections(False)
        self.setSortIndicatorShown(True)
        self.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.setStretchLastSection(False)
        self.setMinimumSectionSize(96)
        self.setDefaultSectionSize(160)
        self.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft
                                 | Qt.AlignmentFlag.AlignVCenter)
        self.sectionResized.connect(self._on_geometry)
        self.sectionMoved.connect(self._on_geometry)
        self.geometriesChanged.connect(self.relayout)
        self._panel = QColor(theme.panel)
        self._band = QColor(theme.header)
        self._line = QColor(theme.border)
        self._flash = None

    # ------------------------------------------------------------------
    def rebuild(self, fields, kinds, shown=None):
        """Cards and filter boxes for *fields*; *shown* (logical index ->
        labels.Shown) the columns that show names for their values."""
        shown = shown or {}
        self.selected_cols = set()
        for w in list(self.cards.values()) + list(self.cells.values()):
            w.deleteLater()
        self.cards, self.cells = {}, {}
        vp = self.viewport()
        for logical, (fld, kind) in enumerate(zip(fields, kinds)):
            card = ProfileCard(logical, fld.name(), kind, self.theme,
                               self.metrics, vp)
            card.clicked.connect(self.profileClicked.emit)
            card.shown = shown.get(logical)
            cell = FilterCell(logical, fld.name(), kind, self.theme,
                              self.metrics, vp)
            cell.shown = shown.get(logical)
            cell.changed.connect(self.filterChanged.emit)
            cell.widthWanted.connect(self._grow_section)
            cell.values_provider = self._provide_values
            if kind == F.BOOL:
                self._make_bool_menu(cell)
            self.cards[logical] = card
            self.cells[logical] = cell
        self.relayout()

    def _grow_section(self, logical, width):
        if self.sectionSize(logical) < width:
            self.resizeSection(logical, width)

    def _provide_values(self, logical):
        return self.values_provider(logical) if self.values_provider else []

    def _make_bool_menu(self, cell):
        menu = QMenu(cell.op_btn)
        colour = self.theme.accent_text
        for symbol, text, op in (("", "any", None), ("✓", "true", "true"),
                                 ("✗", "false", "false"), ("∅", "is NULL", "null"),
                                 ("≠∅", "is not NULL", "notnull")):
            act = menu.addAction(icons.text_glyph(symbol, colour), text)
            act.setIconVisibleInMenu(True)
            act.triggered.connect(lambda _c=False, o=op, c=cell: c.set_bool(o))
        cell.op_btn.setMenu(menu)
        cell.op_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        cell.layout().setStretch(0, 1)

    def set_profiles_visible(self, visible):
        self.profiles_visible = visible
        self.updateGeometry()
        self.relayout()
        view = self.parent()
        if view is not None and hasattr(view, "updateGeometries"):
            view.updateGeometries()
        self.viewport().update()

    def total_height(self):
        return (self.profile_h if self.profiles_visible else 0) \
            + self.name_h + self.filter_h

    def sizeHint(self):
        size = super().sizeHint()
        return QSize(size.width(), self.total_height())

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        return QSize(size.width(), self.total_height())

    def name_top(self):
        return self.profile_h if self.profiles_visible else 0

    def visible_logicals(self):
        """Logical indices of shown columns, left to right."""
        out = []
        for visual in range(self.count()):
            logical = self.logicalIndex(visual)
            if not self.isSectionHidden(logical):
                out.append(logical)
        return out

    def logicals_in_view(self):
        width = self.viewport().width()
        out = []
        for logical in self.visible_logicals():
            if logical in self.frozen:   # always on screen, in the frozen strip
                out.append(logical)
                continue
            x = self.sectionViewportPosition(logical)
            if x + self.sectionSize(logical) > 0 and x < width:
                out.append(logical)
        return out

    # ------------------------------------------------------------------
    def paintSection(self, painter, rect, logical):
        top = self.name_top()
        painter.save()
        if top:
            painter.fillRect(QRect(rect.left(), rect.top(), rect.width(), top),
                             self._panel)
        band = QRect(rect.left(), rect.top() + top + self.name_h, rect.width(),
                     self.filter_h)
        painter.fillRect(band, self._band)
        painter.setPen(QPen(self._line, 1))
        painter.drawLine(band.bottomLeft(), band.bottomRight())
        painter.drawLine(band.topRight(), band.bottomRight())
        painter.restore()
        name_rect = QRect(rect.left(), rect.top() + top, rect.width(), self.name_h)
        if logical in self.selected_cols:
            self._paint_selected_name(painter, name_rect, logical)
        else:
            super().paintSection(painter, name_rect, logical)
        W.paint_sort_arrow(self, painter, name_rect, logical, self.theme.text_dim)

    def _paint_selected_name(self, painter, rect, logical):
        """A selected column's name: drawn by the style like every other
        name (same bold font, padding and alignment on every system), in its
        "checked" state, which the style sheet colours with the selection
        blue and an accent line."""
        opt = QStyleOptionHeader()
        self.initStyleOption(opt)
        init_for = getattr(self, "initStyleOptionForIndex", None)    # Qt6
        if init_for is not None:
            init_for(opt, logical)
        else:
            opt.section = logical
            opt.text = str(self.model().headerData(
                logical, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) or "")
            opt.textAlignment = self.defaultAlignment()
            opt.orientation = Qt.Orientation.Horizontal
        opt.rect = rect
        opt.state |= QStyle.StateFlag.State_On
        painter.save()
        self.style().drawControl(QStyle.ControlElement.CE_Header, opt, painter, self)
        painter.restore()

    def paintEvent(self, event):
        painter = QPainter(self.viewport())
        painter.fillRect(self.viewport().rect(), self._panel)
        painter.end()
        super().paintEvent(event)

    # mouse: only the name band sorts / moves / resizes -----------------
    def _pos(self, event):
        return event.position().toPoint() if hasattr(event, "position") \
            else event.pos()

    def _in_name_band(self, event):
        y = self._pos(event).y()
        top = self.name_top()
        return top <= y < top + self.name_h

    def mousePressEvent(self, event):
        if self._in_name_band(event):
            self._name_press = True
            super().mousePressEvent(event)
        else:
            event.accept()

    def mouseMoveEvent(self, event):
        if self._name_press or self._in_name_band(event):
            super().mouseMoveEvent(event)
        else:
            self.unsetCursor()
            event.accept()

    def mouseReleaseEvent(self, event):
        if self._name_press:
            self._name_press = False
            super().mouseReleaseEvent(event)
        else:
            event.accept()

    def mouseDoubleClickEvent(self, event):
        if self._in_name_band(event):
            super().mouseDoubleClickEvent(event)
        else:
            event.accept()

    # child placement ----------------------------------------------------
    def _on_geometry(self, *_args):
        self.relayout()
        self.layoutChanged.emit()

    def flash(self, logical):
        """Briefly tint a column's profile, name and filter (Go to field)."""
        if self._flash is None:
            self._flash = _ColumnFlash(self.theme.accent, self.viewport())
        self._flash.start(logical)
        self._place_flash()

    def _place_flash(self):
        flash = getattr(self, "_flash", None)    # relayout runs during __init__
        if flash is None or not flash.isVisible():
            return
        if self.isSectionHidden(flash.logical):
            flash.hide()
            return
        flash.setGeometry(self.sectionViewportPosition(flash.logical), 0,
                          self.sectionSize(flash.logical), self.viewport().height())
        flash.raise_()

    def relayout(self):
        self._place_flash()
        top = self.name_top()
        filt_y = top + self.name_h + 3
        width = self.viewport().width()
        vp = self.viewport()
        for logical, card in self.cards.items():
            cell = self.cells[logical]
            if logical in self.frozen:   # placed by the frozen strip's header
                continue
            for widget in (card, cell):  # back from the strip once unfrozen
                if widget.parent() is not vp:
                    widget.setParent(vp)
            if self.isSectionHidden(logical):
                card.hide()
                cell.hide()
                continue
            x = self.sectionViewportPosition(logical)
            w = self.sectionSize(logical)
            on_screen = x + w > 0 and x < width
            if self.profiles_visible and on_screen:
                card.setGeometry(x + 3, 3, max(10, w - 6), self.profile_h - 6)
                card.show()
            else:
                card.hide()
            if on_screen:
                cell.setGeometry(x + 3, filt_y, max(10, w - 6), self.filter_h - 6)
                cell.show()
            else:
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


# ============================================================================
# EXPANDED STATISTICS
# ============================================================================

RAW = Qt.ItemDataRole.UserRole + 1          # raw value a copy uses


class ProfileDetails(QFrame):
    """Full statistics of one column (opened by clicking its profile).

    Both tables are selectable (Ctrl+C copies the selected cells as raw
    values); the Copy and Export footer menus copy or save the summary,
    the distribution or everything, with the scope in *meta*."""

    filterRequested = pyqtSignal(int, object)      # logical, raw value
    exportRequested = pyqtSignal(str)              # "xlsx", "summary", "distribution"
    chartRequested = pyqtSignal()                  # Visualize Statistics

    def __init__(self, logical, name, kind, profile, scope_text, theme,
                 metrics, parent=None, meta=None, shown=None):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("gtsPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.logical = logical
        self.name = name
        self.kind = kind
        self.theme = theme
        self.meta = dict(meta or {})
        self.setMinimumWidth(360)
        self.setStyleSheet(
            f"QFrame#gtsPopup {{ background: {theme.card}; border: 1px solid "
            f"{theme.border}; border-radius: 4px; }}"
            f"QLabel#gtsDim {{ color: {theme.text_dim}; }}"
            f"QLabel#gtsCopied {{ color: {theme.success}; }}"
            f"QTableWidget#gtsStatsTable {{ background: transparent; border: none; }}"
            f"QTableWidget#gtsStatsTable::item {{ padding: 0px; }}"
            f"QTableWidget#gtsStatsTable::item:selected {{ background: {theme.selected};"
            f" color: {theme.selected_text}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)
        head = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icons.field(kind, theme).pixmap(QSize(16, 16)))
        head.addWidget(ic)
        title = QLabel(f"<b>{name}</b>")
        head.addWidget(title, 1)
        kind_lbl = QLabel(F.KIND_LABELS.get(kind, ""))
        kind_lbl.setObjectName("gtsDim")
        head.addWidget(kind_lbl)
        lay.addLayout(head)
        scope = QLabel(scope_text)
        scope.setObjectName("gtsDim")
        scope.setWordWrap(True)
        lay.addWidget(scope)

        self.summary = ST.summary(profile, kind, shown)
        self.dist = ST.distribution(profile, kind, shown)
        self.summary_view = self._summary_table(metrics)
        lay.addWidget(self.summary_view)
        self.dist_view = None
        if self.dist is not None:
            if self.dist.bins:
                self.dist_view = self._bins_table()
                lay.addWidget(self.dist_view)
            else:
                lay.addWidget(self._freq_table(profile, theme, metrics))
        for view in (self.summary_view, self.dist_view):
            if view is not None:
                view.installEventFilter(self)
        lay.addLayout(self._footer(metrics))
        self.fit()

    def fit(self):
        """Show every summary row (call again after a style sheet change)."""
        table = self.summary_view
        table.ensurePolished()
        row_h = table.fontMetrics().height() + 4
        for r in range(table.rowCount()):
            table.setRowHeight(r, row_h)
        table.setFixedHeight(row_h * table.rowCount() + 2 * table.frameWidth() + 2)

    # ------------------------------------------------------------------
    # tables
    # ------------------------------------------------------------------
    def _summary_table(self, metrics):
        """Statistic / value pairs looking like a plain list, but selectable."""
        table = QTableWidget(len(self.summary), 2)
        table.setObjectName("gtsStatsTable")
        table.horizontalHeader().setVisible(False)
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setFrameShape(QFrame.Shape.NoFrame)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setWordWrap(False)
        table.verticalHeader().setMinimumSectionSize(1)
        dim, text = QColor(self.theme.text_dim), QColor(self.theme.text)
        for r, (label, value, _share, shown) in enumerate(self.summary):
            key = QTableWidgetItem(label)
            key.setForeground(dim)
            key.setData(RAW, label)
            val = QTableWidgetItem(shown)
            val.setForeground(text)
            val.setData(RAW, value)
            val.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(r, 0, key)
            table.setItem(r, 1, val)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.setToolTip("Select values and press Ctrl+C to copy them")
        return table

    def _bins_table(self):
        tree = QTreeWidget()
        tree.setRootIsDecorated(False)
        tree.setHeaderLabels(self.dist.shown_header)
        tree.setMaximumHeight(220)
        self._fill_dist(tree)
        self._size_dist_columns(tree)
        return tree

    @staticmethod
    def _size_dist_columns(tree):
        """Records and Share as wide as their numbers, the value or bin
        column gets the rest (so "[1,074.275, 1,153.6)" is not cut)."""
        header = tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, tree.columnCount()):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)

    def _fill_dist(self, tree):
        tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        for raw, shown, key in zip(self.dist.rows, self.dist.shown, self.dist.keys):
            item = QTreeWidgetItem(list(shown))
            for col, value in enumerate(raw):
                item.setData(col, RAW, value)
            item.setData(0, Qt.ItemDataRole.UserRole, key)
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight)
            item.setTextAlignment(2, Qt.AlignmentFlag.AlignRight)
            tree.addTopLevelItem(item)

    def _freq_table(self, p, theme, metrics):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        search = QLineEdit()
        search.setPlaceholderText(f"Search {len(p.frequencies):,} values")
        search.setClearButtonEnabled(True)
        search.setFixedHeight(metrics.control_h)
        lay.addWidget(search)
        tree = QTreeWidget()
        tree.setRootIsDecorated(False)
        tree.setUniformRowHeights(True)
        tree.setHeaderLabels(self.dist.shown_header)
        tree.setMinimumHeight(220)
        self._fill_dist(tree)
        dim = QColor(theme.text_dim)
        for i in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(i)
            if item.text(0) != item.data(0, RAW):          # (empty string) and the like
                item.setForeground(0, dim)
            elif item.data(0, Qt.ItemDataRole.UserRole) != item.data(0, RAW):
                item.setToolTip(0, "Stored value: " + F.display_value(
                    item.data(0, Qt.ItemDataRole.UserRole)))
        self._size_dist_columns(tree)
        tree.setToolTip("Double-click a value to filter the column to it")
        tree.itemDoubleClicked.connect(self._on_value)

        def apply_search(text, t=tree):
            text = text.lower()
            for i in range(t.topLevelItemCount()):
                it = t.topLevelItem(i)
                it.setHidden(text not in it.text(0).lower())
        search.textChanged.connect(apply_search)
        lay.addWidget(tree)
        if p.frequencies_truncated:
            note = QLabel(f"Showing the {len(p.frequencies):,} most common of "
                          f"{p.distinct:,} distinct values.")
            note.setObjectName("gtsDim")
            lay.addWidget(note)
        hint = QLabel("Double-click a value to filter the column to it.")
        hint.setObjectName("gtsDim")
        lay.addWidget(hint)
        self.dist_view = tree
        return box

    def _on_value(self, item, _col):
        self.filterRequested.emit(self.logical, item.data(0, Qt.ItemDataRole.UserRole))
        self.close()

    # ------------------------------------------------------------------
    # copy and export
    # ------------------------------------------------------------------
    def _footer(self, metrics):
        row = QHBoxLayout()
        row.setSpacing(metrics.gap)
        self.chart_btn = W.button(metrics, "Chart…", icons.native(icons.CHART),
                                  "Visualize Statistics: a full chart of this column")
        self.chart_btn.setFixedHeight(metrics.compact_h)
        self.chart_btn.clicked.connect(self.chartRequested.emit)
        row.addWidget(self.chart_btn)
        row.addStretch(1)
        self.copied_label = QLabel("Copied")
        self.copied_label.setObjectName("gtsCopied")
        self.copied_label.setVisible(False)
        row.addWidget(self.copied_label)
        has_dist = self.dist is not None
        no_dist = "This column has no distribution table"
        copy_menu = QMenu(self)
        copy_menu.setToolTipsVisible(True)
        copy_menu.addAction("Summary Statistics").triggered.connect(
            lambda: self.copy_text(ST.summary_tsv(self.summary)))
        act = copy_menu.addAction("Distribution Table")
        act.setEnabled(has_dist)
        act.setToolTip("" if has_dist else no_dist)
        act.triggered.connect(lambda: self.copy_text(ST.distribution_tsv(self.dist)))
        copy_menu.addAction("Everything").triggered.connect(
            lambda: self.copy_text(ST.everything_tsv(self.meta, self.summary, self.dist)))
        export_menu = QMenu(self)
        export_menu.setToolTipsVisible(True)
        act = export_menu.addAction(icons.native(icons.XLSX), "Excel Workbook…")
        act.setEnabled(X.HAS_OPENPYXL)
        act.setToolTip("Summary and Distribution worksheets, with the layer, field, "
                       "filters and records" if X.HAS_OPENPYXL
                       else "Excel export needs the 'openpyxl' package")
        act.triggered.connect(lambda: self.exportRequested.emit("xlsx"))
        export_menu.addAction(icons.native(icons.CSV), "Summary as CSV…").triggered.connect(
            lambda: self.exportRequested.emit("summary"))
        act = export_menu.addAction(icons.native(icons.CSV), "Distribution as CSV…")
        act.setEnabled(has_dist)
        act.setToolTip("" if has_dist else no_dist)
        act.triggered.connect(lambda: self.exportRequested.emit("distribution"))
        self.copy_btn = W.button(metrics, "Copy", icons.native(icons.COPY),
                                 "Copy as a table that pastes into Excel", menu=copy_menu)
        self.export_btn = W.button(metrics, "Export", icons.native(icons.EXPORT),
                                   "Save the statistics to Excel or CSV", menu=export_menu)
        for btn in (self.copy_btn, self.export_btn):
            btn.setFixedHeight(metrics.compact_h)
            row.addWidget(btn)
        self.copy_menu, self.export_menu = copy_menu, export_menu
        return row

    def copy_text(self, text):
        if not text:
            return
        QGuiApplication.clipboard().setText(text)
        self.copied_label.setVisible(True)
        QTimer.singleShot(1500, self._hide_copied)

    def _hide_copied(self):
        try:
            self.copied_label.setVisible(False)
        except RuntimeError:             # the popup closed meanwhile
            pass

    def selection_tsv(self, view):
        """The selected cells of *view* as raw values (a grid, gaps empty)."""
        indexes = [i for i in view.selectionModel().selectedIndexes()]
        if not indexes:
            return ""
        rows = sorted({i.row() for i in indexes})
        cols = sorted({i.column() for i in indexes})
        cells = {(i.row(), i.column()): i.data(RAW) for i in indexes}
        return "\n".join("\t".join(ST.tsv_cell(cells.get((r, c))) if (r, c) in cells else ""
                                    for c in cols) for r in rows)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) \
                and event.matches(QKeySequence.StandardKey.Copy):
            if event.type() == QEvent.Type.ShortcutOverride:
                event.accept()           # ours, not the explorer's "Copy selected rows"
            else:
                self.copy_text(self.selection_tsv(obj))
            return True
        return super().eventFilter(obj, event)

    def data(self):
        """Everything an export needs (taken before the popup closes)."""
        return {"name": self.name, "meta": dict(self.meta), "summary": list(self.summary),
                "dist": self.dist}
