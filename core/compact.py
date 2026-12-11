# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""
Compact record lists for big layers (no QGIS needed, unit tested).

The Attribute Explorer keeps the ids of the records it shows as 8-byte
numbers (``array('q')``) instead of a Python list: about 80 MB at 10
million records instead of about 400 MB.  :class:`RowIndex` finds a
record's row without a dictionary of every record (which alone took
another gigabyte at 10 million): when the ids ascend (the usual order) it
searches the list itself; otherwise it builds a sorted copy with the row
of each id once it is first needed.

numpy does the searching when QGIS has it (it nearly always does); plain
Python works the same, slower.
"""

import bisect
from array import array

from . import fields as F

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:                 # pragma: no cover - QGIS ships numpy
    np = None
    HAS_NUMPY = False

USE_NUMPY = HAS_NUMPY            # tests switch this off to check plain Python


def _np():
    return np if USE_NUMPY else None


def ids(values=()):
    """Feature ids as a compact list (an ``array('q')`` is kept as is)."""
    if isinstance(values, array) and values.typecode == "q":
        return values
    xp = _np()
    if xp is not None and isinstance(values, xp.ndarray):
        return array("q", values.astype(xp.int64, copy=False).tobytes())
    return array("q", values)


def view(values):
    """numpy view of a compact list (no copy), or None without numpy."""
    xp = _np()
    if xp is None or not len(values):
        return None
    return xp.frombuffer(values, dtype=xp.int64)


def ascending(values):
    """True when the ids strictly ascend."""
    n = len(values)
    if n < 2:
        return True
    a = view(values)
    if a is not None:
        return bool((a[1:] > a[:-1]).all())
    return all(values[i] < values[i + 1] for i in range(n - 1))


def take(values, order):
    """``values`` in the order of the row numbers *order*, compact."""
    a = view(values)
    if a is not None:
        return ids(a[np.asarray(order, dtype=np.int64)])
    return array("q", (values[i] for i in order))


def sort_ids(values):
    """The ids ascending (feature id order), compact."""
    a = view(values)
    if a is not None:
        return ids(np.sort(a))
    return array("q", sorted(values))


def without_rows(values, rows):
    """*values* with the entries at the row numbers *rows* (any order)
    taken out, compact; the order of the rest is kept."""
    drop = sorted(set(rows))
    a = view(values)
    if a is not None:
        return ids(np.delete(a, np.asarray(drop, dtype=np.int64)))
    out = array("q", values)
    for row in reversed(drop):
        del out[row]
    return out


def with_ids(values, new):
    """The ascending list *values* with the ids *new* put in their places
    (ids already in it are skipped), compact and still ascending."""
    a = view(values)
    if a is not None:
        q = np.unique(np.fromiter((int(f) for f in new), dtype=np.int64, count=len(new)))
        pos = np.searchsorted(a, q)
        inside = pos < len(a)
        there = np.zeros(len(q), dtype=bool)
        there[inside] = a[pos[inside]] == q[inside]
        return ids(np.insert(a, pos[~there], q[~there]))
    out = array("q", values)
    for fid in sorted({int(f) for f in new}):
        i = bisect.bisect_left(out, fid)
        if i == len(out) or out[i] != fid:
            out.insert(i, fid)
    return out


class RowIndex:
    """Rows of feature ids in a compact list, built when first needed."""

    def __init__(self, values):
        self.values = values
        self._ready = False
        self._ascending = True
        self._keys = None            # sorted ids (when the list is not)
        self._rows = None            # the row of each sorted id
        self._dict = None            # plain Python fallback for any order

    def build(self):
        """Prepare now (in a background job): later look-ups do not sort."""
        self._build()
        return self

    def _build(self):
        if self._ready:
            return
        self._ready = True
        self._ascending = ascending(self.values)
        if self._ascending:
            return
        a = view(self.values)
        if a is not None:
            order = np.argsort(a, kind="stable")
            self._keys = a[order]
            self._rows = order
        else:
            self._dict = {f: i for i, f in enumerate(self.values)}

    def without(self, rows, values):
        """The index of *values*: this index's list with the row numbers
        *rows* taken out (:func:`without_rows`), with no new sort (a sorted
        table of millions of records loses a deleted record at once)."""
        out = RowIndex(values)
        if not self._ready:
            return out
        out._ready = True
        out._ascending = self._ascending     # a part of an ascending list ascends
        if self._ascending:
            return out
        if self._dict is not None:
            out._dict = {f: i for i, f in enumerate(values)}
            return out
        gone = np.asarray(sorted(set(rows)), dtype=np.int64)
        keep = ~np.isin(self._rows, gone)
        kept = self._rows[keep]
        out._keys = self._keys[keep]
        out._rows = kept - np.searchsorted(gone, kept)     # rows above move up
        return out

    def ascends(self):
        """True when the list is in feature id order (ascending)."""
        self._build()
        return self._ascending

    @classmethod
    def of_ascending(cls, values):
        """The index of a list known to ascend (no check, no sort)."""
        out = cls(values)
        out._ready = True
        return out

    def row(self, fid):
        """Row of *fid*, or None when it is not in the list."""
        try:
            fid = int(fid)
        except (TypeError, ValueError):
            return None
        self._build()
        values = self.values
        if self._ascending:
            i = bisect.bisect_left(values, fid)
            return i if i < len(values) and values[i] == fid else None
        if self._dict is not None:
            return self._dict.get(fid)
        keys = self._keys
        i = int(np.searchsorted(keys, fid))
        if i < len(keys) and keys[i] == fid:
            return int(self._rows[i])
        return None

    def rows(self, fids):
        """Rows of those of *fids* that are in the list (any order)."""
        if not fids or not len(self.values):
            return []
        self._build()
        xp = _np()
        if xp is None or self._dict is not None:
            out = []
            for f in fids:
                r = self.row(f)
                if r is not None:
                    out.append(r)
            return out
        q = np.fromiter((int(f) for f in fids), dtype=np.int64, count=len(fids))
        keys = view(self.values) if self._ascending else self._keys
        pos = np.searchsorted(keys, q)
        inside = pos < len(keys)
        pos_in = pos[inside]
        found = keys[pos_in] == q[inside]
        pos_found = pos_in[found]
        rows = pos_found if self._ascending else self._rows[pos_found]
        return rows.tolist()

    def count(self, fids):
        """How many of *fids* are in the list."""
        return len(self.rows(fids))

    def first(self, fids):
        """The smallest row of *fids* in the list, or None."""
        rows = self.rows(fids)
        return min(rows) if rows else None


def _with_nulls(present, missing, desc, xp=None):
    """The sorted records with the NULL ones: NULL is the smallest value, so
    first in an ascending sort and last in a descending one."""
    parts = [present, missing] if desc else [missing, present]
    if xp is not None:
        return xp.concatenate(parts)
    return list(parts[0]) + list(parts[1])


def name_key(name, value):
    """Sort key of *value* by its shown name, then by itself."""
    shown = name(value)
    return (shown.lower(), shown, sort_value(value))


def sort_value(value):
    return (0, value) if isinstance(value, (int, float)) else (1, str(value).lower(),
                                                               str(value))


def order_by_name(vals, name, desc=False):
    """Positions of numbers *vals* (a list or a numpy array) sorted by
    their shown names, ties in reading order (also descending).  The values
    are sorted once; the blocks of equal values are then put in the order
    of their names, without a second sort."""
    xp = _np()
    if xp is None or isinstance(vals, list):
        keyed = {v: name_key(name, v) for v in set(vals)}
        # Python's sort keeps ties in reading order, also reversed
        return sorted(range(len(vals)), key=lambda i: keyed[vals[i]], reverse=desc)
    o = xp.argsort(vals, kind="stable")
    sv = vals[o]
    starts = xp.flatnonzero(xp.concatenate(([True], sv[1:] != sv[:-1])))
    ends = xp.append(starts[1:], sv.size)
    distinct = sv[starts].tolist()
    blocks = sorted(range(len(distinct)), key=lambda i: name_key(name, distinct[i]),
                    reverse=desc)
    if len(blocks) == 1:
        return o
    return xp.concatenate([o[starts[i]:ends[i]] for i in blocks])


class SortKeys:
    """The sort key of each record as a scan reads it, kept compact:
    numbers and dates as 8-byte values, text as codes.  :meth:`order`
    gives exactly the order of ``sort_key(group_value(v))`` (NULL as the
    smallest value, as QGIS's attribute table sorts: first ascending, last
    descending; ties in reading order, *desc* reversed with ties still in
    reading order),
    sorted by numpy, which lets QGIS's screen run while it sorts (Python's
    own sort holds it: about 5 seconds at 10 million records).  Values of
    mixed kinds fall back to Python's sort of the full keys."""

    def __init__(self):
        self.mode = None             # "num", "date", "text", "obj"
        self.null = bytearray()      # per record: 1 = NULL (the smallest value)
        self.vals = array("d")       # num / date keys of the non-NULL records
        self.codes = array("i")      # text: codes of the non-NULL records
        self.index = {}              # text -> code
        self.objs = None             # obj: full sort keys of the non-NULL records

    def _to_objects(self):
        """Mixed kinds: the full sort keys of what was read so far."""
        if self.mode == "num":
            objs = [(1, v) for v in self.vals]
        elif self.mode == "date":
            objs = [(2, v) for v in self.vals]
        elif self.mode == "text":
            labels = [None] * len(self.index)
            for text, code in self.index.items():
                labels[code] = text
            objs = [(3, labels[c].lower(), labels[c]) for c in self.codes]
        else:
            objs = []
        self.mode, self.objs = "obj", objs
        self.vals, self.codes, self.index = array("d"), array("i"), {}

    def add(self, v):
        t = type(v)
        if t is float or t is int or t is bool:
            mode, key = "num", float(v)
        elif t is str:
            mode, key = "text", v
        elif v is None or F.is_null(v):
            self.null.append(1)
            return
        elif hasattr(v, "toJulianDay") and not hasattr(v, "toMSecsSinceEpoch") \
                and v.isValid():                       # a valid QDate
            mode, key = "date", float(v.toJulianDay() - F._JULIAN_OFFSET)
        else:
            full = F.sort_key(F.group_value(v))
            if full[0] == 2:
                mode, key = "date", full[1]
            else:
                mode, key = "obj", full
        self.null.append(0)
        if self.mode is None:
            self.mode = mode
        elif mode != self.mode and self.mode != "obj":
            self._to_objects()                   # mixed kinds: full keys from now
        if self.mode == "obj":
            self.objs.append(key if mode == "obj" else F.sort_key(F.group_value(v)))
        elif mode == "text":
            code = self.index.get(key)
            if code is None:
                code = self.index[key] = len(self.index)
            self.codes.append(code)
        else:
            self.vals.append(key)

    def __len__(self):
        return len(self.null)

    def order(self, desc=False, name=None):
        """Row numbers in sorted order (numpy array, or a list without
        numpy).  *name* (value -> shown text: a Value Map's description)
        sorts by the shown names instead, as QGIS's attribute table does."""
        xp = _np()
        n = len(self.null)
        present = [i for i in range(n) if not self.null[i]] if xp is None else \
            xp.flatnonzero(xp.frombuffer(self.null, dtype=xp.uint8) == 0) if n else \
            xp.zeros(0, dtype=xp.int64)
        missing = [i for i in range(n) if self.null[i]] if xp is None else \
            xp.flatnonzero(xp.frombuffer(self.null, dtype=xp.uint8) == 1) if n else \
            xp.zeros(0, dtype=xp.int64)
        if self.mode == "num" and name is not None and len(present):
            vals = list(self.vals) if xp is None else xp.frombuffer(self.vals,
                                                                    dtype=xp.float64)
            o = order_by_name(vals, name, desc)
            o = [present[i] for i in o] if xp is None else present[o]
            return _with_nulls(o, missing, desc, xp)
        if self.mode == "text":
            labels = sorted(self.index, key=(lambda t: name_key(name, t)) if name
                            else (lambda t: (t.lower(), t)))
            rank = {t: r for r, t in enumerate(labels)}
            by_code = [0] * len(self.index)
            for text, code in self.index.items():
                by_code[code] = rank[text]
            if xp is not None:
                keys = xp.asarray(by_code, dtype=xp.int64)[
                    xp.frombuffer(self.codes, dtype=xp.int32)] if len(self.codes) else \
                    xp.zeros(0, dtype=xp.int64)
            else:
                keys = [by_code[c] for c in self.codes]
        elif self.mode in ("num", "date"):
            keys = xp.frombuffer(self.vals, dtype=xp.float64) if (xp is not None and
                                                                   len(self.vals)) \
                else (list(self.vals) if xp is None else xp.zeros(0))
        elif self.mode == "obj":
            idx = sorted(range(len(self.objs)), key=self.objs.__getitem__, reverse=desc)
            if xp is not None:
                return _with_nulls(present[xp.asarray(idx, dtype=xp.int64)], missing, desc, xp)
            return _with_nulls([present[i] for i in idx], missing, desc)
        else:
            keys = None
        if keys is None or not len(present):
            return _with_nulls(present, missing, desc, xp)
        if xp is None:
            idx = sorted(range(len(keys)), key=keys.__getitem__, reverse=desc)
            return _with_nulls([present[i] for i in idx], missing, desc)
        o = xp.argsort(-keys if desc else keys, kind="stable")
        return _with_nulls(present[o], missing, desc, xp)
