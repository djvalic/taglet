# taglet: the page's API as plain functions. The Moonraker component
# (moonraker/components/taglet.py) calls these with the printer's status
# (Klipper objects as Moonraker's objects/query returns them), Klipper's
# object list and Moonraker's lane_data records; it does the file and
# G-code work itself. The dev server (tools/dev_server.py) and the tests
# call them the same way.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import base64
import re

from . import VERSION, check, gcode, materials, mesh, purge, templates, text, themes, thumb, toolpaths
from .geom import circle, cw, region_area, simplify

GCODE_DIR = "taglet"
MIN_API = (1, 22)
BED_MARGIN = 15.0        # mm kept free round the tags (prime line, clips)
GAP = 5.0                # mm between tags
MAX_TAGS = 24
PART_MACRO = "gcode_macro _TAGLET_MULTI"
IDLE = ("standby", "complete", "cancelled", "error")
DEFAULT_COLOURS = {"plate": "#E5E9F0", "text": "#BF616A", "from": "#5E81AC", "deco": "#A3BE8C"}

STATUS_OBJECTS = {
    "toolhead": ["axis_minimum", "axis_maximum"],
    "ifs": ["channel", "inserted", "loaded_channels", "colors", "busy", "connected"],
    "ifs_materials": None,
    "ad5x_nozzle": ["size"],
    "print_stats": ["state", "filename"],
    "save_variables": ["variables"],
    "kiln_plugins": ["enabled", "api_version"],
    "ad5x_plugins": ["enabled", "api_version"],
    PART_MACRO: None,
}


class ServiceError(ValueError):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


def _num(v, cast=float, default=0):
    try:
        return cast(v)
    except (TypeError, ValueError):
        return default


def parse_api(v):
    try:
        major, minor = str(v).strip().strip('"').split(".")[:2]
        return int(major), int(minor)
    except (TypeError, ValueError):
        return None


def plugins(status):
    return status.get("kiln_plugins") or status.get("ad5x_plugins") or {}


def nozzle(status, cfg=None):
    n = (status.get("ad5x_nozzle") or {}).get("size")
    if not n:
        n = ((cfg or {}).get("extruder") or {}).get("nozzle_diameter")
    n = _num(n, float, 0.4)
    return n if 0.1 <= n <= 1.2 else 0.4


def bed(status):
    """(x0, y0, x1, y1) from Klipper's toolhead axis limits (on Kiln OS the
    safe area for moves), 220 x 220 when they can't be read."""
    th = status.get("toolhead") or {}
    lo, hi = th.get("axis_minimum"), th.get("axis_maximum")
    try:
        b = (float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))
        if b[2] - b[0] >= 50 and b[3] - b[1] >= 50:
            return b
    except (TypeError, ValueError, IndexError):
        pass
    return (0.0, 0.0, 220.0, 220.0)


def is_printing(status):
    return (status.get("print_stats") or {}).get("state") in ("printing", "paused")


def slots(status, lanes=None):
    """The filaments the printer can print from:
    [{n, tool, material, color, temp, bed_temp, inserted, loaded, source}].
    With an IFS (printer.ifs): its slots 1-4, tools mapped by the file
    (IFS_MAP_TOOL). Else Moonraker's lane_data records (AFC's shape: each
    lane's tool in "lane"). Neither: []."""
    out = []
    if "ifs" in status:
        mats = ((status.get("ifs_materials") or {}).get("slots") or {})
        ifs = status.get("ifs") or {}
        inserted = ifs.get("inserted") or [0, 0, 0, 0]
        colors = ifs.get("colors") or ["", "", "", ""]
        loaded = _num(ifs.get("channel"), int, 0)
        # filament fed past a slot's entry sensor and parked in its tube
        # (Kiln's IFS on Klipper firmware) shows in loaded_channels, not in
        # inserted: either one, or the slot in the nozzle, has filament
        parked = set()
        for c in ifs.get("loaded_channels") or []:
            v = _num(c, int, 0)
            if v:
                parked.add(v)
        n_slots = max(4, len(inserted))
        for n in range(1, n_slots + 1):
            m = mats.get(str(n)) or mats.get(n) or {}
            colour = str(m.get("color") or (colors[n - 1] if n - 1 < len(colors) else "") or "")
            out.append({
                "n": n, "tool": None,
                "material": str(m.get("type") or m.get("material") or ""),
                "color": colour.lstrip("#").upper()[:6],
                "temp": _num(m.get("temp"), int, 0),
                "bed_temp": _num(m.get("bed_temp"), int, 0),
                "inserted": (bool(inserted[n - 1]) if n - 1 < len(inserted) else False)
                or n in parked or n == loaded,
                "loaded": loaded == n, "source": "ifs",
            })
        return out
    for key in sorted((lanes or {}).keys()):
        rec = lanes[key]
        if not isinstance(rec, dict):
            continue
        tool = _num(rec.get("lane"), int, -1)
        if tool < 0:
            continue
        mat = str(rec.get("material") or "")
        out.append({
            "n": len(out) + 1, "tool": tool, "material": mat,
            "color": str(rec.get("color") or "").lstrip("#").upper()[:6],
            "temp": _num(rec.get("nozzle_temp"), int, 0),
            "bed_temp": _num(rec.get("bed_temp"), int, 0),
            "inserted": bool(mat), "loaded": False, "source": "lane_data", "key": key,
        })
    return out


def usable(s):
    return bool(s.get("material")) and bool(s.get("inserted"))


def multi(status, objects, sl):
    """Can this printer print more than one colour? {available, reason}.
    The plugin's multicolor.cfg part (plugin.json "parts") is only loaded
    on a printer with filament lanes or more than one tool: its macro in
    Klipper is the plugin manager's word that the printer has them. Then
    two filaments must be ready, and (without an IFS) a tool change macro
    for each lane's tool."""
    if PART_MACRO not in status:
        return {"available": False, "reason": "This printer feeds one filament: tags print in one colour."}
    ready = [s for s in sl if usable(s)]
    if len(ready) < 2:
        return {"available": False,
                "reason": "Load a second filament (with its material set) for two colours."}
    if "ifs" not in status:
        objs = set(objects or [])
        missing = [s["tool"] for s in ready if "gcode_macro T%d" % s["tool"] not in objs]
        if missing:
            return {"available": False,
                    "reason": "This printer has no tool change macro for T%s." % missing[0]}
    return {"available": True, "reason": ""}


def font_samples():
    out = []
    for fid, (name, fn, about) in text.FONTS.items():
        region, info = text.fit(fid, [("Anna", 1.0)], (0, 0, 60, 16))
        out.append({"id": fid, "name": name, "about": about, "sample": svg_path(region)})
    return out


_sketches = {}


def _coarse(region, eps=0.25):
    return [c2 for c2 in (simplify(c, eps) for c in region) if len(c2) >= 3]


def theme_sketches(tid):
    """Each theme's small picture for the template tid ("gift" or "door"):
    {holiday: {theme: {w, h, plate, deco}}}, SVG paths in mm (Y up),
    without the text. Made once."""
    if tid in _sketches:
        return _sketches[tid]
    out = {}
    for h, t in themes.all_themes():
        tag = templates.make({"template": tid, "holiday": h["id"], "theme": t["id"],
                              "text": {"to": "Ann", "name": "Ann"}, "labels": False,
                              "colours": {"deco_own": True}})
        deco = [p[1] for p in tag.parts if p[0] == "deco"]
        out.setdefault(h["id"], {})[t["id"]] = {
            "w": round(tag.w, 1), "h": round(tag.h, 1),
            "plate": svg_path(_coarse(tag.plate_at(tag.thick)), 1),
            "deco": "".join(svg_path(_coarse(r), 1) for r in deco)}
    _sketches[tid] = out
    return out


def state(status, cfg, lanes=None, objects=None):
    """Everything the page needs at start."""
    sl = slots(status, lanes)
    pl = plugins(status)
    api = parse_api(pl.get("api_version"))
    noz = nozzle(status, cfg)
    ext = (cfg or {}).get("extruder") or {}
    return {
        "version": VERSION,
        "api": "%d.%d" % api if api else None,
        "api_ok": bool(api and api >= MIN_API),
        "nozzle": noz,
        "bed": bed(status),
        "printing": is_printing(status),
        "ifs": "ifs" in status,
        "ifs_busy": bool((status.get("ifs") or {}).get("busy")),
        "slots": sl,
        "multi": multi(status, objects, sl),
        "templates": templates.catalogue(),
        "holidays": templates.holidays(),
        "sketches": {tid: theme_sketches(tid) for tid in ("gift", "door")},
        "fonts": font_samples(),
        "materials": list(materials.CHOICES),
        "raise": templates.RAISE,
        "max_temp": _num(ext.get("max_temp"), float, 300.0) or 300.0,
        "webslicer": "webslicer" in (pl.get("enabled") or []),
        "default_colours": DEFAULT_COLOURS,
    }


# ---------- the design ----------

def _slot(sl, n):
    for s in sl:
        if s["n"] == n:
            return s
    return None


def colour_plan(design, sl, multi_ok):
    """(role -> slot (or None with no slots), {from_own, deco_own}, mode).
    Checks the choice against what the printer has."""
    col = design.get("colours") or {}
    mode = col.get("mode") or "single"
    if mode not in ("single", "multi"):
        raise ServiceError("colours: single or multi")
    own = {"from_own": False, "deco_own": False}
    if mode == "multi" and not multi_ok["available"]:
        raise ServiceError(multi_ok["reason"])
    if not sl:
        return {"plate": None, "text": None}, own, mode
    ready = {s["n"] for s in sl if usable(s)}

    def pick(key, fallback):
        v = col.get(key)
        n = _num(v, int, 0) if v not in (None, "") else 0
        return n or fallback

    loaded = next((s["n"] for s in sl if s["loaded"] and usable(s)), None)
    first = loaded or (min(ready) if ready else None)
    plate = pick("plate", first)
    if plate not in ready:
        raise ServiceError("Slot %s has no filament with a material set: load one or pick another slot"
                           % plate if plate else "Load filament and set its material first")
    if mode == "single":
        return {"plate": plate, "text": plate}, own, mode
    if not multi_ok["available"]:
        raise ServiceError(multi_ok["reason"])
    txt = pick("text", None)
    if txt not in ready:
        raise ServiceError("Pick a loaded slot for the text")
    roles = {"plate": plate, "text": txt}
    frm = pick("from", 0)
    if (design.get("template") or "gift") == "gift" and frm and frm != txt:
        if frm not in ready:
            raise ServiceError("Pick a loaded slot for the From line")
        roles["from"] = frm
        own["from_own"] = True
    deco = pick("deco", 0)
    tid = design.get("template") or "gift"
    themed = False
    if "theme" in templates.TEMPLATES.get(tid, {}).get("options", []):
        try:
            th = themes.find(design.get("holiday"), design.get("theme"))
        except KeyError:
            th = None
        themed = bool(th and (themes.door_motif(th) if tid == "door" else th.get("motif")))
    if "stripes" in templates.TEMPLATES.get(tid, {}).get("options", []):
        themed = True               # the candy cane's stripes are its decoration
    if themed and deco and deco != txt:
        if deco not in ready:
            raise ServiceError("Pick a loaded slot for the decoration")
        roles["deco"] = deco
        own["deco_own"] = True
    return roles, own, mode


IRON_DEFAULT = {"plate": True, "text": True, "deco": True}


def iron_all(design):
    """Iron the whole plate (the default: a band round the letters left
    shiny halos on a print), or only round the letters (ironing.plate_all
    false)."""
    ir = design.get("ironing")
    return not (isinstance(ir, dict) and ir.get("plate_all") is False)


def wipe(design):
    """Wipe while retracting on the raised parts: on unless wipe is false."""
    return design.get("wipe") is not False


def iron_roles(design, roles):
    """The colour roles whose tops are ironed: design ironing = {"on",
    "plate", "text" (the letters, From line and border), "deco"}; all on
    by default (the decoration's top lines showed on a print, 2026-12-11)."""
    ir = design.get("ironing")
    if ir is False:
        return ()
    ir = ir if isinstance(ir, dict) else {}
    if ir.get("on") is False:
        return ()
    want = dict(IRON_DEFAULT, **{k: bool(v) for k, v in ir.items() if k in IRON_DEFAULT})
    out = []
    for r in roles:
        key = "text" if r == "from" else r
        if want.get(key):
            out.append(r)
    # a decoration in the letters' colour has their role: ironed with them
    return tuple(out)


def suggest_size(design):
    """The first bigger size of the template whose lines all print at the
    nozzle's smallest capitals, or None."""
    tid = design.get("template") or "gift"
    tp = templates.TEMPLATES.get(tid) or templates.TEMPLATES["gift"]
    keys = list(tp["sizes"])
    cur = design.get("size") or tp["size"]
    if cur not in keys:
        return None
    for k in keys[keys.index(cur) + 1:]:
        try:
            tags = build_tags(dict(design, size=k))
        except ServiceError:
            continue
        if not any(t.small for t in tags):
            return k
    return None


def build_tags(design):
    lines = templates.batch_lines(design)
    if len(lines) > MAX_TAGS:
        raise ServiceError("At most %d tags at a time" % MAX_TAGS)
    try:
        if not lines:
            return [templates.make(design)]
        return [templates.make(design, ln) for ln in lines]
    except (templates.TemplateError, text.TextError) as e:
        raise ServiceError(str(e))


def place(tags, bed_box):
    """Tags in rows from the front, each row left to right with the tags'
    own widths (a candy cane's follows its name), the lot centred on the
    bed: [(Tag, ox, oy)]. ServiceError when they don't fit."""
    x0, y0, x1, y1 = bed_box
    uw, uh = (x1 - x0) - 2 * BED_MARGIN, (y1 - y0) - 2 * BED_MARGIN
    w = max(t.w for t in tags)
    h = max(t.h for t in tags)
    if w > uw or h > uh:
        raise ServiceError("This size (%d x %d mm) is bigger than the bed allows (%d x %d mm): "
                           "pick a smaller size" % (w, h, uw, uh))
    rows = [[]]
    used = 0.0
    for t in tags:
        if rows[-1] and used + GAP + t.w > uw + 1e-9:
            rows.append([])
        used = (used + GAP + t.w) if rows[-1] else t.w
        rows[-1].append(t)
    if len(rows) * h + (len(rows) - 1) * GAP > uh:
        fit = sum(len(r) for r in rows[:max(1, int((uh + GAP) // (h + GAP)))])
        raise ServiceError("Only %d tags of this size fit on the bed at once" % fit)
    # a column's width: the widest tag in it, so equal tags make a grid
    cols = max(len(r) for r in rows)
    cw = [max(r[c].w for r in rows if c < len(r)) for c in range(cols)]
    if sum(cw) + (cols - 1) * GAP > uw + 1e-9:
        cw = [w] * cols
        if cols * w + (cols - 1) * GAP > uw + 1e-9:
            cw = None
    tw = (sum(cw) + (cols - 1) * GAP) if cw else max(
        sum(t.w for t in r) + (len(r) - 1) * GAP for r in rows)
    th = len(rows) * h + (len(rows) - 1) * GAP
    sx = x0 + (x1 - x0) / 2.0 - tw / 2.0
    sy = y0 + (y1 - y0) / 2.0 - th / 2.0
    out = []
    for i, r in enumerate(rows):
        x = sx
        for c, t in enumerate(r):
            slot = cw[c] if cw else t.w
            out.append((t, round(x + (slot - t.w) / 2.0, 3),
                        round(sy + (len(rows) - 1 - i) * (h + GAP) + (h - t.h) / 2.0, 3)))
            x += slot + GAP
    return out


def prepare(design, status, cfg=None, lanes=None, objects=None):
    """The checked design: (placed tags, roles, tools, notes)."""
    design = dict(design or {})
    sl = slots(status, lanes)
    mo = multi(status, objects, sl)
    roles, own, mode = colour_plan(design, sl, mo)
    design["colours"] = dict(design.get("colours") or {}, **own)
    design["_nozzle"] = nozzle(status, cfg)
    tags = build_tags(design)
    placed = place(tags, bed(status))
    ext = (cfg or {}).get("extruder") or {}
    max_temp = _num(ext.get("max_temp"), float, 300.0) or 300.0
    tools = {}
    tool_no = {}
    ifs = "ifs" in status
    for role, n in roles.items():
        if n is None:
            mat = str(design.get("material") or "PLA")
            prof = materials.profile(mat)
            te, be = materials.temps(mat, max_temp=max_temp)
            tools[role] = gcode.Tool(role, 0, None, mat, te, be, prof,
                                     DEFAULT_COLOURS.get(role, ""))
            continue
        s = _slot(sl, n)
        if ifs:
            if n not in tool_no:
                tool_no[n] = len(tool_no)
            t = tool_no[n]
        else:
            t = s["tool"]
        prof = materials.profile(s["material"])
        te, be = materials.temps(s["material"], s["temp"], s["bed_temp"], max_temp)
        tools[role] = gcode.Tool(role, t, n if ifs else None, s["material"], te, be, prof,
                                 "#" + s["color"] if s["color"] else DEFAULT_COLOURS.get(role, ""))
    notes = []
    for t, ox, oy in placed:
        for n in t.notes:
            if n not in notes:
                notes.append(n)
    if any(t.small for t, _, _ in placed):
        tid = design.get("template") or "gift"
        sizes = templates.TEMPLATES[tid]["sizes"]
        k = suggest_size(design)
        if k:
            if templates.TEMPLATES[tid].get("fit_width"):
                notes.append("Pick the %s size (%d mm tall) for letters that size" % (
                    sizes[k][0].lower(), sizes[k][1][1]))
            else:
                notes.append("Pick the %s size (%d x %d mm) for letters that size" % (
                    (sizes[k][0].lower(),) + tuple(sizes[k][1])))
        elif tid == "gift" and design.get("labels", True) is not False:
            notes.append("Even the largest size is tight: fewer letters, or turn off the words "
                         "To and From, gives the names more room")
        else:
            notes.append("Even the largest size is tight: fewer letters give them more room")
    fid = design.get("font") or text.DEFAULT_FONT
    caps = [c for t, _, _ in placed for c in t.text_caps.values() if c > 0]
    w = toolpaths.line_width(nozzle(status, cfg))
    if caps and text.gap_ratio(fid) * min(caps) < w:
        notes.append("%s's gaps between strokes (inside n, a, e) come out %.1f mm at this size, "
                     "narrower than one printed line (%.2f mm): they fill in and the letters "
                     "look solid. Another font, or a bigger size, reads better"
                     % (text.FONTS[fid][0], text.gap_ratio(fid) * min(caps), w))
    thin = toolpaths.Layers(placed, nozzle(status, cfg)).thin_parts()
    if thin:
        notes.append("Some strokes of the %s are thinner than one line and may not print: "
                     "a bigger size or a bolder font helps" % " and ".join(thin))
    raised = [r for r in ("text", "from", "deco") if r in tools]
    if len({tools[r].tool for r in raised}) > 1:
        names = {"text": "letters", "from": "From line", "deco": "decoration"}
        notes.append("The %s are in different colours on the same top layers: the printer "
                     "changes colour on each of those layers, which takes longer"
                     % " and ".join(names[r] for r in raised))
    fams = {r: tools[r].prof["family"] for r in tools}
    if len(set(fams.values())) > 1:
        notes.append("The plate and the text are different materials (%s): they may not stick "
                     "to each other well" % ", ".join(sorted({tools[r].material for r in tools})))
    pg = purge_for(design, status, cfg, placed, tools)
    placed = pg[2]
    if pg[0]["method"] == "tower" and pg[1] is None:
        raise ServiceError("No room on the bed for the purge tower next to the tags: "
                           "fewer tags or a smaller size")
    return placed, roles, tools, notes, mode, own, pg


def purge_for(design, status, cfg, placed, tools):
    """(plan, Tower or None, placed): how colour changes are purged (the
    printer's own setting, purge.py), and the tower when the file purges.
    When the tower doesn't fit beside the centred tags, the tags move
    over to make room (placed is then the new placement)."""
    plate = tools["plate"].tool
    raised = {tools[r].tool for r in tools if r != "plate"}
    multi_colour = len(raised | {plate}) > 1
    pl = purge.plan(status, cfg, multi_colour)
    if pl["method"] != "tower":
        return pl, None, placed
    lh = toolpaths.layer_height(nozzle(status, cfg))
    height = max(t.thick + max([p[2] for p in t.parts] or [0.0]) for t, _, _ in placed)
    strips = max(1, len(raised - {plate}))
    vol = purge.volume(design)
    b = bed(status)
    tw = purge.place(placed, b, strips, vol, lh, height)
    if tw is None:
        tw_w, tw_d = purge.size(strips, vol, lh)
        tags = [t for t, _, _ in placed]
        for smaller in ((b[0], b[1], b[2] - tw_w - purge.GAP, b[3]),
                        (b[0], b[1], b[2], b[3] - tw_d - purge.GAP)):
            try:
                again = place(tags, smaller)
            except ServiceError:
                continue
            tw = purge.place(again, b, strips, vol, lh, height)
            if tw is not None:
                return pl, tw, again
    return pl, tw, placed


def title(design, placed):
    tid = design.get("template") or "gift"
    tp = templates.TEMPLATES[tid]
    lines = templates.batch_lines(design)
    names = ", ".join(lines[:3]) + (" and %d more" % (len(lines) - 3) if len(lines) > 3 else "")
    return "%s, %s%s" % (tp["title"], tp["sizes"][design.get("size") or tp["size"]][0].lower(),
                         (": " + names) if names else "")


def filename(design):
    tid = design.get("template") or "gift"
    lines = templates.batch_lines(design)
    who = lines[0] if lines else "tag"
    if len(lines) > 1:
        who += "-and-%d-more" % (len(lines) - 1)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", "%s-%s" % (tid, who)).strip("-").lower()[:60]
    return "%s/%s.gcode" % (GCODE_DIR, safe or "tag")


def svg_path(region, nd=2):
    out = []
    fmt = "%%.%df %%.%df" % (nd, nd)
    for c in region:
        if not c:
            continue
        out.append("M" + "L".join(fmt % (x, y) for x, y in c) + "Z")
    return "".join(out)


def preview(design, status, cfg=None, lanes=None, objects=None):
    """What the page draws: each tag's plate and raised parts as SVG paths
    (mm, Y up), where it sits on the bed, and the notes."""
    placed, roles, tools, notes, mode, own, pg = prepare(design, status, cfg, lanes, objects)
    out = []
    for t, ox, oy in placed:
        parts = [{"role": role, "what": what, "height": hgt, "path": svg_path(region)}
                 for role, region, hgt, what in t.parts]
        out.append({"w": t.w, "h": t.h, "x": ox, "y": oy, "thick": t.thick,
                    "plate": svg_path(t.plate_at(t.thick)),
                    "holes": [{"x": h.x, "y": h.y, "r": h.r} for h in t.holes],
                    "parts": parts, "caps": {k: round(v, 1) for k, v in t.text_caps.items()}})
    colours = {r: tools[r].colour for r in tools}
    iron = iron_roles(design, tools)
    return {"tags": out, "bed": bed(status), "notes": notes, "mode": mode,
            "ironing": {"roles": list(iron),
                        "minutes": iron_minutes(placed, nozzle(status, cfg), iron, iron_all(design))
                        if iron else 0},
            "min_cap": placed[0][0].min_cap if placed else 0,
            "colours": colours, "own": own,
            "purge": dict(pg[0], volume=purge.volume(design)),
            "tower": pg[1].as_dict() if pg[1] is not None else None,
            "tools": {r: {"slot": tools[r].slot, "material": tools[r].material,
                          "temp": tools[r].temp} for r in tools}}


def make(design, status, cfg=None, lanes=None, objects=None):
    """(filename, gcode, summary) for the design, checked."""
    placed, roles, tools, notes, mode, own, pg = prepare(design, status, cfg, lanes, objects)
    pr = (cfg or {}).get("printer") or {}
    b = bed(status)
    iron = iron_roles(design, tools)
    job = gcode.Job(placed, tools, nozzle(status, cfg), b,
                    _num(pr.get("max_velocity"), float, 600.0) or 600.0,
                    ifs="ifs" in status, title=title(design, placed), tower=pg[1],
                    iron=iron, wipe=wipe(design), iron_all=iron_all(design),
                    swap_retract=purge.swap_retract(cfg, pg[0]["method"]))
    try:
        text_, summary = gcode.make(job)
    except gcode.GcodeError as e:
        raise ServiceError(str(e))
    colours = {r: tools[r].colour for r in tools}
    try:
        thumbs = [thumb.gcode_block(thumb.render(placed, colours, px), px, px) for px in (32, 300)]
    except Exception:       # a thumbnail is a nicety: never fail the print for it
        thumbs = []
    head, rest = text_.split("\n", 1)
    text_ = head + "\n" + "\n".join(thumbs) + ("\n" if thumbs else "") + rest
    ext = (cfg or {}).get("extruder") or {}
    hb = (cfg or {}).get("heater_bed") or {}
    res = check.check(text_, bed=b, layer_height=summary["layer_height"],
                      temp_range=(170, _num(ext.get("max_temp"), float, 300.0) or 300.0),
                      bed_range=(0, _num(hb.get("max_temp"), float, 120.0) or 120.0),
                      ifs="ifs" in status,
                      tower=pg[1].rect if pg[1] is not None else None,
                      iron_regions=iron_regions(placed, iron))
    if res["errors"]:
        raise ServiceError("The G-code didn't pass its check: %s" % "; ".join(res["errors"][:3]), 500)
    summary.update(notes=notes, tags=len(placed), mode=mode, purge=pg[0], check={
        "layers": res["layers"], "changes": res["changes"], "extent": res["extent"]})
    return filename(design), text_, summary


def iron_regions(placed, iron):
    """{"<role> <object>": region on the bed} of the parts ironed, for
    check.py."""
    out = {}
    for i, (t, ox, oy) in enumerate(placed):
        name = gcode.object_name(i)
        for role in iron:
            if role == "plate":
                reg = t.plate_at(t.thick)
            else:
                reg = [c for p in t.parts if p[0] == role for c in p[1]]
            if reg:
                out["%s %s" % (role, name)] = [[(x + ox, y + oy) for x, y in c] for c in reg]
    return out


def iron_minutes(placed, nozzle_, iron, whole=False):
    """Roughly how long the ironing takes (minutes), for the page."""
    lp = toolpaths.Layers(placed, nozzle_, iron, whole)
    return round(lp.iron_seconds() / 60.0, 1)


def models(design, status, cfg=None, lanes=None, objects=None, fmt="3mf", role=None):
    """(filename, bytes) of the design as a 3MF (every tag, a part per
    colour) or an STL (one colour role, or everything with role None)."""
    placed, roles, tools, notes, mode, own, pg = prepare(design, status, cfg, lanes, objects)
    base = filename(design).split("/", 1)[1].rsplit(".", 1)[0]
    by_role = {}
    objs = []
    for i, (t, ox, oy) in enumerate(placed):
        parts = []
        plate = mesh.Mesh()
        outer_rings = [(0.0, t.outline), (t.thick, t.outline)]
        hole_rings = []
        for h in t.holes:
            n = 48
            zs = [0.0]
            if h.cs_depth > 0:
                zs.append(t.thick - h.cs_depth)
            zs.append(t.thick)
            hole_rings.append([(z, cw(circle(h.x, h.y, h.radius_at(z, t.thick), n=n))) for z in zs])
        if len(hole_rings) and any(len(r) != 2 for r in hole_rings):
            # countersinks: every contour needs the same ring heights
            zs = sorted({z for r in hole_rings for z, _ in r})
            outer_rings = [(z, t.outline) for z in zs]
            hole_rings = [[(z, cw(circle(h.x, h.y, h.radius_at(z, t.thick), n=48))) for z in zs]
                          for h in t.holes]
        plate.extend(mesh.solid(outer_rings, hole_rings))
        parts.append(("plate", plate))
        for prole, region, hgt, what in t.parts:
            if prole == "plate":
                # a plate-colour accent: part of the plate's mesh
                plate.extend(mesh.prism(region, t.thick, t.thick + hgt))
                continue
            parts.append((prole, mesh.prism(region, t.thick, t.thick + hgt)))
        moved = []
        for prole, m in parts:
            mm_ = mesh.Mesh()
            mm_.verts = [(x + ox, y + oy, z) for x, y, z in m.verts]
            mm_.tris = list(m.tris)
            moved.append((prole, mm_))
            by_role.setdefault(prole, []).append(mm_)
        objs.append((t, moved))
    if fmt == "stl":
        if role and role not in by_role:
            raise ServiceError("this design has no %s part" % role)
        meshes = by_role[role] if role else [m for r in by_role for m in by_role[r]]
        return "%s%s.stl" % (base, ("-" + role) if role else ""), mesh.stl(meshes)
    if fmt != "3mf":
        raise ServiceError("format: 3mf or stl")
    order = ["plate", "text", "from", "deco"]
    present = [r for r in order if r in by_role]
    single = mode == "single"
    colours = []
    idx = {}
    for r in present:
        c = (tools.get(r).colour if tools.get(r) else "") or DEFAULT_COLOURS[r]
        if single:
            c = (tools["plate"].colour or DEFAULT_COLOURS["plate"])
        idx[r] = len(colours)
        colours.append(c if c.startswith("#") else "#" + c)
    names = {"plate": "plate", "text": "text", "from": "from", "deco": "decoration"}
    lines = templates.batch_lines(design) or ["tag"]
    objects_ = []
    for i, (t, moved) in enumerate(objs):
        nm = lines[i] if i < len(lines) else "tag %d" % (i + 1)
        objects_.append(("%s %s" % (templates.TEMPLATES[t.name]["title"], nm),
                         [("%s %s" % (nm, names[r]), idx[r], m) for r, m in moved]))
    return "%s.3mf" % base, mesh.threemf(objects_, colours, title(design, placed))


def b64(data):
    return base64.b64encode(data).decode("ascii")


def area_of(design):
    """Test helper: the plate and text areas of the first tag."""
    t = build_tags(design)[0]
    return region_area(t.plate_at(0)), sum(region_area(p[1]) for p in t.parts)
