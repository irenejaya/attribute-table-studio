# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""
One big read of features at a time, across the tools.

Two worker threads reading features at once hand Python's lock to each
other at every feature, and both take about six times as long as one after
the other (two reads of a million records: 34 s together, 2.7 s each
alone).  So background reads take turns in a lane, a few thousand features
at a time:

- Attribute Explorer's reads (:func:`.scan.scan`) are urgent: they go
  before the others, which wait until no urgent read is left.
- Reads with the same right (two urgent, or two others: Pivot Table, Data
  Plot, Visualize Statistics) take turns of about a twentieth of a second,
  so a short read never waits for a long one to finish.

Only worker threads use the lane: the GUI thread never waits for it.  A job
waiting for it stops waiting when it is cancelled (``job.check()`` raises).
"""

import itertools
import threading
import time
from contextlib import contextmanager

TURN = 0.05                             # seconds a read keeps the lane while others wait


class ReadLane:
    """The lane (see the module).  A reader holds it with :meth:`hold` and
    calls :meth:`turn` every few thousand features; a thread may hold it
    again inside its own hold."""

    def __init__(self):
        self._cond = threading.Condition()
        self._owner = None              # the thread reading
        self._owner_urgent = False
        self._depth = 0
        self._since = 0.0               # when the owner took the lane
        self._waiting = []              # (urgent, ticket) of the reads waiting, in order
        self._tickets = itertools.count()

    def _next_ticket(self):
        """The read that goes next: the first urgent one, else the first."""
        for urgent, ticket in self._waiting:
            if urgent:
                return ticket
        return self._waiting[0][1] if self._waiting else None

    def _take(self, job, urgent):
        with self._cond:
            entry = (urgent, next(self._tickets))
            self._waiting.append(entry)
            try:
                while self._owner is not None or self._next_ticket() != entry[1]:
                    self._cond.wait(0.05)
                    job.check()
            except BaseException:
                self._waiting.remove(entry)
                self._cond.notify_all()          # the next in line may go now
                raise
            self._waiting.remove(entry)
            self._owner = threading.get_ident()
            self._owner_urgent = urgent
            self._depth = 1
            self._since = time.monotonic()

    @contextmanager
    def hold(self, job, urgent):
        if threading.current_thread() is threading.main_thread():
            yield
            return
        me = threading.get_ident()
        with self._cond:
            nested = self._owner == me
            if nested:
                self._depth += 1
        if not nested:
            self._take(job, urgent)
        try:
            yield
        finally:
            with self._cond:
                if self._owner == me:
                    self._depth -= 1
                    if self._depth <= 0:
                        self._owner, self._depth = None, 0
                        self._cond.notify_all()

    def turn(self, job):
        """Between features of a read that holds the lane: once its turn is
        over, a read waiting with as much right to it (an urgent one, or any
        when this one is not urgent) reads its turn, then this one goes on.
        An urgent read waiting takes the lane from another read at once."""
        me = threading.get_ident()
        with self._cond:
            if self._owner != me or self._depth != 1 or not self._waiting:
                return
            urgent = self._owner_urgent
            urgent_waiting = any(u for u, _t in self._waiting)
            if urgent and not urgent_waiting:
                return
            if (urgent or not urgent_waiting) and time.monotonic() - self._since < TURN:
                return
            self._owner, self._depth = None, 0
            self._cond.notify_all()
        self._take(job, urgent)


LANE = ReadLane()


@contextmanager
def reading(job, urgent=False):
    """Hold the read lane while a background job reads features; urgent for
    Attribute Explorer's own reads.  GDAL's messages meanwhile go to its quiet
    handler (see :mod:`.gdal_guard`)."""
    from .gdal_guard import quiet_gdal
    with quiet_gdal(), LANE.hold(job, urgent):
        yield
