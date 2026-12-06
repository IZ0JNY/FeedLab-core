"""Import a feed from a STEP file (.stp / .step) made in any CAD program.

The STEP file is read with CadQuery / OpenCascade (already used for the STEP export, so nothing new to install on
Windows or in the AppImage). OpenCascade converts the file's length unit (mm, m, inch...) to millimetres by itself.

The feed must be a body of revolution, like every round feed of FeedLab: its axis is found from the cylindrical,
conical and toroidal faces (the largest group of faces sharing one axis), the solid is cut by half-planes through
that axis at several angles, and the cut is the (r, z) profile that FeedLab revolves everywhere else
(FeedGeometry.polygons). So an imported feed goes through the same openEMS model as the built-in feeds: AddRotPoly,
TE11 port in its circular input guide (or the λ/4 plate + WR guide), NF2FF box, 100 cells/λ in the feed.

  * The air inside the feed (bore, horn, chokes, slots) must be the same at every angle, otherwise the file is
    refused (`StepImportError`): a septum, a square horn or a WR transition are not bodies of revolution.
  * Parts outside the field that are not round (square flange, screw holes) are allowed: the profile of the most
    common cut is used and a note says so; they do not change the field inside the feed.
  * z = 0 is the input face (circular guide) and z grows towards the aperture; the input is the end with the
    smaller bore, and `flip=True` turns the feed round when the file has it the other way.
"""
from __future__ import annotations

import math
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .geometry import FeedGeometry
from .waveguide import wavelength_mm

KIND = "step_import"
N_CUTS = 24                  # half-plane cuts, every 15° (offset 7.5° so that screws at 0/45/90° are usually missed)
AIR_TOL_LAMBDA = 0.002       # max difference of the bore between the cuts (fraction of λ) for a body of revolution
AIR_TOL_MM = 0.005


class StepImportError(ValueError):
    """The file cannot be used as a feed. `args[0]` is an Italian message (i18n key), `fmt` its fields."""

    def __init__(self, msg: str, **fmt):
        super().__init__(msg)
        self.msg, self.fmt = msg, fmt


@dataclass
class StepFeed:
    geo: FeedGeometry
    name: str
    unit: str                       # length unit written in the file ("mm", "m", "inch", ...)
    flipped: bool                   # the file had the aperture at the low end
    outer_round: bool               # every cut gives the same outside too
    air_dev_mm: float               # largest difference of the bore between the cuts
    n_solids: int
    notes: list = field(default_factory=list)   # (italian message, fields) pairs for the app


# ------------------------------------------------------------------ file
def file_unit(text: str) -> str:
    """Length unit declared in a STEP file header (OpenCascade converts it to mm anyway)."""
    t = text.upper()
    if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", t) or "'INCH'" in t:
        return "inch"
    if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'FOOT'", t):
        return "ft"
    m = re.search(r"SI_UNIT\s*\(\s*(\.\w+\.|\$)\s*,\s*\.METRE\.", t)
    if m:
        return {".MILLI.": "mm", ".CENTI.": "cm", ".MICRO.": "µm", ".DECI.": "dm", "$": "m"}.get(m.group(1), "mm")
    return "mm"


def _read(path: Path):
    import cadquery as cq
    try:
        wp = cq.importers.importStep(str(path))
    except Exception as e:                           # noqa: BLE001
        raise StepImportError("Il file non si legge come STEP: {err}", err=str(e)[:200]) from e
    solids = [s for v in wp.vals() for s in (v.Solids() if hasattr(v, "Solids") else [])]
    if not solids:
        raise StepImportError("Il file STEP non contiene un solido (solo superfici o linee): esporta il feed come "
                              "corpo solido dal programma CAD.")
    return solids


# ------------------------------------------------------------------ axis
def _axis(solids):
    """(point, direction) of the revolution axis: the cylinder / cone / torus axis that carries most face area."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Sphere, GeomAbs_Torus
    groups = []                     # [point, dir, weight]
    size = max(1.0, max(s.BoundingBox().DiagonalLength for s in solids))
    for s in solids:
        for f in s.Faces():
            ad = BRepAdaptor_Surface(f.wrapped)
            t = ad.GetType()
            if t == GeomAbs_Cylinder:
                ax = ad.Cylinder().Axis()
            elif t == GeomAbs_Cone:
                ax = ad.Cone().Axis()
            elif t == GeomAbs_Torus:
                ax = ad.Torus().Axis()
            elif t == GeomAbs_Sphere:
                continue            # a sphere has no axis of its own
            else:
                continue
            p, d = ax.Location(), ax.Direction()
            cyl = t == GeomAbs_Cylinder
            p = np.array([p.X(), p.Y(), p.Z()]); d = np.array([d.X(), d.Y(), d.Z()])
            d = d / np.linalg.norm(d)
            w = f.Area()
            for g in groups:
                if abs(abs(float(np.dot(g[1], d))) - 1.0) < 1e-6:
                    dp = p - g[0]
                    if np.linalg.norm(dp - np.dot(dp, g[1]) * g[1]) < 1e-4 * size:
                        g[2] += w
                        g[3] = g[3] and cyl
                        break
            else:
                groups.append([p, d, w, cyl])
    if not groups:
        raise StepImportError("Nel file non c'è nessuna superficie cilindrica o conica: non è un feed di "
                              "rivoluzione.")
    p, d, _, _ = max(groups, key=lambda g: g[2])
    # holes: cylinders parallel to the axis but off it (screw holes, dowel holes in the flange)
    holes = 0
    for q, e, _, cyl in groups:
        if cyl and abs(abs(float(np.dot(e, d))) - 1.0) < 1e-6:
            dq = q - p
            if np.linalg.norm(dq - np.dot(dq, d) * d) > 1e-4 * size:
                holes += 1
    _axis.holes = holes
    # foot of the axis nearest the origin, direction with its largest component positive
    p = p - np.dot(p, d) * d
    if d[int(np.argmax(np.abs(d)))] < 0:
        d = -d
    return p, d


def _to_axis(solids, p, d, flip: bool):
    """Solids moved so that the axis is Z, input face at z = 0."""
    import cadquery as cq
    from OCP.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Trsf
    ref = np.array([1.0, 0.0, 0.0]) if abs(d[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    xd = ref - np.dot(ref, d) * d
    xd /= np.linalg.norm(xd)
    tr = gp_Trsf()
    tr.SetTransformation(gp_Ax3(gp_Pnt(*map(float, p)), gp_Dir(*map(float, d)), gp_Dir(*map(float, xd))))
    out = [s.transformShape(cq.Matrix(tr)) for s in solids]
    if flip:
        out = [s.rotate(cq.Vector(0, 0, 0), cq.Vector(1, 0, 0), 180) for s in out]
    zmin = min(s.BoundingBox().zmin for s in out)
    return [s.translate(cq.Vector(0, 0, -zmin)) for s in out]


# ------------------------------------------------------------------ cuts
def _edge_points(edge, step: float):
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Line
    from OCP.TopAbs import TopAbs_REVERSED
    c = BRepAdaptor_Curve(edge.wrapped)
    u0, u1 = c.FirstParameter(), c.LastParameter()
    if c.GetType() == GeomAbs_Line:
        n = 1
    else:
        n = int(min(400, max(4, math.ceil(edge.Length() / step))))
    us = np.linspace(u0, u1, n + 1)
    pts = []
    for u in us:
        q = c.Value(float(u))
        pts.append((q.X(), q.Y(), q.Z()))
    if edge.wrapped.Orientation() == TopAbs_REVERSED:
        pts.reverse()
    return pts


def _wire_points(wire, step: float):
    from OCP.BRepTools import BRepTools_WireExplorer
    import cadquery as cq
    ex = BRepTools_WireExplorer(wire.wrapped)
    pts = []
    while ex.More():
        e = cq.Edge(ex.Current())
        ep = _edge_points(e, step)
        if pts and np.allclose(pts[-1], ep[0], atol=1e-7):
            ep = ep[1:]
        elif pts and np.allclose(pts[-1], ep[-1], atol=1e-7):
            ep = ep[::-1][1:]
        pts.extend(ep)
        ex.Next()
    if len(pts) > 1 and np.allclose(pts[0], pts[-1], atol=1e-7):
        pts = pts[:-1]
    return pts


def _clean(poly, tol=1e-6):
    """drop repeated points and points on a straight line"""
    out = []
    for q in poly:
        if not out or abs(q[0] - out[-1][0]) > tol or abs(q[1] - out[-1][1]) > tol:
            out.append(q)
    if len(out) > 2 and abs(out[0][0] - out[-1][0]) <= tol and abs(out[0][1] - out[-1][1]) <= tol:
        out.pop()
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(cross) < tol * max(1e-9, math.hypot(c[0] - a[0], c[1] - a[1])):
                out.pop(i)
                changed = True
                break
    return out


def _cut(solids, phi_deg: float, r_max: float, z_max: float, step: float):
    """(r, z) polygons of the solids on the half-plane at angle phi (r >= 0), and the number of holes found."""
    import cadquery as cq
    ph = math.radians(phi_deg)
    u = cq.Vector(math.cos(ph), math.sin(ph), 0)
    R, Z = r_max * 1.05 + 1.0, z_max + 1.0
    pts = [u * 0 + cq.Vector(0, 0, -1), u * R + cq.Vector(0, 0, -1), u * R + cq.Vector(0, 0, Z), cq.Vector(0, 0, Z)]
    half = cq.Face.makeFromWires(cq.Wire.makePolygon(pts, close=True))
    polys, holes = [], 0
    for s in solids:
        sec = s.intersect(half)
        for f in sec.Faces():
            w = f.outerWire()
            pp = _wire_points(w, step)
            poly = [(float(x * u.x + y * u.y), float(z)) for x, y, z in pp]
            poly = _clean([(round(max(0.0, r), 9) + 0.0, round(z, 9) + 0.0) for r, z in poly])
            if len(poly) >= 3:
                polys.append(poly)
            holes += len(f.innerWires())
    return polys, holes


def _area(poly) -> float:
    a = 0.0
    for (r0, z0), (r1, z1) in zip(poly, poly[1:] + poly[:1]):
        a += r0 * z1 - r1 * z0
    return 0.5 * a


def _bore(polys, zs):
    """smallest metal radius at each z (np.nan where no metal crosses that z)"""
    out = np.full(len(zs), np.nan)
    for poly in polys:
        p = np.asarray(poly, float)
        q = np.roll(p, -1, axis=0)
        for (r0, z0), (r1, z1) in zip(p, q):
            if abs(z1 - z0) < 1e-9:
                continue
            lo, hi = min(z0, z1), max(z0, z1)
            m = (zs >= lo) & (zs <= hi)
            if m.any():
                r = r0 + (r1 - r0) * (zs[m] - z0) / (z1 - z0)
                out[m] = np.fmin(out[m], r)
    return out


def _profile(polys, step: float):
    """inner wall [(z, r)] from the input face (z = 0) up: the metal nearest the axis at every z. Steps (radius
    changes at one z) become two points with the same z."""
    zv = sorted({round(z, 7) for p in polys for _, z in p})
    prof = []
    for z0, z1 in zip(zv[:-1], zv[1:]):
        if z1 - z0 < 1e-7:
            continue
        e = 1e-6 * max(1.0, z1 - z0)
        r0, r1 = _bore(polys, np.array([z0 + e, z1 - e]))
        if np.isnan(r0) or np.isnan(r1):
            if prof:
                break               # the bore ends: the aperture
            continue
        # the wall may bend inside the interval (arcs are already split into segments, so it is straight)
        if prof and abs(prof[-1][0] - z0) < 1e-9 and abs(prof[-1][1] - r0) < 1e-9:
            prof.append((z1, float(r1)))
        else:
            prof.append((z0, float(r0)))          # start, or a step at z0
            prof.append((z1, float(r1)))
    # drop steps smaller than 1e-5 mm (rounding of the CAD file)
    prof = [q for i, q in enumerate(prof) if i == 0 or abs(q[0] - prof[i - 1][0]) > 1e-7 or abs(q[1] - prof[i - 1][1]) > 1e-5]
    # merge points on one straight line
    out = []
    for q in prof:
        if len(out) >= 2:
            (za, ra), (zb, rb) = out[-2], out[-1]
            cross = (zb - za) * (q[1] - ra) - (rb - ra) * (q[0] - za)
            if abs(cross) < 1e-9 * max(1.0, math.hypot(q[0] - za, q[1] - ra)) and q[0] >= zb:
                out[-1] = q
                continue
        out.append(q)
    return out


# ------------------------------------------------------------------ main
def import_step(src, f_ghz: float, name: str = "", flip: bool | None = None) -> StepFeed:
    """Read a STEP file (path, or the file's bytes) and turn it into a FeedGeometry of kind "step_import".
    flip=None: the input is the end with the smaller bore; True/False forces the other / this way round."""
    tmp = None
    if isinstance(src, (bytes, bytearray)):
        fd, tmp = tempfile.mkstemp(suffix=".step")
        with os.fdopen(fd, "wb") as fh:
            fh.write(src)
        path = Path(tmp)
        text = bytes(src[:200000]).decode("latin-1", "replace")
    else:
        path = Path(src)
        text = path.read_bytes()[:200000].decode("latin-1", "replace")
        name = name or path.name
    try:
        if "ISO-10303-21" not in text[:400].upper():
            raise StepImportError("Il file non è uno STEP (manca l'intestazione ISO-10303-21).")
        solids = _read(path)
    finally:
        if tmp:
            with __import__("contextlib").suppress(OSError):
                os.unlink(tmp)
    lam = wavelength_mm(f_ghz)
    step = max(0.002, lam / 200)
    p, d = _axis(solids)
    n_holes = getattr(_axis, "holes", 0)
    res = _analyse(solids, p, d, False, lam, step)
    auto_flip = False
    if flip is None:
        pr = res["profile"]
        if pr and pr[-1][1] < pr[0][1] * 0.98:          # bore wider at z = 0: the file has the aperture down
            auto_flip = True
    if flip or auto_flip:
        res = _analyse(solids, p, d, True, lam, step)
    flipped = bool(flip or auto_flip)
    prof, polys = res["profile"], res["polys"]
    r_in, r_ap, z_ap = prof[0][1], prof[-1][1], prof[-1][0]
    outer = max(r for poly in polys for r, _ in poly)
    notes = []
    unit = file_unit(text)
    if unit != "mm":
        notes.append(("Unità del file: {unit}, convertite in mm.", {"unit": unit}))
    if not res["outer_round"]:
        notes.append(("Parti esterne non di rivoluzione (flangia quadra, fori delle viti...): nel modello sono "
                      "sostituite dal profilo più frequente; non cambiano il campo dentro il feed.", {}))
    if n_holes and res["outer_round"]:
        notes.append(("Fori fuori asse (viti, spine): {n}. Nel modello openEMS la base è piena: non cambiano il "
                      "campo dentro il feed.", {"n": n_holes}))
    if res["holes"]:
        notes.append(("Cavità chiuse nel metallo ignorate: {n}.", {"n": res["holes"]}))
    if flipped:
        notes.append(("Feed girato: nel file l'ingresso era in alto.", {}))
    params = {"source_file": name or "feed.step", "D_input": 2 * r_in, "D_aperture": 2 * r_ap, "length": z_ap,
              "outer_diameter": 2 * outer, "file_unit": unit}
    geo = FeedGeometry(KIND, float(f_ghz), params, prof, [np.array(poly, float) for poly in polys], float(z_ap),
                       float(r_ap), float(r_in), float(outer),
                       notes=["Feed importato da file STEP"])
    return StepFeed(geo, name or "feed.step", unit, flipped, res["outer_round"], res["air_dev"], len(solids), notes)


def _analyse(solids, p, d, flip, lam, step):
    sol = _to_axis(solids, p, d, flip)
    bb = [s.BoundingBox() for s in sol]
    r_max = max(max(abs(b.xmin), abs(b.xmax), abs(b.ymin), abs(b.ymax)) for b in bb) * math.sqrt(2)
    z_max = max(b.zmax for b in bb)
    cuts = []
    holes = 0
    for k in range(N_CUTS):
        polys, h = _cut(sol, 7.5 + k * 360.0 / N_CUTS, r_max, z_max, step)
        if polys:
            cuts.append(polys)
        holes = max(holes, h)
    if not cuts:
        raise StepImportError("Il taglio lungo l'asse non trova metallo: il solido non è attorno all'asse trovato.")
    zs = np.linspace(0.0, z_max, 2001)[1:-1]
    bores = [_bore(c, zs) for c in cuts]
    ref = bores[0]
    dev = 0.0
    for b in bores[1:]:
        both = ~np.isnan(b) & ~np.isnan(ref)
        if (np.isnan(b) != np.isnan(ref)).sum() > 3:
            dev = max(dev, lam)
        if both.any():
            dev = max(dev, float(np.nanmax(np.abs(b[both] - ref[both]))))
    if dev > max(AIR_TOL_LAMBDA * lam, AIR_TOL_MM):
        raise StepImportError("Il feed non è a simmetria di rivoluzione: l'interno cambia di {dev:.3f} mm girando "
                              "attorno all'asse. Per ora si importano solo feed tondi (guida circolare, coni, "
                              "choke, corrugazioni assiali).", dev=dev)
    areas = np.array([sum(abs(_area(p_)) for p_ in c) for c in cuts])
    med = float(np.median(areas))
    i = int(np.argmin(np.abs(areas - med)))
    outer_round = float(np.max(np.abs(areas - med))) <= 1e-3 * med
    polys = cuts[i]
    prof = _profile(polys, step)
    if len(prof) < 2:
        raise StepImportError("Il feed non ha un foro lungo l'asse: manca la guida d'ingresso.")
    if prof[0][0] > 1e-6:
        raise StepImportError("L'ingresso è chiuso: lungo l'asse il metallo arriva fino alla faccia d'ingresso. "
                              "Serve la guida circolare aperta all'ingresso.")
    if prof[0][1] < 0.02 * lam:
        raise StepImportError("Il foro d'ingresso è troppo piccolo ({d:.3f} mm).", d=2 * prof[0][1])
    # thin parts in the bore between two cuts (a fin, a septum, a screw tip): metal inside the revolved bore
    import cadquery as cq
    zr = [(0.0, 0.0)] + [(r * 0.999, z) for z, r in prof] + [(0.0, prof[-1][0])]
    air = cq.Workplane("XZ").polyline(_clean([(r, z) for r, z in zr])).close().revolve(360, (0, 0, 0), (0, 1, 0)).val()
    inside = sum(s.intersect(air).Volume() for s in sol)
    if inside > 1e-4 * air.Volume():
        raise StepImportError("Il feed non è a simmetria di rivoluzione: dentro la guida c'è del metallo che non gira "
                              "attorno all'asse ({v:.3f} mm³: setto, aletta, vite...). Per ora si importano solo feed "
                              "tondi (guida circolare, coni, choke, corrugazioni assiali).", v=inside)
    return {"polys": polys, "profile": prof, "air_dev": dev, "outer_round": outer_round, "holes": holes}


def cutoff_ok(geo: FeedGeometry) -> bool:
    """True if TE11 propagates in the input guide at the design frequency (1.841 / (2π r) < 1/λ)."""
    return 1.8412 * wavelength_mm(geo.f_ghz) / (2 * math.pi * geo.r_input) < 1.0


# ------------------------------------------------------------------ files of this session
# The app keeps the file's bytes here, under their SHA-1: the feed type "step_import" is then built like any other
# feed, geometry.build("step_import", f, step=<sha>, flip=...), so every tab, the project file and the openEMS jobs
# go through the usual code. A project file carries the bytes too (project.py), and registers them when opened.
REGISTRY: dict = {}            # sha -> (bytes, file name)
_CACHE: dict = {}              # (sha, f, flip) -> StepFeed
_CACHE_SIZE = 16


def register(data: bytes, name: str) -> str:
    import hashlib
    sha = hashlib.sha1(bytes(data)).hexdigest()
    REGISTRY[sha] = (bytes(data), str(name or "feed.step"))
    return sha


def load(sha: str, f_ghz: float, flip: bool | None = None) -> StepFeed:
    """The imported feed at f_ghz (the profile does not depend on the frequency, the arc points do a little)."""
    key = (sha, round(float(f_ghz), 6), flip)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    if sha not in REGISTRY:
        raise StepImportError("Il file STEP del feed importato non è più disponibile: importalo di nuovo.")
    data, name = REGISTRY[sha]
    out = import_step(data, f_ghz, name=name, flip=flip)
    _CACHE[key] = out
    while len(_CACHE) > _CACHE_SIZE:
        _CACHE.pop(next(iter(_CACHE)))
    return out


def build(f_ghz: float, step: str = "", flip: bool | None = None, **_ignored) -> FeedGeometry:
    """geometry.build for kind "step_import": f/D, wall and the CNC options do not change an imported feed."""
    return load(step, f_ghz, flip).geo


def has_rings(geo: FeedGeometry) -> bool:
    """True if the feed has chokes, rings or slots around the bore (more than one metal wall on a radius near the
    aperture): the fast mode-matching model follows only the bore, so it does not apply to such a feed."""
    lam = wavelength_mm(geo.f_ghz)
    zs = np.linspace(max(0.0, geo.z_aperture - 1.5 * lam), geo.z_aperture + 1.5 * lam, 61)
    for z in zs:
        cuts = []
        for poly in geo.polygons:
            p = np.asarray(poly, float)
            q = np.roll(p, -1, axis=0)
            for (r0, z0), (r1, z1) in zip(p, q):
                if abs(z1 - z0) < 1e-9 or not (min(z0, z1) < z < max(z0, z1)):
                    continue
                cuts.append(r0 + (r1 - r0) * (z - z0) / (z1 - z0))
        if len(cuts) > 2:
            return True
    return False


# ------------------------------------------------------------------ matching plate
@dataclass
class StepPlate:
    """λ/4 plate read from a STEP file: the window (a × b, corner radius) through the plate and its length along
    the plate axis. A boss or a spigot around the window makes the window longer than the plate body."""
    name: str
    a: float                        # long side of the window (mm)
    b: float                        # short side
    corner_r: float
    thickness: float                # length of the window through the plate (body + boss)
    body_t: float                   # thickness of the plate body (largest outline)
    outer: float                    # outer diameter (round) or side (square)
    shape: str                      # "round" / "square"
    sections: list                  # stepped window: [{a, b, corner_r, thickness}] from the low face up (one = plain)
    unit: str
    notes: list = field(default_factory=list)


def _plate_axis(solid):
    """normal of the largest plane faces (the plate faces)"""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    best = None
    for f in solid.Faces():
        ad = BRepAdaptor_Surface(f.wrapped)
        if ad.GetType() == GeomAbs_Plane:
            n = ad.Plane().Axis().Direction()
            if best is None or f.Area() > best[0]:
                best = (f.Area(), np.array([n.X(), n.Y(), n.Z()]))
    if best is None:
        raise StepImportError("Nel file non c'è nessuna faccia piana: non è una piastrina.")
    d = best[1] / np.linalg.norm(best[1])
    return d if d[int(np.argmax(np.abs(d)))] > 0 else -d


def _window(wire, step):
    """(a, b, corner radius, centre x, y) of a window outline in the plate plane, long side first"""
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Circle
    pts = np.array(_wire_points(wire, step))[:, :2]
    c = pts.mean(axis=0)
    q = pts - c
    w, v = np.linalg.eigh(q.T @ q)
    ax = v[:, np.argmax(w)]
    u = q @ ax
    t = q @ np.array([-ax[1], ax[0]])
    a, b = float(u.max() - u.min()), float(t.max() - t.min())
    rr = [BRepAdaptor_Curve(e.wrapped).Circle().Radius() for e in wire.Edges()
          if BRepAdaptor_Curve(e.wrapped).GetType() == GeomAbs_Circle]
    r = float(np.median(rr)) if rr else 0.0
    if r >= 0.5 * min(a, b) - 1e-6 and len(rr) >= 2:
        r = 0.5 * min(a, b)          # rounded ends (slot): radius = half the short side
    return max(a, b), min(a, b), r, float(c[0]), float(c[1]), pts


def import_plate(src, name: str = "") -> StepPlate:
    """Read a λ/4 matching plate from a STEP file: the rectangular window near the centre, its corner radius and
    its length (the plate body plus any boss around it). Windows of different size along the axis are a stepped
    transformer (sections)."""
    import cadquery as cq
    from OCP.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Trsf
    tmp = None
    if isinstance(src, (bytes, bytearray)):
        fd, tmp = tempfile.mkstemp(suffix=".step")
        with os.fdopen(fd, "wb") as fh:
            fh.write(src)
        path = Path(tmp)
        text = bytes(src[:200000]).decode("latin-1", "replace")
    else:
        path = Path(src)
        text = path.read_bytes()[:200000].decode("latin-1", "replace")
        name = name or path.name
    try:
        if "ISO-10303-21" not in text[:400].upper():
            raise StepImportError("Il file non è uno STEP (manca l'intestazione ISO-10303-21).")
        solids = _read(path)
    finally:
        if tmp:
            with __import__("contextlib").suppress(OSError):
                os.unlink(tmp)
    body = solids[0]
    for s in solids[1:]:
        body = body.fuse(s)
    d = _plate_axis(body)
    ref = np.array([1.0, 0.0, 0.0]) if abs(d[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    xd = ref - np.dot(ref, d) * d
    xd /= np.linalg.norm(xd)
    bb0 = body.BoundingBox()
    c0 = np.array([bb0.center.x, bb0.center.y, bb0.center.z])
    tr = gp_Trsf()
    tr.SetTransformation(gp_Ax3(gp_Pnt(*map(float, c0)), gp_Dir(*map(float, d)), gp_Dir(*map(float, xd))))
    body = body.transformShape(cq.Matrix(tr))
    bb = body.BoundingBox()
    body = body.translate(cq.Vector(0, 0, -bb.zmin))
    zt = bb.zmax - bb.zmin
    # z levels of the plane faces across the axis: between two of them the plate is a prism
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    zl = {0.0, round(zt, 6)}
    for f in body.Faces():
        ad = BRepAdaptor_Surface(f.wrapped)
        if ad.GetType() == GeomAbs_Plane and abs(abs(ad.Plane().Axis().Direction().Z()) - 1) < 1e-6:
            zl.add(round(f.Center().z, 6))
    zl = sorted(zl)
    R = 2 * max(bb.xlen, bb.ylen)
    secs, outer, shape = [], 0.0, "round"
    area_max = 0.0
    for z0, z1 in zip(zl[:-1], zl[1:]):
        if z1 - z0 < 1e-6:
            continue
        zm = 0.5 * (z0 + z1)
        cut = body.intersect(cq.Face.makePlane(R, R, basePnt=(0, 0, zm), dir=(0, 0, 1)))
        faces = cut.Faces()
        if not faces:
            continue
        win = None                   # the hole around the centre of the plate (not the screw holes)
        cand = []
        for f in faces:
            for w in f.innerWires():
                wb = w.BoundingBox()
                if wb.xmin < 0 < wb.xmax and wb.ymin < 0 < wb.ymax:
                    cand.append((wb.xlen * wb.ylen, w))
        if cand:
            win = min(cand, key=lambda c_: c_[0])[1]
        a_tot = sum(f.Area() for f in faces)
        if a_tot > area_max:
            area_max = a_tot
            ob = faces[0].outerWire().BoundingBox()
            outer = max(ob.xlen, ob.ylen)
            shape = "round" if abs(a_tot + sum(_area_wire(w) for f in faces for w in f.innerWires())
                                   - math.pi * outer ** 2 / 4) < 0.02 * outer ** 2 else "square"
        if win is None:
            continue
        a, b, r, cx, cy, pts = _window(win, 0.01)
        if secs and abs(secs[-1]["a"] - a) < 1e-3 and abs(secs[-1]["b"] - b) < 1e-3 and abs(secs[-1]["corner_r"] - r) < 1e-3:
            secs[-1]["thickness"] += z1 - z0
        else:
            secs.append({"a": a, "b": b, "corner_r": r, "thickness": z1 - z0, "cx": cx, "cy": cy, "pts": pts})
    # a round hole at one end is the feed-side pocket (circular guide), not part of the window
    def _round(q):
        return abs(q["a"] - q["b"]) < 1e-3 and abs(q["corner_r"] - 0.5 * q["a"]) < 1e-3
    pocket, pl_low = None, False
    if len(secs) > 1 and _round(secs[0]) and not _round(secs[-1]):
        pocket, pl_low = secs.pop(0), True
    elif len(secs) > 1 and _round(secs[-1]) and not _round(secs[0]):
        pocket = secs.pop()
        secs.reverse()                 # WR side first, the pocket is on the feed side
    if pocket is not None and len(secs) > 1 and pl_low:
        secs.reverse()                 # pocket at the low end: the WR side is the top
    if pocket is None and len(secs) > 1 and secs[-1]["a"] > secs[0]["a"]:
        secs.reverse()                 # no pocket: the widest window faces the WR guide
    if not secs:
        raise StepImportError("Nella piastrina non c'è una finestra al centro.")
    th = sum(s["thickness"] for s in secs)
    notes = []
    unit = file_unit(text)
    if unit != "mm":
        notes.append(("Unità del file: {unit}, convertite in mm.", {"unit": unit}))
    body_full = _body_thickness(body, zl, R)
    if th > body_full + 1e-3:
        notes.append(("Spallatura attorno alla finestra: la finestra è lunga {t:.2f} mm, il corpo della piastrina "
                      "{c:.2f} mm.", {"t": th, "c": body_full}))
    # a and b of every window along the long side of the window on the WR side (a = along the WR broad wall)
    q0 = secs[0]["pts"] - secs[0]["pts"].mean(axis=0)
    w_, v_ = np.linalg.eigh(q0.T @ q0)
    ax = v_[:, int(np.argmax(w_))]
    for s_ in secs:
        q = s_["pts"] - s_["pts"].mean(axis=0)
        u, t = q @ ax, q @ np.array([-ax[1], ax[0]])
        s_["a"], s_["b"] = float(u.max() - u.min()), float(t.max() - t.min())
    off = max(math.hypot(s["cx"], s["cy"]) for s in secs)
    if off > 0.01:
        notes.append(("Finestra fuori centro di {d:.3f} mm.", {"d": off}))
    for s in secs + ([pocket] if pocket else []):
        s.pop("cx", None); s.pop("cy", None); s.pop("pts", None)
    out = StepPlate(name or "piastrina.step", secs[0]["a"], secs[0]["b"], secs[0]["corner_r"], th, body_full,
                    outer, shape, secs, unit, notes)
    out.pocket = (float(pocket["a"]), float(pocket["thickness"])) if pocket else None
    return out


def _area_wire(w) -> float:
    import cadquery as cq
    try:
        return cq.Face.makeFromWires(w).Area()
    except Exception:            # noqa: BLE001
        return 0.0


def _body_thickness(body, zl, R) -> float:
    """thickness of the plate where its outline is largest (the body, not the boss)"""
    import cadquery as cq
    best, t = 0.0, 0.0
    for z0, z1 in zip(zl[:-1], zl[1:]):
        if z1 - z0 < 1e-6:
            continue
        cut = body.intersect(cq.Face.makePlane(R, R, basePnt=(0, 0, 0.5 * (z0 + z1)), dir=(0, 0, 1)))
        fs = cut.Faces()
        if not fs:
            continue
        ob = max(f.outerWire().BoundingBox().xlen for f in fs)
        if ob > best + 1e-6:
            best, t = ob, z1 - z0
        elif abs(ob - best) <= 1e-6:
            t += z1 - z0
    return t


def plate_payload(pl: StepPlate, wg: str, circ_diam: float, wr_flange_t: float = 5.0) -> dict:
    """openEMS plate dictionary (openems_sim.plate_payload format) for an imported plate on the WR guide `wg`. The
    whole window length is one prism: a boss is modelled as part of the plate (its outside carries no field)."""
    from .waveguide import RECT_WG
    w = RECT_WG[wg]
    out = {"wg": wg, "wr_a": float(w.a_mm), "wr_b": float(w.b_mm), "a": float(pl.a), "b": float(pl.b),
           "corner_r": float(pl.corner_r), "thickness": float(pl.thickness),
           "body_t": float(pl.thickness + (pl.pocket[1] if getattr(pl, "pocket", None) else 0.0)),
           "circ_diam": float(pl.pocket[0] if getattr(pl, "pocket", None) else circ_diam), "outer": float(pl.outer), "shape": pl.shape, "flange_t": wr_flange_t,
           "source_file": pl.name}
    if len(pl.sections) > 1:
        out["sections"] = [{"a": float(s["a"]), "b": float(s["b"]), "corner_r": float(s["corner_r"]),
                            "thickness": float(s["thickness"])} for s in pl.sections]
    return out
