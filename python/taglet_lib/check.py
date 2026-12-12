# taglet: an independent look at a finished G-code file, before it is
# uploaded and by the tests. It reads the file as the printer would (G90
# absolute X/Y/Z, M83 relative E) and checks:
#   - every move stays on the bed (inside the limits given, less a margin);
#   - the layers go up one layer height at a time, the first one at one
#     layer height, and a layer's moves stay at its height (Z hops aside);
#   - the colour changes: each T<n> after PRINT_START, and how many;
#   - temperatures (PRINT_START EXTRUDER=, BED=, M104/M109) inside the
#     hot end's and the bed's range;
#   - the start and end: the tool map before PRINT_START for every tool
#     used (on a printer with an IFS), PRINT_START once, PRINT_END last;
#   - no extrusion before PRINT_START, no unknown commands;
#   - the printer's purge setting left alone (no SAVE_VARIABLE);
#   - with a purge tower (tower=), every colour change happens over it and
#     some filament goes onto it after each change;
#   - ironing (between "; ironing <role> <object>" and "; ironing end"):
#     its lines put down at most IRON_MAX of what a printed line of the same
#     length does, and (with iron_regions=) stay inside the part ironed.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import math
import re

from .geom import point_in_region

IRON_MAX = 0.25

KNOWN = ("G1", "G90", "M83", "M104", "M109", "M106", "M107", "PRINT_START", "PRINT_END",
         "SET_PRINT_STATS_INFO", "IFS_MAP_TOOL", "EXCLUDE_OBJECT_DEFINE",
         "EXCLUDE_OBJECT_START", "EXCLUDE_OBJECT_END")


def _params(parts):
    out = {}
    for p in parts:
        if "=" in p:
            k, v = p.split("=", 1)
            out[k.upper()] = v
        elif len(p) > 1 and p[0].isalpha():
            try:
                out[p[0].upper()] = float(p[1:])
            except ValueError:
                pass
    return out


def check(text, bed=(0.0, 0.0, 220.0, 220.0), layer_height=0.2, margin=1.0,
          temp_range=(170, 300), bed_range=(0, 120), ifs=True, hop=0.6, tower=None,
          iron_regions=None):
    """{"errors": [...], "layers", "changes", "tools", "temps", "bed_temp",
    "extent": (x0, y0, x1, y1), "max_z", "tower_purges"}. tower: the purge
    tower's (x0, y0, x1, y1) when the file has one. iron_regions:
    {"<role> <object>": region in bed coordinates}, the parts ironed."""
    errors = []
    x = y = None
    started = ended = False
    mapped = set()
    tools = []
    cur_tool = None
    changes = 0
    temps = []
    bed_temp = None
    layer_z = []
    layer_no = 0
    total_layers = None
    ext = [float("inf"), float("inf"), float("-inf"), float("-inf")]
    pending_purge = False
    tower_purges = 0
    ironing = None           # "<role> <object>" inside an ironing block
    iron_moves = []          # (line, part, x, y, E per mm)
    line_rates = []          # E per mm of the printed lines
    lines = text.splitlines()
    for n, raw in enumerate(lines, 1):
        note = raw.strip()
        if note.startswith("; ironing "):
            what = note[len("; ironing "):].strip()
            if what == "end":
                if ironing is None:
                    errors.append("line %d: ironing end without a start" % n)
                ironing = None
            else:
                if ironing is not None:
                    errors.append("line %d: ironing inside ironing" % n)
                ironing = what
                if iron_regions is not None and what not in iron_regions:
                    errors.append("line %d: ironing of an unknown part (%s)" % (n, what))
            continue
        ln = raw.split(";", 1)[0].strip()
        if not ln:
            continue
        parts = ln.split()
        cmd = parts[0].upper()
        p = _params(parts[1:])
        if ended:
            errors.append("line %d: %s after PRINT_END" % (n, cmd))
            continue
        if re.match(r"^T\d+$", cmd):
            t = int(cmd[1:])
            if tower is not None:
                if pending_purge:
                    errors.append("line %d: nothing purged on the tower after the last change" % n)
                if x is None or not (tower[0] <= x <= tower[2] and tower[1] <= y <= tower[3]):
                    errors.append("line %d: T%d not over the purge tower" % (n, t))
                pending_purge = cur_tool is not None and t != cur_tool
            if not started:
                errors.append("line %d: tool change before PRINT_START" % n)
            if cur_tool is not None and t != cur_tool:
                changes += 1
            cur_tool = t
            if t not in tools:
                tools.append(t)
            if ifs and t not in mapped:
                errors.append("line %d: T%d has no IFS_MAP_TOOL" % (n, t))
            continue
        if cmd == "SAVE_VARIABLE":
            errors.append("line %d: the file changes a printer setting (%s)" % (n, ln))
            continue
        if cmd not in KNOWN:
            errors.append("line %d: unknown command %s" % (n, cmd))
            continue
        if cmd == "IFS_MAP_TOOL":
            if started:
                errors.append("line %d: IFS_MAP_TOOL after PRINT_START" % n)
            mapped.add(int(p.get("TOOL", -1)))
        elif cmd == "PRINT_START":
            if started:
                errors.append("line %d: a second PRINT_START" % n)
            started = True
            try:
                te, be, tool = int(p["EXTRUDER"]), int(p["BED"]), int(p["TOOL"])
            except (KeyError, ValueError):
                errors.append("line %d: PRINT_START needs BED=, EXTRUDER=, TOOL=" % n)
                continue
            temps.append(te)
            bed_temp = be
            if tool >= 0:
                cur_tool = tool
                tools.append(tool)
                if ifs and tool not in mapped:
                    errors.append("line %d: TOOL=%d has no IFS_MAP_TOOL" % (n, tool))
            if not bed_range[0] <= be <= bed_range[1]:
                errors.append("line %d: bed %d C outside %d-%d" % ((n, be) + tuple(bed_range)))
        elif cmd == "PRINT_END":
            ended = True
        elif cmd in ("M104", "M109"):
            temps.append(int(p.get("S", 0)))
        elif cmd == "SET_PRINT_STATS_INFO":
            if "TOTAL_LAYER" in p:
                total_layers = int(p["TOTAL_LAYER"])
            if "CURRENT_LAYER" in p:
                cl = int(p["CURRENT_LAYER"])
                if cl != layer_no + 1:
                    errors.append("line %d: layer %d after %d" % (n, cl, layer_no))
                layer_no = cl
                layer_z.append(None)
        elif cmd == "G1":
            if "Z" in p:
                nz = p["Z"]
                if layer_z and layer_z[-1] is None:
                    layer_z[-1] = nz
                elif layer_z:
                    if abs(nz - layer_z[-1]) > 1e-6 and not (0 < nz - layer_z[-1] <= hop + 1e-6):
                        errors.append("line %d: Z %.3f in layer %d at %.3f" % (n, nz, layer_no, layer_z[-1]))
            if "X" in p or "Y" in p:
                px, py = x, y
                x = p.get("X", x)
                y = p.get("Y", y)
                if x is None or y is None:
                    errors.append("line %d: a move with only one of X and Y first" % n)
                    continue
                if not (bed[0] + margin <= x <= bed[2] - margin and bed[1] + margin <= y <= bed[3] - margin):
                    errors.append("line %d: X%.2f Y%.2f outside the bed" % (n, x, y))
                if "E" in p and p["E"] > 0:
                    if not started:
                        errors.append("line %d: extrusion before PRINT_START" % n)
                    ext = [min(ext[0], x), min(ext[1], y), max(ext[2], x), max(ext[3], y)]
                    if px is not None:
                        d = math.hypot(x - px, y - py)
                        if d > 0.05:
                            if ironing is not None:
                                iron_moves.append((n, ironing, px, py, x, y, p["E"] / d))
                            else:
                                line_rates.append(p["E"] / d)
                    if pending_purge:
                        if tower[0] <= x <= tower[2] and tower[1] <= y <= tower[3]:
                            tower_purges += 1
                        else:
                            errors.append("line %d: the first line after a colour change is "
                                          "not on the purge tower" % n)
                        pending_purge = False
    if ironing is not None:
        errors.append("an ironing block without its end")
    if iron_moves:
        rates = sorted(line_rates)
        ref = rates[len(rates) // 2] if rates else 0.0
        for n, what, ax, ay, bx, by, rate in iron_moves:
            if rate > IRON_MAX * ref:
                errors.append("line %d: ironing puts down %.0f %% of a line" % (n, 100.0 * rate / ref))
                break
        if iron_regions:
            for n, what, ax, ay, bx, by, rate in iron_moves:
                reg = iron_regions.get(what)
                if reg is None:
                    continue
                if not all(point_in_region(reg, ax + (bx - ax) * t, ay + (by - ay) * t)
                           for t in (0.0, 0.5, 1.0)):
                    errors.append("line %d: ironing outside the %s" % (n, what))
                    break
    if not started:
        errors.append("no PRINT_START")
    if not ended:
        errors.append("PRINT_END is not the last command")
    for t in temps:
        if not temp_range[0] <= t <= temp_range[1]:
            errors.append("temperature %d C outside %d-%d" % ((t,) + tuple(temp_range)))
    zs = [v for v in layer_z if v is not None]
    if len(zs) != len(layer_z):
        errors.append("a layer without a Z move")
    for i, v in enumerate(zs):
        want = round(layer_height * (i + 1), 4)
        if abs(v - want) > 1e-3:
            errors.append("layer %d at Z %.3f, expected %.3f" % (i + 1, v, want))
            break
    if total_layers is not None and total_layers != layer_no:
        errors.append("TOTAL_LAYER=%d but %d layers" % (total_layers, layer_no))
    return {"errors": errors, "layers": layer_no, "changes": changes,
            "tools": tools, "temps": sorted(set(temps)), "bed_temp": bed_temp,
            "extent": tuple(ext), "max_z": max(zs) if zs else 0.0,
            "tower_purges": tower_purges, "iron_moves": len(iron_moves)}
