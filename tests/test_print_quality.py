#!/usr/bin/env python3
"""What the first real print showed (an AD5X, 0.6 mm nozzle, 0.3 mm
layers, a small gift tag in two colours):
  - ironing: on the plate's top and the letters' tops by default, right
    after the part in its colour, a trickle of filament, inside the part,
    a page switch and a per-part choice, in the time estimate;
  - strings: every travel that leaves a part retracts and lifts, the
    islands (letters) go one at a time, PLA retracts as Kiln OS's AD5X
    profile does, an optional wipe;
  - small words: the label words and the From line at least the
    capitals a nozzle prints cleanly, grown inside the tag, or a note
    with a bigger size;
  - a dotted line inside the plate's edge: the fill lines' ends reach the
    inner loop as OrcaSlicer's do, so the top has no gaps there."""
import math
import os
import re
import unittest

import tlh

from taglet_lib import check, gcode, materials, service, templates, toolpaths
from taglet_lib.geom import point_in_region


def owner_status(noz=0.6):
    st = tlh.status("ifs", 1)
    st["ad5x_nozzle"] = {"size": noz}
    st["ifs"]["inserted"] = [1, 1, 1, 1]
    st["ifs_materials"]["slots"]["3"] = {"type": "PLA", "color": "#C0392B", "temp": 220}
    st["ifs_materials"]["slots"]["4"] = {"type": "PLA", "color": "#FFFFFF", "temp": 220}
    return st


def owner_design(**kw):
    d = {"template": "gift", "size": "s", "text": {"to": "Ellie", "from": "Dad"},
         "colours": {"mode": "multi", "plate": 3, "text": 4}}
    d.update(kw)
    return d


_MADE = {}


def made(noz=0.6, **kw):
    key = (noz, repr(sorted(kw.items())))
    if key not in _MADE:
        _MADE[key] = service.make(owner_design(**kw), owner_status(noz), tlh.CFG_PURGE)
    return _MADE[key]


def moves(text):
    """Walk the G-code: [(line, layer, z, x0, y0, x1, y1, e, retracted,
    in_iron)] for every X/Y move."""
    out = []
    layer = 0
    z = 0.0
    x = y = None
    retracted = False
    iron = False
    for n, raw in enumerate(text.splitlines(), 1):
        if raw.startswith("; ironing "):
            iron = not raw.startswith("; ironing end")
            continue
        if raw.startswith("SET_PRINT_STATS_INFO CURRENT_LAYER="):
            layer = int(raw.split("=")[1])
            continue
        if re.match(r"^T\d+$", raw):
            # a purge box swap ends with the filament pulled back
            x = y = None
            retracted = True
            continue
        if not raw.startswith("G1 "):
            continue
        p = {k[0]: float(k[1:]) for k in raw.split()[1:]}
        if "Z" in p:
            z = p["Z"]
        if "X" in p or "Y" in p:
            nx, ny = p.get("X", x), p.get("Y", y)
            e = p.get("E", 0.0)
            if x is not None:
                out.append((n, layer, z, x, y, nx, ny, e, retracted, iron))
            x, y = nx, ny
            if e < 0:
                retracted = True
            elif e > 0:
                retracted = False
        elif "E" in p:
            retracted = p["E"] < 0
    return out


def raised_islands(design, noz=0.6):
    """The raised parts' islands on the bed, as check regions."""
    placed = service.prepare(owner_design(**design), owner_status(noz), tlh.CFG_PURGE)[0]
    from taglet_lib.geom import islands
    out = []
    for t, ox, oy in placed:
        for role, region, hgt, what in t.parts:
            for isl in islands(region):
                out.append([[(x + ox, y + oy) for x, y in c] for c in isl])
    return out


class Ironing(unittest.TestCase):
    def test_defaults_scale_with_nozzle(self):
        self.assertAlmostEqual(toolpaths.iron_spacing(0.4), 0.15)
        self.assertAlmostEqual(toolpaths.iron_spacing(0.6), 0.225)
        self.assertTrue(0.10 <= toolpaths.IRON_FLOW <= 0.15)
        self.assertTrue(20 <= toolpaths.IRON_SPEED <= toolpaths.IRON_SPEED_PLATE <= 60)
        # a trickle even at the plate's speed
        mm3 = (toolpaths.IRON_FLOW * toolpaths.iron_spacing(0.6) * toolpaths.layer_height(0.6)
               * toolpaths.IRON_SPEED_PLATE)
        self.assertLess(mm3, 0.6)

    def test_a_few_minutes(self):
        # the owner's holly tag (large, 0.6) and a plain medium gift tag at
        # 0.4: the whole plate by default at 30 mm/s (9.3 min for the large
        # holly tag; 60 mm/s left the top lines showing on the candy cane)
        d, st = holly3()
        for dd, s_ in ((d, st), (tlh.gift(colours={"mode": "multi", "plate": 1, "text": 2}),
                                 tlh.status("ifs", 1))):
            p = service.preview(dd, s_, tlh.CFG_PURGE)
            self.assertLess(p["ironing"]["minutes"], 12.0)
            self.assertGreater(p["ironing"]["minutes"], 1.0)
            fn, text, s = service.make(dd, s_, tlh.CFG_PURGE)
            off = service.make(dict(dd, ironing={"on": False}), s_, tlh.CFG_PURGE)[2]
            # the page's figure is close to what the file adds
            self.assertLess(abs((s["minutes"] - off["minutes"]) - p["ironing"]["minutes"]), 2.0)
            band = service.preview(dict(dd, ironing={"plate_all": False}), s_, tlh.CFG_PURGE)
            self.assertLess(band["ironing"]["minutes"], p["ironing"]["minutes"])

    def test_whole_plate_by_default(self):
        self.assertTrue(service.iron_all({}))
        self.assertTrue(service.iron_all({"ironing": {"plate": True}}))
        self.assertFalse(service.iron_all({"ironing": {"plate_all": False}}))

    def test_plate_ironed_round_the_letters(self):
        fn, text, s = made(ironing={"plate_all": False})
        placed = service.prepare(owner_design(), owner_status(), tlh.CFG_PURGE)[0]
        t, ox, oy = placed[0]
        pts = []
        for p in t.parts:
            for c in p[1]:
                for i in range(len(c)):
                    (x0, y0), (x1, y1) = c[i], c[(i + 1) % len(c)]
                    n = max(1, int(math.hypot(x1 - x0, y1 - y0) / 0.3))
                    pts += [(ox + x0 + (x1 - x0) * k / n, oy + y0 + (y1 - y0) * k / n)
                            for k in range(n)]
        lines = text.splitlines()
        a = lines.index("; ironing plate tag_1")
        b = lines.index("; ironing end", a)
        far = 0
        for ln in lines[a:b]:
            m = re.match(r"G1 X([0-9.]+) Y([0-9.]+) E", ln)
            if m:
                x, y = float(m.group(1)), float(m.group(2))
                d = min((x - px) ** 2 + (y - py) ** 2 for px, py in pts) ** 0.5
                far += d > toolpaths.IRON_BAND + 0.6
        self.assertEqual(far, 0)

    def test_on_by_default_for_plate_and_letters(self):
        fn, text, s = made()
        self.assertIn("; ironing plate tag_1", text)
        self.assertIn("; ironing text tag_1", text)
        self.assertEqual(s["ironing"]["roles"], ["plate", "text"])
        self.assertGreater(s["ironing"]["minutes"], 1)
        self.assertEqual(text.count("; ironing plate"), 1)

    def test_switch_and_per_part(self):
        fn, text, s = made(ironing={"on": False})
        self.assertNotIn("; ironing", text)
        fn, text2, s2 = made(ironing={"plate": False})
        self.assertNotIn("; ironing plate", text2)
        self.assertIn("; ironing text tag_1", text2)
        # the time estimate counts it
        self.assertGreater(made()[2]["minutes"], s["minutes"])
        self.assertGreater(made()[2]["minutes"], s2["minutes"])

    def test_plate_ironed_on_its_top_layer_in_its_colour_before_the_change(self):
        fn, text, s = made()
        lines = text.splitlines()
        at = lines.index("; ironing plate tag_1")
        change = next(i for i, ln in enumerate(lines) if re.match(r"^T\d+$", ln))
        self.assertLess(at, change)
        layer = [ln for ln in lines[:at] if ln.startswith("SET_PRINT_STATS_INFO CURRENT_LAYER=")][-1]
        n_plate = toolpaths.Layers(service.prepare(owner_design(), owner_status(),
                                                   tlh.CFG_PURGE)[0], 0.6).counts()[0]
        self.assertEqual(layer, "SET_PRINT_STATS_INFO CURRENT_LAYER=%d" % n_plate)
        # the letters: ironed on the last layer, after the colour change
        last = [i for i, ln in enumerate(lines) if ln.startswith("SET_PRINT_STATS_INFO CURRENT_LAYER=")][-1]
        firsts = [i for i, ln in enumerate(lines) if ln.startswith("; ironing text")]
        self.assertTrue(firsts and all(i > last for i in firsts))

    def test_little_filament_and_inside_the_part(self):
        fn, text, s = made()
        mv = moves(text)
        iron = [m for m in mv if m[9] and m[7] > 0]
        self.assertTrue(iron)
        lines = [m for m in mv if not m[9] and m[7] > 0]
        self.assertGreater(len(iron), 100)

        def rate(m):
            return m[7] / max(math.hypot(m[5] - m[3], m[6] - m[4]), 1e-9)

        ref = sorted(rate(m) for m in lines)[len(lines) // 2]
        self.assertLess(max(rate(m) for m in iron if math.hypot(m[5] - m[3], m[6] - m[4]) > 0.05),
                        0.1 * ref)
        # the service ran the checker with the parts; run it again here
        placed = service.prepare(owner_design(), owner_status(), tlh.CFG_PURGE)[0]
        regs = service.iron_regions(placed, ("plate", "text"))
        r = check.check(text, bed=(0, 0, 220, 220), layer_height=s["layer_height"], ifs=True,
                        iron_regions=regs, tower=None)
        self.assertEqual(r["errors"], [])
        self.assertGreater(r["iron_moves"], 100)

    def test_checker_catches_bad_ironing(self):
        fn, text, s = made()
        placed = service.prepare(owner_design(), owner_status(), tlh.CFG_PURGE)[0]
        regs = service.iron_regions(placed, ("plate", "text"))
        lines = text.splitlines()
        k = next(i for i, ln in enumerate(lines) if ln.startswith("; ironing text"))
        j = next(i for i in range(k, len(lines)) if lines[i].startswith("G1 X") and " E" in lines[i]
                 and "E-" not in lines[i])
        # too much filament
        heavy = list(lines)
        heavy[j] = re.sub(r"E[0-9.]+", "E5.0", heavy[j])
        r = check.check("\n".join(heavy), bed=(0, 0, 220, 220), layer_height=s["layer_height"],
                        iron_regions=regs)
        self.assertTrue(any("ironing puts down" in e for e in r["errors"]), r["errors"])
        # off the letters (on the plate beside them)
        off = list(lines)
        off[j] = re.sub(r"X[0-9.]+ Y[0-9.]+", "X%.3f Y%.3f" % (placed[0][1] + 3.0, placed[0][2] + 3.0),
                        off[j])
        r = check.check("\n".join(off), bed=(0, 0, 220, 220), layer_height=s["layer_height"],
                        iron_regions=regs)
        self.assertTrue(any("ironing outside" in e for e in r["errors"]), r["errors"])
        # an ironing block that never ends
        r = check.check(text.replace("; ironing end", "", 1), bed=(0, 0, 220, 220),
                        layer_height=s["layer_height"])
        self.assertTrue(any("ironing" in e for e in r["errors"]))

    def test_preview_shows_the_extra_time(self):
        p = service.preview(owner_design(), owner_status(), tlh.CFG_PURGE)
        self.assertEqual(p["ironing"]["roles"], ["plate", "text"])
        self.assertGreater(p["ironing"]["minutes"], 1)
        p = service.preview(owner_design(ironing={"on": False}), owner_status(), tlh.CFG_PURGE)
        self.assertEqual(p["ironing"], {"roles": [], "minutes": 0})

    def test_decoration_ironed_by_default(self):
        self.assertEqual(service.iron_roles({}, ["plate", "text", "from", "deco"]),
                         ("plate", "text", "from", "deco"))
        self.assertEqual(service.iron_roles({"ironing": {"deco": False}},
                                            ["plate", "text", "deco"]), ("plate", "text"))
        self.assertEqual(service.iron_roles({"ironing": {"deco": True, "plate": False}},
                                            ["plate", "text", "deco"]), ("text", "deco"))


class Strings(unittest.TestCase):
    def test_pla_retracts_as_kilns_ad5x_profile(self):
        p = materials.profile("PLA")
        self.assertGreaterEqual(p["retract"], 1.2)
        self.assertLessEqual(p["retract"], 2.0)
        self.assertGreaterEqual(p["retract_speed"], 30)

    def test_travels_retract_and_lift_between_islands(self):
        fn, text, s = made()
        isl = raised_islands({})
        n_plate = int(round(2.0 / s["layer_height"]))
        mv = moves(text)
        between = 0

        def which(x, y):
            for i, reg in enumerate(isl):
                if point_in_region(reg, x, y):
                    return i
            return None

        layer_z = {}
        for m in mv:
            layer_z[m[1]] = min(layer_z.get(m[1], m[2]), m[2])
        for n, layer, z, x0, y0, x1, y1, e, retracted, iron in mv:
            if e != 0 or layer <= n_plate:
                continue
            d = math.hypot(x1 - x0, y1 - y0)
            if d > gcode.RETRACT_MIN:
                self.assertTrue(retracted, "line %d: a %.1f mm travel without retracting" % (n, d))
            a, b = which(x0, y0), which(x1, y1)
            if a != b and d > 0.01:
                between += 1
                self.assertTrue(retracted, "line %d: leaves a letter without retracting" % n)
                self.assertGreater(z, layer_z[layer] + 0.1, "line %d: not lifted" % n)
        self.assertGreater(between, 5)

    def test_one_letter_at_a_time(self):
        fn, text, s = made(ironing={"on": False})
        isl = raised_islands({})
        n_plate = int(round(2.0 / s["layer_height"]))
        seq = {}
        for n, layer, z, x0, y0, x1, y1, e, retracted, iron in moves(text):
            if e <= 0 or layer <= n_plate:
                continue
            mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            for i, reg in enumerate(isl):
                if point_in_region(reg, mx, my):
                    run = seq.setdefault(layer, [])
                    if not run or run[-1] != i:
                        run.append(i)
                    break
        self.assertTrue(seq)
        for layer, run in seq.items():
            # each letter visited once: no going back for its fill
            self.assertEqual(len(run), len(set(run)), (layer, run))

    def test_travel_is_short(self):
        # nearest-first islands: the raised layer's travel stays well
        # under going round all the letters twice
        fn, text, s = made(ironing={"on": False})
        n_plate = int(round(2.0 / s["layer_height"]))
        travel = sum(math.hypot(m[5] - m[3], m[6] - m[4]) for m in moves(text)
                     if m[7] == 0 and m[1] == n_plate + 1)
        self.assertLess(travel, 400)

    def test_wipe_on_the_raised_parts_by_default(self):
        fn, text, s = made()
        self.assertTrue(s["wipe"])
        n_plate = int(round(2.0 / s["layer_height"]))
        layer = 0
        wipes = {"plate": 0, "raised": 0}
        for ln in text.splitlines():
            if ln.startswith("SET_PRINT_STATS_INFO CURRENT_LAYER="):
                layer = int(ln.split("=")[1])
            if ln.startswith("G1 X") and " E-" in ln:
                wipes["raised" if layer > n_plate else "plate"] += 1
        self.assertGreater(wipes["raised"], 10)
        self.assertEqual(wipes["plate"], 0)
        r = check.check(text, bed=(0, 0, 220, 220), layer_height=s["layer_height"])
        self.assertEqual(r["errors"], [])
        fn, text, s = made(wipe=False)
        self.assertFalse(s["wipe"])
        self.assertFalse([ln for ln in text.splitlines() if ln.startswith("G1 X") and " E-" in ln])

    def test_travel_fast(self):
        fn, text, s = made()
        speeds = {int(m.group(1)) for m in re.finditer(r"^G1 X[0-9.]+ Y[0-9.]+ F(\d+)$", text, re.M)}
        self.assertIn(400 * 60, speeds)
        # held to the printer's own limit
        st = owner_status()
        cfg = dict(tlh.CFG_PURGE, printer={"max_velocity": 250})
        fn, text, s = service.make(owner_design(), st, cfg)
        speeds = {int(m.group(1)) for m in re.finditer(r"^G1 X[0-9.]+ Y[0-9.]+ F(\d+)$", text, re.M)}
        self.assertLessEqual(max(speeds), 250 * 60)

    def test_retraction_adds_up(self):
        # every retraction (wiped or not) is undone before the next line
        # (a box swap leaves 3 mm pulled back: the first line puts it back)
        for kw in ({}, {"wipe": False}):
            fn, text, s = made(**kw)
            e = 0.0
            for ln in text.splitlines():
                if re.match(r"^T\d+$", ln):
                    self.assertLessEqual(abs(e), 1.41)
                    e = -3.0
                if not ln.startswith("G1 ") or " E" not in ln:
                    continue
                v = float(re.search(r" E(-?[0-9.]+)", ln).group(1))
                if v < 0 or ("X" not in ln and "Y" not in ln):
                    e += v
                    self.assertGreaterEqual(e, -3.0001)
                    self.assertLessEqual(e, 1e-4)


class SmallWords(unittest.TestCase):
    def test_min_cap_by_nozzle(self):
        self.assertAlmostEqual(templates.min_cap(0.4), 4.5)
        self.assertAlmostEqual(templates.min_cap(0.6), 6.0)
        self.assertGreater(templates.min_cap(0.8), templates.min_cap(0.6))
        for fid in ("lilita", "archivo", "patua", "sniglet"):
            self.assertGreaterEqual(templates.min_cap(0.6, fid), 6.0)

    def test_owner_tag_grows_its_small_words(self):
        for noz in (0.6, 0.4):
            p = service.preview(owner_design(), owner_status(noz), tlh.CFG_PURGE)
            caps = p["tags"][0]["caps"]
            need = templates.min_cap(noz, "lilita")
            self.assertEqual(p["min_cap"], need)
            self.assertGreaterEqual(caps["To line"], need - 0.05, (noz, caps))
            self.assertGreaterEqual(caps["From line"], need - 0.05, (noz, caps))
            self.assertFalse([n for n in p["notes"] if "prints small" in n], p["notes"])

    def test_from_stays_smaller_than_to(self):
        t = templates.make(dict(owner_design(), _nozzle=0.6))
        heights = {}
        for role, region, hgt, what in t.parts:
            ys = [y for c in region for x, y in c]
            heights[what] = max(ys) - min(ys)
        self.assertLess(heights["From line"], heights["To line"])

    def test_labels_grow_before_the_names_shrink_much(self):
        t4 = templates.make(dict(owner_design(), _nozzle=0.4))
        t6 = templates.make(dict(owner_design(), _nozzle=0.6))
        self.assertGreaterEqual(t6.text_caps["To line"], t4.text_caps["To line"])
        self.assertFalse(t6.small)

    def test_too_long_names_get_a_note_and_a_bigger_size(self):
        d = owner_design(text={"to": "Maximiliana", "from": "Grandma and Grandpa"})
        p = service.preview(d, owner_status(0.6), tlh.CFG_PURGE)
        small = [n for n in p["notes"] if "prints small" in n]
        self.assertTrue(small, p["notes"])
        self.assertIn("0.6 mm nozzle needs 6.0 mm", small[0])
        self.assertTrue([n for n in p["notes"] if n.startswith("Pick the ") or
                         n.startswith("Even the largest")], p["notes"])
        k = service.suggest_size(dict(d, _nozzle=0.6, colours={"mode": "multi"}))
        if k:
            t = service.build_tags(dict(d, size=k, _nozzle=0.6))[0]
            self.assertFalse(t.small)


class EdgeFill(unittest.TestCase):
    def test_fill_ends_where_orcaslicer_clips_them(self):
        lp = toolpaths.Layers([], 0.6)
        w, s = lp.width, lp.spacing
        # the inner loop's inner edge, less 15 % of a line
        self.assertAlmostEqual(lp.fill_erode(2), w / 2 + 1.5 * s - 0.15 * w)
        self.assertLess(lp.fill_erode(2), w / 2 + 1.5 * s)

    def _coverage(self, noz):
        """Share of the band 0.3-3 mm inside the plate's edge covered by
        the top layer's lines (round-ended beads a line wide)."""
        t = templates.make(dict(owner_design(), _nozzle=noz))
        t.parts = []
        lp = toolpaths.Layers([(t, 0.0, 0.0)], noz)
        n_plate = lp.counts()[0]
        z = lp.height * (n_plate - 0.5)
        paths = lp._plate(0, t, z, "solid", math.pi / 4)
        segs = []
        for p in paths:
            if p[0] == "loop":
                pts = p[1]
                segs += [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
            else:
                segs += list(p[1])
        r = lp.width / 2.0
        grid = {}
        for a, b in segs:
            for gx in range(int(min(a[0], b[0]) - r) - 1, int(max(a[0], b[0]) + r) + 2):
                for gy in range(int(min(a[1], b[1]) - r) - 1, int(max(a[1], b[1]) + r) + 2):
                    grid.setdefault((gx, gy), []).append((a, b))

        def covered(x, y):
            for a, b in grid.get((int(math.floor(x)), int(math.floor(y))), ()):
                dx, dy = b[0] - a[0], b[1] - a[1]
                L = dx * dx + dy * dy
                u = 0.0 if L == 0 else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / L))
                if (x - a[0] - u * dx) ** 2 + (y - a[1] - u * dy) ** 2 <= r * r:
                    return True
            return False

        from taglet_lib.geom import offset_region
        outer = t.plate_at(t.thick)
        band_out = offset_region(outer, 0.3)
        band_in = offset_region(outer, 3.0)
        step = 0.07
        tot = hit = 0
        y = 0.0
        while y < t.h:
            x = 0.0
            while x < t.w:
                if point_in_region(band_out, x, y) and not point_in_region(band_in, x, y):
                    tot += 1
                    hit += covered(x, y)
                x += step
            y += step
        return hit / float(tot)

    def test_no_gaps_inside_the_edge(self):
        for noz in (0.6, 0.4):
            self.assertGreater(self._coverage(noz), 0.999, noz)

    def test_seam_stops_short(self):
        fn, text, s = made(ironing={"on": False})
        lines = text.splitlines()
        k = next(i for i, ln in enumerate(lines) if ln == "SET_PRINT_STATS_INFO CURRENT_LAYER=2")
        # the first loop of the layer: from its start back to just short of it
        mv = [m for m in moves("\n".join(lines[k:])) if m[1] == 2]
        start = next(m for m in mv if m[7] > 0)
        x0, y0 = start[3], start[4]
        loop = []
        for m in mv[mv.index(start):]:
            if m[7] <= 0:
                break
            loop.append(m)
        end = loop[-1]
        gap = math.hypot(end[5] - x0, end[6] - y0)
        self.assertAlmostEqual(gap, gcode.SEAM_GAP * 0.6, delta=0.01)


class TreeAndHolly(unittest.TestCase):
    def test_star_tops_the_tree_with_the_hole_through_it(self):
        from taglet_lib import themes
        from taglet_lib.geom import area, bbox, offset_region
        for size in ("s", "m", "l"):
            for border in (False, True):
                d = {"template": "gift", "size": size, "holiday": "christmas", "theme": "tree",
                     "border": border, "text": {"to": "Ellie", "from": "Dad"},
                     "colours": {"deco_own": True}}
                t = templates.make(d)
                deco = [p for p in t.parts if p[3] == "decoration"][0][1]
                words = [c for p in t.parts if p[3] in ("To line", "From line") for c in p[1]]
                dx0, dy0, dx1, dy1 = bbox(deco)
                # the star is at the very top, above everything else
                self.assertGreater(dy1, t.h - 3.0, size)
                self.assertGreater(dy0, bbox(words)[3], size)
                for p in t.parts:
                    if p[3] == "border":
                        self.assertGreater(dy0, bbox(p[1])[3], size)
                # the ribbon hole: through the star's middle, 3 mm or more,
                # its wall to the plate's edge at least 1.5 mm
                hole = t.holes[0]
                self.assertGreaterEqual(2 * hole.r, 3.0)
                self.assertTrue(dx0 < hole.x < dx1 and dy0 < hole.y < dy1)
                wall = min(math.hypot(x - hole.x, y - hole.y) for x, y in t.outline) - hole.r
                self.assertGreaterEqual(wall, 1.5, size)
                self.assertTrue(templates.hole_clear(t), size)
                # the raised star keeps a ring round the hole about 1 mm wide
                for c in deco:
                    if area(c) > 0:
                        self.assertTrue(offset_region([c], 0.45), size)
        self.assertEqual(themes.find("christmas", "tree")["shape"], "tree")

    def test_holly_in_three_colours_on_the_ifs(self):
        st = owner_status()
        st["ifs_materials"]["slots"]["1"] = {"type": "PLA", "color": "#1E8C3A", "temp": 220}
        st["ifs_materials"]["slots"]["2"] = {"type": "PLA", "color": "#FFFFFF", "temp": 220}
        d = {"template": "gift", "size": "m", "holiday": "christmas", "theme": "holly",
             "text": {"to": "Ellie", "from": "Dad"},
             "colours": {"mode": "multi", "plate": 3, "text": 2, "deco": 1}}
        for purge in (1, 0):
            st["save_variables"] = {"variables": {"use_trash_on_print": purge}}
            fn, text, s = service.make(d, st, tlh.CFG_PURGE)
            self.assertEqual(len(s["tools"]), 3)
            # plate to letters, then one change per further top layer: the
            # colour in the nozzle goes first on each layer
            n_text = s["layers"] - int(round(2.0 / s["layer_height"]))
            self.assertEqual(s["changes"], 1 + n_text)
            seq = [ln for ln in text.splitlines() if re.match(r"^T\d+$", ln)]
            self.assertEqual(len(seq), s["changes"])
            self.assertTrue(all(a != b for a, b in zip(seq, seq[1:])))
            r = check.check(text, bed=(0, 0, 220, 220), layer_height=s["layer_height"])
            self.assertEqual(r["errors"], [])


def holly3(**kw):
    st = owner_status()
    st["ifs_materials"]["slots"]["1"] = {"type": "PLA", "color": "#1E8C3A", "temp": 220}
    st["ifs_materials"]["slots"]["2"] = {"type": "PLA", "color": "#FFFFFF", "temp": 220}
    d = {"template": "gift", "size": "l", "holiday": "christmas", "theme": "holly",
         "text": {"to": "Ellie", "from": "Dad"},
         "colours": {"mode": "multi", "plate": 3, "text": 2, "deco": 1}}
    d.update(kw)
    return d, st


class Accents(unittest.TestCase):
    def test_berries_in_the_plate_colour_one_layer_tall(self):
        d, st = holly3()
        placed = service.prepare(dict(d), st, tlh.CFG_PURGE)[0]
        t = placed[0][0]
        acc = [p for p in t.parts if p[3] == "accent"]
        deco = [p for p in t.parts if p[3] == "decoration"]
        self.assertEqual(len(acc), 1)
        self.assertEqual(acc[0][0], "plate")
        self.assertEqual(len(acc[0][1]), 3)                 # three berries
        self.assertAlmostEqual(acc[0][2], toolpaths.layer_height(0.6))
        self.assertEqual(len(deco[0][1]), 2)                # two leaves
        self.assertEqual(deco[0][0], "deco")
        self.assertGreater(deco[0][2], acc[0][2])
        # one colour: the berries are part of the decoration again
        t1 = templates.make(dict(d, colours={"mode": "single"}, _nozzle=0.6))
        self.assertFalse([p for p in t1.parts if p[3] == "accent"])
        self.assertEqual(len([p for p in t1.parts if p[3] == "decoration"][0][1]), 5)

    def test_no_extra_colour_change(self):
        d, st = holly3()
        for purge in (1, 0):
            st["save_variables"] = {"variables": {"use_trash_on_print": purge}}
            fn, text, s = service.make(d, st, tlh.CFG_PURGE)
            n_plate = int(round(2.0 / s["layer_height"]))
            self.assertEqual(s["changes"], 1 + (s["layers"] - n_plate))
            lines = text.splitlines()
            first = lines.index("SET_PRINT_STATS_INFO CURRENT_LAYER=%d" % (n_plate + 1))
            change = next(i for i in range(first, len(lines)) if re.match(r"^T\d+$", lines[i]))
            # the berries go down before the first change of that layer,
            # and nowhere after it
            printed = [ln for ln in lines[first:change] if ln.startswith("G1 X") and " E" in ln
                       and " E-" not in ln]
            self.assertGreater(len(printed), 10)
            r = check.check(text, bed=(0, 0, 220, 220), layer_height=s["layer_height"])
            self.assertEqual(r["errors"], [])

    def test_preview_thumbnail_and_3mf_show_them_in_the_plate_colour(self):
        from taglet_lib import mesh, thumb
        d, st = holly3()
        p = service.preview(d, st, tlh.CFG_PURGE)
        acc = [x for x in p["tags"][0]["parts"] if x["what"] == "accent"]
        self.assertEqual(acc[0]["role"], "plate")
        self.assertEqual(p["colours"]["plate"].lower(), "#c0392b")
        placed = service.prepare(dict(d), st, tlh.CFG_PURGE)[0]
        img = thumb.render(placed, p["colours"], 64)
        self.assertTrue(img)
        # the STL of the plate colour holds the berries too
        fn, plate_stl = service.models(d, st, tlh.CFG_PURGE, fmt="stl", role="plate")
        fn, plain = service.models(dict(d, colours={"mode": "single", "plate": 3}), st,
                                   tlh.CFG_PURGE, fmt="stl", role="plate")
        n = int.from_bytes(plate_stl[80:84], "little")
        self.assertEqual(len(plate_stl), 84 + 50 * n)
        self.assertGreater(n, int.from_bytes(plain[80:84], "little"))
        fn, data = service.models(d, st, tlh.CFG_PURGE, fmt="3mf")
        self.assertTrue(fn.endswith(".3mf"))
        self.assertTrue(hasattr(mesh, "threemf"))

    def test_accents_marked_by_the_motif(self):
        from taglet_lib import themes
        for name, idx in themes.ACCENTS.items():
            cs = themes.motif(name)
            self.assertTrue(all(0 <= i < len(cs) for i in idx))
            main, accent = themes.fit_motif_parts(name, (0, 0, 20, 20))
            self.assertEqual(len(accent), len(idx))
            self.assertEqual(len(main) + len(accent), len(cs))


class LinesApart(unittest.TestCase):
    def test_two_lines_never_overlap(self):
        from taglet_lib import themes
        from taglet_lib.geom import bbox
        texts = {"to": "Annabel", "from": "Grandma and Grandpa", "name": "The Smith Family",
                 "second": "Est. 2024"}
        checked = 0
        for tid, tp in templates.TEMPLATES.items():
            variants = [(None, None)]
            if "theme" in tp["options"]:
                variants += [(h["id"], t["id"]) for h, t in themes.all_themes()]
            for size in tp["sizes"]:
                for hol, th in variants:
                    for noz in (0.4, 0.6):
                        for border in (False, True):
                            d = {"template": tid, "size": size, "text": texts, "border": border,
                                 "_nozzle": noz}
                            if hol:
                                d.update(holiday=hol, theme=th)
                            t = templates.make(d)
                            two = [p for p in t.parts if p[3] in
                                   ("To line", "From line", "name", "second line")]
                            if len(two) < 2:
                                continue
                            a, b = bbox(two[0][1]), bbox(two[1][1])
                            label = (tid, size, hol, th, noz, border)
                            self.assertGreaterEqual(a[1] - b[3], templates.LINE_GAP - 1e-6, label)
                            checked += 1
        self.assertGreater(checked, 500)

    def test_tree_large_fits_ellie_and_dad(self):
        t = templates.make({"template": "gift", "size": "l", "holiday": "christmas",
                            "theme": "tree", "text": {"to": "Ellie", "from": "Dad"},
                            "_nozzle": 0.6})
        self.assertFalse(t.small, t.text_caps)


class Sniglet(unittest.TestCase):
    def test_holes_are_holes(self):
        from taglet_lib import mesh, text
        from taglet_lib.geom import area, lines_area
        region, info = text.fit("sniglet", [("Anna", 1.0)], (0, 0, 60, 16))
        holes = [c for c in region if area(c) < 0]
        self.assertEqual(len(holes), 2)             # the A's and the a's counters
        self.assertAlmostEqual(lines_area(region, 0.02), sum(area(c) for c in region),
                               delta=0.02 * sum(area(c) for c in region))
        m = mesh.prism(region, 0.0, 1.0)
        self.assertEqual(mesh.check_closed(m), 0)
        samples = service.font_samples()
        sn = [f for f in samples if f["id"] == "sniglet"][0]
        self.assertEqual(sn["sample"].count("M"), len(region))

    def test_its_narrow_gaps_get_a_note(self):
        from taglet_lib import text
        self.assertLess(text.gap_ratio("sniglet"), 0.05)
        for fid in ("lilita", "archivo", "patua"):
            self.assertGreater(text.gap_ratio(fid), 0.1)
        st = owner_status()
        p = service.preview(owner_design(font="sniglet"), st, tlh.CFG_PURGE)
        self.assertTrue([n for n in p["notes"] if n.startswith("Sniglet's gaps")], p["notes"])
        p = service.preview(owner_design(), st, tlh.CFG_PURGE)
        self.assertFalse([n for n in p["notes"] if "gaps between strokes" in n])

    def test_gcode(self):
        fn, text_, s = made(font="sniglet")
        r = check.check(text_, bed=(0, 0, 220, 220), layer_height=s["layer_height"])
        self.assertEqual(r["errors"], [])


# a Kiln OS checkout (KILN_OS, or the parent of KILN_TOOLS) checks the real file
KILN_IFS_CFG = os.path.join(os.environ.get("KILN_OS") or os.path.dirname(
    os.environ.get("KILN_TOOLS", "").rstrip("/")) or "/nonexistent", "klipper", "ifs.cfg")
# Kiln OS's purge round, the end of [ifs] purge_gcode (klipper/ifs.cfg)
PURGE_GCODE = """  M83
  G1 E{flush_mm} F{flush_speed}
  M400
  M106 S{wipe_fan}
  G4 P3000
  G1 E-3 F300
  _KILN_IFS_SWAP_WIPE NEW={params.NEW|default(0)|int}"""


def second_print(purge=1, **colours):
    """The owner's second print: white plate (slot 4), red letters and
    berries (slot 3), green leaves (slot 2), large, 0.6."""
    st = tlh.status("ifs", purge)
    st["ad5x_nozzle"] = {"size": 0.6}
    st["ifs"]["inserted"] = [1, 1, 1, 1]
    st["ifs_materials"]["slots"] = {
        "1": {"type": ""}, "2": {"type": "PLA", "color": "#1E8C3A", "temp": 220},
        "3": {"type": "PLA", "color": "#C0392B", "temp": 220},
        "4": {"type": "PLA", "color": "#FFFFFF", "temp": 220}}
    c = {"mode": "multi", "plate": 4, "text": 3, "deco": 2, "accent": "text"}
    c.update(colours)
    d = {"template": "gift", "size": "l", "holiday": "christmas", "theme": "holly",
         "text": {"to": "Ellie", "from": "Dad"}, "colours": c}
    cfg = dict(tlh.CFG_PURGE, ifs=dict(tlh.CFG_PURGE["ifs"], purge_gcode=PURGE_GCODE))
    return d, st, cfg


class AfterTheSwap(unittest.TestCase):
    def test_swap_retract_read_from_purge_gcode(self):
        from taglet_lib import purge
        self.assertEqual(purge.swap_retract({"ifs": {"purge_gcode": PURGE_GCODE}}, "box"), 3.0)
        self.assertEqual(purge.swap_retract({}, "box"), purge.SWAP_RETRACT_DEFAULT)
        self.assertEqual(purge.swap_retract({"ifs": {"purge_gcode": "G1 E90\nG1 E-2\nG1 E-1.5"}},
                                            "box"), 3.5)
        self.assertEqual(purge.swap_retract({"ifs": {"purge_gcode": "G1 E-2\nG1 E{x}"}}, "box"), 0)
        self.assertEqual(purge.swap_retract({"ifs": {"purge_gcode": PURGE_GCODE}}, "tower"), 0)
        try:
            with open(KILN_IFS_CFG) as f:
                txt = f.read()
        except OSError:
            return
        a = txt.index("purge_gcode:\n")
        pg = txt[a + len("purge_gcode:\n"):txt.index("\n\n", a)]
        self.assertEqual(purge.swap_retract({"ifs": {"purge_gcode": pg}}, "box"), 3.0)

    def _after_changes(self, text):
        lines = text.splitlines()
        return [i for i, ln in enumerate(lines) if re.match(r"^T\d+$", ln)], lines

    def test_first_line_puts_back_what_the_swap_pulled(self):
        d, st, cfg = second_print()
        fn, text, s = service.make(d, st, cfg)
        idx, lines = self._after_changes(text)
        self.assertEqual(len(idx), 3)
        for i in idx:
            e_moves = []
            for ln in lines[i + 1:]:
                if ln.startswith("G1 ") and " E" in ln:
                    e_moves.append(ln)
                    if ln.startswith("G1 X"):
                        break
            # one put-back of 3 mm, then the first line: no double prime
            self.assertEqual(e_moves[0], "G1 E3.000 F2100", lines[i:i + 12])
            self.assertEqual(len(e_moves), 2)

    def test_tower_swap_is_primed_already(self):
        d, st, cfg = second_print(purge=0)
        fn, text, s = service.make(d, st, cfg)
        idx, lines = self._after_changes(text)
        for i in idx:
            # nothing put back before the first line on the tower (its own
            # retractions are undone, no more)
            e = 0.0
            for ln in lines[i + 1:]:
                if ln.startswith("G1 ") and " E" in ln:
                    if ln.startswith("G1 X") and " E-" not in ln:
                        break
                    e += float(re.search(r" E(-?[0-9.]+)", ln).group(1))
            self.assertAlmostEqual(e, 0.0, places=3)

    def test_biggest_letter_first_from_the_inside(self):
        from taglet_lib.geom import area, islands, point_in_region
        d, st, cfg = second_print()
        placed = service.prepare(dict(d), st, cfg)[0]
        t, ox, oy = placed[0]
        by_role = {}
        for role, region, hgt, what in t.parts:
            for isl in islands(region):
                by_role.setdefault(role, []).append(
                    (sum(area(c) for c in isl), what, [[(x + ox, y + oy) for x, y in c] for c in isl]))
        fn, text, s = service.make(d, st, cfg)
        idx, lines = self._after_changes(text)
        tool_role = {"T1": "text", "T2": "deco"}
        for i in idx:
            role = tool_role[lines[i]]
            k = next(j for j in range(i, len(lines)) if lines[j] == "; wipe after the colour change")
            wipe = []
            for ln in lines[k + 1:]:
                if not ln.startswith("G1 X"):
                    break
                wipe.append(ln)
            self.assertGreaterEqual(len(wipe), 2)
            first = next(ln for ln in lines[k:] if ln.startswith("G1 X") and " E" in ln
                         and " E-" not in ln)
            m = re.match(r"G1 X([0-9.]+) Y([0-9.]+)", first)
            x, y = float(m.group(1)), float(m.group(2))
            biggest = max(by_role[role], key=lambda b: b[0])
            self.assertTrue(point_in_region(biggest[2], x, y), (lines[i], first))
            # not one of the small label words
            small = [b for b in by_role[role] if b[0] < 0.5 * biggest[0]]
            self.assertFalse(any(point_in_region(b[2], x, y) for b in small))
            # the wipe stays on that letter and prints nothing
            for w_ in wipe:
                self.assertNotIn(" E", w_)
                m = re.match(r"G1 X([0-9.]+) Y([0-9.]+)", w_)
                self.assertTrue(point_in_region(biggest[2], float(m.group(1)), float(m.group(2))))
            # the fill first: the first line is not on the letter's outline
            fill_start = (x, y)
            edge = min(min(math.hypot(px - fill_start[0], py - fill_start[1]) for px, py in c)
                       for c in biggest[2])
            self.assertGreater(edge, 0.3)
        r = check.check(text, bed=(0, 0, 220, 220), layer_height=s["layer_height"])
        self.assertEqual(r["errors"], [])


class AccentChoice(unittest.TestCase):
    def test_page_offers_it_for_holly(self):
        hol = {h["id"]: h for h in templates.holidays()}
        holly = [t for t in hol["christmas"]["themes"] if t["id"] == "holly"][0]
        self.assertEqual(holly["accent"], "berries")
        others = [t for h in hol.values() for t in h["themes"] if t["id"] != "holly"]
        self.assertTrue(all(t["accent"] is None for t in others if t["motif"] != "holly"))
        with open(tlh.os.path.join(tlh.PLUGIN, "web", "app.js")) as f:
            js = f.read()
        self.assertIn("data-accent", js)
        self.assertIn("S.d.colours.accent", js)

    def test_berries_in_the_letters_colour(self):
        d, st, cfg = second_print()
        p = service.preview(d, st, cfg)
        acc = [x for x in p["tags"][0]["parts"] if x["what"] == "accent"]
        self.assertEqual(acc[0]["role"], "text")
        self.assertAlmostEqual(acc[0]["height"], templates.RAISE["low"])
        fn, text, s = service.make(d, st, cfg)
        n_plate = int(round(2.0 / s["layer_height"]))
        self.assertEqual(s["changes"], 1 + (s["layers"] - n_plate))
        # and in the plate's colour: one layer, the same number of changes
        d2, st2, cfg2 = second_print(accent="plate")
        p2 = service.preview(d2, st2, cfg2)
        acc2 = [x for x in p2["tags"][0]["parts"] if x["what"] == "accent"]
        self.assertEqual(acc2[0]["role"], "plate")
        self.assertEqual(service.make(d2, st2, cfg2)[2]["changes"], s["changes"])


class CandyCane(unittest.TestCase):
    def tag(self, size="m", border=False, hole=True, noz=0.6, name="Annabel"):
        return templates.make({"template": "candy", "size": size, "border": border, "hole": hole,
                               "text": {"name": name}, "colours": {"deco_own": True},
                               "_nozzle": noz})

    def test_shape(self):
        from taglet_lib import mesh
        from taglet_lib.geom import area, offset_contour, point_in_region
        cases = [(size, hh, border, noz, "Annabel") for size, hh in (("s", 80), ("m", 100), ("l", 120))
                 for border in (False, True) for noz in (0.4, 0.6)]
        # the shortest bar and the longest: the stripes and the hole the same
        cases += [(size, hh, border, 0.4, name) for size, hh in (("s", 80), ("l", 120))
                  for border in (False, True) for name in ("I", "Bartholomew")]
        for size, hh, border, noz, name in cases:
            t = self.tag(size, border, noz=noz, name=name)
            label = (size, border, noz, name)
            self.assertAlmostEqual(t.h, hh, delta=0.01)
            self.assertLess(t.w, 200)
            self.assertGreater(area(t.outline), 0)
            plate = t.plate_at(t.thick)
            whats = [p[3] for p in t.parts]
            self.assertIn("name", whats)
            self.assertIn("decoration", whats)
            self.assertEqual("border" in whats, border)
            cane = t.cane
            x0, y0, x1, y1 = (cane.xs - cane.pw / 2, cane.py - cane.ph / 2,
                              cane.xs + cane.pw / 2, cane.py + cane.ph / 2)
            for role, region, hgt, what in t.parts:
                for c in region:
                    for x, y in c:
                        self.assertTrue(point_in_region(plate, x, y), (label, what))
                m = mesh.prism(region, t.thick, t.thick + hgt)
                self.assertEqual(mesh.check_closed(m), 0, (label, what))
                if what == "name":
                    # on the plaque
                    for c in region:
                        for x, y in c:
                            self.assertTrue(x0 < x < x1 and y0 < y < y1, label)
                if what == "decoration":
                    self.assertEqual(role, "deco")
                    self.assertGreaterEqual(len(region), 4, label)
                    for c in region:
                        # clear of the plaque
                        for x, y in c:
                            self.assertFalse(y0 - 1.0 < y < y1 + 1.0 and
                                             x0 < x < x1, label)
                        # at least 2.5 nozzle widths across: no slivers
                        self.assertIsNotNone(offset_contour(c, 2.5 * noz / 2.0), label)
            self.assertTrue(templates.hole_clear(t), label)
            hole = t.holes[0]
            self.assertGreaterEqual(2 * hole.r, 3.0)
            wall = min(math.hypot(x - hole.x, y - hole.y) for x, y in t.outline) - hole.r
            self.assertGreaterEqual(wall, 1.5, label)
            if name != "Bartholomew" or size != "s":
                self.assertFalse(t.small, (label, t.text_caps))
        self.assertFalse(self.tag(hole=False).holes)

    def test_bar_follows_the_name(self):
        from taglet_lib import candy
        for size, hh in (("s", 80), ("m", 100), ("l", 120)):
            for border in (False, True):
                last = None
                for name in ("I", "Al", "Ellie", "Annabel", "Maximilian", "Bartholomew Jones"):
                    t = self.tag(size, border, noz=0.4, name=name)
                    c = t.cane
                    label = (size, border, name)
                    # never narrower than the shaft and a round end each side,
                    # never longer than before (0.92 of the height)
                    self.assertGreaterEqual(c.pw, 2 * c.r + c.ph - 1e-6, label)
                    self.assertGreaterEqual(c.pw, candy.bar_min(hh) - 1e-6, label)
                    self.assertLessEqual(c.pw, candy.bar_max(hh) + 1e-6, label)
                    # centred on the shaft
                    xs = [x for x, y in t.outline if abs(y - c.py) < 0.01]
                    self.assertAlmostEqual((min(xs) + max(xs)) / 2.0, c.xs, delta=0.05, msg=label)
                    # the name with half the bar's height free at each end,
                    # unless the bar is as long as it gets
                    ink = [x for p in t.parts if p[3] == "name" for cc in p[1] for x, y in cc]
                    if c.pw < candy.bar_max(hh) - 1e-6:
                        self.assertGreaterEqual(min(ink) - (c.xs - c.pw / 2), c.ph / 2 - 0.05, label)
                        self.assertGreaterEqual((c.xs + c.pw / 2) - max(ink), c.ph / 2 - 0.05, label)
                    # the tag as wide as its outline
                    self.assertAlmostEqual(t.w, max(x for x, y in t.outline), delta=0.01)
                    if last is not None:
                        self.assertGreaterEqual(c.pw, last - 1e-6, label)
                    last = c.pw
                # a short name: a short bar; a long one: the longest
                self.assertLess(self.tag(size, border, name="Ellie").cane.pw, 0.7 * candy.bar_max(hh))
                self.assertAlmostEqual(last, candy.bar_max(hh), delta=1e-6)

    def test_long_name_shrinks_then_says_so(self):
        big = self.tag("m", noz=0.4, name="Ellie")
        long = self.tag("m", noz=0.4, name="Bartholomew Jones")
        self.assertLess(long.text_caps["name"], big.text_caps["name"])
        self.assertFalse(long.small)
        tiny = self.tag("s", noz=0.6, name="Bartholomew Jones")
        self.assertTrue(tiny.small)
        self.assertTrue(any("prints small" in n for n in tiny.notes), tiny.notes)
        _, st, cfg = second_print()
        st["ad5x_nozzle"] = {"size": 0.6}
        p = service.preview({"template": "candy", "size": "s",
                             "text": {"name": "Bartholomew Jones"}}, st, cfg)
        self.assertTrue(any("medium size (100 mm tall)" in n for n in p["notes"]), p["notes"])

    def test_batch_each_bar_its_own(self):
        tags = service.build_tags({"template": "candy", "size": "s",
                                   "text": {"name": "Al\nMaximilian\nEllie\nAnnabel"}})
        ws = [t.w for t in tags]
        self.assertLess(ws[0], ws[1])
        self.assertEqual(len(set(round(w, 1) for w in ws)), 4)
        placed = service.place(tags, (0, 0, 220, 220))
        boxes = [(ox, oy, ox + t.w, oy + t.h) for t, ox, oy in placed]
        for b in boxes:
            self.assertTrue(b[0] >= service.BED_MARGIN - 1e-6 and
                            b[2] <= 220 - service.BED_MARGIN + 1e-6, b)
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                self.assertFalse(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3])
        # narrow bars: more on a row than the widest bar would allow
        row = [t for t, ox, oy in placed if abs(oy - placed[0][2]) < 1e-6]
        self.assertGreater(len(row), int((220 - 2 * service.BED_MARGIN + service.GAP) // (max(ws) + service.GAP)))

    def test_listed_with_one_line(self):
        cat = {t["id"]: t for t in templates.catalogue()}
        self.assertIn("candy", cat)
        self.assertEqual([f["id"] for f in cat["candy"]["fields"]], ["name"])
        self.assertIn("stripes", cat["candy"]["options"])
        # the page shows the height: the width follows the name
        self.assertTrue(cat["candy"]["fit_width"])
        self.assertFalse(cat["gift"]["fit_width"])
        self.assertEqual([s["h"] for s in cat["candy"]["sizes"]], [80, 100, 120])

    def test_three_colours_few_changes(self):
        d, st, cfg = second_print()
        for noz in (0.4, 0.6):
            st["ad5x_nozzle"] = {"size": noz}
            dd = {"template": "candy", "size": "m", "text": {"name": "Annabel\nTom"},
                  "colours": {"mode": "multi", "plate": 4, "text": 2, "deco": 3}}
            p = service.preview(dd, st, cfg)
            self.assertEqual(p["tools"]["deco"]["slot"], 3)
            fn, text, s = service.make(dd, st, cfg)
            self.assertEqual(s["tags"], 2)
            n_plate = int(round(2.4 / s["layer_height"]))
            self.assertEqual(s["changes"], 1 + (s["layers"] - n_plate))
            r = check.check(text, bed=(0, 0, 220, 220), layer_height=s["layer_height"])
            self.assertEqual(r["errors"], [])
        fn, data = service.models(dd, st, cfg, fmt="3mf")
        self.assertTrue(fn.endswith(".3mf"))
        fn, data = service.models(dd, st, cfg, fmt="stl", role="deco")
        self.assertEqual(len(data), 84 + 50 * int.from_bytes(data[80:84], "little"))

    def test_one_colour(self):
        fn, text, s = service.make({"template": "candy", "size": "s", "text": {"name": "Tom"},
                                    "colours": {"mode": "single", "plate": 1}},
                                   tlh.status("ifs"), tlh.CFG)
        self.assertEqual(s["changes"], 0)
        r = check.check(text, bed=(0, 0, 220, 220), layer_height=s["layer_height"])
        self.assertEqual(r["errors"], [])


if __name__ == "__main__":
    unittest.main()
