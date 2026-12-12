# taglet: the print, made as G-code here (no slicer needed). The file
# starts and ends as Kiln OS's own slicer profiles and Kiln Edge's tests do:
#   - the tool map (IFS_MAP_TOOL, on a printer with an IFS) for every tool
#     the file uses;
#   - no purge setting: the printer's own purge mode decides who purges a
#     colour change (purge.py); when that is the file, a purge tower beside
#     the tags (Job.tower) takes each change's purge;
#   - EXCLUDE_OBJECT_DEFINE for each tag (a tag can be cancelled on its own,
#     and the print start meshes and draws its prime line by them);
#   - PRINT_START BED= EXTRUDER= TOOL=, the layer count, then the layers
#     (SET_PRINT_STATS_INFO CURRENT_LAYER=), PRINT_END.
# A colour change is T<n>, with M109 S<t> before it when the new filament
# prints hotter or cooler, so the swap's purge runs at its temperature.
# Travels (against strings): every travel that leaves a part (an island:
# one letter, one piece of a decoration, a plate) retracts and lifts the
# nozzle, a travel inside a part retracts when it is longer than 1 mm,
# the islands of a layer go nearest first, and with Job.wipe the nozzle
# wipes back over the line it just printed while it retracts.
# Ironing runs right after the part it irons, in its colour, between
# "; ironing <role> <object>" and "; ironing end" (check.py looks there).
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import math

from . import VERSION
from . import purge as P
from .geom import crosses
from .toolpaths import IRON_FLOW, IRON_SPEED, IRON_SPEED_PLATE, Layers

FILAMENT_AREA = math.pi * 0.875 * 0.875   # 1.75 mm filament
TRAVEL = 400.0                             # mm/s (Kiln OS's AD5X profiles), within max_velocity
Z_HOP = 0.4
SWAP_SECONDS = 100                         # a colour change with purge, roughly
START_SECONDS = 300                        # heat, home, mesh, prime line
EDGE = 2.0                                 # mm every move keeps from the bed's limits
RETRACT_MIN = 1.0                          # mm: shorter travels inside a part don't retract
WIPE_MM = 1.5                              # mm wiped back along the last line
WIPE_SHARE = 0.3                           # of the retraction, done while wiping
SEAM_GAP = 0.1                             # x nozzle: a loop stops this short of its start

SPEEDS = {"outer": 35, "inner": 50, "solid": 60, "sparse": 80,
          "text_loop": 25, "text_fill": 40, "iron": IRON_SPEED, "iron_plate": IRON_SPEED_PLATE}


def is_iron(kind):
    return kind in ("iron", "iron_plate")
FIRST_LAYER = 25


class GcodeError(ValueError):
    pass


def section(width, height):
    """A line's section in mm², as OrcaSlicer counts it (Kiln Edge)."""
    return (width - height) * height + math.pi * (height / 2.0) ** 2


def extrusion(length, width, height, flow=1.0):
    return section(width, height) * length / FILAMENT_AREA * flow


def iron_extrusion(length, spacing, height):
    """Ironing's trickle, as OrcaSlicer counts it: the flow of a line as
    wide as the ironing spacing and one layer high, times IRON_FLOW."""
    return spacing * height * IRON_FLOW * length / FILAMENT_AREA


class Tool:
    """One colour of the print: role plate/text/from; tool the T number;
    slot the IFS slot (None without an IFS); material, temp, bed, fan,
    retract, max_flow from materials.profile and the slot."""

    def __init__(self, role, tool, slot, material, temp, bed, prof, colour=""):
        self.role = role
        self.tool = tool
        self.slot = slot
        self.material = material
        self.temp = temp
        self.bed = bed
        self.prof = prof
        self.colour = colour


class Job:
    def __init__(self, tags, tools, nozzle=0.4, bed=(0.0, 0.0, 220.0, 220.0),
                 max_velocity=600.0, ifs=True, title="Taglet", tower=None, iron=(),
                 wipe=False, iron_all=False, swap_retract=0.0):
        self.tags = tags            # [(Tag, ox, oy)] placed on the bed
        self.tools = tools          # role -> Tool (roles the tags use)
        self.nozzle = float(nozzle)
        self.bed = bed
        self.max_velocity = float(max_velocity)
        self.ifs = ifs
        self.title = title
        self.tower = tower          # purge.Tower, or None (no tower)
        self.iron = tuple(iron)     # roles whose tops are ironed
        self.wipe = bool(wipe)      # wipe while retracting, on the raised parts
        self.swap_retract = float(swap_retract or 0.0)  # mm a colour change leaves pulled back
        self.iron_all = bool(iron_all)  # iron the whole plate, not a band round the letters


class Writer:
    def __init__(self, job, layers):
        self.job = job
        self.out = []
        self.x = self.y = None
        self.z = 0.0
        self.retracted = False
        self.layer = 0
        self.tool = None
        self.time = 0.0
        self.filament = {}          # role -> mm
        self.changes = 0
        self.lp = layers
        self.layer_no = 0
        self.island = None          # (key, region, ox, oy) of the part the nozzle is on
        self.trail = []             # the last points printed (for the wipe)
        self.iron_time = 0.0
        self.raised = False         # printing a raised part (the wipe is for those)
        self.owed = None            # mm to put back first (after a colour change)
        self.fresh = False          # just changed colour: the next part starts hidden

    def add(self, s):
        self.out.append(s)

    def check_xy(self, x, y):
        x0, y0, x1, y1 = self.job.bed
        if not (x0 + EDGE - 1e-6 <= x <= x1 - EDGE + 1e-6 and y0 + EDGE - 1e-6 <= y <= y1 - EDGE + 1e-6):
            raise GcodeError("move outside the bed: X%.2f Y%.2f" % (x, y))

    def speed(self, kind):
        t = self.tool
        w, h = self.lp.width, self.lp.height
        if is_iron(kind):
            return min(SPEEDS[kind], self.job.max_velocity)
        v = FIRST_LAYER if self.layer_no == 1 else SPEEDS[kind]
        limit = t.prof["max_flow"] / section(w, h)
        if t.prof["family"] == "TPU":
            v = min(v, 20)
        return max(5.0, min(v, limit, self.job.max_velocity))

    def do_retract(self, wipe=False):
        r = self.tool.prof["retract"]
        if not self.retracted and r > 0:
            v = self.tool.prof["retract_speed"]
            if wipe and self.job.wipe and self.raised and len(self.trail) > 1:
                self._wipe(r, v)
            else:
                self.add("G1 E-%.3f F%d" % (r, v * 60))
                self.time += r / v
        self.retracted = True
        self.trail = []

    def _wipe(self, r, v):
        """Retract most of r where the nozzle is, the rest while it goes
        back over the line it just printed (at most WIPE_MM)."""
        first = r * (1.0 - WIPE_SHARE)
        self.add("G1 E-%.3f F%d" % (first, v * 60))
        self.time += first / v
        pts = list(reversed(self.trail))
        moves = []
        left = WIPE_MM
        cx, cy = pts[0]
        for q in pts[1:]:
            d = math.hypot(q[0] - cx, q[1] - cy)
            if d < 1e-6:
                continue
            if d >= left:
                t = left / d
                q = (cx + (q[0] - cx) * t, cy + (q[1] - cy) * t)
                moves.append((q, left))
                left = 0.0
                break
            moves.append((q, d))
            left -= d
            cx, cy = q
        done = WIPE_MM - left
        if done <= 1e-6:
            self.add("G1 E-%.3f F%d" % (r - first, v * 60))
            self.time += (r - first) / v
            return
        wv = min(TRAVEL, self.job.max_velocity) * 0.8
        for q, d in moves:
            self.check_xy(*q)
            self.add("G1 X%.3f Y%.3f E-%.5f F%d" % (q[0], q[1], (r - first) * d / done, wv * 60))
            self.time += d / wv
            self.x, self.y = q

    def unretract(self):
        r = self.tool.prof["retract"] if self.owed is None else self.owed
        self.owed = None
        if self.retracted and r > 0:
            self.add("G1 E%.3f F%d" % (r, self.tool.prof["retract_speed"] * 60))
            self.time += r / self.tool.prof["retract_speed"]
        self.retracted = False

    def wipe_here(self, chain, ox, oy, length=3.0):
        """Along the start of a fill chain and back, not printing: a blob
        or a thread the swap left on the nozzle is wiped off where those
        lines are about to cover it."""
        pts = []
        for a, b in chain:
            pts += [(a[0] + ox, a[1] + oy), (b[0] + ox, b[1] + oy)]
        path = [pts[0]]
        left = length
        for q in pts[1:]:
            p = path[-1]
            d = math.hypot(q[0] - p[0], q[1] - p[1])
            if d < 1e-6:
                continue
            if d >= left:
                t = left / d
                path.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
                left = 0.0
                break
            path.append(q)
            left -= d
        if length - left < 0.5:
            return
        v = min(TRAVEL, self.job.max_velocity) * 0.5
        self.add("; wipe after the colour change")
        for q in path[1:] + list(reversed(path[:-1])):
            self.check_xy(*q)
            self.add("G1 X%.3f Y%.3f F%d" % (q[0], q[1], v * 60))
        self.time += 2 * (length - left) / v
        self.x, self.y = path[0]

    def leaves(self, x, y, island):
        """True when a travel from the nozzle to x, y leaves the part it is
        on (another island, or the straight line crosses the part's edge)."""
        if self.x is None or island is None or self.island is None:
            return True
        if island[0] != self.island[0]:
            return True
        key, region, ox, oy = island
        if region is None:
            return False
        return crosses(region, (self.x - ox, self.y - oy), (x - ox, y - oy))

    def travel(self, x, y, island=None):
        """Move to x, y without printing. island: the part the next lines
        are in, (key, region, ox, oy)."""
        self.check_xy(x, y)
        if self.x is not None and math.hypot(x - self.x, y - self.y) < 0.01:
            self.island = island
            return
        leave = self.leaves(x, y, island)
        dist = None if self.x is None else math.hypot(x - self.x, y - self.y)
        v = min(TRAVEL, self.job.max_velocity)
        if leave:
            # off the part: retract, lift over what is printed already
            self.do_retract(wipe=True)
            dist = None if self.x is None else math.hypot(x - self.x, y - self.y)
            self.add("G1 Z%.3f F600" % (self.z + Z_HOP))
            self.time += 2 * Z_HOP / 10.0
        elif dist > RETRACT_MIN:
            self.do_retract()
        self.add("G1 X%.3f Y%.3f F%d" % (x, y, v * 60))
        self.time += (dist or 50.0) / v
        if leave:
            self.add("G1 Z%.3f F600" % self.z)
        self.x, self.y = x, y
        self.trail = []
        self.island = island

    def extrude(self, x, y, kind):
        self.check_xy(x, y)
        self.unretract()
        w, h = self.lp.width, self.lp.height
        length = math.hypot(x - self.x, y - self.y)
        if length < 1e-4:
            return
        if is_iron(kind):
            e = iron_extrusion(length, self.lp.iron_spacing, h)
        else:
            e = extrusion(length, w, h)
        v = self.speed(kind)
        self.add("G1 X%.3f Y%.3f E%.5f F%d" % (x, y, e, int(v * 60)))
        self.time += length / v
        if is_iron(kind):
            self.iron_time += length / v
        self.filament[self.tool.role] = self.filament.get(self.tool.role, 0.0) + e
        if not self.trail:
            self.trail = [(self.x, self.y)]
        self.trail.append((x, y))
        if len(self.trail) > 24:
            self.trail = self.trail[-24:]
        self.x, self.y = x, y

    def set_tool(self, role):
        t = self.job.tools[role]
        if self.tool is not None and self.tool.tool == t.tool:
            self.tool = t
            return
        if self.tool is not None:
            self.do_retract()
            if t.temp != self.tool.temp:
                self.add("M109 S%d" % t.temp)
            self.add("; colour change: %s (%s) to %s (%s)" % (
                self.tool.role, self.tool.material, t.role, t.material))
            self.add("T%d" % t.tool)
            self.add("G1 Z%.3f F600" % self.z)
            self.changes += 1
            self.time += SWAP_SECONDS
            self.x = self.y = None
            self.island = None
            # the swap leaves the filament as far back as its own last
            # retraction (purge.swap_retract): put back that much, once
            self.retracted = self.job.swap_retract > 0
            self.owed = self.job.swap_retract if self.retracted else None
            self.fresh = self.job.tower is None
            self.add("M106 S%d" % t.prof["fan"])
        self.tool = t

    def path(self, ox, oy, p, island=None):
        """One loop or chain, offset by ox, oy. island: the part it is in
        (key, region, ox, oy); None: a part of its own."""
        typ, pts, kind = p[0], p[1], p[2]
        if island is None:
            island = (("path", id(p)), None, ox, oy)
        if typ == "loop":
            pts = [(x + ox, y + oy) for x, y in pts]
            # start at the point nearest the nozzle
            if self.x is not None:
                k = min(range(len(pts)), key=lambda i: (pts[i][0] - self.x) ** 2 + (pts[i][1] - self.y) ** 2)
                pts = pts[k:] + pts[:k]
            self.travel(pts[0][0], pts[0][1], island)
            ring = pts[1:] + [pts[0]]
            # stop a little short of the start: the seam doesn't bulge
            gap = SEAM_GAP * self.job.nozzle
            last = ring[-2] if len(ring) > 1 else pts[0]
            d = math.hypot(ring[-1][0] - last[0], ring[-1][1] - last[1])
            if d > gap * 2:
                t = 1.0 - gap / d
                ring[-1] = (last[0] + (ring[-1][0] - last[0]) * t, last[1] + (ring[-1][1] - last[1]) * t)
            for q in ring:
                self.extrude(q[0], q[1], kind)
        else:
            segs = [((a[0] + ox, a[1] + oy), (b[0] + ox, b[1] + oy)) for a, b in pts]
            if self.x is not None:
                d0 = (segs[0][0][0] - self.x) ** 2 + (segs[0][0][1] - self.y) ** 2
                d1 = (segs[-1][1][0] - self.x) ** 2 + (segs[-1][1][1] - self.y) ** 2
                if d1 < d0:
                    segs = [(b, a) for a, b in reversed(segs)]
            for i, (a, b) in enumerate(segs):
                gap = None if self.x is None else math.hypot(a[0] - self.x, a[1] - self.y)
                if is_iron(kind) and i > 0 and gap is not None and gap < 3 * self.lp.width:
                    # ironing goes on along the edge to its next line
                    self.extrude(a[0], a[1], kind)
                else:
                    self.travel(a[0], a[1], island)
                self.extrude(b[0], b[1], kind)


def _order_nearest(paths, start):
    """Fill chains, each next one the nearest to the last one's end."""
    left = list(paths)
    out = []
    pos = start
    while left:
        if pos is None:
            p = left.pop(0)
        else:
            def d(p):
                a, b = p[1][0][0], p[1][-1][1]
                return min((a[0] - pos[0]) ** 2 + (a[1] - pos[1]) ** 2,
                           (b[0] - pos[0]) ** 2 + (b[1] - pos[1]) ** 2)
            k = min(range(len(left)), key=lambda i: d(left[i]))
            p = left.pop(k)
        out.append(p)
        a, b = p[1][0][0], p[1][-1][1]
        if pos is None:
            pos = b
        else:
            pos = b if (a[0] - pos[0]) ** 2 + (a[1] - pos[1]) ** 2 <= (b[0] - pos[0]) ** 2 + (b[1] - pos[1]) ** 2 else a
    return out


def _order_loops(paths, start):
    """Loops: inner ones (listed first) before outer ones, each group in
    turn nearest-first."""
    groups = {}
    order = []
    for p in paths:
        k = p[2]
        if k not in groups:
            groups[k] = []
            order.append(k)
        groups[k].append(p)
    out = []
    pos = start
    for k in order:
        left = groups[k]
        while left:
            if pos is None:
                p = left.pop(0)
            else:
                i = min(range(len(left)), key=lambda i: min(
                    (q[0] - pos[0]) ** 2 + (q[1] - pos[1]) ** 2 for q in left[i][1][::4] or left[i][1]))
                p = left.pop(i)
            out.append(p)
            pos = p[1][0]
    return out


def _chain_length(p):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in p[1])


def _island_area(g):
    from .geom import area
    key, region, paths = g
    return sum(area(c) for c in region) if region else 0.0


def _islands(paths):
    """The paths grouped by the island they are in: [(key, region, paths)]
    in the order the islands first come."""
    out = {}
    order = []
    for p in paths:
        region = p[3] if len(p) > 3 else None
        key = id(region) if region is not None else ("path", id(p))
        if key not in out:
            out[key] = (key, region, [])
            order.append(key)
        out[key][2].append(p)
    return [out[k] for k in order]


def _order_islands(groups, w, ox, oy):
    """The islands nearest first from where the nozzle is."""
    left = list(groups)
    out = []
    pos = None if w.x is None else (w.x - ox, w.y - oy)
    while left:
        if pos is None:
            g = left.pop(0)
        else:
            def d(g):
                best = float("inf")
                for p in g[2]:
                    pts = p[1] if p[0] == "loop" else [p[1][0][0], p[1][-1][1]]
                    for q in pts[::3] or pts:
                        best = min(best, (q[0] - pos[0]) ** 2 + (q[1] - pos[1]) ** 2)
                return best
            g = left.pop(min(range(len(left)), key=lambda i: d(left[i])))
        out.append(g)
        last = g[2][-1]
        pos = last[1][0] if last[0] == "loop" else last[1][-1][1]
    return out


def bbox_poly(tag, ox, oy):
    return [(ox, oy), (ox + tag.w, oy), (ox + tag.w, oy + tag.h), (ox, oy + tag.h)]


def object_name(i):
    return "tag_%d" % (i + 1)


def make(job):
    """(gcode text, summary). summary: layers, changes, minutes, filament
    per role (mm and g), z of each layer, warnings."""
    lp = Layers(job.tags, job.nozzle, job.iron, job.iron_all)
    layers = lp.build()
    if not layers:
        raise GcodeError("nothing to print")
    roles_used = []
    for L in layers:
        for role, ti, paths in L["items"]:
            if role not in roles_used:
                roles_used.append(role)
    for r in roles_used:
        if r not in job.tools:
            raise GcodeError("no filament chosen for the %s" % r)
    w = Writer(job, lp)
    first = job.tools["plate"]
    used_tools = []
    for r in roles_used:
        t = job.tools[r]
        if t.tool not in [u.tool for u in used_tools]:
            used_tools.append(t)
    w.add("; Taglet %s: %s" % (VERSION, job.title))
    w.add("; taglet: tags=%d colours=%d nozzle=%s layer_height=%s" % (
        len(job.tags), len(used_tools), job.nozzle, lp.height))
    for t in used_tools:
        w.add("; taglet: T%d %s %s slot=%s %s C" % (
            t.tool, t.role, t.material, t.slot if t.slot else "-", t.temp))
    if job.ifs:
        for t in used_tools:
            if t.slot:
                w.add("IFS_MAP_TOOL TOOL=%d SLOT=%d" % (t.tool, t.slot))
    tower = job.tower
    if tower is not None:
        w.add("; taglet: purge tower X%.2f-%.2f Y%.2f-%.2f, %d strip(s), %g mm3 per change" % (
            tower.x0, tower.x1, tower.y0, tower.y1, tower.strips, tower.purge_mm3))
    for i, (tag, ox, oy) in enumerate(job.tags):
        poly = bbox_poly(tag, ox, oy)
        w.add("EXCLUDE_OBJECT_DEFINE NAME=%s CENTER=%.3f,%.3f POLYGON=[%s]" % (
            object_name(i), ox + tag.w / 2.0, oy + tag.h / 2.0,
            ",".join("[%.3f,%.3f]" % p for p in poly)))
    w.add("PRINT_START BED=%d EXTRUDER=%d TOOL=%d" % (first.bed, first.temp, first.tool))
    w.add("SET_PRINT_STATS_INFO TOTAL_LAYER=%d" % len(layers))
    w.add("G90")
    w.add("M83")
    w.add("M106 S0")
    w.tool = first
    w.time += START_SECONDS
    order = [first.role]
    for L in layers:
        w.layer_no = L["index"] + 1
        w.add("; layer %d, Z %.3f" % (w.layer_no, L["z"]))
        w.add("SET_PRINT_STATS_INFO CURRENT_LAYER=%d" % w.layer_no)
        w.z = L["z"]
        w.add("G1 Z%.3f F600" % w.z)
        if w.layer_no == 2:
            w.add("M106 S%d" % w.tool.prof["fan"])
        # the colour in the nozzle first, then the others
        roles = []
        for role, ti, paths in L["items"]:
            if role not in roles:
                roles.append(role)
        roles.sort(key=lambda r: (job.tools[r].tool != w.tool.tool, order.index(r) if r in order else 99))
        purged = 0
        angle = math.pi / 4 if L["index"] % 2 == 0 else -math.pi / 4
        for role in roles:
            if role not in order:
                order.append(role)
            if tower is not None and w.tool.tool != job.tools[role].tool:
                if purged >= tower.strips:
                    raise GcodeError("more colour changes on layer %d than the tower has strips"
                                     % w.layer_no)
                # change colour over the tower, then purge into its strip
                x0, y0, x1, y1 = tower.strip(purged)
                w.travel((x0 + x1) / 2.0, (y0 + y1) / 2.0)
                w.set_tool(role)
                w.add("; purge on the tower")
                isl = (("tower", purged), None, 0.0, 0.0)
                for p in P.strip_paths(tower, purged, True, angle, lp.width, lp.spacing):
                    w.path(0.0, 0.0, p, isl)
                w.do_retract()
                purged += 1
            w.set_tool(role)
            for ti, (tag, ox, oy) in enumerate(job.tags):
                mine = [p for r, i, ps in L["items"] if r == role and i == ti for p in ps]
                if not mine:
                    continue
                w.add("EXCLUDE_OBJECT_START NAME=%s" % object_name(ti))
                w.raised = role != "plate"
                left = _islands(mine)
                while left:
                    if w.fresh:
                        # just after a colour change: the biggest island
                        # first (a letter of the name, never a small
                        # label word), from its inside out
                        g = max(left, key=_island_area)
                    else:
                        g = _order_islands(left, w, ox, oy)[0]
                    left = [h for h in left if h is not g]
                    key, region, paths = g
                    isl = (key, region, ox, oy)
                    start = None if w.x is None else (w.x - ox, w.y - oy)
                    loops = _order_loops([q for q in paths if q[0] == "loop"], start)
                    last = loops[-1][1][0] if loops else start
                    chains = _order_nearest([q for q in paths if q[0] != "loop" and not is_iron(q[2])], last)
                    if w.fresh and chains:
                        # fill first, after a wipe on the spot it covers:
                        # what the swap left on the nozzle ends up inside
                        # the letter, under its own lines, not on its edge
                        w.fresh = False
                        # from its longest fill line: the most room to
                        # wipe on and to get the flow going
                        long_ = max(chains, key=_chain_length)
                        rest = [q for q in chains if q is not long_]
                        chains = [long_] + _order_nearest(rest, long_[1][-1][1])
                        a = chains[0][1][0][0]
                        w.travel(a[0] + ox, a[1] + oy, isl)
                        w.wipe_here(chains[0][1], ox, oy)
                        order = chains + loops
                    else:
                        w.fresh = False
                        order = loops + chains
                    for q in order:
                        w.path(ox, oy, q, isl)
                    irons = [q for q in paths if is_iron(q[2])]
                    if irons:
                        here = None if w.x is None else (w.x - ox, w.y - oy)
                        w.add("; ironing %s %s" % (role, object_name(ti)))
                        for q in _order_nearest(irons, here):
                            w.path(ox, oy, q, isl)
                        w.add("; ironing end")
                w.do_retract(wipe=True)
                w.add("EXCLUDE_OBJECT_END NAME=%s" % object_name(ti))
        if tower is not None:
            # the rest of the tower on this layer, in the colour in the nozzle
            w.add("; tower")
            for i in range(purged, tower.strips):
                isl = (("tower", i), None, 0.0, 0.0)
                for p in P.strip_paths(tower, i, w.layer_no == 1, angle, lp.width, lp.spacing):
                    w.path(0.0, 0.0, p, isl)
            w.do_retract()
    w.do_retract()
    w.add("M106 S0")
    w.add("PRINT_END")
    text = "\n".join(w.out) + "\n"
    fil = {}
    for role, mm in w.filament.items():
        t = job.tools[role]
        g = mm * FILAMENT_AREA / 1000.0 * t.prof["density"]
        fil[role] = {"mm": round(mm, 1), "g": round(g, 1)}
    summary = {
        "layers": len(layers),
        "layer_height": lp.height,
        "line_width": lp.width,
        "changes": w.changes,
        "minutes": int(math.ceil(w.time / 60.0)),
        "filament": fil,
        "tools": [{"tool": t.tool, "role": t.role, "slot": t.slot, "material": t.material,
                   "temp": t.temp} for t in used_tools],
        "bed_temp": first.bed,
        "height": layers[-1]["z"],
        "thin": lp.thin_parts(),
        "tower": tower.as_dict() if tower is not None else None,
        "ironing": {"roles": [r for r in roles_used if r in job.iron],
                    "minutes": round(w.iron_time / 60.0, 1)},
        "wipe": job.wipe,
    }
    return text, summary
