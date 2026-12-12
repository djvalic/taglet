# taglet: the candy cane template's shapes. A cane standing up: a straight
# shaft, a hook bending over to the left at the top, a short tail down.
# Its middle line is a path of length s (from the shaft's bottom end, up,
# round the hook, down the tail); the cane is the band r mm either side.
# A plaque (a bar with round ends) crosses the shaft below the hook for
# the name, centred on the shaft and as long as the name needs (between
# bar_min and PLAQUE_W of the height); the plate is the cane and the plaque together, built as one
# outline (the shaft is straight where the plaque crosses it).
# The stripes are bands slanted across the cane, laid out along s, so on
# the hook they follow the curve; they stop short of the plaque, the hole
# and the ends.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import math

from .geom import area, circle, cw

# shares of the height H
SHAFT = 0.14          # cane width
BEND = 0.17           # hook radius, middle line
TAIL = 0.12           # the hook's tail, straight part
PLAQUE_H = 0.20       # plaque height
PLAQUE_W = 0.92       # plaque length at most
PLAQUE_Y = 0.36       # plaque middle
STRIPE = 0.055        # stripe width along the middle line
STRIPE_GAP = 0.055    # plain cane between stripes
SLANT = 0.7           # how far a stripe leans: s moves this much per mm across


def bar_min(H):
    """The shortest plaque: the shaft and a round end's radius beyond
    it on both sides."""
    return (SHAFT + PLAQUE_H) * H


def bar_max(H):
    return PLAQUE_W * H


class Cane:
    def __init__(self, H, pw=None):
        """H: the height (mm); pw: the plaque's length (mm), kept between
        bar_min and bar_max (bar_max when None)."""
        self.H = H
        self.r = SHAFT * H / 2.0
        self.R = BEND * H
        self.tail = TAIL * H
        self.yt = H - self.R - self.r            # where the shaft meets the hook
        self.ph = PLAQUE_H * H
        self.pw = min(bar_max(H), max(bar_min(H), bar_max(H) if pw is None else float(pw)))
        # the shaft's middle: the plaque's left end and the hook's tail at
        # x >= 0, one of them at 0
        self.xs = max(self.pw / 2.0, 2 * self.R + self.r)
        self.py = PLAQUE_Y * H
        self.s_shaft = self.yt - self.r          # shaft middle line, from (xs, r)
        self.s_arc = math.pi * self.R
        self.s_end = self.s_shaft + self.s_arc + self.tail
        # the hanging hole: at the top of the hook
        self.hole = (self.xs - self.R, self.yt + self.R, min(2.5, self.r - 1.6))
        self.hole_s = self.s_shaft + self.s_arc / 2.0

    # ---- the middle line ----
    def at(self, s):
        """(point, left normal) on the middle line at s."""
        if s <= self.s_shaft:
            return (self.xs, self.r + s), (-1.0, 0.0)
        s2 = s - self.s_shaft
        if s2 <= self.s_arc:
            a = s2 / self.R
            cx, cy = self.xs - self.R, self.yt
            # angle 0 at the shaft, going over the top to the left
            p = (cx + self.R * math.cos(a), cy + self.R * math.sin(a))
            # moving along +a; left normal points to the centre
            return p, (-math.cos(a), -math.sin(a))
        s3 = s2 - self.s_arc
        return (self.xs - 2 * self.R, self.yt - s3), (1.0, 0.0)

    def point(self, s, t):
        """The point t mm to the left of the middle line at s."""
        (x, y), (nx, ny) = self.at(s)
        return (x + nx * t, y + ny * t)

    # ---- the outline ----
    def outline(self, step=0.6):
        r, xs = self.r, self.xs
        x0p, x1p = xs - self.pw / 2.0, xs + self.pw / 2.0
        py0, py1 = self.py - self.ph / 2.0, self.py + self.ph / 2.0
        pr = self.ph / 2.0
        pts = []
        # the bottom end, round: centre (xs, r), from the left round to the right
        for k in range(1, 24):
            a = math.pi + math.pi * k / 24.0
            pts.append((xs + r * math.cos(a), r + r * math.sin(a)))
        # up the right side; out along the plaque's bottom, round its end,
        # back along its top
        pts.append((xs + r, py0))
        for k in range(0, 25):
            a = -math.pi / 2 + math.pi * k / 24.0
            pts.append((x1p - pr + pr * math.cos(a), self.py + pr * math.sin(a)))
        pts.append((xs + r, py1))
        pts.append((xs + r, self.yt))
        # round the outside of the hook
        n = max(16, int(math.pi * (self.R + r) / step))
        cx, cy = xs - self.R, self.yt
        for k in range(1, n):
            a = math.pi * k / n
            pts.append((cx + (self.R + r) * math.cos(a), cy + (self.R + r) * math.sin(a)))
        # down the tail, round its end, back up its inside
        tx = xs - 2 * self.R
        ty = self.yt - self.tail
        pts.append((tx - r, self.yt))
        for k in range(0, 25):
            a = math.pi + math.pi * k / 24.0
            pts.append((tx + r * math.cos(a), ty + r * math.sin(a)))
        pts.append((tx + r, self.yt))
        # round the inside of the hook, back to the shaft
        n = max(12, int(math.pi * (self.R - r) / step))
        for k in range(1, n):
            a = math.pi - math.pi * k / n
            pts.append((cx + (self.R - r) * math.cos(a), cy + (self.R - r) * math.sin(a)))
        # down the left side, the plaque's left end on the way
        pts.append((xs - r, self.yt))
        pts.append((xs - r, py1))
        for k in range(0, 25):
            a = math.pi / 2 + math.pi * k / 24.0
            pts.append((x0p + pr + pr * math.cos(a), self.py + pr * math.sin(a)))
        pts.append((xs - r, py0))
        pts.append((xs - r, r))
        return pts if area(pts) > 0 else list(reversed(pts))

    def plaque_box(self, inset):
        """The plaque's straight middle part, inset mm in: the name's box."""
        pr = self.ph / 2.0
        return (self.xs - self.pw / 2.0 + pr * 0.55 + inset, self.py - self.ph / 2.0 + inset,
                self.xs + self.pw / 2.0 - pr * 0.55 - inset, self.py + self.ph / 2.0 - inset)

    # ---- the stripes ----
    def stripes(self, inset, gap):
        """[region]: the slanted stripes, each t within the cane less inset
        mm, none within gap mm of the plaque, the hole or the ends."""
        ri = self.r - inset
        if ri < 1.0:
            return []
        w = STRIPE * self.H
        pitch = w + STRIPE_GAP * self.H
        lean = SLANT * ri                       # s shift from one side to the other
        py0, py1 = self.py - self.ph / 2.0, self.py + self.ph / 2.0
        # s ranges kept clear: the bottom end, the plaque, the hole, the tail's end
        clear = [(-1e9, gap + 0.5),
                 (py0 - self.r - gap, py1 - self.r + gap),
                 (self.hole_s - self.hole[2] - gap - 1.0, self.hole_s + self.hole[2] + gap + 1.0),
                 (self.s_end - gap - 0.5, 1e9)]
        out = []
        s0 = py1 - self.r + gap + lean + 0.01
        # from just above the plaque up and round; then below it, down
        starts = []
        s = s0
        while s < self.s_end:
            starts.append(s)
            s += pitch
        s = py0 - self.r - gap - w - lean - 0.01
        while s > 0:
            starts.append(s)
            s -= pitch
        for s in starts:
            lo, hi = s - lean, s + w + lean
            if any(lo < b and hi > a for a, b in clear):
                continue
            out.append(self._stripe(s, w, ri, lean))
        return out

    def _stripe(self, s, w, ri, lean, n=8):
        """One stripe: s at the middle line, w along it, leaning."""
        pts = []
        # one edge: across from the right (t = -ri) to the left (t = +ri)
        for k in range(n + 1):
            t = -ri + 2 * ri * k / n
            pts.append(self.point(s + lean * t / ri, t))
        # along the left side
        m = max(2, int(w / 0.5))
        for k in range(1, m):
            pts.append(self.point(s + lean + w * k / m, ri))
        for k in range(n, -1, -1):
            t = -ri + 2 * ri * k / n
            pts.append(self.point(s + w + lean * t / ri, t))
        for k in range(m - 1, 0, -1):
            pts.append(self.point(s - lean + w * k / m, -ri))
        return [pts if area(pts) > 0 else list(reversed(pts))]

    def hole_contour(self):
        x, y, r = self.hole
        return cw(circle(x, y, r))
