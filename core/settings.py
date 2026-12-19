# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Persistent Attribute Table Studio settings (QgsSettings, user profile scope)."""

from qgis.core import QgsSettings

PREFIX = "AttributeTableStudio"

DEFAULTS = {
    "explorer/openDocked": False,
    # each layer's table opens in a tab of the Explorer window used last
    # ("tab") or in a window of its own ("window", as before version 1.6)
    "explorer/openIn": "tab",
    "pivot/openDocked": False,
    "plot/openDocked": False,
    "compare/openDocked": False,
    "chart/openDocked": False,
    "explorer/summaryVisible": True,
    "explorer/filterDelayMs": 350,
    # opt in: F6 / Shift+F6 / Ctrl+F6 open Attribute Explorer
    "explorer/replaceTableKeys": False,
    # starting editing opens the Quick update row (as QGIS's attribute table)
    "explorer/quickUpdateOnEdit": True,
    # memory for kept columns (fast filters on big layers); 0 = automatic
    "explorer/keepMemoryMB": 0,
    "pivot/cellLimit": 100000,
    "pivot/decimals": 2,
    # Compare's Map row (as QGIS's form view keeps its highlight and auto
    # pan / zoom buttons): rows and map features select each other, the
    # current row's pair is highlighted, the map follows it ("pan", "zoom")
    "compare/linkSelection": True,
    "compare/highlightRow": True,
    "compare/followMap": "none",
}


def _key(key):
    return f"{PREFIX}/{key}"


def value(key):
    default = DEFAULTS[key]
    raw = QgsSettings().value(_key(key), default)
    if isinstance(default, bool):
        if isinstance(raw, str):
            return raw.strip().lower() in ("true", "1", "yes")
        return bool(raw)
    if isinstance(default, int):
        try:
            return int(raw)
        except (TypeError, ValueError):
            return default
    return raw


def set_value(key, val):
    QgsSettings().setValue(_key(key), val)


def raw(key, default=None):
    """Untyped value outside DEFAULTS (window geometry, etc.)."""
    return QgsSettings().value(_key(key), default)


def set_raw(key, val):
    QgsSettings().setValue(_key(key), val)


# ---- QGIS's own settings, shared with QGIS's attribute table -------------
def _app_section():
    section = getattr(QgsSettings, "Section", QgsSettings)
    return getattr(section, "App")


def ask_to_delete_features():
    """QGIS's "Delete n feature(s)" confirmation is on (QGIS's own
    askToDeleteFeatures setting, App section; its "Don't show this message
    again" turns it off)."""
    value = QgsSettings().value("askToDeleteFeatures", True, section=_app_section())
    return str(value).lower() not in ("false", "0")


def set_ask_to_delete_features(on):
    QgsSettings().setValue("askToDeleteFeatures", bool(on), section=_app_section())


QGIS_ADD_METHOD = "/qgis/attributeTableLastAddFeatureMethod"   # QGIS's own key


def last_add_method():
    """How QGIS's attribute table last added a feature: "attributeTable"
    (a row) or "attributeForm" (the form); its Add button repeats it."""
    value = QgsSettings().value(QGIS_ADD_METHOD, "attributeTable")
    return "attributeForm" if value == "attributeForm" else "attributeTable"


def set_last_add_method(method):
    QgsSettings().setValue(QGIS_ADD_METHOD, method)

