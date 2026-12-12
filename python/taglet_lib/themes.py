# taglet: holiday themes. A theme is a plate shape for the gift tag
# and/or a raised decoration (a motif) printed like the text, on the top
# layers only, in its own colour when the printer has more than one.
#
# All artwork here is drawn in code for this plugin: simple shapes (circles,
# polar curves, hand-placed polygons). Nothing is copied from clip art or
# font symbols. Each motif keeps its parts at least about a tenth of its
# size wide, so a motif 10 mm or bigger has no feature under 1 mm for a
# 0.4 mm nozzle; parts of a motif never overlap.
#
# HOLIDAYS is the list the page shows: add a holiday (or a theme) by adding
# an entry. A theme: id, title, shape (SHAPES), motif (MOTIFS or None) and
# where the motif goes on the plain gift tag:
#   end    one motif at the tag's square end (the text moves over)
#   band   a row of small motifs along the top and bottom edges
#   shape  the shape's own decoration spot (a shaped plate)
# The door sign uses the motif in its corners.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import math

from .geom import area, bbox, circle, cw, dedupe

TAU = 2 * math.pi


# ---------- drawing helpers (unit coordinates, about -1..1) ----------

def _ccw(c):
    return c if area(c) > 0 else list(reversed(c))


def polar(fn, n=160, sx=1.0, sy=1.0, cx=0.0, cy=0.0, a0=math.pi / 2):
    pts = []
    for i in range(n):
        t = a0 + TAU * i / n
        r = fn(t)
        pts.append((cx + r * math.cos(t) * sx, cy + r * math.sin(t) * sy))
    return _ccw(pts)


def ell(cx, cy, rx, ry, n=48, rot=0.0):
    ca, sa = math.cos(rot), math.sin(rot)
    pts = []
    for i in range(n):
        t = TAU * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        pts.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return _ccw(pts)


def poly(pts):
    return _ccw([(float(x), float(y)) for x, y in pts])


def mirror(half):
    """A shape symmetric about x = 0 from its right half (top to bottom,
    x >= 0)."""
    pts = list(half) + [(-x, y) for x, y in reversed(half) if abs(x) > 1e-9]
    return poly(pts)


def star(cx, cy, ro, ri, n=5, rot=math.pi / 2, round_r=0.0):
    pts = []
    for i in range(2 * n):
        r = ro if i % 2 == 0 else ri
        t = rot + math.pi * i / n
        pts.append((cx + r * math.cos(t), cy + r * math.sin(t)))
    pts = _ccw(pts)
    if round_r > 0:
        pts = _round_any(pts, round_r)
    return pts


def _round_any(pts, r, step=0.35):
    """Round the convex corners of a counter-clockwise outline by radius r
    (less where the sides are short); concave corners stay sharp."""
    out = []
    n = len(pts)
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        cr = (p1[0] - p0[0]) * (p2[1] - p1[1]) - (p1[1] - p0[1]) * (p2[0] - p1[0])
        a = (p0[0] - p1[0], p0[1] - p1[1])
        b = (p2[0] - p1[0], p2[1] - p1[1])
        la, lb = math.hypot(*a), math.hypot(*b)
        if cr <= 0 or la < 1e-9 or lb < 1e-9:
            out.append(p1)
            continue
        ua, ub = (a[0] / la, a[1] / la), (b[0] / lb, b[1] / lb)
        theta = math.acos(max(-1.0, min(1.0, ua[0] * ub[0] + ua[1] * ub[1])))
        if theta < 1e-6 or theta > math.pi - 1e-3:
            out.append(p1)
            continue
        t = min(r / math.tan(theta / 2.0), la * 0.45, lb * 0.45)
        rr = t * math.tan(theta / 2.0)
        bis = (ua[0] + ub[0], ua[1] + ub[1])
        lbis = math.hypot(*bis)
        dc = rr / math.sin(theta / 2.0)
        c = (p1[0] + bis[0] / lbis * dc, p1[1] + bis[1] / lbis * dc)
        s_ = (p1[0] + ua[0] * t, p1[1] + ua[1] * t)
        e_ = (p1[0] + ub[0] * t, p1[1] + ub[1] * t)
        a0 = math.atan2(s_[1] - c[1], s_[0] - c[0])
        a1 = math.atan2(e_[1] - c[1], e_[0] - c[0])
        while a1 < a0:
            a1 += TAU
        k = max(2, int((a1 - a0) * rr / step) + 1)
        out.extend((c[0] + rr * math.cos(a0 + (a1 - a0) * j / k),
                    c[1] + rr * math.sin(a0 + (a1 - a0) * j / k)) for j in range(k + 1))
    return out


def heart_pts(cx=0.0, cy=0.0, s=1.0, n=80):
    pts = []
    for i in range(n):
        t = TAU * i / n
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x / 17.0 * s, cy + (y + 2.5) / 17.0 * s))
    return _ccw(pts)


def thick(path, w, n_cap=10):
    """A polyline drawn with a pen w wide (round ends) as one outline."""
    left, right = [], []
    m = len(path)
    for i in range(m):
        if i == 0:
            dx, dy = path[1][0] - path[0][0], path[1][1] - path[0][1]
        elif i == m - 1:
            dx, dy = path[-1][0] - path[-2][0], path[-1][1] - path[-2][1]
        else:
            dx, dy = path[i + 1][0] - path[i - 1][0], path[i + 1][1] - path[i - 1][1]
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * w / 2, dx / ln * w / 2
        left.append((path[i][0] + nx, path[i][1] + ny))
        right.append((path[i][0] - nx, path[i][1] - ny))

    def cap(p, a_from):
        return [(p[0] + w / 2 * math.cos(a_from + math.pi * k / n_cap),
                 p[1] + w / 2 * math.sin(a_from + math.pi * k / n_cap)) for k in range(1, n_cap)]
    a_end = math.atan2(left[-1][1] - path[-1][1], left[-1][0] - path[-1][0])
    a_start = math.atan2(right[0][1] - path[0][1], right[0][0] - path[0][0])
    pts = left + cap(path[-1], a_end) + list(reversed(right)) + cap(path[0], a_start)
    return _ccw(pts)


def arc(cx, cy, r, a0, a1, n=24):
    return [(cx + r * math.cos(a0 + (a1 - a0) * k / n), cy + r * math.sin(a0 + (a1 - a0) * k / n))
            for k in range(n + 1)]


def ring(cx, cy, ro, ri, n=64):
    return [_ccw(circle(cx, cy, ro, n=n)), cw(circle(cx, cy, ri, n=n))]


def rect(x0, y0, x1, y1):
    return poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


# ---------- motifs: name -> list of contours ----------

def m_star5():
    return [star(0, 0, 1.0, 0.48, 5, round_r=0.06)]


def m_star6():
    # the outline of two crossed triangles, with a hexagon window
    out = star(0, 0, 1.0, 0.58, 6, round_r=0.04)
    inner = cw([(0.34 * math.cos(math.pi / 2 + TAU * k / 6), 0.34 * math.sin(math.pi / 2 + TAU * k / 6))
                for k in range(6)])
    return [out, inner]


def m_starburst():
    return [polar(lambda t: 0.72 + 0.28 * (1 if int(round((t - math.pi / 2) / (TAU / 24))) % 2 == 0 else -0.3),
                  n=24)]


def m_snowflake():
    # six arms with a cross bar each, one outline
    pts = []
    for k in range(6):
        a = math.pi / 2 + TAU * k / 6
        ca, sa = math.cos(a), math.sin(a)
        # from the corner the arm shares with the one before (where their
        # edges meet), out and back; the next arm starts at the next corner
        arm = [(0.15 / math.tan(math.pi / 6), -0.15), (0.55, -0.15), (0.55, -0.27),
               (0.75, -0.27), (0.75, -0.15), (1.0, -0.15), (1.0, 0.15), (0.75, 0.15),
               (0.75, 0.27), (0.55, 0.27), (0.55, 0.15)]
        for x, y in arm:
            pts.append((x * ca - y * sa, x * sa + y * ca))
    return [poly(pts)]


def m_holly():
    def leaf(cx, cy, rot):
        pts = []
        n = 5
        for i in range(2 * n + 1):
            t = i / (2.0 * n)
            x = -0.62 + 1.24 * t
            w = 0.26 * math.sin(math.pi * t) + (0.07 if i % 2 else 0.0) * math.sin(math.pi * t)
            pts.append((x, w))
        for i in range(2 * n - 1, 0, -1):
            t = i / (2.0 * n)
            x = -0.62 + 1.24 * t
            w = 0.26 * math.sin(math.pi * t) + (0.07 if i % 2 else 0.0) * math.sin(math.pi * t)
            pts.append((x, -w))
        ca, sa = math.cos(rot), math.sin(rot)
        return poly([(cx + x * ca - y * sa, cy + x * sa + y * ca) for x, y in pts])
    return [leaf(-0.5, 0.25, math.radians(28)), leaf(0.5, 0.25, math.radians(152)),
            _ccw(circle(0.0, -0.32, 0.2, n=32)), _ccw(circle(-0.4, -0.62, 0.18, n=32)),
            _ccw(circle(0.4, -0.62, 0.18, n=32))]


def m_tree():
    return [mirror([(0, 1.0), (0.38, 0.45), (0.22, 0.45), (0.58, -0.05), (0.38, -0.05),
                    (0.8, -0.6), (0.14, -0.6), (0.14, -1.0)])]


def m_present():
    box_l = rect(-0.8, -0.95, -0.12, 0.35)
    box_r = rect(0.12, -0.95, 0.8, 0.35)
    bow_l = ell(-0.32, 0.62, 0.3, 0.17, rot=math.radians(20))
    bow_r = ell(0.32, 0.62, 0.3, 0.17, rot=math.radians(-20))
    return [box_l, box_r, bow_l, bow_r]


def m_cake():
    return [rect(-0.9, -1.0, 0.9, -0.42), rect(-0.65, -0.3, 0.65, 0.2),
            rect(-0.13, 0.3, 0.13, 0.62), ell(0, 0.84, 0.15, 0.17)]


def m_confetti():
    return [_ccw(circle(-0.6, 0.2, 0.28, n=28)), rect(-0.12, -0.55, 0.32, -0.12),
            _ccw(circle(0.62, 0.35, 0.3, n=28))]


def m_balloon():
    body = ell(0, 0.25, 0.55, 0.7, n=60)
    knot = poly([(-0.26, -0.98), (0.26, -0.98), (0.0, -0.56)])
    return [body, knot]


def m_menorah():
    # the base, the stem and the bar are one outline; nine candles and flames
    out = [poly([(-0.32, -1.0), (0.32, -1.0), (0.32, -0.82), (0.11, -0.82), (0.11, -0.6),
                 (0.98, -0.6), (0.98, -0.4), (-0.98, -0.4), (-0.98, -0.6), (-0.11, -0.6),
                 (-0.11, -0.82), (-0.32, -0.82)])]
    for k in range(9):
        x = -0.88 + 0.22 * k
        top = 0.3 if k == 4 else 0.1
        out.append(rect(x - 0.08, -0.32, x + 0.08, top))
        out.append(ell(x, top + 0.2, 0.085, 0.13, n=24))
    return out


def m_dreidel():
    return [mirror([(0, 1.0), (0.09, 1.0), (0.09, 0.62), (0.55, 0.62), (0.55, -0.35), (0.0, -1.0)])]


def m_candle():
    return [rect(-0.28, -1.0, 0.28, 0.3), mirror([(0, 1.0), (0.24, 0.62), (0.2, 0.45), (0.0, 0.4)])]


def m_heart():
    return [heart_pts(0, 0, 1.0)]


def m_hearts2():
    return [heart_pts(-0.42, 0.18, 0.62), heart_pts(0.46, -0.3, 0.5)]


def m_envelope():
    outer = rect(-1.0, -0.65, 1.0, 0.65)
    flap = cw(poly([(-0.78, 0.5), (0.78, 0.5), (0.0, -0.12)]))
    return [outer, flap]


def m_egg():
    egg = polar(lambda t: 1.0, n=72, sx=0.66, sy=0.95)
    egg = [(x * (1 - 0.12 * y), y) for x, y in egg]
    band = []
    zz = 7
    for i in range(zz + 1):
        x = -0.48 + 0.96 * i / zz
        band.append((x, 0.12 if i % 2 else -0.02))
    for i in range(zz, -1, -1):
        x = -0.48 + 0.96 * i / zz
        band.append((x, -0.16 if i % 2 else -0.3))
    return [_ccw(egg), cw(band)]


def m_bunny():
    head = _ccw(circle(0, -0.45, 0.5, n=60))
    ear_l = ell(-0.24, 0.45, 0.16, 0.46, rot=math.radians(8))
    ear_r = ell(0.24, 0.45, 0.16, 0.46, rot=math.radians(-8))
    return [head, ear_l, ear_r]


def m_flower5():
    return [polar(lambda t: 0.62 + 0.38 * abs(math.cos(2.5 * (t - math.pi / 2))), n=150),
            cw(circle(0, 0, 0.24, n=36))]


def m_carrot():
    return [mirror([(0, -1.0), (0.3, 0.5), (0.0, 0.55)]),
            ell(0, 0.82, 0.2, 0.2, n=32)]


def m_tulip():
    head = mirror([(0, 0.55), (0.18, 0.95), (0.45, 0.75), (0.42, 0.2), (0.0, 0.0)])
    stem = rect(-0.12, -1.0, 0.12, -0.08)
    leaf = ell(0.42, -0.5, 0.13, 0.32, rot=-0.6)
    return [head, stem, leaf]


def m_butterfly():
    # four wings and a body, apart from each other
    return [ell(-0.5, 0.32, 0.4, 0.3, rot=0.55), ell(0.5, 0.32, 0.4, 0.3, rot=-0.55),
            ell(-0.4, -0.42, 0.28, 0.22, rot=-0.5), ell(0.4, -0.42, 0.28, 0.22, rot=0.5),
            ell(0, -0.05, 0.08, 0.6, n=32)]


def m_tie():
    return [mirror([(0, 1.0), (0.22, 1.0), (0.13, 0.72), (0.32, -0.6), (0.0, -1.0)])]


def m_bowtie():
    return [poly([(-1.0, -0.6), (-0.22, -0.18), (-0.22, 0.18), (-1.0, 0.6)]),
            _ccw(circle(0, 0, 0.17, n=28)),
            poly([(1.0, -0.6), (1.0, 0.6), (0.22, 0.18), (0.22, -0.18)])]


def m_medal():
    out = ring(0, -0.3, 0.68, 0.32)
    out.append(thick([(-0.5, 1.0), (-0.2, 0.5)], 0.3))
    out.append(thick([(0.5, 1.0), (0.2, 0.5)], 0.3))
    return out


def m_bat():
    half = [(0, 0.35), (0.1, 0.55), (0.14, 0.3), (0.45, 0.45), (1.0, 0.25), (0.82, 0.0),
            (0.62, -0.05), (0.5, -0.3), (0.3, -0.12), (0.0, -0.4)]
    return [mirror(half)]


def m_ghost():
    top = arc(0, 0.25, 0.62, 0, math.pi, 24)
    bottom = [(-0.62, -0.9), (-0.42, -0.7), (-0.21, -0.9), (0.0, -0.7), (0.21, -0.9), (0.42, -0.7),
              (0.62, -0.9)]
    body = poly(top + bottom)
    return [body, cw(ell(-0.22, 0.25, 0.1, 0.16)), cw(ell(0.22, 0.25, 0.1, 0.16))]


def m_moon():
    a = arc(0, 0, 1.0, math.radians(60), math.radians(300), 40)
    b = arc(0.42, 0, 0.78, math.radians(255), math.radians(105), 40)
    pts = a + [(x, y) for x, y in b]
    return [poly(pts)]


def m_candycorn():
    return [poly([(-0.7, -1.0), (0.7, -1.0), (0.0, 1.0)])]


def m_rings():
    return ring(-0.5, 0, 0.48, 0.28) + ring(0.5, 0.05, 0.44, 0.25)


def m_bell():
    half = [(0, 1.0), (0.12, 0.95), (0.18, 0.75), (0.32, 0.6), (0.42, 0.1), (0.75, -0.55),
            (0.75, -0.7), (0.0, -0.7)]
    return [mirror(half), _ccw(circle(0, -0.86, 0.14, n=28))]


def m_diamond():
    out = poly([(-1.0, 0.35), (-0.55, 0.8), (0.55, 0.8), (1.0, 0.35), (0.0, -1.0)])
    win = cw(poly([(-0.5, 0.3), (0.5, 0.3), (0.0, -0.45)]))
    return [out, win]


def m_moonstar():
    moon = [(x * 0.8 - 0.2, y * 0.8) for x, y in m_moon()[0]]
    return [poly(moon), star(0.62, 0.45, 0.36, 0.16, 5)]


def m_footprint():
    out = []
    for sx, ox, oy in ((1, -0.5, -0.2), (-1, 0.5, 0.2)):
        out.append(ell(ox, oy - 0.25, 0.32, 0.55))
        for dx, dy, r in ((-0.2, 0.55, 0.16), (0.1, 0.62, 0.14), (0.36, 0.52, 0.13)):
            out.append(_ccw(circle(ox + dx * sx, oy + dy, r, n=24)))
    return out


def m_rattle():
    return ring(0.25, 0.35, 0.6, 0.32) + [thick([(-0.16, -0.1), (-0.75, -0.9)], 0.28)]


def m_onesie():
    return [mirror([(0, 0.85), (0.2, 0.85), (0.36, 1.0), (0.8, 0.6), (0.6, 0.35), (0.42, 0.45),
                    (0.42, -0.7), (0.15, -1.0), (0.0, -1.0)])]


def m_mortarboard():
    top = poly([(-1.0, 0.45), (0.0, 0.85), (1.0, 0.45), (0.0, 0.05)])
    base = poly([(-0.55, -0.15), (-0.55, -0.55), (0.55, -0.55), (0.55, -0.15), (0.0, -0.05)])
    tassel = thick([(0.8, 0.3), (0.84, -0.3)], 0.24)
    return [top, base, tassel]


def m_scroll():
    return [rect(-0.6, -0.42, 0.6, 0.42), ell(-0.85, 0, 0.17, 0.5), ell(0.85, 0, 0.17, 0.5)]


def m_book():
    return [poly([(-1.0, -0.6), (-0.06, -0.75), (-0.06, 0.65), (-1.0, 0.8)]),
            poly([(0.06, -0.75), (1.0, -0.6), (1.0, 0.8), (0.06, 0.65)])]


def m_leaf():
    half = []
    for i in range(8):
        t = i / 8.0
        y = 1.0 - 1.85 * t
        half.append((0.6 * math.sin(math.pi * t) ** 0.8 + (0.08 if i % 2 else 0) * math.sin(math.pi * t), y))
    half += [(0.13, -0.8), (0.13, -1.0), (0.0, -1.0)]
    return [mirror(half)]


def m_acorn():
    cap = poly(arc(0, 0.15, 0.72, 0, math.pi, 24))
    nut = mirror([(0.0, 0.05), (0.6, 0.05), (0.55, -0.4), (0.0, -1.0)])
    stem = rect(-0.13, 0.86, 0.13, 1.06)
    return [cap, nut, stem]


def m_turkey():
    fan = [_ccw(ell(0.85 * math.cos(a), 0.85 * math.sin(a) - 0.25, 0.16, 0.34,
                    rot=a - math.pi / 2)) for a in (math.radians(d) for d in (25, 60, 95, 130, 165))]
    body = _ccw(circle(0, -0.4, 0.45, n=48))
    return fan + [body]


def m_pumpkin():
    body = polar(lambda t: 0.8 * (0.88 + 0.12 * abs(math.cos(2.5 * (t - math.pi / 2)))), n=150,
                 sx=1.15, sy=0.9, cy=-0.15)
    return [body, rect(-0.14, 0.58, 0.14, 0.98)]


def m_cloud():
    return [polar(lambda t: 0.86 + 0.14 * abs(math.cos(3.5 * (t - math.pi / 2))), n=200,
                  sx=1.0, sy=0.7)]


MOTIFS = {
    "star5": m_star5, "star6": m_star6, "starburst": m_starburst, "snowflake": m_snowflake,
    "holly": m_holly, "tree": m_tree, "present": m_present, "cake": m_cake, "confetti": m_confetti,
    "balloon": m_balloon, "menorah": m_menorah, "dreidel": m_dreidel, "candle": m_candle,
    "heart": m_heart, "hearts2": m_hearts2, "envelope": m_envelope, "egg": m_egg, "bunny": m_bunny,
    "flower5": m_flower5, "carrot": m_carrot, "tulip": m_tulip, "butterfly": m_butterfly,
    "tie": m_tie, "bowtie": m_bowtie, "medal": m_medal, "bat": m_bat, "ghost": m_ghost,
    "moon": m_moon, "candycorn": m_candycorn, "rings": m_rings, "bell": m_bell,
    "diamond": m_diamond, "moonstar": m_moonstar, "footprint": m_footprint, "rattle": m_rattle,
    "onesie": m_onesie, "mortarboard": m_mortarboard, "scroll": m_scroll, "book": m_book,
    "leaf": m_leaf, "acorn": m_acorn, "turkey": m_turkey, "pumpkin": m_pumpkin,
    "cloud": m_cloud,
}

# the motif the door sign uses for a theme that is only a plate shape
SHAPE_MOTIF = {"tree": "tree", "star": "star5", "heart": "heart", "balloon": "balloon",
               "egg": "egg", "pumpkin": "pumpkin", "cloud": "cloud", "round": "starburst",
               "scallop": "flower5", "bauble": "snowflake"}


def door_motif(theme):
    if not theme:
        return None
    return theme.get("motif") or SHAPE_MOTIF.get(theme.get("shape"))

_motif_cache = {}


def motif(name):
    if name not in _motif_cache:
        _motif_cache[name] = [c for c in MOTIFS[name]() if len(c) >= 3]
    return _motif_cache[name]


# Parts of a motif in the plate's colour (contour indexes): printed one
# layer tall on the first raised layer, while the plate's filament is still
# in the nozzle, so they cost no colour change (holly's red berries)
ACCENTS = {"holly": (2, 3, 4)}
ACCENT_NAMES = {"holly": "berries"}


def fit_motif_parts(name, box):
    """(main, accent): the motif fitted to box, split into its own colour's
    contours and its plate-colour accents."""
    if name in SMALL and min(box[2] - box[0], box[3] - box[1]) < SMALL[name][1]:
        name = SMALL[name][0]
    cs = fit_motif(name, box)
    acc = set(ACCENTS.get(name, ()))
    return ([c for i, c in enumerate(cs) if i not in acc],
            [c for i, c in enumerate(cs) if i in acc])


# motifs with fine parts, and the simpler motif used below a size (mm)
SMALL = {"menorah": ("candle", 14.0)}


def fit_motif(name, box):
    """The motif scaled (aspect kept) and centred in box (x0, y0, x1, y1)."""
    if name in SMALL and min(box[2] - box[0], box[3] - box[1]) < SMALL[name][1]:
        name = SMALL[name][0]
    cs = motif(name)
    x0, y0, x1, y1 = bbox(cs)
    s = min((box[2] - box[0]) / (x1 - x0), (box[3] - box[1]) / (y1 - y0))
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    return [[(cx + (x - mx) * s, cy + (y - my) * s) for x, y in c] for c in cs]


# ---------- plate shapes for the gift tag ----------
# Each: (outline, hole (x, y, r) or None, text box, motif box or None[,
# border outline[, the decoration itself]]) for a square of side d. The border outline, when given,
# is the plate without its narrow bits (a balloon's knot, a pumpkin's
# stem): the raised border follows it, not them.

SHAPED_SIZES = {"s": 50.0, "m": 62.0, "l": 76.0}


def _box(d, f):
    return (f[0] * d, f[1] * d, f[2] * d, f[3] * d)


def s_round(d):
    r = d / 2.0
    return (_ccw(circle(r, r, r, tol=0.02)), (r, d - 6.0, 2.5), _box(d, (0.12, 0.22, 0.88, 0.6)),
            _box(d, (0.4, 0.62, 0.6, 0.78)))


def s_scallop(d):
    r = d / 2.0
    o = polar(lambda t: r * (0.94 + 0.06 * math.cos(14 * t)), n=280, cx=r, cy=r)
    return (o, (r, 0.94 * d - 6.8, 2.5), _box(d, (0.15, 0.24, 0.85, 0.6)), _box(d, (0.41, 0.58, 0.59, 0.72)))


def s_heart(d):
    pts = heart_pts(d / 2.0, d * 0.47, d * 0.52, n=160)
    tip = min(range(len(pts)), key=lambda i: pts[i][1])
    tx, ty = pts[tip]
    # one sharp corner at the tip (the curve's cusp), then round it
    pts = [p for i, p in enumerate(pts) if i == tip or math.hypot(p[0] - tx, p[1] - ty) > d * 0.1]
    o = _round_any(pts, d * 0.05)
    return (o, (d * 0.3, d * 0.74, 2.5), _box(d, (0.2, 0.36, 0.8, 0.62)), None)


def s_star(d):
    o = star(d / 2.0, d * 0.47, d * 0.53, d * 0.33, 5, round_r=d * 0.035)
    return (o, (d / 2.0, d * 0.82, 2.2), _box(d, (0.3, 0.33, 0.7, 0.58)), None)


def _seg_x(p, q, r, t):
    """Where segments pq and rt cross: (u along pq, v along rt) or None."""
    d1 = (q[0] - p[0], q[1] - p[1])
    d2 = (t[0] - r[0], t[1] - r[1])
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-12:
        return None
    u = ((r[0] - p[0]) * d2[1] - (r[1] - p[1]) * d2[0]) / den
    v = ((r[0] - p[0]) * d1[1] - (r[1] - p[1]) * d1[0]) / den
    if 0.0 <= u <= 1.0 and 0.0 <= v <= 1.0:
        return u, v
    return None


def _union_cap(a, b):
    """The outline of a and b together, for a cap b (a star) over one
    corner of a (the tree's tip): both counter-clockwise, a's outline
    going into b once and out of it once."""
    na, nb = len(a), len(b)
    hits = []
    for i in range(na):
        p, q = a[i], a[(i + 1) % na]
        for j in range(nb):
            r = _seg_x(p, q, b[j], b[(j + 1) % nb])
            if r is not None:
                hits.append((i, r[0], j, (p[0] + (q[0] - p[0]) * r[0], p[1] + (q[1] - p[1]) * r[0])))
    hits.sort()
    if len(hits) != 2:
        raise ValueError("the cap must cross the outline twice")
    (i1, _, j1, p1), (i2, _, j2, p2) = hits
    # a up to where it goes into b, round b to where a comes out, on along a
    out = list(a[:i1 + 1]) + [p1]
    j = (j1 + 1) % nb
    while True:
        out.append(b[j])
        if j == j2:
            break
        j = (j + 1) % nb
    out.append(p2)
    out += list(a[i2 + 1:])
    return dedupe(out)


TREE_STAR = (0.97, 0.16)     # the topper's middle (x d) and its outer radius (x d)


def s_tree(d):
    """A tree with a star on its tip: the star is part of the plate, the
    ribbon hole goes through its middle, and the raised star (the theme's
    decoration) has a window round the hole. The raised border follows
    the tree below the star."""
    half = [(0, 1.0), (0.24, 0.72), (0.15, 0.72), (0.36, 0.45), (0.25, 0.45), (0.48, 0.14),
            (0.1, 0.14), (0.1, 0.0)]
    tree = _round_any([(d / 2.0 + x * d, y * d) for x, y in mirror(half)], d * 0.025)
    cy, ro = TREE_STAR[0] * d, TREE_STAR[1] * d
    topper = star(d / 2.0, cy, ro, ro * 0.5, 5, round_r=d * 0.02)
    outline = _union_cap(tree, topper)
    # a 3 mm or bigger hole, its wall to the star's notches at least 1.5 mm
    hr = max(1.6, d * 0.032)
    # the border's tree: cut flat below the star
    cut = 0.84
    body = [(d / 2.0 + x * d, y * d) for x, y in _flat_top(half, cut)]
    border = _round_any(body, d * 0.025)
    k = 0.86
    mbox = (d / 2.0 - ro * k, cy - ro * k, d / 2.0 + ro * k, cy + ro * k)
    raised = [star(d / 2.0, cy, ro * k, ro * k * 0.5, 5, round_r=d * 0.015),
              cw(circle(d / 2.0, cy, hr + 0.6))]
    # the lines: To where the bottom tier narrows, From on its wide foot
    lines = (_box(d, (0.26, 0.31, 0.74, 0.43)), _box(d, (0.16, 0.165, 0.84, 0.285)))
    return (outline, (d / 2.0, cy, hr), lines, mbox, border, raised)


def _flat_top(half, cut):
    """The tree's outline (unit size, x about 0) cut flat at y = cut."""
    pts = mirror(half)
    out = []
    n = len(pts)
    for i in range(n):
        p, q = pts[i], pts[(i + 1) % n]
        if p[1] <= cut:
            out.append(p)
        if (p[1] - cut) * (q[1] - cut) < 0:
            t = (cut - p[1]) / (q[1] - p[1])
            out.append((p[0] + (q[0] - p[0]) * t, cut))
    return out


def s_bauble(d):
    r = d * 0.45
    cx, cy = d / 2.0, d * 0.45
    a0 = math.asin(0.12 * d / r)
    body = arc(cx, cy, r, math.pi / 2 + a0, math.pi / 2 - a0 + TAU, 120)
    top = cy + r * math.cos(a0)
    cap = [(cx + 0.12 * d, top), (cx + 0.12 * d, top + 0.08 * d), (cx - 0.12 * d, top + 0.08 * d),
           (cx - 0.12 * d, top)]
    o = _ccw(body + cap)
    return (o, (cx, top - 0.5, 2.3), _box(d, (0.12, 0.2, 0.88, 0.56)), _box(d, (0.4, 0.58, 0.6, 0.74)))


def s_balloon(d):
    cx = d / 2.0
    body = ell(cx, d * 0.56, d * 0.4, d * 0.44, n=120)
    pts = [p for p in body]
    bottom = min(range(len(pts)), key=lambda i: pts[i][1])
    knot = [(cx + 0.08 * d, d * 0.03), (cx - 0.08 * d, d * 0.03)]
    pts = pts[:bottom] + [(cx + 0.06 * d, d * 0.13)] + knot + [(cx - 0.06 * d, d * 0.13)] + pts[bottom + 1:]
    return (_ccw(pts), (cx, d * 0.88, 2.3), _box(d, (0.17, 0.38, 0.83, 0.7)), None, body)


def s_egg(d):
    pts = polar(lambda t: 1.0, n=160, sx=0.38 * d, sy=0.48 * d, cx=d / 2.0, cy=d / 2.0)
    pts = [(d / 2.0 + (x - d / 2.0) * (1 - 0.18 * (y - d / 2.0) / (0.48 * d)), y) for x, y in pts]
    return (_ccw(pts), (d / 2.0, d * 0.86, 2.2), _box(d, (0.2, 0.3, 0.8, 0.6)), None)


def s_pumpkin(d):
    r = d * 0.44
    cx, cy = d / 2.0, d * 0.45
    body = polar(lambda t: r * (0.9 + 0.1 * abs(math.cos(2.5 * (t - math.pi / 2)))), n=200,
                 sx=1.08, sy=0.92, cx=cx, cy=cy)
    top = max(range(len(body)), key=lambda i: body[i][1])
    ty = body[top][1]
    stem = [(cx + 0.06 * d, ty - 0.5), (cx + 0.09 * d, ty + 0.11 * d), (cx - 0.02 * d, ty + 0.11 * d),
            (cx - 0.06 * d, ty - 0.5)]
    pts = body[:top] + stem + body[top + 1:]
    return (_ccw(pts), (cx, d * 0.7, 2.3), _box(d, (0.14, 0.24, 0.86, 0.58)), None, body)


def s_cloud(d):
    cx, cy = d / 2.0, d / 2.0
    pts = polar(lambda t: 0.86 + 0.14 * abs(math.cos(3.5 * (t - math.pi / 2))), n=240,
                sx=0.5 * d, sy=0.36 * d, cx=cx, cy=cy)
    return (_ccw(pts), (cx, cy + 0.26 * d, 2.2), _box(d, (0.14, 0.3, 0.86, 0.6)), None)


SHAPES = {"tag": None, "round": s_round, "scallop": s_scallop, "heart": s_heart, "star": s_star,
          "tree": s_tree, "bauble": s_bauble, "balloon": s_balloon, "egg": s_egg,
          "pumpkin": s_pumpkin, "cloud": s_cloud}


# ---------- the holidays ----------

def _t(tid, title, shape="tag", motif=None, place="end"):
    return {"id": tid, "title": title, "shape": shape, "motif": motif,
            "place": place if motif else None}


HOLIDAYS = [
    {"id": "christmas", "title": "Christmas", "themes": [
        _t("tree", "Christmas tree", "tree", "star5", "shape"),
        _t("star", "Star", "star"),
        _t("bauble", "Bauble", "bauble", "snowflake", "shape"),
        _t("holly", "Holly", motif="holly"),
        _t("snowflakes", "Snowflake border", motif="snowflake", place="band")]},
    {"id": "birthday", "title": "Birthday", "themes": [
        _t("balloon", "Balloon", "balloon"),
        _t("present", "Present", motif="present"),
        _t("cake", "Cake", motif="cake"),
        _t("starburst", "Star burst", "round", "starburst", "shape"),
        _t("confetti", "Confetti", motif="confetti", place="band")]},
    {"id": "hanukkah", "title": "Hanukkah", "themes": [
        _t("star6", "Star of David", motif="star6"),
        _t("menorah", "Menorah", motif="menorah"),
        _t("dreidel", "Dreidel", motif="dreidel"),
        _t("gelt", "Gelt coin", "scallop", "star6", "shape"),
        _t("candles", "Candle border", motif="candle", place="band")]},
    {"id": "valentines", "title": "Valentine's Day", "themes": [
        _t("heart", "Heart", "heart"),
        _t("hearts", "Two hearts", motif="hearts2"),
        _t("letter", "Love letter", motif="envelope"),
        _t("round", "Round with heart", "scallop", "heart", "shape"),
        _t("border", "Heart border", motif="heart", place="band")]},
    {"id": "easter", "title": "Easter", "themes": [
        _t("egg", "Egg", "egg"),
        _t("painted", "Painted egg", motif="egg"),
        _t("bunny", "Bunny", motif="bunny"),
        _t("flower", "Flower", motif="flower5"),
        _t("carrots", "Carrot border", motif="carrot", place="band")]},
    {"id": "mothers", "title": "Mother's Day", "themes": [
        _t("flower", "Flower", "scallop", "flower5", "shape"),
        _t("tulip", "Tulip", motif="tulip"),
        _t("heart", "Heart", "heart"),
        _t("butterfly", "Butterfly", motif="butterfly"),
        _t("border", "Flower border", motif="flower5", place="band")]},
    {"id": "fathers", "title": "Father's Day", "themes": [
        _t("tie", "Tie", motif="tie"),
        _t("bowtie", "Bow tie", motif="bowtie"),
        _t("medal", "Medal", motif="medal"),
        _t("star", "Star", "star"),
        _t("stars", "Star border", motif="star5", place="band")]},
    {"id": "halloween", "title": "Halloween", "themes": [
        _t("pumpkin", "Pumpkin", "pumpkin"),
        _t("bat", "Bat", motif="bat"),
        _t("ghost", "Ghost", motif="ghost"),
        _t("moon", "Moon", "round", "moon", "shape"),
        _t("candycorn", "Candy corn border", motif="candycorn", place="band")]},
    {"id": "wedding", "title": "Wedding or anniversary", "themes": [
        _t("rings", "Rings", motif="rings"),
        _t("heart", "Heart", "heart"),
        _t("bell", "Bell", motif="bell"),
        _t("diamond", "Diamond", motif="diamond"),
        _t("border", "Heart border", motif="heart", place="band")]},
    {"id": "baby", "title": "Baby shower or new baby", "themes": [
        _t("cloud", "Cloud", "cloud"),
        _t("moonstar", "Moon and star", motif="moonstar"),
        _t("feet", "Footprints", motif="footprint"),
        _t("rattle", "Rattle", motif="rattle"),
        _t("onesie", "Baby clothes", motif="onesie")]},
    {"id": "graduation", "title": "Graduation", "themes": [
        _t("cap", "Cap", motif="mortarboard"),
        _t("diploma", "Diploma", motif="scroll"),
        _t("star", "Star", "star"),
        _t("book", "Book", motif="book"),
        _t("stars", "Star border", motif="star5", place="band")]},
    {"id": "thanksgiving", "title": "Thanksgiving", "themes": [
        _t("leaf", "Leaf", motif="leaf"),
        _t("acorn", "Acorn", motif="acorn"),
        _t("pumpkin", "Pumpkin", "pumpkin"),
        _t("turkey", "Turkey", motif="turkey"),
        _t("leaves", "Leaf border", motif="leaf", place="band")]},
]


def find(holiday, theme):
    """The theme dict, or None for no theme. KeyError for unknown ids."""
    if not holiday or not theme:
        return None
    for h in HOLIDAYS:
        if h["id"] == holiday:
            for t in h["themes"]:
                if t["id"] == theme:
                    return t
            raise KeyError("no theme %r for %s" % (theme, h["title"]))
    raise KeyError("no holiday %r" % holiday)


def all_themes():
    for h in HOLIDAYS:
        for t in h["themes"]:
            yield h, t
