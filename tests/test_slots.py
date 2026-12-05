# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""A button's clicked and a menu command's triggered send Qt's 'checked'
along: a method connected to them gets it in its first parameter, so
"Autosize All Columns" got False as its list of columns and "Plotted
values as CSV" took False as its file name.  This reads the code (no QGIS
needed) and fails on any such connection to a method of the same class
(the Explorer's mixins included) that has a parameter, except where the
signal's argument is what the method asks for."""

import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (class, method): the signal's argument is wanted (QMenu.triggered sends
# the action; QCalendarWidget.clicked sends the date)
INTENDED = {("FilterCell", "_on_op_action"), ("CalendarPopup", "_done")}


def _sources():
    for folder in ("ui", "."):
        base = os.path.join(ROOT, folder)
        for name in sorted(os.listdir(base)):
            if name.endswith(".py"):
                path = os.path.join(base, name)
                with open(path, encoding="utf-8") as fh:
                    yield os.path.relpath(path, ROOT), ast.parse(fh.read())


class CheckedArgument(unittest.TestCase):
    def test_clicked_and_triggered_slots_take_no_checked(self):
        trees = list(_sources())
        classes, bases = {}, {}
        for _path, tree in trees:
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    classes[node.name] = {
                        item.name: [a.arg for a in item.args.posonlyargs + item.args.args][1:]
                        for item in node.body if isinstance(item, ast.FunctionDef)}
                    bases[node.name] = [getattr(b, "id", getattr(b, "attr", "")) for b in node.bases]

        def lookup(cls, name, seen=()):
            if cls in seen or cls not in classes:
                return None, None
            if name in classes[cls]:
                return cls, classes[cls][name]
            for base in bases.get(cls, []):
                found = lookup(base, name, seen + (cls,))
                if found[0]:
                    return found
            return None, None

        # the Explorer is made of mixins: a mixin's self is the panel
        panel = next(c for c, b in bases.items() if sum("Mixin" in x for x in b) >= 2)
        found = []
        for path, tree in trees:
            for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
                owner = panel if cls.name.endswith("Mixin") else cls.name
                for node in ast.walk(cls):
                    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                            and node.func.attr == "connect" and node.args):
                        continue
                    signal = node.func.value
                    if not (isinstance(signal, ast.Attribute)
                            and signal.attr in ("clicked", "triggered")):
                        continue
                    slot = node.args[0]
                    if not (isinstance(slot, ast.Attribute) and isinstance(slot.value, ast.Name)
                            and slot.value.id == "self"):
                        continue
                    where, params = lookup(owner, slot.attr)
                    if where is None:
                        where, params = lookup(cls.name, slot.attr)
                    if params and (where, slot.attr) not in INTENDED:
                        found.append(f"{path}:{node.lineno} {signal.attr} -> "
                                     f"{where}.{slot.attr}({', '.join(params)})")
        self.assertGreater(len(classes), 20)
        self.assertEqual(found, [], "connect through a lambda (or give the slot no "
                         "parameters):\n" + "\n".join(found))


if __name__ == "__main__":
    unittest.main()
