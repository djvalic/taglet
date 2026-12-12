# taglet: how a colour change is purged, and the purge tower.
#
# The file follows the purge setting the printer already has; it never
# changes it (no SAVE_VARIABLE).
#
# On Kiln OS with an IFS, [ifs] purge_mode_variable (set by the nopoop
# plugin, on by default) names a save variable, zMod's use_trash_on_print,
# that says who purges a colour change in a print (klipper/extras/ifs.py,
# klipper/plugins/nopoop):
#   1, or not set   the printer purges in its purge box ("trash")
#   0               the printer only primes (12 mm), from layer 2 on over
#                   the print position; the file's prime tower takes the
#                   purge (zMod's "nopoop")
#   2               the printer only primes at the box; the file purges
# Without purge_mode_variable (nopoop off) every change purges in the box.
# A printer without an IFS (tool changer, lanes) has no purge box here:
# the file purges on a tower.
#
# The tower: a block next to the tags, as tall as they are, printed on
# every layer so it stands on itself. A layer with colour changes has one
# strip per change: right after a change the new colour fills its strip
# solid (the purge). The other strips, and every layer without a change,
# print with walls and a light fill in the colour in the nozzle. The head
# goes to the tower before each change, so a printer that primes at the
# print position (mode 0) primes there. The tower is not a labelled object
# (EXCLUDE_OBJECT_DEFINE): Kiln's prime at the print position refuses
# spots within 5 mm of a labelled object, so the tower keeps GAP from the
# tags.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import math
import re

from .toolpaths import fill_chains, perimeters

DEFAULT_VOLUME = 80.0        # mm³ purged on the tower per colour change
VOLUME_RANGE = (20.0, 400.0)
GAP = 10.0                   # mm between the tags and the tower
EDGE = 8.0                   # mm the tower keeps from the bed's limits
MIN_SIDE = 12.0              # a tower narrower than this is made wider
MAX_DEPTH = 45.0
FILL_MARGIN = 1.15           # solid fill puts down a little less than area x height
SPARSE = 0.35                # fill of the strips that don't purge


def _num(v, cast=float, default=None):
    try:
        return cast(v)
    except (TypeError, ValueError):
        return default


def plan(status, cfg, multi_colour):
    """{"method": "none" | "box" | "tower", "variable", "mode", "why"}:
    how this printer purges a colour change, read from its settings."""
    if not multi_colour:
        return {"method": "none", "variable": None, "mode": None,
                "why": "One colour: no colour changes, nothing to purge."}
    if "ifs" not in status:
        return {"method": "tower", "variable": None, "mode": None,
                "why": "This printer has no purge box for colour changes, so the tags "
                       "print a purge tower next to them."}
    ifs_cfg = (cfg or {}).get("ifs") or {}
    var = ifs_cfg.get("purge_mode_variable")
    if not var:
        return {"method": "box", "variable": None, "mode": None,
                "why": "The printer purges every colour change in its purge box (its "
                       "purge mode setting is off), so no tower is needed."}
    var = str(var).strip().lower()
    vals = ((status.get("save_variables") or {}).get("variables") or {})
    mode = _num(vals.get(var), int)
    if mode == 0:
        return {"method": "tower", "variable": var, "mode": 0,
                "why": "The printer's purge mode is %s = 0 (prime tower): it only primes "
                       "at a colour change, so the tags print a purge tower and change "
                       "colour over it." % var}
    if mode == 2:
        return {"method": "tower", "variable": var, "mode": 2,
                "why": "The printer's purge mode is %s = 2 (the file purges): it only "
                       "primes in the purge box, so the tags print a purge tower." % var}
    return {"method": "box", "variable": var, "mode": mode,
            "why": "The printer's purge mode is %s = %s (purge box): it purges each "
                   "colour change in its purge box, so no tower is needed."
                   % (var, "not set" if mode is None else mode)}


# Kiln OS's purge box round ([ifs] purge_gcode in klipper/ifs.cfg) ends
# "G1 E<flush> F<speed>", a 3 s fan pause, "G1 E-3 F300", the box wipe;
# after_gcode then takes the head back with RESTORE_GCODE_STATE, which
# moves X/Y/Z only. So a box swap leaves the filament that far back from
# the nozzle tip, and the first line after it has to put it back.
SWAP_RETRACT_DEFAULT = 3.0


def swap_retract(cfg, method):
    """mm of filament a colour change leaves retracted, for the file to put
    back before its first line: for the purge box, the retraction after the
    last flush in the printer's purge_gcode (Kiln OS: 3 mm); a priming swap
    (tower) leaves the nozzle full; no IFS (tool change macros): none."""
    if method != "box":
        return 0.0
    text = str(((cfg or {}).get("ifs") or {}).get("purge_gcode") or "")
    if not text.strip():
        return SWAP_RETRACT_DEFAULT
    back = 0.0
    for raw in text.splitlines():
        ln = raw.split("#", 1)[0].split(";", 1)[0].strip().upper()
        if not ln.startswith("G1 "):
            continue
        m = re.search(r"\bE(-?)(\{|[0-9.]+)", ln)
        if not m:
            continue
        if not m.group(1):
            back = 0.0                  # a feed (the flush, maybe a template value)
        elif m.group(2) != "{":
            back += float(m.group(2))
    return round(min(back, 20.0), 3)


def volume(design):
    v = _num((design or {}).get("purge_volume"), float, DEFAULT_VOLUME)
    if v is None:
        v = DEFAULT_VOLUME
    return max(VOLUME_RANGE[0], min(VOLUME_RANGE[1], v))


class Tower:
    """The tower's rectangle (x0, y0, x1, y1) on the bed, split along X
    into `strips` strips, one per colour change on a layer."""

    def __init__(self, x0, y0, x1, y1, strips, height, purge_mm3):
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1
        self.strips = strips
        self.height = height
        self.purge_mm3 = purge_mm3

    @property
    def rect(self):
        return (self.x0, self.y0, self.x1, self.y1)

    @property
    def w(self):
        return self.x1 - self.x0

    @property
    def d(self):
        return self.y1 - self.y0

    def strip(self, i):
        sw = self.w / self.strips
        return (self.x0 + i * sw, self.y0, self.x0 + (i + 1) * sw, self.y1)

    def as_dict(self):
        return {"x0": round(self.x0, 2), "y0": round(self.y0, 2), "x1": round(self.x1, 2),
                "y1": round(self.y1, 2), "strips": self.strips, "height": round(self.height, 3),
                "purge_mm3": self.purge_mm3}


def size(strips, purge_mm3, layer_height):
    """(width, depth) in mm: each strip holds purge_mm3 in one layer."""
    a1 = purge_mm3 / layer_height * FILL_MARGIN
    total = a1 * strips
    depth = max(MIN_SIDE, min(MAX_DEPTH, math.sqrt(total)))
    width = max(MIN_SIDE, total / depth)
    return round(width, 2), round(depth, 2)


def place(placed, bed, strips, purge_mm3, layer_height, height):
    """A Tower beside the placed tags [(Tag, ox, oy)], or None when there is
    no room. Tried right, left, behind, in front of the tags."""
    w, d = size(strips, purge_mm3, layer_height)
    tx0 = min(ox for t, ox, oy in placed)
    ty0 = min(oy for t, ox, oy in placed)
    tx1 = max(ox + t.w for t, ox, oy in placed)
    ty1 = max(oy + t.h for t, ox, oy in placed)
    cx, cy = (tx0 + tx1) / 2.0, (ty0 + ty1) / 2.0
    bx0, by0, bx1, by1 = bed
    for x0, y0 in ((tx1 + GAP, cy - d / 2.0), (tx0 - GAP - w, cy - d / 2.0),
                   (cx - w / 2.0, ty1 + GAP), (cx - w / 2.0, ty0 - GAP - d)):
        # pull it along the tags' side to stay on the bed
        if x0 < tx1 and x0 + w > tx0:          # behind or in front: slide in X
            x0 = max(bx0 + EDGE, min(x0, bx1 - EDGE - w))
        else:                                  # left or right: slide in Y
            y0 = max(by0 + EDGE, min(y0, by1 - EDGE - d))
        if x0 >= bx0 + EDGE and x0 + w <= bx1 - EDGE and y0 >= by0 + EDGE and y0 + d <= by1 - EDGE:
            if clear((x0, y0, x0 + w, y0 + d), placed):
                return Tower(round(x0, 3), round(y0, 3), round(x0 + w, 3), round(y0 + d, 3),
                             strips, height, purge_mm3)
    return None


def clear(rect, placed, gap=GAP - 1e-6):
    """rect keeps gap from every tag's box."""
    x0, y0, x1, y1 = rect
    for t, ox, oy in placed:
        if x0 < ox + t.w + gap and x1 > ox - gap and y0 < oy + t.h + gap and y1 > oy - gap:
            return False
    return True


def _rect_region(r):
    x0, y0, x1, y1 = r
    return [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]


def strip_paths(tower, i, solid, angle, width, spacing):
    """The paths of strip i (bed coordinates): its wall, then its fill,
    solid (a purge, or the first layer) or light."""
    region = _rect_region(tower.strip(i))
    out = [("loop", c, "outer") for k, c in perimeters(region, width, spacing, 1)]
    pitch = spacing if solid else spacing / SPARSE
    erode = width / 2.0 + 0.85 * spacing
    for ch in fill_chains(region, angle, pitch, erode, shortest=0.1):
        out.append(("chain", ch, "solid" if solid else "sparse"))
    return out
