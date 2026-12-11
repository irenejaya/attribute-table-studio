# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""
Coded values: what a field's widget shows for a stored value.

In *Layer Properties > Attributes Form* a field can store one value and show
another: Value Map (a code and its description), Value Relation and
Relation Reference (a key and a name from another table), Date/Time (a
display format).  QGIS's attribute table shows the widget's value, and so
does Attribute Explorer.

Only the shown text changes.  Reading, counting, filtering and sorting keep
working on the stored values; a :class:`Shown` is made once per field in the
main thread (from the widget's own list, or by reading the other table once,
up to :data:`READ_LIMIT` records) and is then plain data: a shown value is
one dictionary lookup, safe in a job's thread.
"""

import datetime
import json

from qgis.core import (Qgis, QgsExpression, QgsExpressionContext,
                       QgsExpressionContextUtils, QgsFeatureRequest, QgsMessageLog,
                       QgsProject, QgsValueMapFieldFormatter,
                       QgsValueRelationFieldFormatter)
from qgis.PyQt.QtCore import QDate, QDateTime, QTime

from . import fields as F
from . import filters as FL

LOG_TAG = "Attribute Table Studio"
READ_LIMIT = 100000            # a bigger other table is not read: stored values show

MAP, RELATION, REFERENCE, DATE = "map", "relation", "reference", "date"
KIND_NAMES = {MAP: "Value Map", RELATION: "Value Relation",
              REFERENCE: "Relation Reference", DATE: "Date/Time"}

# QGIS's stand-in for NULL in a Value Map list
_MAP_NULL = getattr(QgsValueMapFieldFormatter, "NULL_VALUE",
                    "{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}")
_NO_GEOMETRY = getattr(QgsFeatureRequest, "NoGeometry", None) or \
    QgsFeatureRequest.Flag.NoGeometry

# typed text filters that can be matched on the shown names
TEXT_FILTER_OPS = ("contains", "ncontains", "eq", "ne", "starts")


def key_text(value):
    """A stored value as text, as QGIS matches it with a widget's list
    (QVariant::toString): the number 2.0 is "2", as the code "2" is."""
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() and abs(value) < 1e15 \
            else repr(value)
    return F.display_value(value)


def split_multi(value):
    """The keys of a multiple choice ("{1,3}", a JSON list or a list), as
    QGIS's Value Relation reads them."""
    if isinstance(value, (list, tuple)):
        items = list(value)
    else:
        text = str(value).strip()
        if text.startswith("["):
            try:
                items = json.loads(text)
            except ValueError:
                return []
            if not isinstance(items, list):
                return []
        elif text.startswith("{") and text.endswith("}"):
            items, word, quoted, escaped = [], "", False, False
            for ch in text[1:-1]:
                if escaped:
                    word, escaped = word + ch, False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    quoted = not quoted
                elif ch == "," and not quoted:
                    items.append(word.strip())
                    word = ""
                else:
                    word += ch
            if word.strip():
                items.append(word.strip())
        else:
            return []
    return [key_text(v) for v in items if not F.is_null(v) and key_text(v) != ""]


class Shown:
    """What one field's widget shows: a name for each stored value it knows
    (*table*: key text -> name) or a display format (*fmt*, Date/Time)."""

    def __init__(self, kind, field, table=None, fmt="", multi=False, source=""):
        self.kind = kind
        self.field = field                  # a copy of the QgsField
        self.table = dict(table or {})
        self.fmt = fmt
        self.multi = multi
        self.source = source                # the other table's name
        self.order = list(self.table)       # a multiple choice lists names in this order

    @property
    def by_name(self):
        """Sorting and typed filters follow the names (as QGIS sorts a Value
        Map); a date sorts as a date, a multiple choice by its stored text."""
        return self.kind != DATE and not self.multi

    def describe(self):
        """Text for the column name's tooltip."""
        if self.kind == DATE:
            return f"Date/Time widget: shown as {self.fmt}"
        where = f" from {self.source}" if self.source else ""
        return f"{KIND_NAMES[self.kind]} widget: shows names{where}"

    def text(self, value):
        """The shown text of a non-NULL stored value, as QGIS shows it."""
        if self.kind == DATE:
            return format_date(value, self.fmt)
        if self.multi:
            keys = set(split_multi(value))
            return "{" + ", ".join(self.table[k] for k in self.order if k in keys) + "}"
        key = key_text(value)
        name = self.table.get(key)
        if name is not None:
            return name
        if self.kind == MAP:                # as QGIS: the value in brackets
            return f"({F.cell_text(self.field, value)})"
        if self.kind == RELATION:
            return f"({key})"
        return key                          # Relation Reference: the stored value

    def matching(self, op, text, case_sensitive=False):
        """The stored values (as the field holds them) whose name matches
        typed text with *op* (its positive twin for a "not" operator)."""
        op = FL.NEGATED.get(op, op)
        if not case_sensitive and op != "eq":
            text = text.lower()
        out = []
        for key, name in self.table.items():
            seen = name if case_sensitive or op == "eq" else name.lower()
            if (op == "eq" and seen == text) or (op == "starts" and seen.startswith(text)) \
                    or (op == "contains" and text in seen):
                out.append(self.stored(key))
        return out

    def stored(self, key):
        """A key text as the field's own value (2 for "2" in a number field)."""
        kind = F.field_kind(self.field)
        try:
            if kind == F.INTEGER:
                return int(key)
            if kind == F.REAL:
                return float(key)
        except ValueError:
            pass
        return key


def format_date(value, fmt):
    """A date, date and time or time in *fmt*, as QGIS's Date/Time widget
    shows it; anything else as its text."""
    v = value
    if isinstance(v, datetime.datetime):
        v = QDateTime(QDate(v.year, v.month, v.day),
                      QTime(v.hour, v.minute, v.second, v.microsecond // 1000))
    elif isinstance(v, datetime.date):
        v = QDate(v.year, v.month, v.day)
    elif isinstance(v, datetime.time):
        v = QTime(v.hour, v.minute, v.second, v.microsecond // 1000)
    if isinstance(v, QDate):
        v = QDateTime(v, QTime(0, 0, 0))
    if isinstance(v, (QDateTime, QTime)) and v.isValid():
        return v.toString(fmt)
    return F.display_value(value)


def translate(flt, shown, case_sensitive=False):
    """Typed text filters on a field that shows names, as filters on its
    stored values: [filter, ...] (the "is one of" the matching values; two
    that match nothing when none matches), [] for none at all, or None when
    the filter stays as it is."""
    if shown is None or not shown.by_name or flt.op not in TEXT_FILTER_OPS \
            or flt.kind != F.TEXT:
        return None
    keys = shown.matching(flt.op, str(flt.value), case_sensitive)
    negative = flt.op in FL.NEGATED
    if keys:
        return [FL.ColumnFilter(flt.field, flt.kind, "notin" if negative else "in",
                                values=keys)]
    if negative:                      # nothing left out: every record
        return []
    return [FL.ColumnFilter(flt.field, flt.kind, "null"),       # no record
            FL.ColumnFilter(flt.field, flt.kind, "notnull")]


# ----------------------------------------------------------------------------
# Making them (main thread)
# ----------------------------------------------------------------------------

def widget_setup(layer, idx):
    """The widget QGIS's attribute table uses for field *idx* (its own
    choice when none is set: a relation's field shows the parent's name)."""
    try:
        from qgis.gui import QgsGui
        registry = QgsGui.editorWidgetRegistry()
        best = (registry.findBest(layer, layer.fields().at(idx).name())
                if registry is not None else None)
    except Exception:                      # noqa: BLE001  (no GUI: the set one)
        best = None
    return best if best is not None else layer.editorWidgetSetup(idx)


def shown_for(layer, idx, project=None):
    """(Shown or None, note) for field *idx* of *layer*; *note* says why a
    widget with names shows the stored values (its other table too big)."""
    project = project or QgsProject.instance()
    setup = widget_setup(layer, idx)
    wtype = setup.type()
    cfg = setup.config() or {}
    field = layer.fields().at(idx)
    try:
        if wtype == "ValueMap":
            return _value_map(field, cfg), ""
        if wtype == "ValueRelation":
            return _value_relation(field, cfg, project)
        if wtype == "RelationReference":
            return _relation_reference(layer, field, cfg, project)
        if wtype == "DateTime":
            return _date_time(field, cfg), ""
    except Exception as exc:               # noqa: BLE001  (shown as stored)
        QgsMessageLog.logMessage(f"{layer.name()} › {field.name()}: shows the stored "
                                 f"values ({wtype}: {exc})", LOG_TAG,
                                 Qgis.MessageLevel.Warning)
    return None, ""


def _value_map(field, cfg):
    entries = []
    m = cfg.get("map")
    if isinstance(m, list):
        for item in m:
            if isinstance(item, dict):
                entries.extend(item.items())
    elif isinstance(m, dict):
        entries = list(m.items())
    table = {}
    for name, code in entries:
        if F.is_null(code) or str(code) == _MAP_NULL:
            continue
        table.setdefault(key_text(code), str(name))     # QGIS shows the first
    return Shown(MAP, field, table) if table else None


def _too_big(other):
    count = other.featureCount()
    return count is not None and count > READ_LIMIT


def _big_note(other):
    return (f"Shows the stored values: {other.name()} has more than "
            f"{READ_LIMIT:,} records")


def _value_relation(field, cfg, project):
    other = QgsValueRelationFieldFormatter.resolveLayer(cfg, project)
    if other is None or not other.isValid():
        return None, ""
    if _too_big(other):
        return None, _big_note(other)
    fields = other.fields()
    key_i = fields.lookupField(cfg.get("Key") or "")
    val_i = fields.lookupField(cfg.get("Value") or "")
    if key_i < 0 or val_i < 0:
        return None, ""
    req = QgsFeatureRequest().setFlags(_NO_GEOMETRY).setLimit(READ_LIMIT + 1)
    expr = cfg.get("FilterExpression") or ""
    if expr and not QgsValueRelationFieldFormatter.expressionRequiresFormScope(expr):
        req.setExpressionContext(QgsExpressionContext(
            QgsExpressionContextUtils.globalProjectLayerScopes(other)))
        req.setFilterExpression(expr)
    else:
        req.setSubsetOfAttributes([key_i, val_i])
    items = []
    for feat in other.getFeatures(req):
        key = feat.attribute(key_i)
        if F.is_null(key):
            continue
        name = feat.attribute(val_i)
        items.append((key, "" if F.is_null(name) else F.display_value(name)))
    if len(items) > READ_LIMIT:
        return None, _big_note(other)
    if cfg.get("OrderByValue"):
        items.sort(key=lambda kv: (kv[1].lower(), kv[1]))
    else:
        items.sort(key=lambda kv: F.sort_key(F.group_value(kv[0])))
    table = {}
    for key, name in items:
        table.setdefault(key_text(key), name)
    multi = bool(cfg.get("AllowMulti"))
    return Shown(RELATION, field, table, multi=multi, source=other.name()), ""


def _relation_reference(layer, field, cfg, project):
    rel = project.relationManager().relation(cfg.get("Relation") or "")
    if not rel.isValid() or rel.referencingLayerId() != layer.id() \
            or len(rel.referencingFields()) != 1:
        return None, ""
    parent = rel.referencedLayer()
    if parent is None or not parent.isValid():
        return None, ""
    if _too_big(parent):
        return None, _big_note(parent)
    key_i = rel.referencedFields()[0]
    expr = QgsExpression(parent.displayExpression())
    ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(parent))
    expr.prepare(ctx)
    req = QgsFeatureRequest().setFlags(_NO_GEOMETRY).setLimit(READ_LIMIT + 1)
    table, n = {}, 0
    for feat in parent.getFeatures(req):
        n += 1
        key = feat.attribute(key_i)
        if F.is_null(key):
            continue
        ctx.setFeature(feat)
        name = expr.evaluate(ctx)
        if expr.hasEvalError():
            name = key
        table.setdefault(key_text(key), "" if F.is_null(name) else F.display_value(name))
    if n > READ_LIMIT:
        return None, _big_note(parent)
    return Shown(REFERENCE, field, table, source=parent.name()), ""


def _date_time(field, cfg):
    if F.field_kind(field) not in (F.DATE, F.DATETIME, F.TIME):
        return None
    fmt = cfg.get("display_format") or ""
    if not fmt:
        return None
    try:
        from qgis.core import QgsDateTimeFieldFormatter
        default = QgsDateTimeFieldFormatter.defaultDisplayFormat(field.type())
    except Exception:                      # noqa: BLE001  (an older QGIS)
        default = None
    if fmt == default:
        return None                        # what the table shows already
    return Shown(DATE, field, fmt=fmt)


def shown_fields(layer, project=None):
    """({field index: Shown}, {field index: note}) for every field of *layer*."""
    shown, notes = {}, {}
    if layer is None:
        return shown, notes
    for idx in range(layer.fields().count()):
        s, note = shown_for(layer, idx, project)
        if s is not None:
            shown[idx] = s
        elif note:
            notes[idx] = note
    return shown, notes
