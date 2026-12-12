#!/usr/bin/env python3
"""The bundled fonts: each reads, has the letters people type, its outlines
are turned the right way (outer contours counter-clockwise), kerning works,
and every font has its licence beside it."""
import os
import unittest

import tlh

from taglet_lib import text
from taglet_lib.geom import area


class Fonts(unittest.TestCase):
    def test_all_fonts(self):
        for fid in text.FONTS:
            f = text.font(fid)
            self.assertEqual(text.missing_chars(fid, "Annabel & Ziggy 2026 O'Neil-Smith!"), [], fid)
            region, info = text.fit(fid, [("Ob", 1.0)], (0, 0, 40, 20))
            areas = [area(c) for c in region]
            self.assertTrue(any(a > 0 for a in areas), fid)
            self.assertTrue(any(a < 0 for a in areas), "the O's hole: " + fid)
            self.assertGreater(sum(areas), 0, fid)
            self.assertGreater(f.cap_height, 0)

    def test_fit_stays_in_box(self):
        for fid in text.FONTS:
            region, info = text.fit(fid, [("To ", 0.5), ("Maximilian", 1.0)], (5, 5, 65, 25))
            xs = [x for c in region for x, y in c]
            ys = [y for c in region for x, y in c]
            self.assertGreaterEqual(min(xs), 5 - 1e-6)
            self.assertLessEqual(max(xs), 65 + 1e-6)
            self.assertGreaterEqual(min(ys), 5 - 1e-6)
            self.assertLessEqual(max(ys), 25 + 1e-6)

    def test_kerning(self):
        f = text.font("lilita")
        self.assertNotEqual(f.kerning(f.glyph_id("A"), f.glyph_id("V")), 0)

    def test_missing(self):
        self.assertEqual(text.missing_chars("lilita", "Anna中"), ["中"])

    def test_licences(self):
        d = os.path.join(tlh.PLUGIN, "fonts")
        for fid, (name, fn, about) in text.FONTS.items():
            self.assertTrue(os.path.exists(os.path.join(d, fn)), fn)
            lic = os.path.join(d, "OFL-%s.txt" % fn.split("-")[0])
            with open(lic) as f:
                self.assertIn("SIL OPEN FONT LICENSE", f.read().upper(), lic)


if __name__ == "__main__":
    unittest.main()
