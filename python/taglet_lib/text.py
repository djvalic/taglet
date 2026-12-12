# taglet: the bundled fonts and a line of text laid out in mm, fitted to
# a box. Fonts are read once per process.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import os

from .font import Font, FontError
from .geom import area, bbox, dedupe

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "fonts")

# id: (shown name, file, a word on its look)
FONTS = {
    "lilita": ("Lilita One", "LilitaOne-Regular.ttf", "bold and rounded"),
    "archivo": ("Archivo Black", "ArchivoBlack-Regular.ttf", "heavy, plain"),
    "patua": ("Patua One", "PatuaOne-Regular.ttf", "slab serif"),
    "sniglet": ("Sniglet", "Sniglet-ExtraBold.ttf", "soft and very heavy: for big letters"),
}
DEFAULT_FONT = "lilita"
TOL = 0.025          # mm: how close the flattened curves stay to the letter

_cache = {}


class TextError(ValueError):
    pass


def font(fid):
    if fid not in FONTS:
        raise TextError("unknown font %r" % fid)
    if fid not in _cache:
        path = os.path.join(FONT_DIR, FONTS[fid][1])
        try:
            with open(path, "rb") as f:
                _cache[fid] = Font(f.read(), FONTS[fid][0])
        except (OSError, FontError) as e:
            raise TextError("font %s can't be read: %s" % (FONTS[fid][0], e))
    return _cache[fid]


def missing_chars(fid, text):
    f = font(fid)
    return sorted({ch for ch in text if not ch.isspace() and not f.has(ch)})


def shape(fid, runs):
    """runs: [(text, relative size)] on one baseline. Returns (contours at
    1 mm per em for size 1.0, total advance) before fitting."""
    f = font(fid)
    em = float(f.units)
    out = []
    x = 0.0
    prev = None
    for text, rel in runs:
        for ch in text:
            gid = f.glyph_id(ch)
            if prev is not None and prev[1] == rel:
                x += f.kerning(prev[0], gid) / em * rel
            s = rel / em
            for c in f.outline(gid, TOL / s / 40.0):
                out.append([(x + px * s, py * s) for px, py in c])
            x += f.advance(gid) / em * rel
            prev = (gid, rel)
        prev = None
    return out, x


_STROKE = {}


def stroke_ratio(fid):
    """The font's stroke width as a share of its capital height, measured
    on a lower case l (area over height)."""
    if fid not in _STROKE:
        f = font(fid)
        cap = (f.cap_height or f.units * 0.7) / float(f.units)
        contours, adv = shape(fid, [("l", 1.0)])
        a = abs(sum(area(c) for c in contours))
        b = bbox(contours)
        _STROKE[fid] = a / max(b[3] - b[1], 1e-6) / cap if contours else 0.25
    return _STROKE[fid]


_GAP = {}


def gap_ratio(fid):
    """The font's narrowest gap between strokes as a share of its capital
    height, measured between the legs of a lower case n (half way up, clear
    of serifs). A heavy rounded font has very little (Sniglet ExtraBold:
    about 0.03), so its gaps close up at small sizes."""
    if fid not in _GAP:
        from .geom import Scan
        f = font(fid)
        cap = (f.cap_height or f.units * 0.7) / float(f.units)
        contours, adv = shape(fid, [("n", 1.0)])
        b = bbox(contours)
        sc = Scan(contours)
        gaps = []
        for fr in (0.3, 0.35, 0.4, 0.45):
            iv = sc.intervals(b[1] + (b[3] - b[1]) * fr)
            if len(iv) > 1:
                gaps.append(iv[1][0] - iv[0][1])
        _GAP[fid] = min(gaps) / cap if gaps else 0.2
    return _GAP[fid]


def fit(fid, runs, box, min_ref=None):
    """The runs laid out and scaled to fit box (x0, y0, x1, y1) mm, centred
    in it. min_ref: never taller than the box allows for text this tall
    (em fraction): a short name gets the height of capitals, not more.
    Returns (region, info) with info: scale (mm per em), cap (capital
    height, mm), ink (bbox)."""
    f = font(fid)
    cap = (f.cap_height or f.units * 0.7) / float(f.units)
    contours, adv = shape(fid, runs)
    if not contours:
        return [], {"scale": 0.0, "cap": 0.0, "ink": None}
    x0, y0, x1, y1 = bbox(contours)
    w, h = x1 - x0, y1 - y0
    ref_h = max(h, cap if min_ref is None else min_ref)
    bw, bh = box[2] - box[0], box[3] - box[1]
    s = min(bw / w, bh / ref_h)
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    # centre the ink, but keep capitals and lower case on the same line
    # across names: centre on the line's own ink
    ox = cx - (x0 + x1) / 2.0 * s
    oy = cy - (y0 + y1) / 2.0 * s
    region = [dedupe([(ox + x * s, oy + y * s) for x, y in c]) for c in contours]
    region = [c for c in region if len(c) >= 3]
    return region, {"scale": s, "cap": cap * s, "ink": bbox(region)}


def fit_scaled(fid, runs, box, s):
    """The runs at a given scale (mm per em), centred in box."""
    contours, adv = shape(fid, runs)
    if not contours:
        return [], {"scale": 0.0, "cap": 0.0, "ink": None}
    f = font(fid)
    cap = (f.cap_height or f.units * 0.7) / float(f.units)
    x0, y0, x1, y1 = bbox(contours)
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    ox = cx - (x0 + x1) / 2.0 * s
    oy = cy - (y0 + y1) / 2.0 * s
    region = [dedupe([(ox + x * s, oy + y * s) for x, y in c]) for c in contours]
    region = [c for c in region if len(c) >= 3]
    return region, {"scale": s, "cap": cap * s, "ink": bbox(region)}
