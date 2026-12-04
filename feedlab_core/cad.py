"""CAD export (STEP / STL) and 3D mesh for preview, using CadQuery (OpenCascade)."""
from __future__ import annotations

import hashlib
import math
import pickle
from collections import OrderedDict
from pathlib import Path

import numpy as np

from .geometry import FeedGeometry, RectHornGeometry


# ------------------------------------------------------------------ mesh cache
# OpenCascade booleans and tessellation take from a fraction of a second to several seconds, and Streamlit runs
# the whole page again at every click: the meshes of the 3D previews are kept for the last geometries seen.
_MESH_CACHE: "OrderedDict[str, tuple]" = OrderedDict()
MESH_CACHE_SIZE = 24


def _memo(tag: str, fn, obj, *args):
    """fn(obj, *args) computed once per (tag, content of obj, args); the content is hashed through pickle."""
    try:
        key = tag + hashlib.sha1(pickle.dumps((obj, args), protocol=4)).hexdigest()
    except Exception:                     # not picklable: no cache
        return fn(obj, *args)
    hit = _MESH_CACHE.get(key)
    if hit is not None:
        _MESH_CACHE.move_to_end(key)
        return hit
    out = fn(obj, *args)
    _MESH_CACHE[key] = out
    while len(_MESH_CACHE) > MESH_CACHE_SIZE:
        _MESH_CACHE.popitem(last=False)
    return out


def _cq():
    import cadquery as cq  # heavy import, keep lazy
    return cq


def solid(geo) -> "object":
    """CadQuery Workplane with the metal body of the feed (z = 0 at input flange face)."""
    cq = _cq()
    if isinstance(geo, RectHornGeometry):
        return _rect_solid(geo)
    body = None
    for poly in geo.polygons:
        pts = [(float(r), float(z)) for r, z in poly]
        # sketch in XZ plane (x = radius, z = axis) and revolve about the Z axis
        wp = cq.Workplane("XZ").polyline(pts).close().revolve(360, (0, 0, 0), (0, 1, 0))
        body = wp if body is None else body.union(wp)
    side = geo.params.get("base_square")
    if side:                               # square base (WR flange size): box with the input bore
        t = float(geo.params.get("flange_thickness", 3.0))
        box = cq.Workplane("XY").rect(side, side).extrude(t).cut(
            cq.Workplane("XY").circle(geo.r_input).extrude(t))
        body = body.union(box)
    mnt = getattr(geo, "mount", None)
    if mnt is not None:                    # holes in the input flange (z = 0 face, axis = Z)
        t = float(geo.params.get("flange_thickness", 3.0))
        for h in mnt.feed_holes:
            depth = t if h.kind in ("tap", "cbore_back") else min(t, h.depth or t)
            if h.kind == "tap" and h.depth and geo.params.get("solid_hole_depth"):
                depth = h.depth                    # blind hole in the solid cylinder (CNC option 1)
            body = body.cut(cq.Workplane("XY").center(h.x, h.y).circle(h.dia / 2).extrude(depth))
            if h.kind == "cbore_back" and h.cb_depth > 0:           # head counterbore on the horn side, in the base only: the horn
                z0 = t - h.cb_depth                  # body is never cut (if it covers a head, geometry warns)
                body = body.cut(cq.Workplane("XY").workplane(offset=z0).center(h.x, h.y)
                                .circle(h.cb_dia / 2).extrude(h.cb_depth))
    return body


def _rect_solid(geo: RectHornGeometry):
    """Pyramidal or diagonal horn. With a standard waveguide (params "wg") the base is that guide's real
    flange (square UBR/UG or round MIL UG-383/385/387, Flann/MIL-DTL-3922 hole pattern, dowel holes on the round
    ones); a diagonal horn with a WR guide gets the flange rotated 45° with the WR aperture through the base, a
    step transition WR -> square guide (field along the diagonal). Without a guide: plain square plate."""
    cq = _cq()
    p = geo.params
    a, b, t = p["a"], p["b"], p["wall"]
    Lin, L = p["input_length"], p["axial_length"]
    AH, AE = p["aperture_H"], p["aperture_E"]
    fl, rot = rect_flange(geo)
    tf = flange_thickness(geo)
    outer_wg = cq.Workplane("XY").rect(a + 2 * t, b + 2 * t).extrude(Lin)
    outer_h = (cq.Workplane("XY").workplane(offset=Lin).rect(a + 2 * t, b + 2 * t)
               .workplane(offset=L).rect(AH + 2 * t, AE + 2 * t).loft())
    inner_h = (cq.Workplane("XY").workplane(offset=Lin).rect(a, b)
               .workplane(offset=L).rect(AH, AE).loft())
    if fl is None:
        m = max(8.0, 0.3 * geo.lam)
        flange = cq.Workplane("XY").rect(a + 2 * t + 2 * m, b + 2 * t + 2 * m).extrude(tf)
    elif fl.shape == "square":
        flange = cq.Workplane("XY").rect(fl.A, fl.A).extrude(tf)
    else:
        flange = cq.Workplane("XY").circle(fl.A / 2).extrude(tf)
    if fl is not None and rot:
        flange = flange.rotate((0, 0, 0), (0, 0, 1), rot)
    body = outer_wg.union(outer_h).union(flange)
    if geo.kind == "diagonal_horn" and fl is not None:          # WR aperture (rotated 45°) through the flange,
        from .waveguide import RECT_WG                         # then the square input guide: step transition
        w = RECT_WG[p["wg"]]
        wr = cq.Workplane("XY").rect(w.a_mm, w.b_mm).extrude(tf).rotate((0, 0, 0), (0, 0, 1), rot)
        inner_wg = cq.Workplane("XY").workplane(offset=tf).rect(a, b).extrude(Lin - tf)
        body = body.cut(wr).cut(inner_wg).cut(inner_h)
    else:
        inner_wg = cq.Workplane("XY").rect(a, b).extrude(Lin)
        body = body.cut(inner_wg).cut(inner_h)
    for x, y, d, depth in rect_flange_holes(geo):
        body = body.cut(cq.Workplane("XY").center(x, y).circle(d / 2).extrude(depth))
    return body


def rect_flange(geo: RectHornGeometry):
    """(standard flange or None, rotation in degrees) of a pyramidal / diagonal horn's base."""
    from .flanges import FLANGES
    fl = FLANGES.get(geo.params.get("wg") or "")
    if fl is None:
        return None, 0.0
    return fl, (45.0 if geo.kind == "diagonal_horn" else 0.0)


def flange_thickness(geo: RectHornGeometry) -> float:
    fl, _ = rect_flange(geo)
    return max(3.0, 0.1 * geo.lam) if fl is not None else max(2.0, 0.1 * geo.lam)


def rect_flange_holes(geo: RectHornGeometry) -> list[tuple[float, float, float, float]]:
    """Holes (x, y, diameter, depth) of the standard flange on the horn base: the 4 screw holes through and,
    on round MIL flanges, the 4 dowel holes (3 mm deep)."""
    from .flanges import DOWEL_HOLE_ROUND, flange_hole
    fl, rot = rect_flange(geo)
    if fl is None:
        return []
    tf = flange_thickness(geo)
    if fl.shape == "square":
        pts = [(sx * fl.F, sy * fl.E, flange_hole(fl.wg), tf) for sx in (1, -1) for sy in (1, -1)]
    else:
        r = fl.pcd / 2
        pts = [(r * math.cos(math.radians(a_)), r * math.sin(math.radians(a_)), flange_hole(fl.wg), tf)
               for a_ in (0, 90, 180, 270)]
        pts += [(r * math.cos(math.radians(a_)), r * math.sin(math.radians(a_)), DOWEL_HOLE_ROUND, min(3.0, tf))
                for a_ in (45, 135, 225, 315)]
    c, s_ = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    return [(x * c - y * s_, x * s_ + y * c, d, k) for x, y, d, k in pts]


def export_step(geo, path: str | Path) -> Path:
    cq = _cq()
    path = Path(path)
    cq.exporters.export(solid(geo), str(path), exportType="STEP")
    return path


def export_stl(geo, path: str | Path, tol: float | None = None) -> Path:
    cq = _cq()
    path = Path(path)
    tol = tol or max(0.01, geo.lam / 200)
    cq.exporters.export(solid(geo), str(path), exportType="STL", tolerance=tol, angularTolerance=0.1)
    return path


def mesh_base(geo, above_mm: float = 4.0, tol: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Mesh of the feed base only (z from 0 to flange thickness + above_mm): holes and counterbores at a glance."""
    return _memo("base", _mesh_base, geo, above_mm, tol)


def _mesh_base(geo, above_mm, tol):
    cq = _cq()
    tol = tol or max(0.02, geo.lam / 80)
    t = float(geo.params.get("flange_thickness", 3.0))
    R = float(getattr(geo, "outer_radius", 0) or 50.0) * 2.5 + 10.0
    box = cq.Workplane("XY").workplane(offset=-1.0).rect(R, R).extrude(t + above_mm + 1.0)
    shape = solid(geo).intersect(box).val()
    verts, tris = shape.tessellate(tol, 0.2)
    return np.array([(p.x, p.y, p.z) for p in verts]), np.array(tris, dtype=int)


def mesh(geo, tol: float | None = None, cut: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Triangle mesh (vertices Nx3, faces Mx3) for 3D preview: the real solid, holes, counterbores and square
    base included. cut=True removes the x>0, y>0 quarter to show the inside."""
    return _memo("mesh", _mesh, geo, tol, cut)


def _mesh(geo, tol, cut):
    cq = _cq()
    tol = tol or max(0.02, geo.lam / 60)
    body = solid(geo)
    if cut:
        L = float(getattr(geo, "z_aperture", 0) or geo.length) + 2.0
        R = float(getattr(geo, "outer_radius", 0) or 0.0) * 1.6 + 5.0
        if isinstance(geo, RectHornGeometry):          # pyramidal / diagonal horn: no outer radius, use the
            R = max(R, geo.blockage_diameter() + 60.0)  # aperture diagonal (flange and its holes included)
        elif R < 10.0:
            R = 85.0
        body = body.cut(cq.Workplane("XY").workplane(offset=-1.0).center(R / 2, R / 2).rect(R, R).extrude(L + 2.0))
    shape = body.val()
    from .view3d import FINE_ANGLE           # round faces in ≈ 3° segments: smooth, no stripes (Ivan, 2026-12-04)
    verts, tris = shape.tessellate(tol, FINE_ANGLE)
    v = np.array([(p.x, p.y, p.z) for p in verts])
    f = np.array(tris, dtype=int)
    return v, f


def profile_mesh(geo: FeedGeometry, n_phi: int = 72, cut_deg: float = 0.0):
    """Lightweight surface-of-revolution mesh straight from the polygons (no OpenCascade).
    cut_deg > 0 removes a wedge to show the interior."""
    V, F = [], []
    phi0 = math.radians(cut_deg)
    phis = np.linspace(phi0, 2 * math.pi, n_phi)
    side = geo.params.get("base_square")
    if side:                               # square base: flange rim vertices pushed out to the square
        phis = np.unique(np.concatenate([phis, [a for a in np.arange(1, 8, 2) * math.pi / 4 if a > phi0]]))
    for poly in geo.polygons:
        P = np.vstack([poly, poly[:1]])
        base = len(V)
        for ph in phis:
            sq = 1 / max(abs(math.cos(ph)), abs(math.sin(ph)))
            for r, z in P:
                rr = r * sq if side and abs(r - side / 2) < 1e-6 else r
                V.append((rr * math.cos(ph), rr * math.sin(ph), z))
        n = len(P)
        for i in range(len(phis) - 1):
            for j in range(n - 1):
                a = base + i * n + j; b = a + n
                F.append((a, b, a + 1)); F.append((a + 1, b, b + 1))
    return np.array(V), np.array(F)
