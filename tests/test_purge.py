#!/usr/bin/env python3
"""Purging colour changes: the file follows the printer's own purge
setting and never changes it. In the purge box modes there is no tower;
when the printer only primes (use_trash_on_print 0 or 2) or has no purge
box (no IFS), a purge tower beside the tags takes each change's purge:
its size, its place (on the bed, clear of the tags), its height (the
tags'), every change over it, the G-code checks."""
import unittest

import tlh

from taglet_lib import check, purge, service, themes

MULTI = {"mode": "multi", "plate": 1, "text": 2}
THREE = {"mode": "multi", "plate": 1, "text": 2, "from": 3}


def make(design, st, cfg=None, lanes=None, objs=None):
    return service.make(design, st, cfg or tlh.CFG_PURGE, lanes or {}, objs or [])


def read(text, s, ifs=True):
    tw = s["tower"]
    return check.check(text, bed=(0, 0, 220, 220), layer_height=s["layer_height"],
                       temp_range=(170, 300), bed_range=(0, 110), ifs=ifs,
                       tower=(tw["x0"], tw["y0"], tw["x1"], tw["y1"]) if tw else None)


class Plan(unittest.TestCase):
    def test_modes(self):
        cfg = tlh.CFG_PURGE
        for mode, want in ((None, "box"), (1, "box"), (0, "tower"), (2, "tower"), (5, "box")):
            p = purge.plan(tlh.status("ifs", mode), cfg, True)
            self.assertEqual(p["method"], want, mode)
            self.assertEqual(p["variable"], "use_trash_on_print")
            self.assertIn("use_trash_on_print", p["why"])

    def test_no_purge_mode_setting(self):
        # nopoop off: no purge_mode_variable, every change purges at the box
        p = purge.plan(tlh.status("ifs", 0), tlh.CFG, True)
        self.assertEqual(p["method"], "box")

    def test_no_ifs(self):
        self.assertEqual(purge.plan(tlh.status("lanes"), tlh.CFG, True)["method"], "tower")

    def test_one_colour(self):
        self.assertEqual(purge.plan(tlh.status("ifs", 0), tlh.CFG_PURGE, False)["method"],
                         "none")


class BoxLeavesSettingAlone(unittest.TestCase):
    def test_box(self):
        for mode in (None, 1):
            fn, text, s = make(tlh.gift(colours=THREE), tlh.status("ifs", mode))
            self.assertEqual(s["purge"]["method"], "box")
            self.assertIsNone(s["tower"])
            self.assertNotIn("SAVE_VARIABLE", text)
            self.assertNotIn("use_trash_on_print", text)
            self.assertNotIn("purge tower", text)
            self.assertEqual(read(text, s)["errors"], [])

    def test_no_file_sets_it(self):
        for mode in (None, 0, 1, 2):
            for col in ({"mode": "single"}, MULTI, THREE):
                fn, text, s = make(tlh.gift(colours=col), tlh.status("ifs", mode))
                self.assertNotIn("SAVE_VARIABLE", text)

    def test_checker_refuses_setting_change(self):
        fn, text, s = make(tlh.gift(colours=MULTI), tlh.status("ifs", 1))
        bad = text.replace("PRINT_START", "SAVE_VARIABLE VARIABLE=use_trash_on_print VALUE=1\n"
                           "PRINT_START", 1)
        self.assertTrue(read(bad, s)["errors"])


class TowerGeometry(unittest.TestCase):
    def test_size_holds_the_purge(self):
        for strips in (1, 2, 3):
            for vol in (20, 80, 400):
                for lh in (0.1, 0.2, 0.3):
                    w, d = purge.size(strips, vol, lh)
                    self.assertGreaterEqual(min(w, d), purge.MIN_SIDE)
                    self.assertGreaterEqual(w / strips * d * lh, vol)
                    self.assertLessEqual(d, purge.MAX_DEPTH)

    def test_volume_clamped(self):
        self.assertEqual(purge.volume({}), purge.DEFAULT_VOLUME)
        self.assertEqual(purge.volume({"purge_volume": 5}), purge.VOLUME_RANGE[0])
        self.assertEqual(purge.volume({"purge_volume": "lots"}), purge.DEFAULT_VOLUME)

    def test_placed_clear_and_on_bed(self):
        for d in (tlh.gift(colours=THREE),
                  {"template": "keychain", "text": {"name": "\n".join("ABCDEFGHIJ")},
                   "colours": MULTI},
                  {"template": "door", "size": "l", "text": {"name": "A\nB"}, "colours": MULTI}):
            p = service.preview(d, tlh.status("ifs", 0), tlh.CFG_PURGE)
            tw = p["tower"]
            self.assertIsNotNone(tw, d["template"])
            self.assertGreaterEqual(tw["x0"], purge.EDGE)
            self.assertGreaterEqual(tw["y0"], purge.EDGE)
            self.assertLessEqual(tw["x1"], 220 - purge.EDGE)
            self.assertLessEqual(tw["y1"], 220 - purge.EDGE)
            for t in p["tags"]:
                apart = (tw["x0"] >= t["x"] + t["w"] + purge.GAP - 1e-6 or
                         tw["x1"] <= t["x"] - purge.GAP + 1e-6 or
                         tw["y0"] >= t["y"] + t["h"] + purge.GAP - 1e-6 or
                         tw["y1"] <= t["y"] - purge.GAP + 1e-6)
                self.assertTrue(apart, d["template"])

    def test_no_room(self):
        st = tlh.status("ifs", 0)
        st["toolhead"]["axis_maximum"] = [160.0, 160.0, 200.0, 0.0]
        d = {"template": "door", "size": "s", "text": {"name": "A\nB"}, "colours": MULTI}
        # the tags fit, and so does a tower for 80 mm3 (the tags move over)
        self.assertIsNotNone(service.preview(d, st, tlh.CFG_PURGE)["tower"])
        with self.assertRaises(service.ServiceError) as cm:
            service.preview(dict(d, purge_volume=400), st, tlh.CFG_PURGE)
        self.assertIn("purge tower", str(cm.exception))


class TowerGcode(unittest.TestCase):
    def check_file(self, design, st, cfg=None, lanes=None, objs=None, ifs=True):
        fn, text, s = make(design, st, cfg, lanes, objs)
        self.assertEqual(s["purge"]["method"], "tower")
        r = read(text, s, ifs)
        self.assertEqual(r["errors"], [])
        # every change over the tower, each followed by its purge there
        self.assertEqual(r["tower_purges"], r["changes"])
        self.assertGreaterEqual(r["changes"], 1)
        # the tower on every layer, up to the tags' height
        self.assertEqual(text.count("\n; tower\n"), s["layers"])
        self.assertAlmostEqual(s["tower"]["height"], s["height"], places=3)
        tw = s["tower"]
        layer_hits = 0
        for chunk in text.split("SET_PRINT_STATS_INFO CURRENT_LAYER=")[1:]:
            hit = False
            for ln in chunk.split("\n"):
                if ln.startswith("G1 X") and " E" in ln:
                    p = check._params(ln.split()[1:])
                    if tw["x0"] <= p["X"] <= tw["x1"] and tw["y0"] <= p["Y"] <= tw["y1"]:
                        hit = True
                        break
            layer_hits += hit
        self.assertEqual(layer_hits, s["layers"])
        # not a labelled object: Kiln's prime at the print refuses those
        self.assertNotIn("NAME=tower", text)
        return text, s

    def test_mode_0_and_2(self):
        for mode in (0, 2):
            text, s = self.check_file(tlh.gift(colours=MULTI), tlh.status("ifs", mode))
            self.assertEqual(s["tower"]["strips"], 1)
            text, s = self.check_file(tlh.gift(colours=THREE), tlh.status("ifs", mode))
            self.assertEqual(s["tower"]["strips"], 2)

    def test_lanes(self):
        self.check_file(tlh.gift(colours=MULTI), tlh.status("lanes"), tlh.CFG,
                        tlh.LANES, tlh.TOOL_MACROS, ifs=False)

    def test_purge_volume(self):
        small = make(tlh.gift(colours=MULTI, purge_volume=40), tlh.status("ifs", 0))[2]
        big = make(tlh.gift(colours=MULTI, purge_volume=200), tlh.status("ifs", 0))[2]

        def a(t):
            return (t["x1"] - t["x0"]) * (t["y1"] - t["y0"])
        self.assertLess(a(small["tower"]), a(big["tower"]))
        self.assertGreater(big["filament"]["text"]["mm"], small["filament"]["text"]["mm"])

    def test_single_colour_no_tower(self):
        fn, text, s = make(tlh.gift(), tlh.status("ifs", 0))
        self.assertIsNone(s["tower"])
        self.assertEqual(s["purge"]["method"], "none")

    def test_checker_catches_change_off_tower(self):
        text, s = self.check_file(tlh.gift(colours=MULTI), tlh.status("ifs", 0))
        lines = text.split("\n")
        i = lines.index("T1")
        lines.insert(i, "G1 X20 Y20 F9000")
        self.assertTrue(any("not over the purge tower" in e
                            for e in read("\n".join(lines), s)["errors"]))

    def test_every_gift_theme(self):
        for h, t in themes.all_themes():
            d = tlh.gift(holiday=h["id"], theme=t["id"],
                           colours={"mode": "multi", "plate": 1, "text": 2, "deco": 3})
            fn, text, s = make(d, tlh.status("ifs", 0))
            r = read(text, s)
            self.assertEqual(r["errors"], [], t["id"])
            self.assertEqual(r["tower_purges"], r["changes"], t["id"])


if __name__ == "__main__":
    unittest.main()
