#!/usr/bin/env python3
"""The G-code for real designs, read back by check.py (an independent
reader) and by a few direct looks: every move inside the bed, layers one
height apart, temperatures from the slot's material, the tool map and the
colour changes (one for plate then letters; more only when the raised
parts have more than one colour), PRINT_START and PRINT_END. Every
holiday theme's G-code passes the same checks."""
import re
import unittest

import tlh

from taglet_lib import check, service, themes, templates


def make(design, which="ifs"):
    st = tlh.status(which)
    lanes = tlh.LANES if which == "lanes" else {}
    objs = tlh.TOOL_MACROS if which == "lanes" else []
    return service.make(design, st, tlh.CFG, lanes, objs)


def read(text, which="ifs", lh=None):
    return check.check(text, bed=(0, 0, 220, 220), layer_height=lh or 0.2,
                       temp_range=(170, 300), bed_range=(0, 110), ifs=which == "ifs")


class Single(unittest.TestCase):
    def test_gift_one_colour(self):
        fn, text, s = make(tlh.gift(colours={"mode": "single", "plate": 2}))
        self.assertEqual(fn, "taglet/gift-annabel.gcode")
        r = read(text, lh=s["layer_height"])
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["changes"], 0)
        self.assertEqual(s["changes"], 0)
        self.assertIn("IFS_MAP_TOOL TOOL=0 SLOT=2", text)
        self.assertNotIn("use_trash_on_print", text)
        self.assertEqual(text.count("PRINT_START"), 1)
        self.assertTrue(text.rstrip().endswith("PRINT_END") or "PRINT_END" in text.splitlines()[-5:])
        # slot 2 names no temperature: PLA's
        self.assertRegex(text, r"PRINT_START BED=\d+ EXTRUDER=2[01]\d TOOL=0")
        self.assertEqual(r["layers"], s["layers"])
        x0, y0, x1, y1 = r["extent"]
        self.assertGreater(x0, 0)
        self.assertLess(x1, 220)

    def test_thumbnail(self):
        fn, text, s = make(tlh.gift())
        self.assertRegex(text, r"; thumbnail begin 300x300 \d+")
        self.assertRegex(text, r"; thumbnail begin 32x32 \d+")

    def test_no_slots_material(self):
        d = tlh.gift(material="PETG")
        fn, text, s = make(d, "single")
        self.assertEqual(read(text, "single", s["layer_height"])["errors"], [])
        self.assertNotIn("IFS_MAP_TOOL", text)
        m = re.search(r"EXTRUDER=(\d+)", text)
        self.assertGreaterEqual(int(m.group(1)), 230)


class Multi(unittest.TestCase):
    def test_plate_then_letters(self):
        fn, text, s = make(tlh.gift(colours={"mode": "multi", "plate": 1, "text": 2}))
        r = read(text, lh=s["layer_height"])
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["changes"], 1)
        self.assertIn("IFS_MAP_TOOL TOOL=0 SLOT=1", text)
        self.assertIn("IFS_MAP_TOOL TOOL=1 SLOT=2", text)
        # the printer's purge setting is left as it is
        self.assertNotIn("SAVE_VARIABLE", text)
        # the change is on the first layer above the plate
        body = text.split("PRINT_START", 1)[1]
        before = body.split("\nT1", 1)[0]
        plate_layers = int(round(2.0 / s["layer_height"]))
        self.assertEqual(before.count("CURRENT_LAYER="), plate_layers + 1)

    def test_from_own_colour(self):
        d = tlh.gift(colours={"mode": "multi", "plate": 1, "text": 2, "from": 3})
        fn, text, s = make(d)
        r = read(text, lh=s["layer_height"])
        self.assertEqual(r["errors"], [])
        raised = s["layers"] - int(round(2.0 / s["layer_height"]))
        # plate -> letters, then the two raised colours swap on every
        # raised layer
        self.assertEqual(r["changes"], 1 + raised)
        self.assertTrue(any("same top layers" in n for n in s["notes"]))
        # PETG in slot 3: its temperature before its change
        self.assertRegex(text, r"M109 S2[3-5]\d\n; colour change: text \(PLA\) to from \(PETG\)\nT2")

    def test_lanes_printer(self):
        d = tlh.gift(colours={"mode": "multi", "plate": 1, "text": 2})
        fn, text, s = make(d, "lanes")
        r = read(text, "lanes", s["layer_height"])
        self.assertEqual(r["errors"], [])
        self.assertNotIn("IFS_MAP_TOOL", text)
        self.assertIn("TOOL=0", text)
        self.assertIn("\nT1", text)

    def test_single_printer_refuses_multi(self):
        with self.assertRaises(service.ServiceError):
            make(tlh.gift(colours={"mode": "multi", "plate": 1, "text": 2}), "single")

    def test_lanes_without_tool_macro(self):
        st = tlh.status("lanes")
        with self.assertRaises(service.ServiceError) as cm:
            service.make(tlh.gift(colours={"mode": "multi", "plate": 1, "text": 2}),
                         st, tlh.CFG, tlh.LANES, ["gcode_macro T0"])
        self.assertIn("T1", str(cm.exception))


class Every(unittest.TestCase):
    def test_every_template(self):
        for tid, tp in templates.TEMPLATES.items():
            for size in tp["sizes"]:
                d = {"template": tid, "size": size, "border": True,
                     "text": {"to": "Ann", "from": "Bo", "name": "Ann", "second": "2026"},
                     "colours": {"mode": "multi", "plate": 1, "text": 2}}
                fn, text, s = make(d)
                r = read(text, lh=s["layer_height"])
                self.assertEqual(r["errors"], [], "%s %s" % (tid, size))
                self.assertEqual(r["changes"], 1, "%s %s" % (tid, size))

    def test_every_theme(self):
        for tid in ("gift", "door"):
            for h, t in themes.all_themes():
                d = {"template": tid, "size": "m", "holiday": h["id"], "theme": t["id"],
                     "text": {"to": "Annabel", "from": "Grandpa", "name": "The Smiths"},
                     "colours": {"mode": "multi", "plate": 1, "text": 2, "deco": 3}}
                fn, text, s = make(d)
                r = read(text, lh=s["layer_height"])
                label = "%s %s/%s" % (tid, h["id"], t["id"])
                self.assertEqual(r["errors"], [], label)
                self.assertGreaterEqual(r["changes"], 1, label)
                if tid == "door" or t["motif"]:
                    self.assertIn("IFS_MAP_TOOL TOOL=2 SLOT=3", text, label)
                else:
                    self.assertNotIn("SLOT=3", text, label)

    def test_batch_fits_or_refuses(self):
        d = {"template": "keychain", "size": "m", "text": {"name": "\n".join("ABCDEFGHIJ")}}
        fn, text, s = make(d)
        self.assertEqual(s["tags"], 10)
        self.assertEqual(text.count("EXCLUDE_OBJECT_DEFINE"), 10)
        self.assertEqual(read(text, lh=s["layer_height"])["errors"], [])
        d = {"template": "door", "size": "l", "text": {"name": "\n".join("ABCDEFGH")}}
        with self.assertRaises(service.ServiceError):
            make(d)


class Checker(unittest.TestCase):
    """check.py itself finds what it should."""
    def test_finds_problems(self):
        fn, text, s = make(tlh.gift())
        lh = s["layer_height"]
        self.assertEqual(read(text, lh=lh)["errors"], [])
        bad = text.replace("PRINT_END", "")
        self.assertTrue(read(bad, lh=lh)["errors"])
        lines = text.split("\n")
        i = next(k for k, ln in enumerate(lines) if ln.startswith("G1 X") and " E" in ln
                 and "PRINT_START" in "\n".join(lines[:k]))
        lines[i] = "G1 X400 Y10 E0.5"
        self.assertTrue(read("\n".join(lines), lh=lh)["errors"])
        self.assertTrue(read(text.replace("EXTRUDER=", "EXTRUDER=4", 1), lh=lh)["errors"])


if __name__ == "__main__":
    unittest.main()
