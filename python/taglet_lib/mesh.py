# taglet: solid models for the downloads. Each part of a tag (the plate,
# the raised text in one colour, ...) becomes a closed triangle mesh: its
# outline stood up as walls, the tops and bottoms cut into triangles (ear
# clipping, holes joined to their outline by a bridge). Written as binary
# STL (one file per colour) or as one 3MF with an object per tag and a part
# per colour (core 3MF: components and base materials, which Kiln Fire and
# desktop slicers read).
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import io
import math
import struct
import zipfile
from xml.sax.saxutils import escape

from . import VERSION
from .geom import area, point_in_region


# ---------- triangulation ----------

def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _in_tri(p, a, b, c):
    return (_cross(a, b, p) >= -1e-12 and _cross(b, c, p) >= -1e-12 and
            _cross(c, a, p) >= -1e-12)


def _occurrence(poly, pts, k, target):
    """poly may hold a point twice (where an earlier bridge left it): the
    occurrence of poly[k]'s point whose corner opens towards target."""
    p = pts[poly[k]]
    same = [j for j in range(len(poly)) if pts[poly[j]] == p]
    if len(same) < 2:
        return k
    n = len(poly)
    want = math.atan2(target[1] - p[1], target[0] - p[0])
    for j in same:
        nx = pts[poly[(j + 1) % n]]
        pv = pts[poly[j - 1]]
        a0 = math.atan2(nx[1] - p[1], nx[0] - p[0])
        a1 = math.atan2(pv[1] - p[1], pv[0] - p[0])
        span = (a1 - a0) % (2 * math.pi)
        if 0 < (want - a0) % (2 * math.pi) < span:
            return j
    return k


def _bridge(poly, pts, hole):
    """Join hole (index list, clockwise) into poly (index list,
    counter-clockwise) through a bridge from the hole's right-most point
    to a point of poly it can see."""
    m = max(hole, key=lambda i: (pts[i][0], pts[i][1]))
    mx, my = pts[m]
    best, bx = None, float("inf")
    n = len(poly)
    for k in range(n):
        a, b = pts[poly[k]], pts[poly[(k + 1) % n]]
        if (a[1] <= my <= b[1] or b[1] <= my <= a[1]) and a[1] != b[1]:
            x = a[0] + (my - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            if mx <= x < bx:
                bx = x
                best = k if a[0] > b[0] else (k + 1) % n
                if x == a[0] and a[1] == my:
                    best = k
                elif x == b[0] and b[1] == my:
                    best = (k + 1) % n
    if best is None:
        best = min(range(n), key=lambda k: math.hypot(pts[poly[k]][0] - mx, pts[poly[k]][1] - my))
    elif math.hypot(pts[poly[best]][0] - bx, pts[poly[best]][1] - my) < 1e-9:
        pass    # the ray meets a corner: that corner sees the hole
    else:
        # a corner of the polygon inside the triangle (hole point, hit
        # point, chosen end) sees the hole better: take the one with the
        # smallest angle to the ray
        p = pts[poly[best]]
        hit = (bx, my)
        cand, cang = best, None
        for k in range(n):
            q = pts[poly[k]]
            if q[0] < mx or k == best:
                continue
            if _in_tri(q, (mx, my), hit, p) or _in_tri(q, (mx, my), p, hit):
                ang = abs(math.atan2(q[1] - my, q[0] - mx))
                if cang is None or ang < cang:
                    cand, cang = k, ang
        best = cand
    best = _occurrence(poly, pts, best, (mx, my))
    hk = hole.index(m)
    ring = hole[hk:] + hole[:hk]
    return poly[:best + 1] + ring + [m, poly[best]] + poly[best + 1:]


def triangulate(pts, outer, holes):
    """Triangles (index triples into pts, counter-clockwise) for the area
    inside outer (counter-clockwise index list) and outside holes
    (clockwise index lists)."""
    poly = list(outer)
    for h in sorted(holes, key=lambda h: -max(pts[i][0] for i in h)):
        poly = _bridge(poly, pts, list(h))
    tris = []
    guard = 0
    while len(poly) > 3 and guard < 100000:
        guard += 1
        n = len(poly)
        found = False
        for k in range(n):
            ia, ib, ic = poly[k - 1], poly[k], poly[(k + 1) % n]
            a, b, c = pts[ia], pts[ib], pts[ic]
            if _cross(a, b, c) <= 1e-12:
                continue
            ok = True
            for j in range(n):
                q = poly[j]
                if q in (ia, ib, ic):
                    continue
                p = pts[q]
                if p in (a, b, c):
                    continue
                if _in_tri(p, a, b, c):
                    ok = False
                    break
            if ok:
                tris.append((ia, ib, ic))
                del poly[k]
                found = True
                break
        if not found:
            # nothing clean left (rounding): take the flattest corner
            k = max(range(n), key=lambda k: _cross(pts[poly[k - 1]], pts[poly[k]],
                                                   pts[poly[(k + 1) % n]]))
            if _cross(pts[poly[k - 1]], pts[poly[k]], pts[poly[(k + 1) % n]]) > 1e-12:
                tris.append((poly[k - 1], poly[k], poly[(k + 1) % n]))
            del poly[k]
    if len(poly) == 3 and _cross(pts[poly[0]], pts[poly[1]], pts[poly[2]]) > 1e-12:
        tris.append(tuple(poly))
    return tris


def groups(region):
    """[(outer, [holes])]: each clockwise contour under the smallest
    counter-clockwise one around it."""
    outers = [c for c in region if area(c) > 0]
    holes = [c for c in region if area(c) < 0]
    out = [(o, []) for o in outers]
    for h in holes:
        best, ba = None, None
        for i, o in enumerate(outers):
            if point_in_region([o], h[0][0], h[0][1]):
                a = area(o)
                if ba is None or a < ba:
                    best, ba = i, a
        if best is not None:
            out[best][1].append(h)
    return out


# ---------- solids ----------

class Mesh:
    def __init__(self):
        self.verts = []
        self.tris = []

    def add_v(self, x, y, z):
        self.verts.append((x, y, z))
        return len(self.verts) - 1

    def extend(self, other):
        base = len(self.verts)
        self.verts.extend(other.verts)
        self.tris.extend((a + base, b + base, c + base) for a, b, c in other.tris)


def solid(outer_rings, hole_rings):
    """A closed mesh from one outline and its holes, each given as rings
    [(z, [(x, y), ...]), ...] from bottom to top (the same number of points
    in every ring of a contour; all contours start and end at the same
    heights). The walls join each ring to the next; the bottom and top are
    triangulated."""
    m = Mesh()
    contours = [outer_rings] + list(hole_rings)
    ids = []
    for rings in contours:
        ids.append([[m.add_v(x, y, z) for x, y in pts] for z, pts in rings])
    for rings_ids in ids:
        for lo, hi in zip(rings_ids, rings_ids[1:]):
            n = len(lo)
            for i in range(n):
                j = (i + 1) % n
                m.tris.append((lo[i], lo[j], hi[j]))
                m.tris.append((lo[i], hi[j], hi[i]))
    for level, flip in ((0, True), (-1, False)):
        pts2 = {}
        for rings_ids, rings in zip(ids, contours):
            for vi, p in zip(rings_ids[level], rings[level][1]):
                pts2[vi] = p
        outer = ids[0][level]
        holes = [r[level] for r in ids[1:]]
        for a, b, c in triangulate(pts2, outer, holes):
            m.tris.append((a, c, b) if flip else (a, b, c))
    return m


def prism(region, z0, z1):
    """A straight extrusion of a region (outlines with their holes)."""
    m = Mesh()
    for outer, holes in groups(region):
        m.extend(solid([(z0, outer), (z1, outer)], [[(z0, h), (z1, h)] for h in holes]))
    return m


# ---------- files ----------

def _normal(a, b, c):
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return nx / ln, ny / ln, nz / ln


def stl(meshes, name="Taglet"):
    """Binary STL of all meshes together."""
    tris = []
    for m in meshes:
        for a, b, c in m.tris:
            tris.append((m.verts[a], m.verts[b], m.verts[c]))
    head = ("%s %s" % (name, VERSION)).encode("ascii", "replace")[:80].ljust(80, b" ")
    out = io.BytesIO()
    out.write(head)
    out.write(struct.pack("<I", len(tris)))
    for a, b, c in tris:
        out.write(struct.pack("<12fH", *(_normal(a, b, c) + a + b + c + (0,))))
    return out.getvalue()


def _mesh_xml(m):
    v = "".join('<vertex x="%.4f" y="%.4f" z="%.4f"/>' % p for p in m.verts)
    t = "".join('<triangle v1="%d" v2="%d" v3="%d"/>' % tr for tr in m.tris)
    return "<mesh><vertices>%s</vertices><triangles>%s</triangles></mesh>" % (v, t)


def threemf(objects, colours, title="Taglet"):
    """objects: [(name, [(part name, colour index, Mesh)])]; colours:
    ['#RRGGBB', ...] by index. One 3MF object per tag, its parts as
    components, each part's colour a base material."""
    res, items = [], []
    nid = 2
    for name, parts in objects:
        comp = []
        for pname, ci, m in parts:
            res.append('<object id="%d" name="%s" type="model" pid="1" pindex="%d">%s</object>'
                       % (nid, escape(pname, {'"': "&quot;"}), ci, _mesh_xml(m)))
            comp.append('<component objectid="%d"/>' % nid)
            nid += 1
        res.append('<object id="%d" name="%s" type="model"><components>%s</components></object>'
                   % (nid, escape(name, {'"': "&quot;"}), "".join(comp)))
        items.append('<item objectid="%d"/>' % nid)
        nid += 1
    base = "".join('<base name="Colour %d" displaycolor="%s"/>' % (i + 1, c)
                   for i, c in enumerate(colours))
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n'
             '<model unit="millimeter" xml:lang="en-US" '
             'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             '<metadata name="Title">%s</metadata>'
             '<metadata name="Application">Taglet %s</metadata>'
             '<resources><basematerials id="1">%s</basematerials>%s</resources>'
             '<build>%s</build></model>\n'
             % (escape(title), VERSION, base, "".join(res), "".join(items)))
    types = ('<?xml version="1.0" encoding="UTF-8"?>\n'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
             '</Types>\n')
    rels = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
            '</Relationships>\n')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", model)
    return buf.getvalue()


def check_closed(m):
    """Every edge used once in each direction (a closed, consistently
    turned surface): the number of edges that aren't."""
    seen = {}
    for a, b, c in m.tris:
        for e in ((a, b), (b, c), (c, a)):
            seen[e] = seen.get(e, 0) + 1
    bad = 0
    for (a, b), n in seen.items():
        if n != 1 or seen.get((b, a), 0) != 1:
            bad += 1
    return bad


def volume(m):
    v = 0.0
    for a, b, c in m.tris:
        p, q, r = m.verts[a], m.verts[b], m.verts[c]
        v += (p[0] * (q[1] * r[2] - q[2] * r[1]) - p[1] * (q[0] * r[2] - q[2] * r[0]) +
              p[2] * (q[0] * r[1] - q[1] * r[0])) / 6.0
    return v
