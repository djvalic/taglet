# taglet: the tag cut into layers and nozzle paths. Flat parts only:
# every layer of the plate is its outline (with holes), every layer of the
# raised parts their outline, so there is nothing to slice, only to fill:
#   - perimeters: the outline moved inwards by half a line, then by one
#     line spacing for each further loop (inner loops first, as OrcaSlicer
#     prints them);
#   - solid fill: lines one line spacing apart at +-45 degrees, kept clear
#     of the perimeters by eroding the region (geom.Scan.eroded), joined
#     into zigzags where one line follows the next;
#   - sparse fill: the same lines further apart in the plate's middle;
#   - ironing (when asked for): on a part's top layer, after it, the nozzle
#     goes over the top again with lines a fraction of a line apart and a
#     trickle of filament, which smooths the top (kind "iron").
# Raised parts are kept as islands (a letter, a decoration piece: one
# outline with its holes), each with its own paths, so the G-code prints
# one island at a time and knows when a travel leaves a part.
# The line spacing is OrcaSlicer's (Kiln Edge's line_spacing), so the
# filament per area matches a slicer's.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import math

from .geom import Scan, area, intersect, islands, offset_region, subtract

PLATE_LOOPS = 2
TEXT_LOOPS = 1
SPARSE = 0.20            # sparse fill density in the plate's middle
BOTTOM_MM = 0.6          # solid layers at the bottom (mm)
TOP_MM = 0.8             # solid layers under the raised parts (mm)
# Ironing: lines 0.375 x the nozzle apart (0.15 mm for 0.4, as Bambu
# Studio's default; 0.225 for 0.6), 15 % of the flow of a line that wide
# and one layer high, at 30 mm/s for the plate and the letters alike (the
# plate at 60 left the top lines showing on a whole-plate candy cane print:
# only the slow corners round the letters came out smooth). The plate is
# ironed in a band round the raised parts (IRON_BAND mm, where it shows
# most), or all of it when asked.
IRON_FLOW = 0.15
IRON_SPEED = 30.0
IRON_SPEED_PLATE = 30.0
IRON_BAND = 3.0


def line_width(nozzle):
    return round(nozzle * 1.125, 3)


def layer_height(nozzle):
    return round(min(max(nozzle * 0.5, 0.1), 0.4), 3)


def iron_spacing(nozzle):
    return round(nozzle * 0.375, 3)


def line_spacing(width, height):
    """OrcaSlicer's spacing of side-by-side lines (Kiln Edge)."""
    return width - height * (1.0 - math.pi / 4.0)


def perimeters(region, width, spacing, loops):
    """[(loop index, contour)]: loop 0 is the outside one."""
    out = []
    for k in range(loops):
        for c in offset_region(region, width / 2.0 + k * spacing):
            out.append((k, c))
    return out


def fill_chains(region, angle, pitch, erode, phase=0.5, shortest=0.3, minus=None, near=None):
    """Fill lines across region at angle (radians), pitch mm apart, inside
    the region shrunk by erode mm (pieces shorter than shortest x pitch
    left out; minus: a region the lines keep out of; near: (region, r),
    only within r mm of that region). Lines that follow
    each other with one piece each are joined into chains (zigzags).
    Returns [[(p0, p1), ...]] in bed coordinates."""
    if not region:
        return []
    sc = Scan(region, angle)
    if sc.ymin == float("inf"):
        return []
    sm = Scan(minus, angle) if minus else None
    sn = (Scan(near[0], angle), near[1]) if near and near[0] else None
    rows = []
    y = sc.ymin + pitch * phase
    while y < sc.ymax:
        segs = sc.eroded(y, erode)
        if sn is not None:
            segs = intersect(segs, sn[0].dilated(y, sn[1]))
        if sm is not None:
            segs = subtract(segs, sm.intervals(y))
        segs = [s for s in segs if s[1] - s[0] > shortest * pitch]
        rows.append((y, segs))
        y += pitch
    used = [[False] * len(segs) for _, segs in rows]
    chains = []
    for r, (y, segs) in enumerate(rows):
        for i, seg in enumerate(segs):
            if used[r][i]:
                continue
            used[r][i] = True
            chain = [(r, i)]
            cr, ci = r, i
            while cr + 1 < len(rows):
                a0, a1 = rows[cr][1][ci]
                nxt = [j for j, (b0, b1) in enumerate(rows[cr + 1][1])
                       if b1 > a0 and b0 < a1 and not used[cr + 1][j]]
                if len(nxt) != 1:
                    break
                j = nxt[0]
                b0, b1 = rows[cr + 1][1][j]
                back = [k for k, (c0, c1) in enumerate(rows[cr][1]) if c1 > b0 and c0 < b1]
                if len(back) != 1:
                    break
                used[cr + 1][j] = True
                chain.append((cr + 1, j))
                cr, ci = cr + 1, j
            pts = []
            for n, (cr, ci) in enumerate(chain):
                yy = rows[cr][0]
                a, b = rows[cr][1][ci]
                if n % 2:
                    a, b = b, a
                pts.append((sc.to_xy(a, yy), sc.to_xy(b, yy)))
            chains.append(pts)
    return chains


class Layers:
    """The layers of a set of tags: for each, its height and, per tag and
    colour role, the paths: ("loop", points, kind, island) or ("chain",
    [(p0, p1), ...], kind, island) with kind one of outer, inner, solid,
    sparse, text_loop, text_fill, iron, and island the piece (region, tag
    coordinates) the path is in. iron: the roles whose top is ironed
    (plate, text, from, deco)."""

    def __init__(self, tags, nozzle, iron=(), iron_all=False):
        self.tags = tags               # [(Tag, ox, oy)]
        self.nozzle = nozzle
        self.width = line_width(nozzle)
        self.height = layer_height(nozzle)
        self.spacing = line_spacing(self.width, self.height)
        self.iron_spacing = iron_spacing(nozzle)
        self.iron = set(iron or ())
        self.iron_all = bool(iron_all)  # the whole plate, not a band round the letters
        self._cache = {}
        self.warnings = []

    def counts(self):
        h = self.height
        thick = max(t.thick for t, _, _ in self.tags)
        n_plate = max(3, int(round(thick / h)))
        raise_mm = max([p[2] for t, _, _ in self.tags for p in t.parts] or [0])
        n_text = max(2, int(round(raise_mm / h))) if raise_mm else 0
        return n_plate, n_text

    def fill_erode(self, loops):
        """How far in from the outline the fill lines end, as OrcaSlicer
        clips them: the inner edge of the innermost loop (its middle plus
        half a line spacing), less the 15 % infill/wall overlap (of the
        line width). The line's round end then reaches into the loop, so
        lines that meet the edge at a slant leave no gap between their
        ends (a disk-eroded end half a line further in left a dotted line
        inside the plate's edge on the top)."""
        return self.width / 2.0 + (loops - 0.5) * self.spacing - 0.15 * self.width

    def _plate(self, ti, tag, z, kind, angle, iron=False):
        key = ("plate", ti, tag.plate_key(z), kind, round(angle, 3), iron)
        if key in self._cache:
            return self._cache[key]
        region = tag.plate_at(z)
        loops = perimeters(region, self.width, self.spacing, PLATE_LOOPS)
        paths = [("loop", c, "outer" if k == 0 else "inner", region)
                 for k, c in sorted(loops, key=lambda kc: -kc[0])]
        erode = self.fill_erode(PLATE_LOOPS)
        if kind == "solid":
            chains = fill_chains(region, angle, self.spacing, erode)
            paths += [("chain", ch, "solid", region) for ch in chains]
        else:
            pitch = self.width / SPARSE
            chains = fill_chains(region, angle, pitch, erode)
            paths += [("chain", ch, "sparse", region) for ch in chains]
        if iron:
            # the top the raised parts leave showing
            minus = [c for p in tag.parts for c in p[1]]
            near = None if self.iron_all or not minus else (minus, IRON_BAND)
            chains = fill_chains(region, angle + math.pi / 2, self.iron_spacing,
                                 self.width / 2.0, shortest=0.5, minus=minus, near=near)
            paths += [("chain", ch, "iron_plate", region) for ch in chains]
        self._cache[key] = paths
        return paths

    def _raised(self, ti, pi, region, angle, iron=False):
        key = ("raised", ti, pi, round(angle, 3), iron)
        if key in self._cache:
            return self._cache[key]
        paths = []
        for isl in islands(region):
            loops = perimeters(isl, self.width, self.spacing, TEXT_LOOPS)
            paths += [("loop", c, "text_loop", isl) for k, c in loops]
            # closer to the loop than the plate's fill (the line's own width
            # from the edge): letters are mostly strokes two or three lines
            # wide, and the short lines there close the gap the loop leaves
            erode = self.width + (TEXT_LOOPS - 1) * self.spacing
            chains = fill_chains(isl, angle, self.spacing, erode, shortest=0.1)
            paths += [("chain", ch, "text_fill", isl) for ch in chains]
            if iron:
                chains = fill_chains(isl, angle + math.pi / 2, self.iron_spacing,
                                     self.width / 2.0, shortest=0.5)
                paths += [("chain", ch, "iron", isl) for ch in chains]
        self._cache[key] = paths
        return paths

    def iron_seconds(self):
        """About how long the ironing takes (s), for the page: the lines
        it would print, at their speeds, plus a turn at each line's end."""
        h = self.height
        n_plate, n_text = self.counts()
        tot = 0.0
        for ti, (t, _, _) in enumerate(self.tags):
            chains = []
            if "plate" in self.iron:
                chains += [p for p in self._plate(ti, t, t.thick - h / 2.0, "solid",
                                                   math.pi / 4, True) if p[2] == "iron_plate"]
            for pi, (role, region, hgt, what) in enumerate(t.parts):
                if role in self.iron:
                    chains += [p for p in self._raised(ti, pi, region, math.pi / 4, True)
                               if p[2] == "iron"]
            for typ, segs, kind, isl in chains:
                v = IRON_SPEED_PLATE if kind == "iron_plate" else IRON_SPEED
                length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in segs)
                tot += length / v + 0.035 * len(segs)
        return tot

    def thin_parts(self):
        """The raised parts with strokes thinner than one line: [what]."""
        out = []
        for t, _, _ in self.tags:
            for role, region, hgt, what in t.parts:
                big = [c for c in region if area(c) > self.width * self.width]
                kept = offset_region(big, self.width / 2.0)
                lost = sum(abs(area(c)) for c in big) - sum(abs(area(c)) for c in kept)
                if len(kept) < len([c for c in big if area(c) > 0]) or \
                        lost > 0.75 * sum(abs(area(c)) for c in big):
                    out.append(what)
        return sorted(set(out))

    def build(self):
        """[{"z", "height", "index", "items": [(role, tag index, paths)]}]"""
        n_plate, n_text = self.counts()
        h = self.height
        bottom = max(2, int(math.ceil(BOTTOM_MM / h - 1e-6)))
        top = max(3, int(math.ceil(TOP_MM / h - 1e-6)))
        layers = []
        for i in range(n_plate + n_text):
            z = round(h * (i + 1), 4)
            angle = math.pi / 4 if i % 2 == 0 else -math.pi / 4
            items = []
            for ti, (tag, ox, oy) in enumerate(self.tags):
                tn = max(3, int(round(tag.thick / h)))
                if i < tn:
                    kind = "solid" if (i < bottom or i >= tn - top) else "sparse"
                    iron = i == tn - 1 and "plate" in self.iron
                    items.append(("plate", ti, self._plate(ti, tag, z - h / 2.0, kind, angle, iron)))
                else:
                    for pi, (role, region, hgt, what) in enumerate(tag.parts):
                        # plate-colour accents are one layer; raised parts two or more
                        k = max(1 if role == "plate" else 2, int(round(hgt / h)))
                        if i < tn + k:
                            iron = i == tn + k - 1 and role in self.iron
                            items.append((role, ti, self._raised(ti, pi, region, angle, iron)))
            if items:
                layers.append({"z": z, "height": h, "index": len(layers), "items": items})
        return layers
