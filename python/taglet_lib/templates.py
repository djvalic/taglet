# taglet: the tag templates. Each one turns the page's choices into a
# Tag: the plate (its outline and holes, how thick), and the raised parts
# on top of it (the text lines and the border), each with the colour role
# it prints in:
#   plate   the base
#   text    the main text (and the border)
#   from    the gift tag's From line, when it has a colour of its own
#   deco    a theme's decoration (themes.py), when it has a colour of its own
# Coordinates in mm, the tag's lower left corner at 0, 0, Y up.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import math

from . import text as T
from . import candy as CC
from . import themes as TH
from .toolpaths import layer_height
from .geom import bbox, circle, cw, offset_contour, point_in_region, round_polygon, rounded_rect

RAISE = {"low": 0.6, "medium": 1.0, "high": 1.4}
FROM_MAX = 0.75        # the From line is at most this size of the To line
LABEL_SIZES = (0.55, 0.7, 0.85)     # the words To and From, x the name, tried in turn
# The two lines' share of the box height (main line from, second line up
# to), tried in turn when the second line would print too small; the
# lines' ink always keeps LINE_GAP mm apart
SPLITS = ((0.42, 0.32), (0.40, 0.36), (0.38, 0.38))
LINE_GAP = 1.5


def min_cap(nozzle, fid=None):
    """The smallest capital height (mm) a nozzle prints cleanly: 4.5 mm at
    0.4, 6 mm at 0.6, and at least big enough for strokes two lines wide
    in the font (a stroke one line wide comes out as a blob)."""
    n = float(nozzle or 0.4)
    cap = 1.5 + 7.5 * n
    if fid:
        cap = max(cap, 2.0 * round(n * 1.125, 3) / max(T.stroke_ratio(fid), 0.1))
    return round(cap, 1)

# id: title, what it is, sizes (key: (label, dims)), plate thickness,
# default raised text, which text fields it has
TEMPLATES = {
    "gift": {
        "title": "Gift tag",
        "about": "A tag with a ribbon hole: To in large letters, From smaller.",
        "sizes": {"s": ("Small", (60, 30)), "m": ("Medium", (76, 38)), "l": ("Large", (90, 45))},
        "size": "m", "thick": 2.0, "raise": "low",
        "fields": ["to", "from"], "batch": "to",
        "options": ["labels", "border", "hole", "theme"],
    },
    "door": {
        "title": "Door sign",
        "about": "A plaque for a door: a name, an optional second line, screw holes or a flat back for tape.",
        "sizes": {"s": ("Small", (120, 40)), "m": ("Medium", (150, 50)), "l": ("Large", (180, 60))},
        "size": "m", "thick": 3.0, "raise": "medium",
        "fields": ["name", "second"], "batch": "name",
        "options": ["border", "mount", "theme"],
    },
    "keychain": {
        "title": "Keychain or bag tag",
        "about": "A small tag with a hole for a key ring.",
        "sizes": {"s": ("Small", (50, 16)), "m": ("Medium", (60, 20)), "l": ("Large", (75, 24))},
        "size": "m", "thick": 3.0, "raise": "low",
        "fields": ["name"], "batch": "name",
        "options": ["border", "hole"],
    },
    "ornament": {
        "title": "Round ornament",
        "about": "A round hanging ornament: a name and an optional second line, such as the year.",
        "sizes": {"s": ("Small", (60, 60)), "m": ("Medium", (75, 75)), "l": ("Large", (90, 90))},
        "size": "m", "thick": 2.4, "raise": "low",
        "fields": ["name", "second"], "batch": "name",
        "options": ["border", "hole"],
    },
    "label": {
        "title": "Desk or locker label",
        "about": "A flat label for a desk, locker or shelf, no holes.",
        "sizes": {"s": ("Small", (80, 20)), "m": ("Medium", (100, 25)), "l": ("Large", (130, 32))},
        "size": "m", "thick": 2.0, "raise": "low",
        "fields": ["name", "second"], "batch": "name",
        "options": ["border"],
    },
    "candy": {
        "title": "Candy cane",
        "about": "A candy cane with raised stripes and the name on a bar across it, as long "
                 "as the name needs, with a hanging hole in the hook.",
        # (the most width, height): the bar, so the width, fits each name
        "sizes": {k: (lab, (round(CC.bar_max(hh)), hh)) for k, lab, hh in
                  (("s", "Small", 80), ("m", "Medium", 100), ("l", "Large", 120))},
        "fit_width": True,
        "size": "m", "thick": 2.4, "raise": "low",
        "fields": ["name"], "batch": "name",
        "options": ["border", "hole", "stripes"],
    },
}

FIELD_TITLES = {"to": "To", "from": "From", "name": "Name", "second": "Second line"}
MAX_LEN = 40


class TemplateError(ValueError):
    pass


class Hole:
    """A round hole through the plate; cs_r/cs_depth: a countersink (the
    hole widens to cs_r over the top cs_depth mm), for a screw head."""

    def __init__(self, x, y, r, cs_r=0.0, cs_depth=0.0):
        self.x, self.y, self.r = x, y, r
        self.cs_r, self.cs_depth = cs_r, cs_depth

    def radius_at(self, z, thick):
        if self.cs_depth <= 0 or z <= thick - self.cs_depth:
            return self.r
        t = (z - (thick - self.cs_depth)) / self.cs_depth
        return self.r + (self.cs_r - self.r) * min(1.0, t)


class Tag:
    def __init__(self, name, outline, holes, thick, w, h):
        self.name = name
        self.outline = outline          # counter-clockwise
        self.holes = holes
        self.thick = thick
        self.w, self.h = w, h
        self.parts = []                 # [(role, region, height, what)]
        self.notes = []
        self.text_caps = {}             # line: its smallest capitals (mm)
        self.min_cap = 0.0              # what the nozzle needs (min_cap)
        self.small = []                 # lines under min_cap
        self.decos = []                 # theme decorations: [region]
        self.accents = []               # and their plate-colour accents, the same order

    def plate_at(self, z):
        """The plate's region at height z (countersinks widen the holes)."""
        reg = [self.outline]
        for hole in self.holes:
            reg.append(cw(circle(hole.x, hole.y, hole.radius_at(z, self.thick))))
        return reg

    def plate_key(self, z):
        return tuple(round(h.radius_at(z, self.thick), 3) for h in self.holes)


def _ring(outline, a, b):
    """The band between a and b mm inside a convex outline."""
    o = offset_contour(outline, a)
    i = offset_contour(outline, b)
    if o is None or i is None:
        return []
    return [o, list(reversed(i))]


def clean(s):
    s = " ".join(str(s or "").split())
    return s[:MAX_LEN]


def make(design, name_line=None):
    """One Tag from the design (the page's choices). name_line: the batch
    field's text for this tag (else the field's first line)."""
    tid = design.get("template") or "gift"
    if tid not in TEMPLATES:
        raise TemplateError("unknown template %r" % tid)
    tp = TEMPLATES[tid]
    size = design.get("size") or tp["size"]
    if size not in tp["sizes"]:
        raise TemplateError("unknown size %r for %s" % (size, tp["title"]))
    w, h = [float(v) for v in tp["sizes"][size][1]]
    fid = design.get("font") or T.DEFAULT_FONT
    if fid not in T.FONTS:
        raise TemplateError("unknown font %r" % fid)
    fields = design.get("text") or {}
    vals = {}
    for f in tp["fields"]:
        v = fields.get(f) or ""
        if f == tp["batch"]:
            v = name_line if name_line is not None else (str(v).splitlines() or [""])[0]
        vals[f] = clean(v)
    for f, v in vals.items():
        miss = T.missing_chars(fid, v)
        if miss:
            raise TemplateError("%s has no %s: pick another font or leave %s out"
                                % (T.FONTS[fid][0], " ".join(miss), "it" if len(miss) == 1 else "them"))
    try:
        theme = TH.find(design.get("holiday"), design.get("theme")) if "theme" in tp["options"] else None
    except KeyError as e:
        raise TemplateError(str(e).strip("'\""))
    design = dict(design, _theme=theme)
    border = bool(design.get("border"))
    hole_on = design.get("hole", True) is not False
    thick = tp["thick"]
    raise_mm = RAISE.get(design.get("raise") or tp["raise"], RAISE[tp["raise"]])
    builder = {"gift": _gift, "door": _door, "keychain": _keychain,
               "ornament": _ornament, "label": _label, "candy": _candy}[tid]
    need = min_cap(design.get("_nozzle") or 0.4, fid)
    design["_min_cap"] = need
    tag = builder(w, h, thick, vals, fid, border, hole_on, design)
    tag.min_cap = need
    tag.raise_mm = raise_mm
    if border:
        ring = _ring(getattr(tag, "border_outline", tag.outline), tag.border_at[0], tag.border_at[1])
        if ring:
            tag.parts.append(("text", ring, raise_mm, "border"))
    for role, region, what in tag.text_parts:
        if region:
            tag.parts.append((role, region, raise_mm, what))
    deco_role = "deco" if (design.get("colours") or {}).get("deco_own") else "text"
    multi = (design.get("colours") or {}).get("mode") == "multi"
    for region, accent in zip(getattr(tag, "decos", []), getattr(tag, "accents", [])):
        if not multi:
            # one colour: the accents are just more of the decoration
            region = region + accent
            accent = []
        if region:
            tag.parts.append((deco_role, region, raise_mm, "decoration"))
        if accent and (design.get("colours") or {}).get("accent") == "text":
            # in the letters' colour (a light plate under red berries):
            # raised like the letters, printed with them
            tag.parts.append(("text", accent, raise_mm, "accent"))
        elif accent:
            # in the plate's colour, one layer tall: printed on the first
            # raised layer before the colour changes (no change of its own)
            tag.parts.append(("plate", accent, accent_mm(design), "accent"))
    tag.theme = theme
    if not any(p[3] != "border" for p in tag.parts):
        raise TemplateError("Type the %s" % FIELD_TITLES[tp["batch"]].lower()
                            if tp["batch"] != "to" else "Type a name for To")
    for what, cap in tag.text_caps.items():
        if cap < need - 0.05:
            tag.small.append(what)
            tag.notes.append("The %s prints small (capitals %.1f mm; a %g mm nozzle needs %.1f mm "
                             "for clean letters)" % (what, cap, float(design.get("_nozzle") or 0.4),
                                                     need))
    return tag


# ---------- the templates ----------

def _label_runs(label, name, on):
    if on and name:
        return [(label + " ", 0.55), (name, 1.0)]
    return [(name, 1.0)]


def accent_mm(design):
    """An accent's height: one layer at the nozzle's layer height."""
    return layer_height(float(design.get("_nozzle") or 0.4))


def _motif(tag, name, box):
    main, accent = TH.fit_motif_parts(name, box)
    tag.decos.append(main)
    tag.accents.append(accent)


def _clear_box(box, outline, inset, step=0.3):
    """box made smaller, a side at a time, until its sides keep inset mm
    inside outline (clear of the raised border)."""
    inner = offset_contour(outline, inset)
    if inner is None:
        return box
    x0, y0, x1, y1 = box

    def out(pts):
        return any(not point_in_region([inner], x, y) for x, y in pts)

    for _ in range(200):
        n = 12
        sides = {
            "b": [(x0 + (x1 - x0) * k / n, y0) for k in range(n + 1)],
            "t": [(x0 + (x1 - x0) * k / n, y1) for k in range(n + 1)],
            "l": [(x0, y0 + (y1 - y0) * k / n) for k in range(n + 1)],
            "r": [(x1, y0 + (y1 - y0) * k / n) for k in range(n + 1)],
        }
        bad = [k for k, pts in sides.items() if out(pts)]
        if not bad or x1 - x0 < 4 * step or y1 - y0 < 4 * step:
            break
        # the corners: pull in the shorter way (top/bottom first on a wide box)
        for k in bad:
            if k == "b":
                y0 += step
            elif k == "t":
                y1 -= step
            elif k == "l":
                x0 += step
            else:
                x1 -= step
    return (x0, y0, x1, y1)


def _sized(runs, rel):
    """The runs with the label word (the run smaller than 1) at rel."""
    return [(t, rel if r < 1.0 else r) for t, r in runs]


def _least(runs):
    return min(r for _, r in runs)


def _two_lines(tag, fid, main, second, box, main_role="text", second_role="text",
               main_what="name", second_what="second line", runs_main=None,
               runs_second=None, second_max=0.6, need=0.0, lines=None):
    """A main line and an optional smaller one under it, in box. need: the
    smallest capitals (mm) the label words and the second line may have:
    the label words grow (up to LABEL_SIZES), the second line grows past
    second_max and takes more of the box (SPLITS) until they are that big,
    and as far as the box allows when they can't be. lines: a box for
    each line (main, second) instead of splitting box."""
    x0, y0, x1, y1 = box
    bh = y1 - y0
    parts = []
    rm = runs_main or ([(main, 1.0)] if main else [])
    rs = runs_second or ([(second, 1.0)] if second else [])
    if rm and rs:
        best = None
        pairs = [lines] if lines else [((x0, y0 + bh * a, x1, y1), (x0, y0, x1, y0 + bh * b))
                                       for a, b in SPLITS]
        for top, bot in pairs:
            for rel in LABEL_SIZES:
                m_runs, s_runs = _sized(rm, rel), _sized(rs, rel)
                reg_m, im = T.fit(fid, m_runs, top)
                reg_s, is_ = T.fit(fid, s_runs, bot)
                if not im["scale"] or not is_["scale"]:
                    continue
                cap_em = im["cap"] / im["scale"]
                want = im["scale"] * second_max
                grow = need / (cap_em * _least(s_runs)) if need else 0.0
                # never as big as the main line
                sc = min(is_["scale"], max(want, min(grow, im["scale"] * 0.95)))
                if sc < is_["scale"] - 1e-9:
                    reg_s, is_ = T.fit_scaled(fid, s_runs, bot, sc)
                # keep the lines apart: the second one smaller until its
                # top is LINE_GAP under the main line's lowest ink
                for _ in range(60):
                    if im["ink"][1] - is_["ink"][3] >= LINE_GAP - 1e-6 or sc < 1e-3:
                        break
                    sc *= 0.95
                    reg_s, is_ = T.fit_scaled(fid, s_runs, bot, sc)
                small_m = im["cap"] * _least(m_runs) if _least(m_runs) < 1.0 else im["cap"]
                small_s = is_["cap"] * _least(s_runs)
                worst = min(small_m if _least(m_runs) < 1.0 else float("inf"), small_s)
                cand = (worst, reg_m, im, reg_s, is_, small_m, small_s)
                if best is None or worst > best[0] + 1e-9:
                    best = cand
                if worst >= need - 1e-9:
                    best = cand
                    break
            if best is not None and best[0] >= need - 1e-9:
                break
        if best is None:
            return parts
        worst, reg_m, im, reg_s, is_, small_m, small_s = best
        parts.append((main_role, reg_m, main_what))
        parts.append((second_role, reg_s, second_what))
        tag.text_caps[main_what] = small_m
        tag.text_caps[second_what] = small_s
    elif rm:
        best = None
        for rel in LABEL_SIZES:
            runs = _sized(rm, rel)
            reg_m, im = T.fit(fid, runs, (x0, y0 + bh * 0.1, x1, y1 - bh * 0.1))
            small = im["cap"] * _least(runs)
            if best is None or small > best[0]:
                best = (small, reg_m)
            if small >= need - 1e-9 or _least(runs) >= 1.0:
                break
        parts.append((main_role, best[1], main_what))
        tag.text_caps[main_what] = best[0]
    elif rs:
        reg_s, is_ = T.fit(fid, rs, (x0, y0 + bh * 0.2, x1, y1 - bh * 0.2))
        parts.append((second_role, reg_s, second_what))
        tag.text_caps[second_what] = is_["cap"] * _least(rs)
    return parts


def _gift(w, h, thick, vals, fid, border, hole_on, design):
    theme = design.get("_theme")
    shape = theme["shape"] if theme else "tag"
    labels = design.get("labels", True) is not False
    from_role = "from" if (design.get("colours") or {}).get("from_own") else "text"
    lines = None                 # a box per line, from a shape that has them
    if shape != "tag":
        size = design.get("size") or "m"
        d = TH.SHAPED_SIZES.get(size, TH.SHAPED_SIZES["m"])
        res = TH.SHAPES[shape](d)
        outline, hole, box, mbox = res[:4]
        x0, y0, x1, y1 = bbox([outline])
        holes = [Hole(*hole)] if (hole_on and hole) else []
        tag = Tag("gift", outline, holes, thick, x1, y1)
        tag.border_outline = res[4] if len(res) > 4 else outline
        tag.decos, tag.accents = [], []
        if theme.get("motif") and theme.get("place") == "shape" and mbox:
            if len(res) > 5 and res[5]:
                # drawn with the shape: its first contour, then a window
                # round the hole (left out with no hole)
                tag.decos.append(res[5] if hole_on else res[5][:1])
                tag.accents.append([])
            else:
                _motif(tag, theme["motif"], mbox)
        tag.border_at = (1.2, 2.4)
        if len(box) == 2:
            # a box for each line (a tree: the To line higher up where
            # the tier is narrower, the From line on its wide bottom)
            inset = (tag.border_at[1] + 0.8) if border else 1.0
            lines = tuple(_clear_box(b, tag.border_outline, inset) for b in box)
            box = (lines[1][0], lines[1][1], lines[1][2], lines[0][3])
            box = _clear_box(box, tag.border_outline, inset)
        elif border:
            box = _clear_box(box, tag.border_outline, tag.border_at[1] + 0.8)
    else:
        c = 0.3 * h
        pts = [(c, 0.0), (w, 0.0), (w, h), (c, h), (0.0, h / 2.0)]
        outline = round_polygon(pts, min(3.0, h * 0.1))
        hole_r = 2.5 if h >= 34 else 2.0
        hx = 0.2 * h + hole_r
        holes = [Hole(hx, h / 2.0, hole_r)] if hole_on else []
        tag = Tag("gift", outline, holes, thick, w, h)
        m = 2.2 + (1.8 if border else 0.0)
        left = (hx + hole_r + 2.5) if hole_on else (c * 0.8 + m)
        box = [max(left, c * 0.6 + m), m + 0.5, w - m - 0.5, h - m - 0.5]
        tag.decos, tag.accents = [], []
        place = theme.get("place") if theme else None
        if place == "end":
            ds = h * 0.56
            mb = (w - m - 0.5 - ds, (h - ds) / 2.0, w - m - 0.5, (h + ds) / 2.0)
            _motif(tag, theme["motif"], mb)
            box[2] = mb[0] - 2.0
        elif place == "band":
            # one row along the top edge: the text keeps most of the height
            bh = max(h * 0.2, 8.0)
            span = (box[0], w - m - 0.5)
            n = max(2, int((span[1] - span[0]) // (bh * 1.7)))
            step = (span[1] - span[0]) / n
            yb = box[3] - bh
            for k in range(n):
                cx = span[0] + step * (k + 0.5)
                _motif(tag, theme["motif"], (cx - bh / 2, yb, cx + bh / 2, yb + bh))
            box[3] -= bh + 1.5
        tag.border_at = (1.2, 2.6)
        box = tuple(box)
    tag.text_parts = _two_lines(
        tag, fid, vals.get("to"), vals.get("from"), box, lines=lines,
        main_role="text", second_role=from_role, main_what="To line", second_what="From line",
        runs_main=_label_runs("To", vals.get("to"), labels) if vals.get("to") else None,
        runs_second=_label_runs("From", vals.get("from"), labels) if vals.get("from") else None,
        second_max=FROM_MAX, need=design.get("_min_cap", 0.0))
    return tag


def _door(w, h, thick, vals, fid, border, hole_on, design):
    outline = rounded_rect(0, 0, w, h, min(6.0, h * 0.15))
    screws = (design.get("mount") or "screws") == "screws"
    holes = []
    inset = 0.0
    if screws:
        hx = max(9.0, w * 0.065)
        holes = [Hole(hx, h / 2.0, 2.2, 4.4, 2.0), Hole(w - hx, h / 2.0, 2.2, 4.4, 2.0)]
        inset = hx + 4.4 + 2.5
    tag = Tag("door", outline, holes, thick, w, h)
    m = 3.0 + (2.0 if border else 0.0)
    box = (max(m, inset), m, w - max(m, inset), h - m)
    tag.decos, tag.accents = [], []
    theme = design.get("_theme")
    if TH.door_motif(theme):
        cs = h * 0.25
        mc = m + 0.5
        for bx, by in ((mc, h - mc - cs), (w - mc - cs, h - mc - cs), (mc, mc), (w - mc - cs, mc)):
            _motif(tag, TH.door_motif(theme), (bx, by, bx + cs, by + cs))
        side = mc + cs + 2.0
        box = (max(box[0], side), box[1], min(box[2], w - side), box[3])
    tag.text_parts = _two_lines(tag, fid, vals.get("name"), vals.get("second"), box,
                                main_what="name", second_what="second line", second_max=0.55,
                                need=design.get("_min_cap", 0.0))
    tag.border_at = (1.5, 3.1)
    if not screws:
        tag.notes.append("Flat back: fix it with double-sided tape or mounting strips")
    return tag


def _keychain(w, h, thick, vals, fid, border, hole_on, design):
    outline = rounded_rect(0, 0, w, h, min(5.0, h * 0.3))
    hole_r = 2.5 if h >= 18 else 2.0
    hx = hole_r + 2.8
    holes = [Hole(hx, h / 2.0, hole_r)] if hole_on else []
    tag = Tag("keychain", outline, holes, thick, w, h)
    m = 2.0 + (1.6 if border else 0.0)
    left = (hx + hole_r + 2.0) if hole_on else m
    box = (left, m, w - m, h - m)
    tag.text_parts = _two_lines(tag, fid, vals.get("name"), None, box, main_what="name",
                                need=design.get("_min_cap", 0.0))
    tag.border_at = (1.0, 2.2)
    if border and hole_on:
        # the border goes round the hole: keep it clear of the ring
        tag.border_at = (1.0, 2.0)
    return tag


def _ornament(w, h, thick, vals, fid, border, hole_on, design):
    r = w / 2.0
    outline = circle(r, r, r, tol=0.02)
    holes = [Hole(r, w - 6.0, 2.5)] if hole_on else []
    tag = Tag("ornament", outline, holes, thick, w, w)
    bw = w * 0.80
    bh = w * 0.46
    cy = r - w * 0.04
    box = (r - bw / 2.0, cy - bh / 2.0, r + bw / 2.0, cy + bh / 2.0)
    tag.text_parts = _two_lines(tag, fid, vals.get("name"), vals.get("second"), box,
                                main_what="name", second_what="second line", second_max=0.6,
                                need=design.get("_min_cap", 0.0))
    tag.border_at = (1.2, 2.8)
    return tag


def _label(w, h, thick, vals, fid, border, hole_on, design):
    outline = rounded_rect(0, 0, w, h, min(4.0, h * 0.2))
    tag = Tag("label", outline, [], thick, w, h)
    m = 2.0 + (1.8 if border else 0.0)
    box = (m + 1.0, m, w - m - 1.0, h - m)
    tag.text_parts = _two_lines(tag, fid, vals.get("name"), vals.get("second"), box,
                                main_what="name", second_what="second line", second_max=0.6,
                                need=design.get("_min_cap", 0.0))
    tag.border_at = (1.2, 2.6)
    return tag


def _candy(w, h, thick, vals, fid, border, hole_on, design):
    """A candy cane (candy.py): the name on the plaque, the stripes the
    decoration (its own colour when picked, else the letters'). The
    plaque is as long as the name needs at the size's letter height,
    with half the plaque's height free at each end; a name too long for
    the longest plaque gets smaller letters (and a note when they come
    out under the nozzle's smallest)."""
    at = (1.0, 2.0)                       # the border's band
    ins = 1.2 + ((at[1] + 0.4) if border else 0.0)
    full = CC.Cane(h)
    _, by0, _, by1 = full.plaque_box(ins)
    name = vals.get("name")
    nw = 0.0
    if name:
        bh = by1 - by0
        _, info = T.fit(fid, [(name, 1.0)], (0.0, by0 + bh * 0.1, 1e5, by1 - bh * 0.1))
        if info["ink"]:
            nw = info["ink"][2] - info["ink"][0]
    # the name's box is the plaque less 0.55 of a round end and ins at
    # each end (Cane.plaque_box)
    pw = max(nw + full.ph, nw + full.ph * 0.55 + 2 * ins) + 0.05
    cane = CC.Cane(h, pw)
    outline = cane.outline()
    holes = [Hole(*cane.hole)] if hole_on else []
    _, _, x1, y1 = bbox([outline])
    tag = Tag("candy", outline, holes, thick, x1, y1)
    tag.border_at = at
    inset = (at[1] + 0.8) if border else 1.0
    tag.decos, tag.accents = [[c for st in cane.stripes(inset, 1.2) for c in st]], [[]]
    box = cane.plaque_box(ins)
    tag.text_parts = _two_lines(tag, fid, name, None, box, main_what="name",
                                need=design.get("_min_cap", 0.0))
    tag.cane = cane
    return tag


def batch_lines(design):
    """The batch field's lines (one tag each), empty lines dropped."""
    tid = design.get("template") or "gift"
    tp = TEMPLATES.get(tid) or TEMPLATES["gift"]
    raw = str((design.get("text") or {}).get(tp["batch"]) or "")
    lines = [clean(x) for x in raw.splitlines()]
    return [x for x in lines if x]


def catalogue():
    """The templates for the page."""
    out = []
    for tid, tp in TEMPLATES.items():
        out.append({
            "id": tid, "title": tp["title"], "about": tp["about"],
            "sizes": [{"id": k, "label": v[0], "w": v[1][0], "h": v[1][1]}
                      for k, v in tp["sizes"].items()],
            # the width follows the text (w is the most): show the height
            "fit_width": bool(tp.get("fit_width")),
            "size": tp["size"], "thick": tp["thick"], "raise": tp["raise"],
            "fields": [{"id": f, "title": FIELD_TITLES[f], "batch": f == tp["batch"]}
                       for f in tp["fields"]],
            "options": tp["options"],
        })
    return out


def holidays():
    """The holidays and their themes for the page (accent: what a motif's
    plate-colour accents are called, such as holly's berries, or None)."""
    return [{"id": h["id"], "title": h["title"],
             "themes": [{"id": t["id"], "title": t["title"], "shape": t["shape"],
                         "motif": t["motif"], "accent": TH.ACCENT_NAMES.get(t["motif"])}
                        for t in h["themes"]]} for h in TH.HOLIDAYS]


def hole_clear(tag):
    """True when every text part keeps clear of the holes (test helper)."""
    for role, region, hgt, what in tag.parts:
        for c in region:
            for x, y in c:
                for hole in tag.holes:
                    if math.hypot(x - hole.x, y - hole.y) < hole.radius_at(tag.thick, tag.thick):
                        return False
    return True
