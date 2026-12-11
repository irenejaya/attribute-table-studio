# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""
The two tables of a column's statistics popup - the summary and the
distribution (histogram bins or value frequencies) - in two forms: the
text the popup shows, and the raw values copies and exports use (full
precision, counts as numbers, shares as fractions 0-1).
"""

from . import fields as F
from . import stats as S
from .export import export_value

SUMMARY_HEADER = ["Statistic", "Value", "Share"]


def fmt_pct(n, base):
    """'0%', '<1%', '93%', '>99%', '100%' (never rounds up to a false 100%)."""
    if not base or not n:
        return "0%"
    p = 100.0 * n / base
    if p < 1:
        return "<1%"
    if n < base and p >= 99.5:
        return ">99%"
    return f"{p:.0f}%"


def fmt_value(value, kind):
    """Short display of a statistic (min / max / earliest ...)."""
    if value is None:
        return F.NULL_TEXT
    if kind in F.NUMERIC:
        return F.format_number(value)
    return F.display_value(value)


def _share(n, base):
    return n / base if base else None


def _names(shown):
    """*shown* (labels.Shown) gives names for stored values (not a date)."""
    return shown is not None and shown.kind != "date"


def summary(p, kind, shown=None):
    """[(statistic, value, share or None, shown text)] in popup order.
    *shown*: the field's widget shows names (no sum or mean of codes) or
    dates in its display format."""
    rows = []

    def add(label, value, shown, share=None):
        rows.append((label, value, share, shown))

    add("Records in scope", p.count, f"{p.count:,}")
    for label, n in (("Non-NULL", p.non_null), ("Missing (NULL)", p.missing),
                     ("Distinct (non-NULL)", p.distinct)):
        add(label, n, f"{n:,}  ({fmt_pct(n, p.count)})", _share(n, p.count))
    if kind in F.NUMERIC and _names(shown):
        if p.invalid:
            add("Invalid (NaN / infinite)", p.invalid, f"{p.invalid:,}")
    elif kind in F.NUMERIC:
        add("Valid numbers", p.valid, f"{p.valid:,}")
        if p.valid:
            for label, value in (("Sum", p.total), ("Mean", p.mean), ("Median", p.median),
                                 ("Minimum", p.minimum), ("Maximum", p.maximum),
                                 ("Std dev (population)", p.std)):
                add(label, value, F.format_number(value))
        if p.invalid:
            add("Invalid (NaN / infinite)", p.invalid, f"{p.invalid:,}")
    elif kind in F.TEMPORAL:
        if p.valid:
            for label, value in (("Earliest", p.earliest), ("Latest", p.latest)):
                text = shown.text(value) if shown is not None and value is not None \
                    else fmt_value(value, kind)
                add(label, value, text)
        if p.invalid:
            add("Invalid", p.invalid, f"{p.invalid:,}")
    elif kind == F.BOOL:
        for label, n in (("true", p.true_count), ("false", p.false_count)):
            add(label, n, f"{n:,}  ({fmt_pct(n, p.count)})", _share(n, p.count))
        add("Denominator", p.count, f"{p.count:,} records in scope")
    else:
        add("Empty strings", p.blank, f"{p.blank:,}")
        add("Whitespace only", p.whitespace, f"{p.whitespace:,}")
    return rows


class Distribution:
    """*header* for copies and exports, *shown_header* for the popup;
    *rows* raw (label, count, share), *shown* the popup text."""

    def __init__(self, header, shown_header, rows, shown, note="", keys=None, bins=False):
        self.header = header
        self.shown_header = shown_header
        self.rows = rows
        self.shown = shown
        self.note = note
        self.keys = keys if keys is not None else [r[0] for r in rows]  # stored values
        self.bins = bins


def distribution(p, kind, shown=None):
    """The popup's distribution table, or None when it shows none.  *shown*:
    the field's widget shows names, which the table lists (with the counts
    of the stored values)."""
    names = _names(shown) and bool(p.frequencies)
    if (kind in F.NUMERIC or kind in F.TEMPORAL) and not names:
        if not p.bins or len(p.bins) < 2:
            return None
        fmt = (lambda v: F.key_to_text(v, kind)) if kind in F.TEMPORAL \
            else F.format_number
        rows, shown = [], []
        for i, (lo, hi, count) in enumerate(p.bins):
            label = S.bin_label(lo, hi, i == len(p.bins) - 1, p.integer_bins, fmt)
            rows.append((label, count, _share(count, p.valid)))
            shown.append((label, f"{count:,}", fmt_pct(count, p.valid)))
        return Distribution(["Bin", "Records", "Share"], ["Bin", "Records", "Share"],
                            rows, shown, bins=True)
    if kind == F.BOOL or not p.frequencies:
        return None
    named = shown if names else None
    rows, shown, keys = [], [], []
    for value, count in p.frequencies:
        text = value
        if named is not None and value != "":
            text = named.text(value)            # the name (the stored value: keys)
        label = text if text != "" else "(empty string)"
        if text and not text.strip():
            label = f"(whitespace ×{len(text)})"
        rows.append((text, count, _share(count, p.non_null)))
        shown.append((label, f"{count:,}", fmt_pct(count, p.non_null)))
        keys.append(value)
    note = (f"The {len(p.frequencies):,} most common of {p.distinct:,} distinct values"
            if p.frequencies_truncated else "")
    return Distribution(["Value", "Records", "Share of non-NULL"],
                        ["Value", "Records", "% of non-NULL"], rows, shown, note, keys)


# ----------------------------------------------------------------------------
# tab separated text (pastes into Excel as a table)
# ----------------------------------------------------------------------------

def tsv_cell(value):
    return export_value(value).replace("\t", " ").replace("\r", " ").replace("\n", " ")


def tsv(header, rows):
    lines = ["\t".join(header)] if header else []
    lines += ["\t".join(tsv_cell(v) for v in row) for row in rows]
    return "\n".join(lines)


def summary_tsv(rows):
    return tsv(SUMMARY_HEADER, [(label, value, share) for label, value, share, _s in rows])


def distribution_tsv(dist):
    return tsv(dist.header, dist.rows) if dist is not None else ""


def everything_tsv(meta, rows, dist):
    """Scope (layer, field, filters, records), the summary and the
    distribution, separated by blank lines."""
    parts = [tsv([], [(k, v) for k, v in meta.items()]), summary_tsv(rows)]
    if dist is not None:
        if dist.note:
            parts[0] += "\n" + tsv([], [("Distribution", dist.note)])
        parts.append(distribution_tsv(dist))
    return "\n\n".join(parts)
