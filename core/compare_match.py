# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Pairing OLD and NEW features by location (Geometry and Table Compare).

Points pair with the nearest point within *distance*.  Lines and polygons
pair by overlap (the share they have in common), or, when they do not
overlap, within *distance*, nearer first.  Pairs are taken best first, each
feature once.  The pieces left over by a split (or a merge) are flagged
with the feature they came from; two candidates with the same score are
flagged *Ambiguous* (the lower feature ID is paired).

No Qt widgets: geometries in, pairs and flags out.
"""

import math
import time

from qgis.core import QgsSpatialIndex

POINT, LINE, POLYGON = "point", "line", "polygon"
NEAR, OVERLAP = "near", "overlap"
SPLIT, MERGED, AMBIGUOUS = "Split", "Merged", "Ambiguous"
FLAGS = (SPLIT, MERGED, AMBIGUOUS)
PIECE_SHARE = 0.5            # a split or merged piece: over half of it lies in the other
_SEGMENTS = 8                # buffer segments for lines
TICK_EVERY = 0.1             # seconds between two ticks (a window stays responsive)


def ticker(tick, every=TICK_EVERY):
    """A function to call for every item of a long loop: it calls *tick()*
    once *every* seconds at most (never when *tick* is None)."""
    if tick is None:
        return lambda: None
    last = [time.monotonic()]

    def poke():
        now = time.monotonic()
        if now - last[0] >= every:
            last[0] = now
            tick()
    return poke


class Result:
    """*pairs*: {old fid: (new fid, how, value)} (how: NEAR with the
    distance, OVERLAP with the share); *old_left* / *new_left*: the fids
    not paired, sorted; *flags*: {(side, fid): {flag: [other side's fids]}}
    with side "old" or "new"."""

    def __init__(self):
        self.pairs = {}
        self.old_left = []
        self.new_left = []
        self.flags = {}

    def flag(self, side, fid, name, other):
        ids = self.flags.setdefault((side, fid), {}).setdefault(name, [])
        if other not in ids:
            ids.append(other)
            ids.sort()

    def flags_of(self, old_fid=None, new_fid=None):
        """The flags of a row ({flag: (old fids, new fids)}): those of its
        OLD and its NEW feature together."""
        out = {}
        for side, fid in (("old", old_fid), ("new", new_fid)):
            if fid is None:
                continue
            for name, ids in self.flags.get((side, fid), {}).items():
                olds, news = out.setdefault(name, ([], []))
                (news if side == "old" else olds).extend(ids)
        return {k: (sorted(set(o)), sorted(set(n))) for k, (o, n) in out.items()}


def _present(g):
    return g is not None and not g.isNull() and not g.isEmpty()


def _round(x):
    """Scores compared to 6 significant digits, so noise (a CRS round trip)
    is a tie."""
    return 0.0 if x == 0 else round(x, 5 - int(math.floor(math.log10(abs(x)))))


class _Scorer:
    """The score of an (OLD, NEW) candidate: a sort key (smaller is better)
    and (how, value), or None when the two are too far apart."""

    def __init__(self, gtype, distance):
        self.gtype = gtype
        self.distance = distance
        self._buffers = {}

    def _buffer(self, side, fid, g):
        key = (side, fid)
        if key not in self._buffers:
            self._buffers[key] = g.buffer(self.distance, _SEGMENTS)
        return self._buffers[key]

    def shared(self, og, ng, o, n):
        """The share OLD and NEW have in common (0 to 1)."""
        if self.gtype == POLYGON:
            if not og.intersects(ng):
                return 0.0
            inter = og.intersection(ng).area()
            union = og.area() + ng.area() - inter
            return inter / union if union > 0 else 0.0
        total = og.length() + ng.length()
        if total <= 0:
            return 0.0
        if self.distance > 0:
            common = (og.intersection(self._buffer("new", n, ng)).length()
                      + ng.intersection(self._buffer("old", o, og)).length())
        else:
            common = 2 * og.intersection(ng).length()
        return min(common / total, 1.0)

    def piece(self, piece, whole, p, w, piece_side):
        """The share of *piece* that lies in *whole* (split and merge)."""
        if self.gtype == POLYGON:
            area = piece.area()
            return piece.intersection(whole).area() / area if area > 0 else 0.0
        length = piece.length()
        if length <= 0:
            return 0.0
        if self.distance > 0:
            other = "new" if piece_side == "old" else "old"
            inside = piece.intersection(self._buffer(other, w, whole)).length()
        else:
            inside = piece.intersection(whole).length()
        return min(inside / length, 1.0)

    def score(self, og, ng, o, n):
        if self.gtype != POINT:
            share = self.shared(og, ng, o, n)
            if share > 0:
                return (0, -_round(share)), (OVERLAP, share)
        d = og.distance(ng)
        if d > self.distance:
            return None
        return (1 if self.gtype != POINT else 0, _round(d)), (NEAR, d)


def match(old, new, gtype, distance, tick=None):
    """Pair *old* and *new* ({fid: QgsGeometry}, in one CRS) by location.
    *gtype*: POINT, LINE or POLYGON; *distance* in the CRS's units;
    *tick()* is called now and then (to keep a window responsive)."""
    result = Result()
    poke = ticker(tick)
    scorer = _Scorer(gtype, max(float(distance), 0.0))
    index = QgsSpatialIndex()
    new_ok = {}
    for fid, g in new.items():
        poke()
        if _present(g):
            index.addFeature(fid, g.boundingBox())
            new_ok[fid] = g
    old_ok = {fid: g for fid, g in old.items() if _present(g)}

    cands = []                   # (key, old fid, new fid, (how, value))
    for o, og in old_ok.items():
        poke()
        rect = og.boundingBox()
        rect.grow(scorer.distance)
        for n in index.intersects(rect):
            s = scorer.score(og, new_ok[n], o, n)
            if s is not None:
                cands.append((s[0], o, n, s[1]))
    cands.sort(key=lambda c: (c[0], c[1], c[2]))
    poke()

    used_old, used_new = set(), set()
    by_old, by_new = {}, {}
    for c in cands:
        poke()
        by_old.setdefault(c[1], []).append(c)
        by_new.setdefault(c[2], []).append(c)
    for key, o, n, how in cands:
        poke()
        if o in used_old or n in used_new:
            continue
        # a tie: another free feature with the same score
        for k2, o2, n2, _h in by_old[o]:
            if k2 == key and n2 != n and n2 not in used_new:
                result.flag("old", o, AMBIGUOUS, n2)
                result.flag("new", n2, AMBIGUOUS, o)
        for k2, o2, n2, _h in by_new[n]:
            if k2 == key and o2 != o and o2 not in used_old:
                result.flag("new", n, AMBIGUOUS, o2)
                result.flag("old", o2, AMBIGUOUS, n)
        result.pairs[o] = (n, how[0], how[1])
        used_old.add(o)
        used_new.add(n)

    result.old_left = sorted(set(old) - used_old)
    result.new_left = sorted(set(new) - used_new)
    if gtype == POINT:
        return result

    # the pieces left by a split (NEW) or a merge (OLD)
    paired_new = {n: o for o, (n, _h, _v) in result.pairs.items()}
    for n in result.new_left:
        poke()
        best = None
        for _k, o, _n, how in by_new.get(n, ()):
            if how[0] != OVERLAP or o not in result.pairs:
                continue
            share = scorer.piece(new_ok[n], old_ok[o], n, o, "new")
            if share > PIECE_SHARE and (best is None or share > best[0]):
                best = (share, o)
        if best is not None:
            result.flag("new", n, SPLIT, best[1])
            result.flag("old", best[1], SPLIT, n)
    for o in result.old_left:
        poke()
        best = None
        for _k, _o, n, how in by_old.get(o, ()):
            if how[0] != OVERLAP or n not in paired_new:
                continue
            share = scorer.piece(old_ok[o], new_ok[n], o, n, "old")
            if share > PIECE_SHARE and (best is None or share > best[0]):
                best = (share, n)
        if best is not None:
            result.flag("old", o, MERGED, best[1])
            result.flag("new", best[1], MERGED, o)
    return result

