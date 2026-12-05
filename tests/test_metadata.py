# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""metadata.txt reads as the QGIS plugin repository reads it (no QGIS
needed): Python's ConfigParser, where a % starts an interpolation, so a
plain % ("100% stacked") stops the upload.

Run from the repository root:  python -m unittest discover -s tests
"""

import configparser
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Metadata(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "metadata.txt"), encoding="utf-8") as fh:
            self.text = fh.read()

    def test_reads_as_the_plugin_repository_reads_it(self):
        parser = configparser.ConfigParser()
        parser.read_string(self.text)
        for key in parser["general"]:
            parser.get("general", key)          # every value, interpolated
        for key in ("name", "version", "qgisMinimumVersion", "description",
                    "about", "author", "email", "changelog"):
            self.assertTrue(parser.get("general", key).strip(), key)

    def test_no_percent_sign(self):
        """Not even an escaped one: QGIS's own plugin manager may show it
        doubled."""
        lines = [n for n, line in enumerate(self.text.splitlines(), 1) if "%" in line]
        self.assertEqual(lines, [], f"metadata.txt has a % on line(s) {lines}")


if __name__ == "__main__":
    unittest.main()
