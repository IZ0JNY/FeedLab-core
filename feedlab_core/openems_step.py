# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""A feed drawn in a CAD program (STEP file: CST, Fusion, FreeCAD, SolidWorks...) turned into an openEMS model as
it is, fed by its own input waveguide. Shared by the FeedLab programs (first in cm-FeedLab for Bill KB2SA's CST
model, here for the feeds alone: horns of any shape, with their flange).

The STEP solids are read with CadQuery (OpenCASCADE, already used for FeedLab's own STEP files); each one becomes
CSXCAD primitives with no change of shape:

* box (six axis-aligned planes)                         -> AddBox
* round rod / tube along x, y or z                      -> AddCylinder / AddCylindricalShell
* any other prism along x, y or z (flange with holes...) -> AddLinPoly of its cross-section
* solid of revolution about the feed axis (conical, corrugated, choke horns) -> AddRotPoly of its exact profile
* anything else (pyramidal or diagonal horn, square-to-round transition...) -> pieces between its flat faces, each
  a prism, a solid of revolution or slabs along the axis of its exact cross-sections (one feed cell thick)

The feed axis is found by itself: the axis with an opening at both ends; the larger one is the aperture. The model
is turned so the beam looks to +z, the input face sits at z = 0 and the input guide is centred on the axis; a
rectangular guide is turned with its broad wall along y, so TE10 is polarised along x like the TE11 of the round
feeds (FeedLab's E-plane is phi = 0). The input guide is continued behind the feed into the back PML and fed there
with openEMS' waveguide port (rectangular TE10 or circular TE11), as in every FeedLab feed model.

Solids of material "Air"/"Vacuum" are skipped; every other material is PEC. The generated script is the one of
openems_sim (_TEMPLATE) with its own ``build``: same results.json, same deep analysis (feed on the dish, G/T).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from .openems_sim import DeepConfig, _TEMPLATE, suggested_cells

TOL = 0.01
MIN_WALL_CELLS = 1.5          # thinner curved walls are thickened outward to this many feed cells
_RING_TOL = 0.2               # gap closed when chaining the edges of a section (set from λ by import_step)


# ------------------------------------------------------------------ reading the STEP file
def step_names(path: str | Path) -> list[str]:
    """Solid names in the order of the file (ADVANCED_BREP_SHAPE_REPRESENTATION('assembly|name', ...)), the order in
    which OpenCASCADE gives the solids."""
    txt = Path(path).read_text(errors="replace")
    return [n.split("|")[-1] for n in re.findall(r"ADVANCED_BREP_SHAPE_REPRESENTATION\('([^']*)'", txt)]


def step_materials(path: str | Path) -> dict:
    """Solid name -> material layer (CST writes PRESENTATION_LAYER_ASSIGNMENT('PEC'|'Air'|..., (#solids)))."""
    txt = Path(path).read_text(errors="replace")
    ids = {m.group(1): m.group(2).split("|")[-1]
           for m in re.finditer(r"#(\d+)=MANIFOLD_SOLID_BREP\('([^']*)'", txt)}
    out = {}
    for m in re.finditer(r"PRESENTATION_LAYER_ASSIGNMENT\('([^']*)','[^']*',\(([^)]*)\)\)", txt):
        for ref in re.findall(r"#(\d+)", m.group(2)):
            if ref in ids:
                out[ids[ref]] = m.group(1)
    return out


_TYPES = {"PLANE": "Plane", "CYLINDER": "Cylinder", "REVOLUTION": "Surface of Revolution"}


def _faces(solid):
    out = []
    for f in solid.Faces():
        bb = f.BoundingBox()
        out.append({"face": f, "type": _TYPES.get(f.geomType(), f.geomType()),
                    "lo": np.array([bb.xmin, bb.ymin, bb.zmin]), "hi": np.array([bb.xmax, bb.ymax, bb.zmax])})
    return out


def _wire_pts(w, n=121):
    pts = []
    for e in w.Edges():
        k = 2 if e.geomType() == "LINE" else n
        q = [(v.x, v.y, v.z) for v in e.positions(list(np.linspace(0.0, 1.0, k)))]
        pts.append(np.array(q))
    return pts


def _rings(segs, tol=None):
    tol = _RING_TOL if tol is None else tol
    segs = list(segs)
    out = []
    while segs:
        ring = list(segs.pop(0))
        while np.linalg.norm(ring[-1] - ring[0]) > tol and segs:
            best = None
            for i, s in enumerate(segs):
                for rev in (False, True):
                    q = s[::-1] if rev else s
                    d = np.linalg.norm(q[0] - ring[-1])
                    if best is None or d < best[0]:
                        best = (d, i, rev)
            if best[0] > tol:
                break
            s = segs.pop(best[1])
            ring += list((s[::-1] if best[2] else s)[1:])
        out.append(np.array(ring))
    return out


def _plane_ax(axis):
    """The two in-plane axes in CSXCAD's order for a polygon normal to ``axis`` (x: y,z; y: z,x; z: x,y)."""
    return [(1, 2), (2, 0), (0, 1)][axis]


def _surface_poly(faces, axis):
    """shapely geometry of planar faces normal to ``axis`` (outer wire minus inner wires)."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    a, b = _plane_ax(axis)
    parts = []
    for f in faces:
        rings = []
        for w in [f.outerWire()] + list(f.innerWires()):
            rings += [r for r in _rings(_wire_pts(w)) if len(r) >= 3]
        ps = sorted((Polygon(r[:, [a, b]]).buffer(0) for r in rings), key=lambda p: -p.area)
        geo = None
        for p in ps:
            geo = p if geo is None else geo.symmetric_difference(p)
        if geo is not None:
            parts.append(geo)
    return unary_union(parts) if parts else None


def _section(solid, axis, c):
    """Exact cross-section of ``solid`` by the plane coordinate[axis] = c (shapely geometry or None)."""
    import cadquery as cq
    bb = solid.BoundingBox()
    ctr = [0.5 * (bb.xmin + bb.xmax), 0.5 * (bb.ymin + bb.ymax), 0.5 * (bb.zmin + bb.zmax)]
    size = 2 * max(bb.xlen, bb.ylen, bb.zlen) + 20
    ctr[axis] = c
    nrm = [0.0, 0.0, 0.0]
    nrm[axis] = 1.0
    sec = solid.intersect(cq.Face.makePlane(size, size, basePnt=tuple(ctr), dir=tuple(nrm)))
    faces = [f for f in sec.Faces()]
    return _surface_poly(faces, axis) if faces else None


def _face_pts(face, nu, nv):
    """Points of a face on a grid of its own (u, v) parameters."""
    u0, u1, v0, v1 = face._uvBounds()
    return np.array([[q.x, q.y, q.z] for q in (face.positionAt(u, v)
                                                for u in np.linspace(u0, u1, nu) for v in np.linspace(v0, v1, nv))])


def _cyl_radius(face, axis, center):
    """Radius of a cylindrical face around ``center`` (the solid's axis), from points of the surface."""
    a, b = [k for k in range(3) if k != axis]
    p = _face_pts(face, 5, 3)
    r = np.hypot(p[:, a] - center[0], p[:, b] - center[1])
    return float(np.median(r)), float(r.max() - r.min())


def _holefree(geo):
    """Polygon(s) with holes -> polygons without holes (CSXCAD polygons have none): cut through each hole."""
    from shapely.geometry import LineString, MultiPolygon, Polygon
    from shapely.ops import split
    todo = list(geo.geoms) if isinstance(geo, MultiPolygon) else [geo]
    out = []
    while todo:
        p = todo.pop()
        if p.is_empty or p.area < 1e-6:
            continue
        if not isinstance(p, Polygon):
            todo += [q for q in getattr(p, "geoms", []) if isinstance(q, Polygon)]
            continue
        if not p.interiors:
            out.append(p)
            continue
        cx = p.interiors[0].centroid.x
        x0, y0, x1, y1 = p.bounds
        pieces = split(p, LineString([(cx, y0 - 1), (cx, y1 + 1)]))
        todo += [q for q in pieces.geoms if isinstance(q, Polygon)]
    return out


def _rectilinear(geo) -> bool:
    from shapely.geometry import MultiPolygon
    for p in (geo.geoms if isinstance(geo, MultiPolygon) else [geo]):
        for ring in [p.exterior] + list(p.interiors):
            c = np.array(ring.coords)
            d = np.diff(c, axis=0)
            if np.any((np.abs(d[:, 0]) > 1e-3) & (np.abs(d[:, 1]) > 1e-3)):
                return False
    return True


def _thicken_out(geo, t):
    """Curved thin wall thickened outward (away from the axis) by t mm: union of copies scaled about the axis,
    so the inner surfaces stay put."""
    from shapely import affinity
    from shapely.ops import unary_union
    if t <= 0 or geo is None or geo.is_empty:
        return geo
    x0, y0, x1, y1 = geo.bounds
    rmin = max(1.0, min(np.hypot(x, y) for x, y in [(x0, y0), (x1, y1), (x0, y1), (x1, y0)]) * 0.5)
    rmax = max(np.hypot(x, y) for x, y in [(x0, y0), (x1, y1), (x0, y1), (x1, y0)])
    n = max(2, int(math.ceil(t / 0.25)))
    out = [geo]
    for k in range(1, n + 1):
        s = 1.0 + (t * k / n) / max(rmin, 1e-3)
        s = min(s, 1.0 + (t * k / n) / max(rmax * 0.5, 1e-3)) if rmax > 0 else s
        out.append(affinity.scale(geo, s, s, origin=(0, 0)))
    return unary_union(out).simplify(0.02)


def _poly_pts(p):
    c = np.array(p.exterior.coords)[:-1]
    return [[float(v) for v in c[:, 0]], [float(v) for v in c[:, 1]]]


# ------------------------------------------------------------------ the model


def _thin_lines(v, dmin):
    """Two mesh lines closer than dmin (a flat sheet thinner than half a cell) -> one line in the middle."""
    out = []
    for x in v:
        if out and x - out[-1] < dmin:
            out[-1] = 0.5 * (out[-1] + x)
        else:
            out.append(x)
    return out


def _pbox(p):
    if p["kind"] == "rot":
        return _pbox_rot(p)
    if p["kind"] in ("box",):
        return np.minimum(p["start"], p["stop"]), np.maximum(p["start"], p["stop"])
    if p["kind"] in ("cyl", "shell"):
        r = p.get("r_out_model", p.get("r_out", p.get("r")))
        st, sp = np.array(p["start"]), np.array(p["stop"])
        ax = int(np.argmax(np.abs(sp - st)))
        lo, hi = np.minimum(st, sp) - r, np.maximum(st, sp) + r
        lo[ax], hi[ax] = min(st[ax], sp[ax]), max(st[ax], sp[ax])
        return lo, hi
    a, b = _plane_ax(p["axis"])
    lo, hi = np.zeros(3), np.zeros(3)
    lo[a], hi[a] = min(p["pts"][0]), max(p["pts"][0])
    lo[b], hi[b] = min(p["pts"][1]), max(p["pts"][1])
    lo[p["axis"]], hi[p["axis"]] = p["lo"], p["hi"]
    return lo, hi




def _transform(solids, axis, flip, quarter):
    """Feed axis -> z (aperture to +z when flip is False), then a quarter turn about z when ``quarter``."""
    out = []
    for s in solids:
        if axis == 0:
            s = s.rotate((0, 0, 0), (0, 1, 0), -90)          # x -> z
        elif axis == 1:
            s = s.rotate((0, 0, 0), (1, 0, 0), 90)           # y -> z
        if flip:
            s = s.rotate((0, 0, 0), (1, 0, 0), 180)
        if quarter:
            s = s.rotate((0, 0, 0), (0, 0, 1), 90)
        out.append(s)
    return out


def _union_section(solids, axis, c):
    from shapely.ops import unary_union
    parts = []
    for s in solids:
        bb = s.BoundingBox()
        lo, hi = [bb.xmin, bb.ymin, bb.zmin][axis], [bb.xmax, bb.ymax, bb.zmax][axis]
        if lo - 1e-9 <= c <= hi + 1e-9:
            g = _section(s, axis, c)
            if g is not None and not g.is_empty:
                parts.append(g.buffer(0))
    return unary_union(parts) if parts else None


def _holes(geo):
    """Openings of a cross-section (interiors of its polygons) as shapely polygons."""
    from shapely.geometry import MultiPolygon, Polygon
    if geo is None or geo.is_empty:
        return []
    out = []
    for p in (geo.geoms if isinstance(geo, MultiPolygon) else [geo]):
        if isinstance(p, Polygon):
            out += [Polygon(r) for r in p.interiors if Polygon(r).area > 1e-6]
    return out


def _guide_shape(h):
    """(kind, sizes) of the input guide's opening: ('rect', a along x, b along y) or ('circ', radius)."""
    x0, y0, x1, y1 = h.bounds
    w, t = x1 - x0, y1 - y0
    if h.area > 0.995 * w * t:
        return "rect", (w, t)
    c = h.centroid
    r = np.hypot(*(np.array(h.exterior.coords)[:, :2] - [c.x, c.y]).T)
    if r.max() - r.min() < 0.01 * r.mean() + 1e-3 and abs(w - t) < 0.01 * w + 1e-3:
        return "circ", (float(r.mean()),)          # the vertices lie on the circle (the area is a chord short)
    raise ValueError("the input guide of the feed is neither rectangular (axis-aligned) nor circular")


def _find_axis(solids, lam):
    """(axis, aperture at the high end?) of the feed: the axis with an opening at both ends of the model."""
    best = None
    for ax in (2, 0, 1):
        lo = min([s.BoundingBox().xmin, s.BoundingBox().ymin, s.BoundingBox().zmin][ax] for s in solids)
        hi = max([s.BoundingBox().xmax, s.BoundingBox().ymax, s.BoundingBox().zmax][ax] for s in solids)
        d = min(0.02 * lam, 0.01 * (hi - lo))
        h_lo = _holes(_union_section(solids, ax, lo + d))
        h_hi = _holes(_union_section(solids, ax, hi - d))
        if not h_lo or not h_hi:
            continue
        a_lo, a_hi = max(h.area for h in h_lo), max(h.area for h in h_hi)
        score = (max(a_lo, a_hi), hi - lo)
        if best is None or score > best[0]:
            best = (score, ax, a_hi >= a_lo)
    if best is None:
        raise ValueError("no feed axis found: the model needs an opening at both ends (input guide and aperture)")
    return best[1], best[2]


def _revolution(solid, ctr=(0.0, 0.0)):
    """Half-plane profile (shapely, coordinates (r, z)) when ``solid`` is a solid of revolution about the z axis
    through ``ctr``, else None. Test: the volume of the profile turned about the axis (Pappus) equals the solid's."""
    from shapely import affinity
    from shapely.geometry import box
    import cadquery as cq
    bb = solid.BoundingBox()
    if abs(0.5 * (bb.xmin + bb.xmax) - ctr[0]) > 0.01 * bb.xlen + 1e-3 or \
            abs(0.5 * (bb.ymin + bb.ymax) - ctr[1]) > 0.01 * bb.ylen + 1e-3 or abs(bb.xlen - bb.ylen) > 0.01 * bb.xlen + 1e-3:
        return None
    size = 2 * max(bb.xlen, bb.ylen, bb.zlen) + 20
    sec = solid.intersect(cq.Face.makePlane(size, size, basePnt=(ctr[0], ctr[1], 0.5 * (bb.zmin + bb.zmax)),
                                            dir=(0, 1, 0)))
    faces = list(sec.Faces())
    if not faces:
        return None
    g = _surface_poly(faces, 1)                     # coordinates (z, x)
    if g is None or g.is_empty:
        return None
    g = affinity.affine_transform(g, [0, 1, 1, 0, -ctr[0], 0])          # -> (r = x - xc, z)
    g = g.intersection(box(0.0, bb.zmin - 1, bb.xlen + 1, bb.zmax + 1)).buffer(0)
    if g.is_empty:
        return None
    from shapely.geometry import MultiPolygon
    v = 0.0
    for p in (g.geoms if isinstance(g, MultiPolygon) else [g]):
        v += 2 * math.pi * p.area * p.centroid.x
    vol = solid.Volume()
    return g if vol > 0 and abs(v - vol) < 2e-3 * vol else None


def _rot_pts(p, tol):
    """RotPoly points [[r...], [z...]] of a profile polygon (simplified to ``tol``)."""
    q = p.simplify(tol, preserve_topology=True)
    c = np.array(q.exterior.coords)[:-1]
    return [[max(0.0, float(v)) for v in c[:, 0]], [float(v) for v in c[:, 1]]]


def _prism(faces, lo, hi):
    """Axis of a prism (caps normal to it, sides spanning its whole length), or None."""
    for ax in (2, 0, 1):
        caps = [f for f in faces if f["type"] == "Plane" and f["hi"][ax] - f["lo"][ax] < TOL]
        side = [f for f in faces if f not in caps]
        if caps and all(abs(f["lo"][ax] - lo[ax]) < 0.01 and abs(f["hi"][ax] - hi[ax]) < 0.01 for f in side) \
                and all(abs(f["lo"][ax] - lo[ax]) < 0.01 or abs(f["lo"][ax] - hi[ax]) < 0.01 for f in caps) \
                and all(f["type"] in ("Plane", "Cylinder") for f in side):
            return ax, caps, side
    return None


def import_step(path: str | Path, f0_ghz: float, f_hi_ghz: float | None = None, cells_per_lambda: int | None = None,
                progress=None) -> dict:
    """Geometry payload of the openEMS script for the feed of a STEP file (mm). See the module docstring.
    ``progress(fraction, text)`` is called while the solids are converted."""
    global _RING_TOL
    import cadquery as cq
    from shapely.geometry import MultiPolygon
    f_hi = float(f_hi_ghz or 1.1 * f0_ghz)
    lam0 = 299.792458 / f0_ghz
    cells = int(cells_per_lambda or suggested_cells(f0_ghz))
    res = 299.792458 / f_hi / cells
    dmin = 0.5 * res
    _RING_TOL = max(0.002, min(0.2, lam0 / 300))
    names = step_names(path)
    mats = step_materials(path)
    solids = cq.importers.importStep(str(path)).solids().vals()
    if not solids:
        raise ValueError("the STEP file has no solids")
    report, metal = [], []
    for i, v in enumerate(solids):
        name = (names[i] if i < len(names) else "") or f"solid{i + 1}"
        layer = mats.get(name, "PEC")
        if re.fullmatch(r"(?i)air|vacuum|vuoto|aria", layer.strip()):
            report.append((name, "air (vacuum): skipped"))
            continue
        if not re.search(r"(?i)pec|copper|alu|brass|steel|metal|silver|gold|rame|ottone|acciaio|argento|oro", layer):
            report.append((name, f"material «{layer}» treated as PEC"))
        metal.append((name, v))
    if not metal:
        raise ValueError("the STEP file has no metal solids")

    # ---- orientation: feed axis -> z, aperture to +z, input guide on the axis, broad wall of a WR guide along y
    sol = [v for _, v in metal]
    axis, ap_hi = _find_axis(sol, lam0)
    sol = _transform(sol, axis, not ap_hi, False)
    z_lo = min(s.BoundingBox().zmin for s in sol)
    z_hi = max(s.BoundingBox().zmax for s in sol)
    d = min(0.02 * lam0, 0.01 * (z_hi - z_lo))
    ap = max(_holes(_union_section(sol, 2, z_hi - d)), key=lambda h: h.area)
    back = _holes(_union_section(sol, 2, z_lo + d))
    hin = min(back, key=lambda h: h.centroid.distance(ap.centroid))
    kind, size = _guide_shape(hin)
    quarter = kind == "rect" and size[0] > size[1]
    dx, dy = -hin.centroid.x, -hin.centroid.y
    sol = [s.translate((dx, dy, -z_lo)) for s in sol]
    if quarter:
        sol = _transform(sol, 2, False, True)
        size = (size[1], size[0])
    turn = {0: "x", 1: "y", 2: "z"}[axis]
    report.append(("—", f"feed axis {turn} of the STEP -> z, aperture to +z"
                        + (", turned 90° about the axis (broad wall of the guide along y)" if quarter else "")))
    z_ap = max(s.BoundingBox().zmax for s in sol)
    ap = max(_holes(_union_section(sol, 2, z_ap - d)), key=lambda h: h.area)
    if kind == "rect":
        port = {"kind": "rect", "b": float(size[0]), "a": float(size[1])}          # b along x, a (broad) along y
        report.append(("—", f"input guide {port['a']:.3f} × {port['b']:.3f} mm: port TE10 (E along x)"))
        r_in = 0.5 * math.hypot(port["a"], port["b"])
    else:
        port = {"kind": "circ", "r": float(size[0])}
        report.append(("—", f"input guide Ø {2 * size[0]:.3f} mm: port TE11 (E along x)"))
        r_in = float(size[0])

    # ---- the solids -> CSXCAD primitives
    prims = []
    key = {0: [0.0], 1: [0.0], 2: [0.0]}
    for n, (name, v) in enumerate(zip([m[0] for m in metal], sol)):
        if progress:
            progress(n / len(sol), name)
        bb = v.BoundingBox()
        lo, hi = np.array([bb.xmin, bb.ymin, bb.zmin]), np.array([bb.xmax, bb.ymax, bb.zmax])
        faces = _faces(v)
        for f in faces:                               # axis-aligned flat faces -> mesh lines
            if f["type"] == "Plane":
                for kk in range(3):
                    if f["hi"][kk] - f["lo"][kk] < TOL:
                        key[kk].append(float(f["lo"][kk]))
        pr = _prism(faces, lo, hi)
        if pr is not None:
            ax, caps, side = pr
            a, b = [k for k in range(3) if k != ax]
            cyl = [f for f in side if f["type"] == "Cylinder"]
            planes = [f for f in side if f["type"] == "Plane"]
            c2 = (0.5 * (lo[a] + hi[a]), 0.5 * (lo[b] + hi[b]))
            key[ax] += [float(lo[ax]), float(hi[ax])]
            if cyl and not planes:
                radii = sorted({round(_cyl_radius(f["face"], ax, c2)[0], 4) for f in cyl})
                if len(radii) <= 2:
                    st, sp = [0.0] * 3, [0.0] * 3
                    st[ax], sp[ax] = float(lo[ax]), float(hi[ax])
                    st[a] = sp[a] = float(c2[0])
                    st[b] = sp[b] = float(c2[1])
                    for r in radii:
                        key[a] += [c2[0] - r, c2[0] + r]
                        key[b] += [c2[1] - r, c2[1] + r]
                    if len(radii) == 1:
                        prims.append({"kind": "cyl", "start": st, "stop": sp, "r": radii[0], "name": name})
                        report.append((name, f"rod Ø {2 * radii[0]:.3f} mm along {'xyz'[ax]}"))
                    else:
                        prims.append({"kind": "shell", "start": st, "stop": sp, "r_in": radii[0], "r_out": radii[1],
                                      "name": name})
                        report.append((name, f"tube Ø {2 * radii[0]:.3f}/{2 * radii[1]:.3f} mm along {'xyz'[ax]}"))
                    continue
            if not cyl and len(faces) == 6:
                prims.append({"kind": "box", "start": [float(x) for x in lo], "stop": [float(x) for x in hi],
                              "name": name})
                report.append((name, "box %s..%s" % (np.round(lo, 3).tolist(), np.round(hi, 3).tolist())))
                continue
            cap = [f["face"] for f in caps if abs(f["lo"][ax] - lo[ax]) < 0.01]
            geo = _surface_poly(cap, ax)
            polys = _holefree(geo)
            for p in polys:
                prims.append({"kind": "poly", "axis": ax, "lo": float(lo[ax]), "hi": float(hi[ax]),
                              "pts": _poly_pts(p), "name": name})
            report.append((name, f"prism along {'xyz'[ax]}, section {geo.area:.2f} mm² ({len(polys)} polygons)"))
            continue
        prof = _revolution(v)
        if prof is not None:
            nps = 0
            for p in (prof.geoms if isinstance(prof, MultiPolygon) else [prof]):
                for q in _holefree(p):
                    pts = _rot_pts(q, 0.05 * res)
                    prims.append({"kind": "rot", "pts": pts, "name": name})
                    key[0] += [s * r for r in pts[0] for s in (1, -1)]
                    key[1] += [s * r for r in pts[0] for s in (1, -1)]
                    key[2] += list(pts[1])
                    nps += 1
            report.append((name, f"solid of revolution about the feed axis: exact profile ({nps} polygons)"))
            continue
        # anything else: pieces between its flat faces normal to z, each a prism, a revolution or slabs
        zs = sorted({float(lo[2]), float(hi[2])} | {float(f["lo"][2]) for f in faces if f["type"] == "Plane"
                                                     and f["hi"][2] - f["lo"][2] < TOL})
        zs = [z for k, z in enumerate(zs) if k == 0 or z - zs[k - 1] > 1e-4]
        n_pr, n_rot, n_sl, thick = 0, 0, 0, 0.0
        for z0, z1 in zip(zs[:-1], zs[1:]):
            piece = v.intersect(cq.Solid.makeBox(hi[0] - lo[0] + 2, hi[1] - lo[1] + 2, z1 - z0,
                                                 pnt=cq.Vector(lo[0] - 1, lo[1] - 1, z0)))
            if piece.Volume() <= 1e-9:
                continue
            e = min(0.01 * (z1 - z0), 0.1 * res)
            s0, sm, s1 = (_section(piece, 2, z) for z in (z0 + e, 0.5 * (z0 + z1), z1 - e))
            if sm is None or sm.is_empty:
                continue
            if s0 is not None and s1 is not None and s0.symmetric_difference(sm).area < 1e-4 * sm.area \
                    and s1.symmetric_difference(sm).area < 1e-4 * sm.area:
                for p in _holefree(sm):
                    prims.append({"kind": "poly", "axis": 2, "lo": z0, "hi": z1, "pts": _poly_pts(p), "name": name})
                n_pr += 1
                continue
            pp = _revolution(piece)
            if pp is not None:
                for p in (pp.geoms if isinstance(pp, MultiPolygon) else [pp]):
                    for q in _holefree(p):
                        pts = _rot_pts(q, 0.05 * res)
                        prims.append({"kind": "rot", "pts": pts, "name": name})
                        key[0] += [s * r for r in pts[0] for s in (1, -1)]
                        key[1] += [s * r for r in pts[0] for s in (1, -1)]
                n_rot += 1
                continue
            m = max(1, int(math.ceil((z1 - z0) / res - 1e-9)))
            slabs = []
            for k in range(m):
                a0, a1 = z0 + (z1 - z0) * k / m, z0 + (z1 - z0) * (k + 1) / m
                geo = _section(piece, 2, 0.5 * (a0 + a1))
                if geo is None or geo.is_empty:
                    continue
                if slabs and abs(slabs[-1][1] - a0) < 1e-9 and \
                        slabs[-1][2].symmetric_difference(geo).area < 1e-4 * geo.area:
                    slabs[-1][1] = a1
                else:
                    slabs.append([a0, a1, geo])
            for a0, a1, geo in slabs:
                if not _rectilinear(geo):
                    w = 2 * geo.area / geo.length if geo.length > 0 else 1e9
                    t = max(0.0, MIN_WALL_CELLS * res - w)
                    if t > 0:
                        geo = _thicken_out(geo, t)
                        thick = max(thick, t)
                for p in _holefree(geo):
                    prims.append({"kind": "poly", "axis": 2, "lo": a0, "hi": a1, "pts": _poly_pts(p), "name": name})
                n_sl += 1
        report.append((name, f"general solid: {n_pr} prisms, {n_rot} solids of revolution, {n_sl} slabs along z of "
                             f"its exact sections" + (f", thin curved walls thickened outward by up to {thick:.3f} mm"
                                                      if thick else "")))
    if progress:
        progress(1.0, "")

    lo_f = np.min([_pbox(p)[0] for p in prims], axis=0)
    hi_f = np.max([_pbox(p)[1] for p in prims], axis=0)
    r_ap = float(math.sqrt(ap.area / math.pi))
    ab = ap.bounds
    r_fine = max(abs(ab[0]), abs(ab[1]), abs(ab[2]), abs(ab[3]), r_in) + 0.5 * lam0
    for k in key:
        key[k] = _thin_lines(sorted({round(float(x), 5) for x in key[k]}), dmin)
    outer = float(max(np.abs(lo_f[:2]).max(), np.abs(hi_f[:2]).max()))
    return {"kind": "step_import", "f0_ghz": float(f0_ghz), "source": Path(path).name,
            "params": {"source": Path(path).name, "cells_per_lambda": cells, "axis": turn,
                       "turned_quarter": bool(quarter)},
            "prims": prims, "port": port,
            "key": {"xyz"[k]: [float(x) for x in key[k]] for k in range(3)},
            "fine_lo": [float(x) for x in lo_f], "fine_hi": [float(x) for x in hi_f],
            "z_aperture": float(z_ap), "outer_radius": outer, "r_aperture": r_ap, "r_fine": float(min(outer, r_fine)),
            "r_input": float(r_in), "report": [list(r) for r in report], "polys": []}


def _pbox_rot(p):
    r = max(p["pts"][0])
    return np.array([-r, -r, min(p["pts"][1])]), np.array([r, r, max(p["pts"][1])])


# ------------------------------------------------------------------ the script
def default_config(G: dict, **kw) -> DeepConfig:
    """Same settings as FeedLab's own feed runs: band ±10 %, 20 cells/λ in the air, end at −40 dB, full model."""
    f0 = G["f0_ghz"]
    base = dict(cells_per_lambda=int(G["params"]["cells_per_lambda"]), air_cells_per_lambda=20, f_lo=0.9 * f0,
                f_hi=1.1 * f0, end_db=40.0, symmetry=1, label=f"STEP {G['source']}")
    base.update(kw)
    return DeepConfig(**base)


def make_script(G: dict, out_dir: str | Path, cfg: DeepConfig | None = None, name: str = "sim_step.py") -> Path:
    cfg = (cfg or default_config(G)).resolved(G["f0_ghz"])
    cfg = replace(cfg, symmetry=1)                       # a drawn feed need not be symmetric: whole model
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {"format": "feedlab-openems-config", "version": 2, "geometry": G, "config": asdict(cfg), "notes": []}
    (out_dir / "feed.json").write_text(json.dumps(payload, indent=1))
    js = json.dumps(payload, ensure_ascii=True).replace("'", "\\u0027")
    path = out_dir / name
    path.write_text(template().replace("@@CONFIG@@", js).replace("@@NAME@@", path.name), encoding="utf-8")
    return path


def template() -> str:
    from . import product
    a = _TEMPLATE.index("def build(sim_path):")
    b = _TEMPLATE.index("def preview():")
    head = _TEMPLATE[:a].replace('"""FeedLab - openEMS full-wave "deep analysis" of a dish feed. Auto-generated.',
                                 f'"""{product.NAME} - openEMS model of a feed imported from a STEP file. Auto-generated.')
    return head + _BUILD + "\n\n" + _TEMPLATE[b:].replace("@@FZ_GHZ@@", "40.0")


def mesh_estimate(G: dict, cfg: DeepConfig) -> dict:
    """Rough size/time/RAM of the run (same mesh rules as the script, uniform-cell approximation)."""
    c = cfg.resolved(G["f0_ghz"])
    lam_min = 299.792458 / c.f_hi
    lam0 = 299.792458 / G["f0_ghz"]
    res = lam_min / c.cells_per_lambda
    air = int(c.air_cells_per_lambda or 0)
    res_air = lam_min / air if 0 < air < c.cells_per_lambda else res
    pad = c.pad_lambda * lam0 + 10 * res_air
    gr = float(c.grading or 1.4)
    n_grade = math.log(res_air / res) / math.log(gr) if res_air > res else 0.0
    grade_len = res * sum(gr ** k for k in range(int(n_grade)))

    def _n(fine_len, air_len):
        return fine_len / res + 2 * n_grade + max(0.0, air_len - 2 * grade_len) / res_air + 16
    r_f = float(G["r_fine"])
    nxy = _n(2 * r_f, 2 * (G["outer_radius"] - r_f) + 2 * pad)
    z_back = _z_back(G, lam0)
    nz = _n(G["z_aperture"], pad - z_back)
    cells = nxy * nxy * nz
    dt = res * 1e-3 / (299792458.0 * 3 ** 0.5)
    bw = (c.f_hi - c.f_lo) * 1e9
    ts = min(c.nr_ts, int(3.0 * (18.0 / (2 * math.pi * 0.5 * bw * dt)) + 60 * (G["z_aperture"] + 2 * pad) / res))
    t_s = cells * ts / 100e6
    return {"cells": int(cells), "nx": int(nxy), "nz": int(nz), "res_mm": res, "timesteps_est": int(ts),
            "ram_mb": cells * 90 / 1e6 + 150, "time_min": t_s / 60.0}


def _z_back(G, lam0):
    P = G["port"]
    return -max(1.25 * lam0, 3 * G["r_input"], 1.5 * float(P.get("a") or 0.0))


_BUILD = r'''def build(sim_path):
    import numpy as np
    from CSXCAD import ContinuousStructure
    from openEMS import openEMS
    from openEMS.physical_constants import C0

    unit = 1e-3
    f0, f_lo, f_hi = G["f0_ghz"] * 1e9, C["f_lo"] * 1e9, C["f_hi"] * 1e9
    lam_min = C0 / f_hi / unit
    lam0 = C0 / f0 / unit
    res = lam_min / C["cells_per_lambda"]
    air = int(C.get("air_cells_per_lambda") or 0)
    res_air = lam_min / air if 0 < air < C["cells_per_lambda"] else res
    GR = float(C.get("grading") or 1.4)
    P = G["port"]
    Z_AP = float(G["z_aperture"])

    FDTD = openEMS(NrTS=int(C["nr_ts"]), EndCriteria=10 ** (-C["end_db"] / 10.0))
    FDTD.SetGaussExcite(0.5 * (f_lo + f_hi), 0.5 * (f_hi - f_lo))
    FDTD.SetBoundaryCond(["PML_8"] * 6)
    CSX = ContinuousStructure()
    FDTD.SetCSX(CSX)
    mesh = CSX.GetGrid()
    mesh.SetDeltaUnit(unit)
    metal = CSX.AddMetal("step_feed")

    for p in G["prims"]:
        k = p["kind"]
        if k == "box":
            metal.AddBox(p["start"], p["stop"], priority=10)
        elif k == "cyl":
            metal.AddCylinder(p["start"], p["stop"], p["r"], priority=10)
        elif k == "shell":
            ro = float(p.get("r_out_model") or p["r_out"])
            ri = float(p["r_in"])
            metal.AddCylindricalShell(p["start"], p["stop"], 0.5 * (ri + ro), ro - ri, priority=10)
        elif k == "poly":
            metal.AddLinPoly(points=np.array(p["pts"]), norm_dir="xyz"[p["axis"]], elevation=p["lo"],
                             length=p["hi"] - p["lo"], priority=10)
        elif k == "rot":
            metal.AddRotPoly(points=np.array(p["pts"]), norm_dir="x", elevation=0, rot_axis="z",
                             angle=[0, 2 * np.pi], priority=10)

    # ---- the input guide continued behind the feed (z < 0) into the back PML, where its port is
    w_in = max(1.0, 2.0 * res)
    z_back = -max(1.25 * lam0, 3 * G["r_input"], 1.5 * float(P.get("a") or 0.0))
    key = {k: list(G["key"][k]) for k in "xyz"}
    if P["kind"] == "rect":
        WA, WB = float(P["a"]), float(P["b"])            # a broad wall along y, b along x: TE10 polarised along x
        metal.AddBox([-(0.5 * WB + w_in), -(0.5 * WA + w_in), z_back], [0.5 * WB + w_in, 0.5 * WA + w_in, 0.0],
                     priority=10)
        CSX.AddMaterial("guide", epsilon=1.0).AddBox([-0.5 * WB, -0.5 * WA, z_back], [0.5 * WB, 0.5 * WA, 0.0],
                                                     priority=20)
        hx, hy = [0.5 * WB, 0.5 * WB + w_in], [0.5 * WA, 0.5 * WA + w_in]
    else:
        R_IN = float(P["r"])
        metal.AddRotPoly(points=np.array([[R_IN + w_in, R_IN + w_in, R_IN, R_IN], [z_back, 0.0, 0.0, z_back]]),
                         norm_dir="x", elevation=0, rot_axis="z", angle=[0, 2 * np.pi], priority=10)
        hx = hy = [R_IN, R_IN + w_in]
    key["x"] += [s * v for v in hx for s in (1, -1)]
    key["y"] += [s * v for v in hy for s in (1, -1)]
    key["z"] += [z_back]

    # ---- mesh: fine (res) over the feed out to r_fine, graded to res_air out to the PML
    try:
        from CSXCAD.SmoothMeshLines import SmoothMeshLines
    except ImportError:
        def SmoothMeshLines(lines, max_res, ratio=1.4):
            v = sorted(set(float(x) for x in lines))
            out = [v[0]]
            for b in v[1:]:
                n = max(1, int(np.ceil((b - out[-1]) / max_res - 1e-9)))
                a0 = out[-1]
                out += [a0 + (b - a0) * k / n for k in range(1, n + 1)]
            return np.array(out)
    dmin = float(C.get("min_cell_frac") or 0.0) * res

    def merge(lines):
        out = []
        for v in sorted(set(float(x) for x in lines)):
            if out and v - out[-1] < dmin:
                out[-1] = 0.5 * (out[-1] + v)
                continue
            out.append(v)
        return out

    def graded(kk, lo, hi, ends):
        inner = merge([v for v in kk if lo <= v <= hi] + [lo, hi])
        inner = list(SmoothMeshLines(np.array(inner), res, ratio=GR))
        outer = merge([v for v in kk if not lo <= v <= hi])
        allv = np.array(sorted(set(inner + [float(e) for e in ends] + outer)))
        return SmoothMeshLines(allv, res_air, ratio=GR)

    pad = C["pad_lambda"] * lam0 + 10 * res_air
    m_f = 1.9 * res
    R_F = float(G["r_fine"])
    R_END = max(abs(v) for v in G["fine_lo"][:2] + G["fine_hi"][:2] + [hx[-1], hy[-1]]) + pad
    Z_END = max(Z_AP, G["fine_hi"][2]) + pad
    Z_BACK = min(z_back, G["fine_lo"][2] - pad)
    mesh.SetLines("x", graded(key["x"], -R_F - m_f, R_F + m_f, (-R_END, R_END)))
    mesh.SetLines("y", graded(key["y"], -R_F - m_f, R_F + m_f, (-R_END, R_END)))
    mesh.SetLines("z", graded(key["z"], min(G["fine_lo"][2], 0.0) - m_f, Z_AP + m_f, (Z_BACK, Z_END)))
    x_lines, y_lines, z_lines = mesh.GetLines("x"), mesh.GetLines("y"), mesh.GetLines("z")

    if P["kind"] == "rect":
        start = [-0.5 * WB, -0.5 * WA, z_lines[10]]
        stop = [0.5 * WB, 0.5 * WA, z_lines[10] + 0.25 * lam0]
        port = FDTD.AddRectWaveGuidePort(0, start, stop, "z", WB * unit, WA * unit, "TE01", 1)
    else:
        start = [-R_IN, -R_IN, z_lines[10]]
        stop = [R_IN, R_IN, z_lines[10] + 0.25 * lam0]
        port = FDTD.AddCircWaveGuidePort(0, start, stop, "z", R_IN * unit, "TE11", 0, 1)
    if stop[2] > -0.05 * lam0:
        raise RuntimeError("input guide too short for the port (z %.2f mm)" % stop[2])

    nf2ff = FDTD.CreateNF2FFBox("nf2ff", [x_lines[10], y_lines[10], z_lines[10]],
                                [x_lines[-11], y_lines[-11], z_lines[-11]], directions=[1, 1, 1, 1, 0, 1])
    if C.get("dump_fields"):
        try:
            dump = CSX.AddDump("Ef_xz", dump_type=10, file_type=0, frequency=[f0])
            dump.AddBox([x_lines[0], 0, z_lines[0]], [x_lines[-1], 0, z_lines[-1]])
        except Exception as e:
            print("field dump not available:", e, flush=True)
    info = dict(nx=len(x_lines), ny=len(y_lines), nz=len(z_lines),
                cells=len(x_lines) * len(y_lines) * len(z_lines), res_mm=res,
                min_cell_mm=float(min(np.diff(x_lines).min(), np.diff(y_lines).min(), np.diff(z_lines).min())))
    print("mesh", info, flush=True)
    return dict(FDTD=FDTD, CSX=CSX, port=port, nf2ff=nf2ff, unit=unit, info=info, Z_AP=Z_AP, PORT_Z=float(stop[2]))
'''


def create_job(G: dict, cfg: DeepConfig, label: str = "", project: dict | None = None) -> Path:
    """A job in FeedLab's openEMS work folder (the tab «Full-wave openEMS» follows it and opens its results)."""
    import time
    from . import openems_local
    base = Path(G["source"]).stem
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = openems_local._slug(f"{stamp}_step_{base}_{G['f0_ghz']:g}GHz_{label}")
    jd = openems_local.work_dir() / name
    i = 1
    while jd.exists():
        jd = openems_local.work_dir() / f"{name}_{i}"
        i += 1
    c = replace(cfg, label=label or f"STEP {base}", openems_root=openems_local.find_install().root or "")
    script = make_script(G, jd, c, name=f"sim_step_{openems_local._slug(base)}.py")
    meta = {"label": c.label, "study": "STEP", "kind": "STEP", "f_ghz": G["f0_ghz"], "created": time.time(),
            "script": script.name, "cells_per_lambda": c.cells_per_lambda,
            "params": {"source": G["source"]}, "project": project or {}}
    try:
        meta["est_time_s"] = 60.0 * float(mesh_estimate(G, c)["time_min"])
    except Exception:
        pass
    (jd / "job.json").write_text(json.dumps(meta, indent=1, default=str))
    return jd


def scripts_zip(G: dict, cfg: DeepConfig) -> bytes:
    """The script, its feed.json and a LEGGIMI/README, for another PC."""
    import io
    import tempfile
    import zipfile
    from . import product
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as td, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        p = make_script(G, Path(td), cfg, name="sim_step.py")
        z.write(p, "sim_step.py")
        z.write(Path(td) / "feed.json", "feed.json")
        z.writestr("LEGGIMI_README.txt", _README.format(
            app=product.NAME, src=G["source"], f=G["f0_ghz"], cells=cfg.cells_per_lambda,
            air=cfg.air_cells_per_lambda,
            parts_it="\n".join(f"  {r['Solido']}: {r['Nel modello openEMS']}" for r in report_rows(G, "it")),
            parts_en="\n".join(f"  {r['Solido']}: {r['Nel modello openEMS']}" for r in report_rows(G, "en"))))
    return buf.getvalue()


_IT = (("air (vacuum): skipped", "aria (vuoto): non serve"), ("feed axis", "asse del feed"),
       ("of the STEP", "dello STEP"), ("aperture to", "apertura verso"),
       ("turned 90° about the axis (broad wall of the guide along y)", "ruotato di 90° sull'asse (lato largo della guida lungo y)"),
       ("input guide", "guida d'ingresso"), ("port", "porta"), ("along x", "lungo x"),
       ("solid of revolution about the feed axis: exact profile", "solido di rivoluzione attorno all'asse: profilo esatto"),
       ("solids of revolution", "solidi di rivoluzione"), ("general solid:", "solido generico:"),
       ("prisms", "prismi"), ("slabs along z of its exact sections", "fette lungo z delle sue sezioni esatte"),
       ("thin curved walls thickened outward by up to", "pareti curve sottili ispessite verso l'esterno fino a"),
       ("polygons", "poligoni"), ("tube", "tubo"), ("rod", "tondino"), ("prism along", "prisma lungo"),
       ("section", "sezione"), ("box", "parallelepipedo"), ("along", "lungo"),
       ("treated as PEC", "trattato come PEC"), ("material", "materiale"))


def report_rows(G: dict, lang: str | None = None) -> list[dict]:
    """The solids and what each one became, for the table of the app (Italian or English)."""
    from . import i18n
    it = (lang or i18n.get_lang()) == "it"
    rows = []
    for a, b in G["report"]:
        if it:
            for en, tx in _IT:
                b = b.replace(en, tx)
        rows.append({"Solido": a, "Nel modello openEMS": b})
    return rows


_README = """{app} - feed da file STEP ({src}) in openEMS, {f:g} GHz / feed from a STEP file in openEMS
Mesh: {cells} celle/lambda nel feed, {air} in aria / cells per wavelength in the feed, in the air.

Solidi dello STEP e come sono nel modello:
{parts_it}

STEP solids and how they are modelled:
{parts_en}

Avvio / Run:          python -u sim_step.py
Anteprima / Preview:  python sim_step.py --preview   (AppCSXCAD, senza simulare / no simulation)
Risultati / Results:  results.json -> {app}, scheda «Full-wave openEMS», «Risultati» / tab «Full-wave openEMS», «Results»
Serve openEMS >= 0.0.36 con i binding Python (numpy, h5py) / needs openEMS >= 0.0.36 with its Python bindings.
"""
