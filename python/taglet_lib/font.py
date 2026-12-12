# taglet: a small TrueType reader. Enough of the format to lay out a
# line of text: the character map, glyph outlines (simple and composite
# glyphs, quadratic curves), advance widths and pair kerning (GPOS 'kern'
# pair adjustment, else the old 'kern' table). Plain Python, no libraries:
# the printer has none and the builder's tests run without them.
#
# Outlines come out as closed polylines in font units, the curves flattened
# to a tolerance, every contour turned so the filled side is on its left
# (outer contours counter-clockwise, y up). Filling uses the non-zero rule.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import math
import struct


class FontError(ValueError):
    pass


def _u16(d, o):
    return struct.unpack_from(">H", d, o)[0]


def _i16(d, o):
    return struct.unpack_from(">h", d, o)[0]


def _u32(d, o):
    return struct.unpack_from(">I", d, o)[0]


class Font:
    def __init__(self, data, name=""):
        self.data = data
        self.name = name
        if len(data) < 12 or _u32(data, 0) not in (0x00010000, 0x74727565):
            raise FontError("%s: not a TrueType font" % name)
        self.tables = {}
        for i in range(_u16(data, 4)):
            o = 12 + 16 * i
            tag = data[o:o + 4].decode("latin-1")
            self.tables[tag] = (_u32(data, o + 8), _u32(data, o + 12))
        for t in ("head", "maxp", "hhea", "hmtx", "loca", "glyf", "cmap"):
            if t not in self.tables:
                raise FontError("%s: no %s table (only TrueType outlines are read)" % (name, t))
        head = self.tables["head"][0]
        self.units = _u16(data, head + 18)
        self.loca_long = _i16(data, head + 50) == 1
        self.num_glyphs = _u16(data, self.tables["maxp"][0] + 4)
        hhea = self.tables["hhea"][0]
        self.ascender = _i16(data, hhea + 4)
        self.descender = _i16(data, hhea + 6)
        self.n_hmetrics = _u16(data, hhea + 34)
        self.cap_height = None
        if "OS/2" in self.tables:
            o, ln = self.tables["OS/2"]
            if ln >= 90 and _u16(data, o) >= 2:
                self.cap_height = _i16(data, o + 88) or None
        self.cmap = self._read_cmap()
        self._outlines = {}
        self._kern = None
        self._turn = None

    # ---------- character map ----------
    def _read_cmap(self):
        d = self.data
        base = self.tables["cmap"][0]
        best = None
        for i in range(_u16(d, base + 2)):
            o = base + 4 + 8 * i
            pid, eid, off = _u16(d, o), _u16(d, o + 2), _u32(d, o + 4)
            fmt = _u16(d, base + off)
            rank = {(3, 10): 0, (0, 4): 1, (3, 1): 2, (0, 3): 3}.get((pid, eid), 9)
            if fmt in (4, 12) and (best is None or rank < best[0]):
                best = (rank, base + off, fmt)
        if best is None:
            raise FontError("%s: no Unicode character map" % self.name)
        _, o, fmt = best
        out = {}
        if fmt == 4:
            segs = _u16(d, o + 6) // 2
            ends = o + 14
            starts = ends + 2 * segs + 2
            deltas = starts + 2 * segs
            ranges = deltas + 2 * segs
            for s in range(segs):
                end, start = _u16(d, ends + 2 * s), _u16(d, starts + 2 * s)
                delta, ro = _i16(d, deltas + 2 * s), _u16(d, ranges + 2 * s)
                for c in range(start, end + 1):
                    if c == 0xFFFF:
                        continue
                    if ro == 0:
                        g = (c + delta) & 0xFFFF
                    else:
                        p = ranges + 2 * s + ro + 2 * (c - start)
                        g = _u16(d, p)
                        if g:
                            g = (g + delta) & 0xFFFF
                    if g:
                        out[c] = g
        else:
            for i in range(_u32(d, o + 12)):
                p = o + 16 + 12 * i
                start, end, g0 = _u32(d, p), _u32(d, p + 4), _u32(d, p + 8)
                for c in range(start, min(end, start + 0x10000) + 1):
                    out[c] = g0 + c - start
        return out

    def glyph_id(self, ch):
        return self.cmap.get(ord(ch), 0)

    def has(self, ch):
        return ord(ch) in self.cmap

    def advance(self, gid):
        hm = self.tables["hmtx"][0]
        i = min(gid, self.n_hmetrics - 1)
        return _u16(self.data, hm + 4 * i)

    # ---------- outlines ----------
    def _glyf_range(self, gid):
        lo = self.tables["loca"][0]
        if self.loca_long:
            a, b = _u32(self.data, lo + 4 * gid), _u32(self.data, lo + 4 * gid + 4)
        else:
            a, b = 2 * _u16(self.data, lo + 2 * gid), 2 * _u16(self.data, lo + 2 * gid + 2)
        g = self.tables["glyf"][0]
        return g + a, b - a

    def _points(self, gid, depth=0):
        """[contour: [(x, y, on_curve)]] in font units."""
        if gid >= self.num_glyphs or depth > 8:
            return []
        o, ln = self._glyf_range(gid)
        if ln <= 0:
            return []
        d = self.data
        nc = _i16(d, o)
        if nc >= 0:
            ends = [_u16(d, o + 10 + 2 * i) for i in range(nc)]
            n = ends[-1] + 1 if ends else 0
            p = o + 10 + 2 * nc
            p += 2 + _u16(d, p)
            flags = []
            while len(flags) < n:
                f = d[p]
                p += 1
                flags.append(f)
                if f & 8:
                    r = d[p]
                    p += 1
                    flags.extend([f] * r)
            flags = flags[:n]
            xs, ys = [], []
            for coords, short, same in ((xs, 2, 16), (ys, 4, 32)):
                v = 0
                for f in flags:
                    if f & short:
                        dv = d[p]
                        p += 1
                        v += dv if f & same else -dv
                    elif not f & same:
                        v += _i16(d, p)
                        p += 2
                    coords.append(v)
            out, start = [], 0
            for e in ends:
                out.append([(xs[i], ys[i], bool(flags[i] & 1)) for i in range(start, e + 1)])
                start = e + 1
            return out
        # composite: parts placed with an offset and optional scale
        out = []
        p = o + 10
        while True:
            flags, sub = _u16(d, p), _u16(d, p + 2)
            p += 4
            if flags & 1:
                a1, a2 = _i16(d, p), _i16(d, p + 2)
                p += 4
            else:
                a1, a2 = struct.unpack_from(">bb", d, p)
                p += 2
            xx, xy, yx, yy = 1.0, 0.0, 0.0, 1.0
            if flags & 8:
                xx = yy = _i16(d, p) / 16384.0
                p += 2
            elif flags & 0x40:
                xx, yy = _i16(d, p) / 16384.0, _i16(d, p + 2) / 16384.0
                p += 4
            elif flags & 0x80:
                xx, xy, yx, yy = [_i16(d, p + 2 * k) / 16384.0 for k in range(4)]
                p += 8
            dx, dy = (a1, a2) if flags & 2 else (0, 0)   # point matching: not used by these fonts
            for c in self._points(sub, depth + 1):
                out.append([(x * xx + y * yx + dx, x * xy + y * yy + dy, on) for x, y, on in c])
            if not flags & 0x20:
                break
        return out

    def outline(self, gid, tol):
        """Closed polylines in font units for glyph gid, curves flattened
        to tol font units; filled side on the left (non-zero rule)."""
        key = (gid, round(tol, 3))
        if key in self._outlines:
            return self._outlines[key]
        contours = []
        for c in self._points(gid):
            poly = _flatten(c, tol)
            if len(poly) >= 3:
                contours.append(poly)
        if self._turn_all():
            contours = [list(reversed(c)) for c in contours]
        self._outlines[key] = contours
        return contours

    def _turn_all(self):
        """TrueType draws outer contours clockwise: turn every contour
        when this font does (read once from a few plain letters)."""
        if self._turn is None:
            votes = 0
            for ch in "OoHIl":
                if not self.has(ch):
                    continue
                cs = [_flatten(c, self.units / 100.0) for c in self._points(self.glyph_id(ch))]
                cs = [c for c in cs if len(c) >= 3]
                if cs:
                    big = max(cs, key=lambda c: abs(_area(c)))
                    votes += 1 if _area(big) < 0 else -1
            self._turn = votes > 0
        return self._turn

    # ---------- kerning ----------
    def kerning(self, left, right):
        if self._kern is None:
            self._kern = _Kern(self)
        return self._kern.get(left, right)


def _area(pts):
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i][0], pts[i][1]
        x1, y1 = pts[(i + 1) % n][0], pts[(i + 1) % n][1]
        a += x0 * y1 - x1 * y0
    return a / 2.0


def _flatten(points, tol):
    """TrueType on/off curve points to a polyline (quadratic Beziers
    split until they stay within tol)."""
    n = len(points)
    if n == 0:
        return []
    # start on an on-curve point (or the midpoint of two off-curve ones)
    start = next((i for i in range(n) if points[i][2]), None)
    if start is None:
        a, b = points[0], points[1 % n]
        pts = [((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0, True)] + list(points[1:]) + [points[0]]
    else:
        pts = list(points[start:]) + list(points[:start])
    out = [(float(pts[0][0]), float(pts[0][1]))]
    cur = out[0]
    ctrl = None
    seq = pts[1:] + [pts[0]]
    for x, y, on in seq:
        if on:
            if ctrl is None:
                out.append((float(x), float(y)))
            else:
                _quad(out, cur, ctrl, (x, y), tol)
                ctrl = None
            cur = (float(x), float(y))
        else:
            if ctrl is not None:
                mid = ((ctrl[0] + x) / 2.0, (ctrl[1] + y) / 2.0)
                _quad(out, cur, ctrl, mid, tol)
                cur = mid
            ctrl = (x, y)
    if ctrl is not None:
        _quad(out, cur, ctrl, out[0], tol)
    if len(out) > 1 and out[-1] == out[0]:
        out.pop()
    # drop repeats
    clean = []
    for p in out:
        if not clean or abs(p[0] - clean[-1][0]) > 1e-9 or abs(p[1] - clean[-1][1]) > 1e-9:
            clean.append(p)
    return clean


def _quad(out, p0, p1, p2, tol):
    dx = p0[0] - 2 * p1[0] + p2[0]
    dy = p0[1] - 2 * p1[1] + p2[1]
    dev = math.hypot(dx, dy) / 4.0
    n = max(1, int(math.ceil(math.sqrt(dev / max(tol, 1e-6)))))
    n = min(n, 32)
    for i in range(1, n + 1):
        t = i / float(n)
        u = 1 - t
        out.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                    u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))


class _Kern:
    """Pair kerning: GPOS lookups of the 'kern' feature (pair adjustment,
    formats 1 and 2, also through extension lookups), else the old 'kern'
    table (format 0). Only the first glyph's X advance is used."""

    def __init__(self, font):
        self.d = font.data
        self.subtables = []
        self.pairs = {}
        try:
            if "GPOS" in font.tables:
                self._gpos(font.tables["GPOS"][0])
            if not self.subtables and "kern" in font.tables:
                self._kern(font.tables["kern"][0])
        except (struct.error, IndexError):
            self.subtables = []
        self.cache = {}

    def _gpos(self, base):
        d = self.d
        feats, lookups = base + _u16(d, base + 6), base + _u16(d, base + 8)
        idx = []
        for i in range(_u16(d, feats)):
            rec = feats + 2 + 6 * i
            if d[rec:rec + 4] == b"kern":
                f = feats + _u16(d, rec + 4)
                for k in range(_u16(d, f + 2)):
                    li = _u16(d, f + 4 + 2 * k)
                    if li not in idx:
                        idx.append(li)
        for li in sorted(idx):
            lk = lookups + _u16(d, lookups + 2 + 2 * li)
            ltype = _u16(d, lk)
            for s in range(_u16(d, lk + 4)):
                st = lk + _u16(d, lk + 6 + 2 * s)
                t = ltype
                if t == 9:
                    t = _u16(d, st + 2)
                    st = st + _u32(d, st + 4)
                if t == 2:
                    self.subtables.append(st)

    def _kern(self, base):
        d = self.d
        p = base + 4
        for _ in range(_u16(d, base + 2)):
            ln, cov = _u16(d, p + 2), _u16(d, p + 4)
            if cov >> 8 == 0 and cov & 1:
                n = _u16(d, p + 6)
                for i in range(n):
                    q = p + 14 + 6 * i
                    self.pairs[(_u16(d, q), _u16(d, q + 2))] = _i16(d, q + 4)
            p += ln

    def _coverage(self, o, gid):
        d = self.d
        fmt = _u16(d, o)
        if fmt == 1:
            n = _u16(d, o + 2)
            lo, hi = 0, n - 1
            while lo <= hi:
                mid = (lo + hi) // 2
                g = _u16(d, o + 4 + 2 * mid)
                if g == gid:
                    return mid
                if g < gid:
                    lo = mid + 1
                else:
                    hi = mid - 1
            return -1
        if fmt == 2:
            for i in range(_u16(d, o + 2)):
                r = o + 4 + 6 * i
                s, e, si = _u16(d, r), _u16(d, r + 2), _u16(d, r + 4)
                if s <= gid <= e:
                    return si + gid - s
        return -1

    def _classdef(self, o, gid):
        d = self.d
        fmt = _u16(d, o)
        if fmt == 1:
            start, n = _u16(d, o + 2), _u16(d, o + 4)
            if start <= gid < start + n:
                return _u16(d, o + 6 + 2 * (gid - start))
        elif fmt == 2:
            for i in range(_u16(d, o + 2)):
                r = o + 4 + 6 * i
                if _u16(d, r) <= gid <= _u16(d, r + 2):
                    return _u16(d, r + 4)
        return 0

    @staticmethod
    def _vsize(vf):
        return 2 * bin(vf & 0xFF).count("1")

    @staticmethod
    def _xadv(d, o, vf):
        if not vf & 4:
            return 0
        return _i16(d, o + 2 * bin(vf & 3).count("1"))

    def get(self, a, b):
        key = (a, b)
        if key in self.cache:
            return self.cache[key]
        v = self.pairs.get(key, 0) if not self.subtables else self._lookup(a, b)
        self.cache[key] = v
        return v

    def _lookup(self, a, b):
        d = self.d
        for st in self.subtables:
            fmt = _u16(d, st)
            cov = self._coverage(st + _u16(d, st + 2), a)
            if cov < 0:
                continue
            vf1, vf2 = _u16(d, st + 4), _u16(d, st + 6)
            s1, s2 = self._vsize(vf1), self._vsize(vf2)
            if fmt == 1:
                if cov >= _u16(d, st + 8):
                    continue
                ps = st + _u16(d, st + 10 + 2 * cov)
                rec = 2 + s1 + s2
                lo, hi = 0, _u16(d, ps) - 1
                while lo <= hi:
                    mid = (lo + hi) // 2
                    r = ps + 2 + rec * mid
                    g = _u16(d, r)
                    if g == b:
                        return self._xadv(d, r + 2, vf1)
                    if g < b:
                        lo = mid + 1
                    else:
                        hi = mid - 1
            elif fmt == 2:
                c1 = self._classdef(st + _u16(d, st + 8), a)
                c2 = self._classdef(st + _u16(d, st + 10), b)
                n1, n2 = _u16(d, st + 12), _u16(d, st + 14)
                if c1 < n1 and c2 < n2:
                    r = st + 16 + (c1 * n2 + c2) * (s1 + s2)
                    return self._xadv(d, r, vf1)
                return 0
        return 0
