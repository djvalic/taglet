#!/usr/bin/env python3
"""The page's API as functions: the printer's slots (IFS, lane_data, none),
when more than one colour is offered, the preview, placing tags on the
bed, the 3MF and STL downloads."""
import io
import json
import unittest
import zipfile

import tlh

from taglet_lib import VERSION, service


class Slots(unittest.TestCase):
    def test_ifs(self):
        sl = service.slots(tlh.status("ifs"))
        self.assertEqual([s["n"] for s in sl], [1, 2, 3, 4])
        self.assertEqual(sl[0]["color"], "C0392B")
        self.assertTrue(sl[0]["loaded"])
        self.assertFalse(service.usable(sl[3]))

    def test_ifs_on_klipper_firmware(self):
        """The owner's AD5X (IFS on Klipper MCU firmware): inserted all
        False, the filament parked in the tubes in loaded_channels. Every
        slot with a material counts as loaded, and so does the slot in the
        nozzle."""
        st = tlh.status("ifs")
        st["ifs"] = {"connected": True, "mode": "mcu", "channel": 1,
                     "inserted": [False] * 4, "loaded_channels": [1, 2, 3, 4],
                     "active_channel": 1, "tool_map": {"0": 1, "1": 2, "2": 3, "3": 4},
                     "busy": False}
        sl = service.slots(st)
        self.assertEqual([s["inserted"] for s in sl], [True] * 4)
        self.assertEqual([service.usable(s) for s in sl], [True, True, True, False])
        self.assertTrue(service.multi(st, [], sl)["available"])
        fn, text, s = service.make(tlh.gift(colours={"mode": "multi", "plate": 1, "text": 2}),
                                   st, tlh.CFG)
        self.assertIn("IFS_MAP_TOOL TOOL=1 SLOT=2", text)
        # only the channel in the nozzle
        st["ifs"]["loaded_channels"] = []
        self.assertEqual([s["inserted"] for s in service.slots(st)], [True, False, False, False])
        self.assertIn("loaded_channels", service.STATUS_OBJECTS["ifs"])

    def test_lanes(self):
        sl = service.slots(tlh.status("lanes"), tlh.LANES)
        self.assertEqual([(s["n"], s["tool"]) for s in sl], [(1, 0), (2, 1)])
        self.assertEqual(sl[1]["bed_temp"], 55)

    def test_none(self):
        self.assertEqual(service.slots(tlh.status("single")), [])


class Multi(unittest.TestCase):
    def test_gating(self):
        st = tlh.status("ifs")
        self.assertTrue(service.multi(st, [], service.slots(st))["available"])
        # the multicolor part not loaded (one filament): no
        del st[service.PART_MACRO]
        m = service.multi(st, [], service.slots(st))
        self.assertFalse(m["available"])
        self.assertIn("one colour", m["reason"])
        # one usable filament: no
        st = tlh.status("ifs")
        for n in ("2", "3"):
            st["ifs_materials"]["slots"][n]["type"] = ""
        self.assertFalse(service.multi(st, [], service.slots(st))["available"])
        # lanes need their tool change macros
        st = tlh.status("lanes")
        sl = service.slots(st, tlh.LANES)
        self.assertTrue(service.multi(st, tlh.TOOL_MACROS, sl)["available"])
        self.assertFalse(service.multi(st, ["gcode_macro T0"], sl)["available"])


class State(unittest.TestCase):
    def test_state(self):
        st = service.state(tlh.status("ifs"), tlh.CFG)
        self.assertEqual(st["version"], VERSION)
        self.assertTrue(st["api_ok"])
        self.assertEqual(st["bed"], (0.0, 0.0, 220.0, 220.0))
        self.assertEqual(len(st["holidays"]), 12)
        self.assertEqual(set(st["sketches"]), {"gift", "door"})
        for h in st["holidays"]:
            for t in h["themes"]:
                sk = st["sketches"]["gift"][h["id"]][t["id"]]
                self.assertTrue(sk["plate"].startswith("M"))
        self.assertEqual(len(st["fonts"]), 4)
        json.dumps(st)

    def test_old_os(self):
        s = tlh.status("ifs")
        s["ad5x_plugins"]["api_version"] = "1.21"
        self.assertFalse(service.state(s, tlh.CFG)["api_ok"])

    def test_bed_from_toolhead(self):
        s = tlh.status("single")
        s["toolhead"]["axis_maximum"] = [300.0, 250.0, 300.0, 0.0]
        self.assertEqual(service.bed(s), (0.0, 0.0, 300.0, 250.0))


class Preview(unittest.TestCase):
    def test_preview(self):
        p = service.preview(tlh.gift(holiday="christmas", theme="holly",
                                       colours={"mode": "multi", "plate": 1, "text": 2,
                                                "deco": 3}), tlh.status("ifs"), tlh.CFG)
        self.assertEqual(len(p["tags"]), 1)
        roles = {x["role"] for x in p["tags"][0]["parts"]}
        # holly's berries: a plate-colour accent
        self.assertEqual(roles, {"text", "deco", "plate"})
        self.assertEqual([x["what"] for x in p["tags"][0]["parts"] if x["role"] == "plate"],
                         ["accent"])
        self.assertEqual(p["tools"]["deco"]["slot"], 3)
        self.assertEqual(p["colours"]["deco"], "#27AE60")
        self.assertTrue(any("different materials" in n for n in p["notes"]))

    def test_errors_are_plain(self):
        for d in ({"template": "gift", "text": {}},
                  tlh.gift(colours={"mode": "multi", "plate": 4, "text": 2}),
                  tlh.gift(colours={"mode": "rainbow"})):
            with self.assertRaises(service.ServiceError):
                service.preview(d, tlh.status("ifs"), tlh.CFG)

    def test_place_centred(self):
        tags = service.build_tags({"template": "keychain", "text": {"name": "A\nB"}})
        placed = service.place(tags, (0, 0, 220, 220))
        xs = [ox for t, ox, oy in placed] + [ox + t.w for t, ox, oy in placed]
        self.assertAlmostEqual(min(xs) + max(xs), 220, places=2)

    def test_too_big(self):
        tags = service.build_tags({"template": "door", "size": "l", "text": {"name": "A"}})
        with self.assertRaises(service.ServiceError):
            service.place(tags, (0, 0, 150, 150))


class Models(unittest.TestCase):
    def test_3mf(self):
        d = tlh.gift(holiday="birthday", theme="cake",
                       colours={"mode": "multi", "plate": 1, "text": 2, "deco": 3})
        fn, data = service.models(d, tlh.status("ifs"), tlh.CFG, fmt="3mf")
        self.assertEqual(fn, "gift-annabel.3mf")
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertIn("3D/3dmodel.model", z.namelist())
        self.assertIn("[Content_Types].xml", z.namelist())
        model = z.read("3D/3dmodel.model").decode()
        self.assertIn("<basematerials", model)
        self.assertEqual(model.count("<base "), 3)
        self.assertIn('displaycolor="#27AE60"', model.upper().replace("DISPLAYCOLOR", "displaycolor"))

    def test_stl_per_role(self):
        d = tlh.gift(colours={"mode": "multi", "plate": 1, "text": 2})
        st = tlh.status("ifs")
        fn, plate = service.models(d, st, tlh.CFG, fmt="stl", role="plate")
        fn2, text = service.models(d, st, tlh.CFG, fmt="stl", role="text")
        fn3, both = service.models(d, st, tlh.CFG, fmt="stl")
        self.assertEqual((fn, fn2, fn3), ("gift-annabel-plate.stl", "gift-annabel-text.stl",
                                          "gift-annabel.stl"))
        n = lambda b: int.from_bytes(b[80:84], "little")  # noqa: E731
        self.assertEqual(n(both), n(plate) + n(text))
        with self.assertRaises(service.ServiceError):
            service.models(d, st, tlh.CFG, fmt="stl", role="deco")


if __name__ == "__main__":
    unittest.main()
