# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""
Feature reads shielded from a broken GDAL error handler.

GDAL passes its warnings and errors to the handler on top of a stack kept
per thread.  A Python handler put there by other code (another plugin, a
startup script) that fails when GDAL calls it (one written with the wrong
arguments, for example) leaves a Python exception behind each time GDAL
reports anything, and the plugin's next call into QGIS then fails with
"returned a result with an exception set".  While the plugin reads
features, :func:`quiet_gdal` puts GDAL's own quiet handler on top of the
stack of that thread, so the handler underneath is never called; it is
taken off straight after.  GDAL still records its last message, which QGIS
reads for its own reports.
"""

import functools
import logging
from contextlib import contextmanager

try:
    from osgeo import gdal
except Exception:  # noqa: BLE001  (no GDAL bindings: nothing to shield)
    gdal = None


@contextmanager
def quiet_gdal():
    """GDAL's quiet error handler while the block runs, in this thread."""
    pushed = False
    if gdal is not None:
        try:
            gdal.PushErrorHandler("CPLQuietErrorHandler")
            pushed = True
        except Exception:  # noqa: BLE001
            pushed = False
    try:
        yield
    finally:
        if pushed:
            try:
                gdal.PopErrorHandler()
            except Exception as exc:  # noqa: BLE001  (said, never raised)
                _note_pop_failure(exc)


def _note_pop_failure(exc):
    """GDAL could not take the quiet handler off again (not seen in
    practice): QGIS's message log says so (Python's log without QGIS)."""
    text = f"GDAL's quiet error handler could not be taken off: {exc}"
    try:
        from qgis.core import Qgis, QgsMessageLog
    except ImportError:
        logging.getLogger(__name__).warning(text)
        return
    QgsMessageLog.logMessage(text, "Attribute Table Studio", Qgis.MessageLevel.Warning)


def shielded(fn):
    """*fn* runs with GDAL's quiet error handler (see :func:`quiet_gdal`):
    for methods Qt calls with fixed arguments (a cell's editor, its
    constraint check, writing a value).  Never for a signal's slot: the
    wrapper takes any arguments, so PyQt would pass on a signal's extra ones
    (a button's 'checked') that the method does not take."""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        with quiet_gdal():
            return fn(*args, **kwargs)
    return run
