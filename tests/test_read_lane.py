# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Unit tests for the read lane (no QGIS needed): background reads take
turns, Attribute Explorer's reads go first, a short read never waits for a
long one of the same right, a cancelled job stops waiting, a thread may
hold the lane inside its own hold, the GUI thread never waits.

Run from the repository root:  python -m unittest discover -s tests
"""

import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import read_lane as RL  # noqa: E402


class Cancelled(Exception):
    pass


class Job:
    def __init__(self):
        self.cancel = False

    def check(self):
        if self.cancel:
            raise Cancelled()


class ReadLaneTest(unittest.TestCase):
    def setUp(self):
        self.lane = RL.ReadLane()
        self.log = []
        self.lock = threading.Lock()

    def note(self, what):
        with self.lock:
            self.log.append(what)

    def start(self, fn, *args):
        t = threading.Thread(target=fn, args=args, daemon=True)
        t.start()
        return t

    def test_reads_take_turns(self):
        inside = [0]
        most = [0]

        def read(name):
            with self.lane.hold(Job(), False):
                with self.lock:
                    inside[0] += 1
                    most[0] = max(most[0], inside[0])
                time.sleep(0.05)
                with self.lock:
                    inside[0] -= 1
            self.note(name)

        threads = [self.start(read, k) for k in range(4)]
        for t in threads:
            t.join(5)
        self.assertEqual(most[0], 1)
        self.assertEqual(sorted(self.log), [0, 1, 2, 3])

    def test_a_table_read_goes_first(self):
        plot_reading = threading.Event()
        table_done = threading.Event()

        def plot_read():
            job = Job()
            with self.lane.hold(job, False):
                plot_reading.set()
                for k in range(200):            # features, stepping aside between
                    time.sleep(0.005)
                    self.lane.turn(job)
                    if table_done.is_set() and "plot after table" not in self.log:
                        self.note("plot after table")
                self.note("plot done")

        def table_read():
            with self.lane.hold(Job(), True):
                self.note("table reads")
                time.sleep(0.05)
            table_done.set()

        a = self.start(plot_read)
        self.assertTrue(plot_reading.wait(5))
        b = self.start(table_read)
        b.join(5)
        a.join(10)
        self.assertEqual(self.log, ["table reads", "plot after table", "plot done"])

    def long_and_short(self, urgent_long, urgent_short):
        """A long read holds the lane; a short one starts after it."""
        long_in = threading.Event()

        def read(name, steps, urgent, started=None):
            job = Job()
            with self.lane.hold(job, urgent):
                if started is not None:
                    started.set()
                for _k in range(steps):
                    time.sleep(0.002)
                    self.lane.turn(job)
            self.note(name)

        a = self.start(read, "long", 400, urgent_long, long_in)
        self.assertTrue(long_in.wait(5))
        b = self.start(read, "short", 10, urgent_short)
        a.join(10)
        b.join(10)
        return self.log

    def test_a_short_read_never_waits_for_a_long_one(self):
        self.assertEqual(self.long_and_short(False, False), ["short", "long"])

    def test_two_explorer_reads_take_turns(self):
        self.assertEqual(self.long_and_short(True, True), ["short", "long"])

    def test_an_explorer_read_keeps_the_lane_from_others(self):
        self.assertEqual(self.long_and_short(True, False), ["long", "short"])

    def test_a_cancelled_job_stops_waiting(self):
        holding = threading.Event()
        release = threading.Event()
        job = Job()
        errors = []

        def holder():
            with self.lane.hold(Job(), True):
                holding.set()
                release.wait(5)

        def waiter():
            try:
                with self.lane.hold(job, False):
                    self.note("waiter read")
            except Cancelled:
                errors.append("cancelled")

        a = self.start(holder)
        self.assertTrue(holding.wait(5))
        b = self.start(waiter)
        time.sleep(0.15)
        job.cancel = True
        b.join(5)
        self.assertFalse(b.is_alive())
        self.assertEqual(errors, ["cancelled"])
        release.set()
        a.join(5)
        done = []                               # the lane is free again

        def later():
            with self.lane.hold(Job(), False):
                done.append(True)

        c = self.start(later)
        c.join(5)
        self.assertEqual(done, [True])

    def test_cancelled_while_stepping_aside(self):
        job = Job()
        plot_reading = threading.Event()
        table_in = threading.Event()
        table_go = threading.Event()
        out = []

        def plot_read():
            try:
                with self.lane.hold(job, False):
                    plot_reading.set()
                    while True:
                        time.sleep(0.005)
                        self.lane.turn(job)
            except Cancelled:
                out.append("plot cancelled")

        def table_read():
            with self.lane.hold(Job(), True):
                table_in.set()
                table_go.wait(5)

        a = self.start(plot_read)
        self.assertTrue(plot_reading.wait(5))
        b = self.start(table_read)
        self.assertTrue(table_in.wait(5))
        job.cancel = True                       # cancelled while the table reads
        a.join(5)
        self.assertEqual(out, ["plot cancelled"])
        table_go.set()
        b.join(5)
        done = []

        def later():
            with self.lane.hold(Job(), False):
                done.append(True)

        c = self.start(later)
        c.join(5)
        self.assertEqual(done, [True])

    def test_hold_inside_own_hold(self):
        done = []

        def read():
            job = Job()
            with self.lane.hold(job, True):
                with self.lane.hold(job, False):
                    self.lane.turn(job)
                with self.lane.hold(job, True):
                    pass
                done.append(True)

        t = self.start(read)
        t.join(5)
        self.assertEqual(done, [True])
        t = self.start(read)
        t.join(5)
        self.assertEqual(done, [True, True])

    def test_gui_thread_never_waits(self):
        holding = threading.Event()
        release = threading.Event()

        def holder():
            with self.lane.hold(Job(), True):
                holding.set()
                release.wait(5)

        a = self.start(holder)
        self.assertTrue(holding.wait(5))
        t0 = time.perf_counter()
        with self.lane.hold(Job(), True):      # this test runs on the main thread
            pass
        self.assertLess(time.perf_counter() - t0, 0.04)
        release.set()
        a.join(5)


if __name__ == "__main__":
    unittest.main()
