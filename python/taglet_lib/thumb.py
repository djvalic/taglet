# taglet: thumbnails for the G-code (the screen, Fluidd and Mainsail
# show them; Moonraker reads "; thumbnail begin WxH len" blocks from any
# file). The tags are drawn from above, tilted a little so the raised
# parts stand out, each part in its filament's colour, and written as PNG
# with the standard library only.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import base64
import math
import struct
import zlib

from .geom import Scan, bbox


def png(width, height, rgba):
    """rgba: bytearray width*height*4, top row first."""
    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        raw.extend(rgba[y * stride:(y + 1) * stride])

    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def hex_rgb(c, default=(242, 153, 74)):
    c = str(c or "").lstrip("#")
    if len(c) >= 6:
        try:
            return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            pass
    return default


def shade(rgb, f):
    return tuple(max(0, min(255, int(v * f))) for v in rgb)


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 4)

    def fill(self, region, rgb):
        """Region in pixel coordinates (y down), non-zero rule, each row
        sampled at its middle."""
        if not region:
            return
        sc = Scan(region)
        x0, y0, x1, y1 = bbox(region)
        ya, yb = max(0, int(math.floor(y0))), min(self.h - 1, int(math.ceil(y1)))
        run = bytes(rgb) + b"\xff"
        for py in range(ya, yb + 1):
            for a, b in sc.intervals(py + 0.5):
                xa = max(0, int(round(a)))
                xb = min(self.w, int(round(b)))
                if xb > xa:
                    o = (py * self.w + xa) * 4
                    self.px[o:o + (xb - xa) * 4] = run * (xb - xa)

    def png(self):
        return png(self.w, self.h, self.px)


def render(tags, colours, size, tilt=0.55):
    """tags: [(Tag, ox, oy)] on the bed; colours: role -> '#RRGGBB'.
    A size x size PNG of all tags, fitted with a margin."""
    xs0 = min(ox for t, ox, oy in tags)
    ys0 = min(oy for t, ox, oy in tags)
    xs1 = max(ox + t.w for t, ox, oy in tags)
    ys1 = max(oy + t.h for t, ox, oy in tags)
    span = max(xs1 - xs0, (ys1 - ys0) * tilt + 6.0)
    s = size * 0.9 / span
    cx, cy = (xs0 + xs1) / 2.0, (ys0 + ys1) / 2.0
    cv = Canvas(size, size)

    def tx(region, z):
        return [[(size / 2.0 + (x - cx) * s, size / 2.0 - ((y - cy) * tilt + z) * s)
                 for x, y in c] for c in region]
    for tag, ox, oy in tags:
        base = hex_rgb(colours.get("plate"))
        plate = [[(x + ox, y + oy) for x, y in c] for c in tag.plate_at(0)]
        for k in range(4):
            z = tag.thick * k / 3.0
            cv.fill(tx(plate, z), shade(base, 0.55 if k < 3 else 1.0))
        top = tag.thick
        for role, region, hgt, what in tag.parts:
            col = hex_rgb(colours.get(role) or colours.get("text"), (236, 239, 244))
            reg = [[(x + ox, y + oy) for x, y in c] for c in region]
            steps = 2
            for k in range(steps + 1):
                cv.fill(tx(reg, top + hgt * k / steps), shade(col, 0.6 if k < steps else 1.0))
    return cv.png()


def gcode_block(data, width, height):
    b = base64.b64encode(data).decode()
    lines = ["; thumbnail begin %dx%d %d" % (width, height, len(b))]
    for i in range(0, len(b), 78):
        lines.append("; " + b[i:i + 78])
    lines.append("; thumbnail end")
    return "\n".join(lines)
