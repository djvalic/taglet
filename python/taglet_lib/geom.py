# taglet: flat geometry. A region is a list of closed contours (lists of
# (x, y) in mm) filled by the non-zero rule, every contour with the filled
# side on its left: outer contours counter-clockwise, holes clockwise.
#
# What the slicer needs from it: a contour moved inwards (perimeters), and
# the region cut along parallel lines (fill), optionally shrunk by a disk
# (the fill keeps clear of the perimeters). Both work for any outline,
# letters included, without a general polygon clipper.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import math

EPS = 1e-9


# ---------- contours ----------

def area(c):
    a = 0.0
    n = len(c)
    for i in range(n):
        x0, y0 = c[i]
        x1, y1 = c[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return a / 2.0


def region_area(region):
    return sum(area(c) for c in region)


def bbox(region):
    xs = [p[0] for c in region for p in c]
    ys = [p[1] for c in region for p in c]
    if not xs:
        return (0.0, 0.0, 0.0, 0.0)
    return (min(xs), min(ys), max(xs), max(ys))


def ccw(c):
    return c if area(c) >= 0 else list(reversed(c))


def cw(c):
    return c if area(c) <= 0 else list(reversed(c))


def move(region, dx, dy):
    return [[(x + dx, y + dy) for x, y in c] for c in region]


def scale(region, s, ox=0.0, oy=0.0):
    return [[(ox + x * s, oy + y * s) for x, y in c] for c in region]


def rotate_pts(c, ang):
    ca, sa = math.cos(ang), math.sin(ang)
    return [(x * ca - y * sa, x * sa + y * ca) for x, y in c]


def segments_for(r, tol=0.02):
    """Sides of a circle of radius r so it stays within tol of round."""
    if r <= tol:
        return 8
    n = int(math.ceil(math.pi / math.acos(max(-1.0, 1 - tol / r))))
    return max(12, min(n, 180))


def circle(cx, cy, r, n=None, tol=0.02):
    n = n or segments_for(r, tol)
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def round_polygon(pts, r, tol=0.02):
    """A convex counter-clockwise polygon with every corner rounded by
    radius r (clamped so the arcs fit the sides)."""
    n = len(pts)
    out = []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        a = (p0[0] - p1[0], p0[1] - p1[1])
        b = (p2[0] - p1[0], p2[1] - p1[1])
        la, lb = math.hypot(*a), math.hypot(*b)
        ua, ub = (a[0] / la, a[1] / la), (b[0] / lb, b[1] / lb)
        cosang = max(-1.0, min(1.0, ua[0] * ub[0] + ua[1] * ub[1]))
        theta = math.acos(cosang)             # inner angle
        if r <= 0 or theta < 1e-6 or theta > math.pi - 1e-6:
            out.append(p1)
            continue
        t = r / math.tan(theta / 2.0)
        t_max = min(la, lb) / 2.0
        rr = r
        if t > t_max:
            t = t_max
            rr = t * math.tan(theta / 2.0)
        s = (p1[0] + ua[0] * t, p1[1] + ua[1] * t)
        e = (p1[0] + ub[0] * t, p1[1] + ub[1] * t)
        bis = (ua[0] + ub[0], ua[1] + ub[1])
        lbis = math.hypot(*bis)
        dc = rr / math.sin(theta / 2.0)
        c = (p1[0] + bis[0] / lbis * dc, p1[1] + bis[1] / lbis * dc)
        a0 = math.atan2(s[1] - c[1], s[0] - c[0])
        a1 = math.atan2(e[1] - c[1], e[0] - c[0])
        while a1 < a0:
            a1 += 2 * math.pi
        if a1 - a0 > math.pi:
            a1 -= 2 * math.pi
        steps = max(2, int(math.ceil(abs(a1 - a0) / (2 * math.pi) * segments_for(rr, tol))))
        for k in range(steps + 1):
            ang = a0 + (a1 - a0) * k / steps
            out.append((c[0] + rr * math.cos(ang), c[1] + rr * math.sin(ang)))
    return dedupe(out)


def rounded_rect(x0, y0, x1, y1, r, tol=0.02):
    return round_polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], r, tol)


def dedupe(c, eps=1e-6):
    out = []
    for p in c:
        if not out or abs(p[0] - out[-1][0]) > eps or abs(p[1] - out[-1][1]) > eps:
            out.append(p)
    while len(out) > 1 and abs(out[0][0] - out[-1][0]) <= eps and abs(out[0][1] - out[-1][1]) <= eps:
        out.pop()
    return out


def simplify(c, eps=0.005):
    """Drop points that lie (within eps mm) on the line through their
    neighbours."""
    c = dedupe(c)
    changed = True
    while changed and len(c) > 3:
        changed = False
        out = []
        n = len(c)
        i = 0
        while i < n:
            p0, p1, p2 = out[-1] if out else c[-1], c[i], c[(i + 1) % n]
            dx, dy = p2[0] - p0[0], p2[1] - p0[1]
            ln = math.hypot(dx, dy)
            if ln > EPS and abs((p1[0] - p0[0]) * dy - (p1[1] - p0[1]) * dx) / ln < eps \
                    and (p1[0] - p0[0]) * dx + (p1[1] - p0[1]) * dy > 0 \
                    and (p2[0] - p1[0]) * dx + (p2[1] - p1[1]) * dy > 0 and n - (i - len(out)) > 3:
                changed = True
                i += 1
                continue
            out.append(p1)
            i += 1
        c = out
    return c


def point_in_region(region, x, y):
    w = 0
    for c in region:
        n = len(c)
        for i in range(n):
            x0, y0 = c[i]
            x1, y1 = c[(i + 1) % n]
            if y0 <= y < y1 or y1 <= y < y0:
                xc = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
                if xc > x:
                    w += 1 if y1 > y0 else -1
    return w != 0


# ---------- moving a contour inwards ----------

def _line_x(p, d, q, e):
    """Intersection of lines p + t d and q + s e (None when parallel)."""
    den = d[0] * e[1] - d[1] * e[0]
    if abs(den) < 1e-12:
        return None
    t = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / den
    return (p[0] + t * d[0], p[1] + t * d[1])


def offset_contour(c, dist):
    """The contour moved dist mm to its left (into the filled side: inwards
    for an outer contour, outwards into the material for a hole). Sides
    that a large dist turns round (thin parts) are dropped as the sides
    next to them meet; None when nothing is left."""
    c = dedupe(c)
    if len(c) < 3:
        return None
    n = len(c)
    # each side: (point on the moved line, direction, original direction)
    sides = []
    for i in range(n):
        p, q = c[i], c[(i + 1) % n]
        dx, dy = q[0] - p[0], q[1] - p[1]
        ln = math.hypot(dx, dy)
        if ln < 1e-9:
            continue
        ux, uy = dx / ln, dy / ln
        sides.append(((p[0] - uy * dist, p[1] + ux * dist), (ux, uy)))
    limit = 6.0 * abs(dist) + 1e-6
    orig_area = area(c)
    for _ in range(len(sides) + 1):
        m = len(sides)
        if m < 3:
            return None
        pts = []
        for i in range(m):
            (pa, da), (pb, db) = sides[i - 1], sides[i]
            x = _line_x(pa, da, pb, db)
            if x is None or math.hypot(x[0] - pb[0], x[1] - pb[1]) > limit:
                x = pb
            pts.append(x)
        # a side whose moved piece points backwards has vanished
        bad = []
        for i in range(m):
            a, b = pts[i], pts[(i + 1) % m]
            d = sides[i][1]
            if (b[0] - a[0]) * d[0] + (b[1] - a[1]) * d[1] < -1e-9:
                bad.append(i)
        if not bad:
            break
        drop = set(bad[::2]) if len(bad) > 1 else set(bad)
        sides = [s for i, s in enumerate(sides) if i not in drop]
    else:
        return None
    pts = dedupe(pts)
    if len(pts) < 3:
        return None
    a = area(pts)
    if a * orig_area <= 0 or abs(a) < 1e-4:
        return None
    return pts


def offset_region(region, dist):
    out = []
    for c in region:
        o = offset_contour(c, dist)
        if o is not None:
            out.append(o)
    return out


# ---------- cutting along lines ----------

class Scan:
    """The region's sides, rotated by -angle so fill lines at that angle
    run along X, kept in Y buckets for quick lookups."""

    BUCKET = 1.0

    def __init__(self, region, angle=0.0):
        self.angle = angle
        ca, sa = math.cos(-angle), math.sin(-angle)
        self.edges = []
        buckets = {}
        ymin, ymax = float("inf"), float("-inf")
        for c in region:
            n = len(c)
            rc = [(x * ca - y * sa, x * sa + y * ca) for x, y in c]
            for i in range(n):
                x0, y0 = rc[i]
                x1, y1 = rc[(i + 1) % n]
                if abs(y1 - y0) < 1e-12:
                    continue
                w = 1 if y1 > y0 else -1
                lo, hi = (y0, y1) if y0 < y1 else (y1, y0)
                e = (y0, y1, x0, (x1 - x0) / (y1 - y0), w, lo, hi)
                k = len(self.edges)
                self.edges.append(e)
                for b in range(int(math.floor(lo / self.BUCKET)), int(math.floor(hi / self.BUCKET)) + 1):
                    buckets.setdefault(b, []).append(k)
                ymin, ymax = min(ymin, lo), max(ymax, hi)
        self.buckets = buckets
        self.ymin, self.ymax = ymin, ymax

    def intervals(self, y):
        """[(x0, x1)] inside the region on the line at y (rotated frame)."""
        idx = self.buckets.get(int(math.floor(y / self.BUCKET)))
        if not idx:
            return []
        xs = []
        for k in idx:
            y0, y1, x0, slope, w, lo, hi = self.edges[k]
            if lo <= y < hi:
                xs.append((x0 + (y - y0) * slope, w))
        if not xs:
            return []
        xs.sort()
        out = []
        wind = 0
        start = None
        for x, w in xs:
            before = wind
            wind += w
            if before == 0 and wind != 0:
                start = x
            elif before != 0 and wind == 0:
                if x - start > 1e-9:
                    if out and start - out[-1][1] < 1e-9:
                        out[-1] = (out[-1][0], x)
                    else:
                        out.append((start, x))
        return out

    def eroded(self, y, r, samples=None):
        """Intervals at y of the region shrunk by a disk of radius r."""
        if r <= 1e-9:
            return self.intervals(y)
        k = samples or max(5, min(13, int(math.ceil(2 * r / 0.08)) | 1))
        cur = None
        for i in range(k):
            dy = -r + 2 * r * i / (k - 1)
            half = math.sqrt(max(0.0, r * r - dy * dy))
            iv = [(a + half, b - half) for a, b in self.intervals(y + dy) if b - a > 2 * half]
            cur = iv if cur is None else intersect(cur, iv)
            if not cur:
                return []
        return cur

    def dilated(self, y, r, samples=None):
        """Intervals at y of the region grown by a disk of radius r."""
        if r <= 1e-9:
            return self.intervals(y)
        k = samples or max(5, min(17, int(math.ceil(2 * r / 0.5)) | 1))
        out = []
        for i in range(k):
            dy = -r + 2 * r * i / (k - 1)
            half = math.sqrt(max(0.0, r * r - dy * dy))
            out += [(a - half, b + half) for a, b in self.intervals(y + dy)]
        return merge(out)

    def to_xy(self, x, y):
        ca, sa = math.cos(self.angle), math.sin(self.angle)
        return (x * ca - y * sa, x * sa + y * ca)


def merge(iv):
    """Overlapping intervals joined, sorted."""
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def intersect(a, b):
    out = []
    i = j = 0
    while i < len(a) and j < len(b):
        lo = max(a[i][0], b[j][0])
        hi = min(a[i][1], b[j][1])
        if hi > lo:
            out.append((lo, hi))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return out


def lines_area(region, step=0.1):
    """The region's filled area measured on lines step mm apart (checks
    the non-zero filling independently of the contours' areas)."""
    s = Scan(region)
    tot = 0.0
    y = math.floor(s.ymin / step) * step + step / 2
    while y < s.ymax:
        tot += sum(b - a for a, b in s.intervals(y)) * step
        y += step
    return tot


def subtract(a, b):
    """Intervals a less intervals b (both sorted, not overlapping)."""
    out = []
    j = 0
    for lo, hi in a:
        cur = lo
        while j < len(b) and b[j][1] <= cur:
            j += 1
        k = j
        while k < len(b) and b[k][0] < hi:
            if b[k][0] > cur:
                out.append((cur, b[k][0]))
            cur = max(cur, b[k][1])
            k += 1
        if hi > cur:
            out.append((cur, hi))
    return out


def islands(region):
    """The region split into its separate pieces: [region]. Outlines are
    the counter-clockwise contours, holes the clockwise ones; each hole
    goes with the smallest outline around it, and outlines that overlap
    (letters that touch) stay one piece."""
    outs = [c for c in region if area(c) > 0]
    holes = [c for c in region if area(c) <= 0]
    boxes = [bbox([c]) for c in outs]
    parent = list(range(len(outs)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(outs)):
        for j in range(i + 1, len(outs)):
            a, b = boxes[i], boxes[j]
            if a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1]:
                continue
            if point_in_region([outs[i]], *outs[j][0]) or point_in_region([outs[j]], *outs[i][0]) \
                    or _contours_cross(outs[i], outs[j]):
                parent[root(i)] = root(j)
    groups = {}
    for i, c in enumerate(outs):
        groups.setdefault(root(i), []).append(c)
    for h in holes:
        best = None
        for i, c in enumerate(outs):
            if point_in_region([c], h[0][0], h[0][1]):
                if best is None or area(c) < area(outs[best]):
                    best = i
        if best is not None:
            groups[root(best)].append(h)
    return list(groups.values())


def _contours_cross(c, d):
    n = len(c)
    for i in range(n):
        if crosses([d], c[i], c[(i + 1) % n]):
            return True
    return False


def _cross(p, q, r, s):
    """True when segments pq and rs cross (touching ends aside)."""
    d1x, d1y = q[0] - p[0], q[1] - p[1]
    d2x, d2y = s[0] - r[0], s[1] - r[1]
    den = d1x * d2y - d1y * d2x
    if abs(den) < 1e-12:
        return False
    t = ((r[0] - p[0]) * d2y - (r[1] - p[1]) * d2x) / den
    u = ((r[0] - p[0]) * d1y - (r[1] - p[1]) * d1x) / den
    return 1e-9 < t < 1 - 1e-9 and 1e-9 < u < 1 - 1e-9


def crosses(region, a, b):
    """True when the straight line from a to b crosses one of the region's
    contours (it leaves the region on the way, or comes in from outside)."""
    x0, x1 = min(a[0], b[0]), max(a[0], b[0])
    y0, y1 = min(a[1], b[1]), max(a[1], b[1])
    for c in region:
        n = len(c)
        for i in range(n):
            p, q = c[i], c[(i + 1) % n]
            if max(p[0], q[0]) < x0 or min(p[0], q[0]) > x1 or \
                    max(p[1], q[1]) < y0 or min(p[1], q[1]) > y1:
                continue
            if _cross(a, b, p, q):
                return True
    return False
