#!/usr/bin/env python3
"""Templates and holiday themes as shapes: every template, size and theme
builds; the plate is one closed solid with its holes; text and
decorations sit inside the plate and clear of the holes; the gift tag's
From is smaller than its To; decorations have no part under about 1 mm
(a 0.4 mm nozzle draws them); every theme's meshes are closed."""
import math
import unittest

import tlh  # noqa: F401

from taglet_lib import mesh, service, templates, themes
from taglet_lib.geom import Scan, area, bbox, offset_contour, point_in_region

NAMES = {"to": "Annabel", "from": "Grandpa", "name": "The Smiths", "second": "Room 4"}


def design(tid, size, **kw):
    d = {"template": tid, "size": size, "text": dict(NAMES), "border": True}
    d.update(kw)
    return d


def inside(tag, region, margin=0.0):
    plate = tag.plate_at(tag.thick)
    for c in region:
        for x, y in c:
            if not point_in_region(plate, x, y):
                return False
            for h in tag.holes:
                if math.hypot(x - h.x, y - h.y) < h.radius_at(tag.thick, tag.thick) + margin:
                    return False
    return True


class Templates(unittest.TestCase):
    def test_every_template_and_size(self):
        for tid, tp in templates.TEMPLATES.items():
            for size in tp["sizes"]:
                tag = templates.make(design(tid, size))
                self.assertGreater(area(tag.outline), 0, tid)
                for role, region, h, what in tag.parts:
                    self.assertTrue(inside(tag, region), "%s %s %s" % (tid, size, what))
                self.assertTrue(templates.hole_clear(tag), tid)

    def test_gift_from_smaller(self):
        for size in ("s", "m", "l"):
            tag = templates.make(design("gift", size))
            caps = tag.text_caps
            # FROM_MAX of the To line, unless it had to grow to the
            # nozzle's smallest clean capitals; always shorter than To
            self.assertLessEqual(caps["From line"],
                                 max(caps["To line"] * templates.FROM_MAX, tag.min_cap) + 1e-6)
            hts = {}
            for role, region, h, what in tag.parts:
                ys = [y for c in region for x, y in c]
                hts[what] = max(ys) - min(ys)
            self.assertLess(hts["From line"], hts["To line"])

    def test_door_mounts(self):
        screws = templates.make(design("door", "m", mount="screws"))
        flat = templates.make(design("door", "m", mount="flat"))
        self.assertEqual(len(screws.holes), 2)
        self.assertEqual(flat.holes, [])

    def test_batch(self):
        d = design("keychain", "m")
        d["text"]["name"] = "Max\n\n Leo \nIvy"
        self.assertEqual(templates.batch_lines(d), ["Max", "Leo", "Ivy"])

    def test_errors_plain(self):
        with self.assertRaises(templates.TemplateError):
            templates.make({"template": "gift", "text": {}})
        with self.assertRaises(templates.TemplateError):
            templates.make(design("gift", "m", holiday="christmas", theme="nope"))


class Themes(unittest.TestCase):
    def test_holiday_list(self):
        ids = [h["id"] for h in themes.HOLIDAYS]
        for want in ("christmas", "birthday", "hanukkah", "valentines", "easter", "mothers",
                     "fathers", "halloween", "wedding", "baby", "graduation", "thanksgiving"):
            self.assertIn(want, ids)
        self.assertEqual(len(ids), len(set(ids)))
        for h in themes.HOLIDAYS:
            self.assertEqual(len(h["themes"]), 5, h["id"])
            tids = [t["id"] for t in h["themes"]]
            self.assertEqual(len(tids), len(set(tids)), h["id"])
            for t in h["themes"]:
                self.assertIn(t["shape"], themes.SHAPES)
                self.assertTrue(t["motif"] is None or t["motif"] in themes.MOTIFS)
                self.assertTrue(t["motif"] or t["shape"] != "tag", t)
                self.assertTrue(themes.door_motif(t), "door sign: " + t["id"])

    def test_motifs_are_clean(self):
        for name in themes.MOTIFS:
            cs = themes.motif(name)
            self.assertTrue(cs, name)
            self.assertGreater(sum(area(c) for c in cs), 0, name)

    def test_motif_parts_apart(self):
        """No part of a motif overlaps another or itself: the filled area
        is the sum of the parts' areas."""
        for name in themes.MOTIFS:
            cs = themes.motif(name)
            x0, y0, x1, y1 = bbox(cs)
            sc, n = Scan(cs), 400
            dy = (y1 - y0) / n
            filled = sum(sum(b - a for a, b in sc.intervals(y0 + (k + 0.5) * dy)) * dy
                         for k in range(n))
            self.assertAlmostEqual(filled, sum(area(c) for c in cs),
                                   delta=0.01 * filled, msg=name)

    def test_every_theme_builds_inside_the_plate(self):
        for tid in ("gift", "door"):
            for size in templates.TEMPLATES[tid]["sizes"]:
                for h, t in themes.all_themes():
                    d = design(tid, size, holiday=h["id"], theme=t["id"],
                               colours={"deco_own": True})
                    tag = templates.make(d)
                    label = "%s %s %s/%s" % (tid, size, h["id"], t["id"])
                    decos = [p for p in tag.parts if p[3] == "decoration"]
                    if tid == "door" or t["motif"]:
                        self.assertTrue(decos, label)
                    for role, region, hgt, what in tag.parts:
                        self.assertTrue(inside(tag, region), "%s: %s" % (label, what))
                    for role, region, hgt, what in decos:
                        self.assertEqual(role, "deco")
                        for c in region:
                            if area(c) > 0:
                                # no part narrower than about 0.9 mm
                                self.assertIsNotNone(offset_contour(c, 0.45), label)

    def test_every_theme_mesh_closed(self):
        for h, t in themes.all_themes():
            for tid in ("gift", "door"):
                d = design(tid, "s", holiday=h["id"], theme=t["id"], colours={"deco_own": True})
                st = tlh.status("single")
                fn, data = service.models(d, st, fmt="stl")
                self.assertEqual(len(data), 84 + 50 * int.from_bytes(data[80:84], "little"))
                tag = templates.make(d)
                for role, region, hgt, what in tag.parts:
                    m = mesh.prism(region, tag.thick, tag.thick + hgt)
                    self.assertEqual(mesh.check_closed(m), 0, "%s %s %s" % (tid, t["id"], what))
                    self.assertAlmostEqual(mesh.volume(m), sum(area(c) for c in region) * hgt,
                                           delta=0.01 * abs(mesh.volume(m)) + 0.01)

    def test_shaped_gift_sizes(self):
        small = templates.make(design("gift", "s", holiday="valentines", theme="heart"))
        large = templates.make(design("gift", "l", holiday="valentines", theme="heart"))
        self.assertLess(small.w, large.w)


if __name__ == "__main__":
    unittest.main()
