# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""3D detail of the bolted stack  external waveguide flange | λ/4 plate | feed base.

Shows, in one plotly figure, the three parts as they are assembled (or pulled apart along the axis), cut in
half through a chosen pair of holes, with the screws, the alignment pins and the THREADS: the tapped holes
get a real helical thread surface (ISO 60° profile, true pitch) and so do the screw shanks, so it is easy to
see where every screw is threaded. `hole_check` compares the holes of the three parts position by position.

Coordinates: feed base from z = 0 (face against the plate) up; plate from −T to 0; waveguide flange below.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import view3d
from .flanges import CSK, FLANGES, HEADS, MIL_HOLE, PAN, PITCH, SCREWS, WASHER_OD, _rot, hole_role

COL = {"feed": "#c9a227", "plate": "#e0c46c", "guide": "#9fb7d6", "socket": "#0d1117", "pin": "#c3c8ce"}     # pins: steel (silver)
# colours by role: what fixes feed + plate to the external waveguide (orange threads, steel screws) and what
# holds the plate on the feed (magenta threads, purple screws, as in the cross-section sketch)
ROLE_COL = {"flange": {"thread": "#f08c00", "screw": "#56606e", "head": "#353d48", "axis": "#f08c00"},
            "plate": {"thread": "#e64980", "screw": "#9c36b5", "head": "#5f1f70", "axis": "#9c36b5"},
            "pin": {"axis": "#7d8590"}}
ROLE_LEG = {"flange": ("Filetti feed → guida esterna", "Viti feed → guida esterna"),
            "plate": ("Filetti piastrina → feed", "Viti piastrina → feed")}
ROLE_NAME = {"flange": "Foro della flangia", "plate": "Vite piastrina → feed", "pin": "Pin di allineamento"}


# ------------------------------------------------------------------ the stack
@dataclass
class Screw:
    name: str                 # thread, e.g. "M3", "4-40 UNC"
    x: float
    y: float
    z_bear: float             # z of the bearing face under the head
    z_tip: float              # z of the screw end
    head: str                 # "allen" | "flat"
    role: str                 # "flange" | "plate"
    shift: str                # which part it moves with when the view is exploded: "feed" | "guide" | "plate"
    length: str = ""          # commercial length ("16 mm", '1/2"'), "" = not a commercial length
    washer: float = 0.0       # flat washer(s) under the head, total thickness (mm); drawn as a ring (1.1.0)

    @property
    def designation_both(self) -> str:
        """Designation; UNC screws also with the length in mm: «M3×12», «4-40 UNC × 1/2" (12.7 mm)»."""
        L = abs(self.z_tip - self.z_bear) + (self.washer or 0.0)            # whole screw (the washer is under the head)
        if not self.length:
            return self.designation
        return f"{self.designation} ({L:.1f} mm)" if '"' in self.length else self.designation   # metric: mm only

    @property
    def designation(self) -> str:
        """What the tooltip shows: «M3×16», «4-40 UNC × 5/8"»; without a commercial length, the drawn one (≈)."""
        if self.length:
            return (f"{self.name}×{self.length.replace(' mm', '')}" if self.length.endswith(" mm")
                    else f"{self.name} × {self.length}")
        return f"{self.name} × ≈{abs(self.z_tip - self.z_bear):.1f} mm"


@dataclass
class Thread:                 # a tapped hole
    name: str
    x: float
    y: float
    z0: float
    z1: float
    part: str                 # "feed" | "plate" | "guide"
    role: str = "flange"      # "flange" (feed + plate onto the external waveguide) | "plate" (plate → feed)


def guide_thickness(screw: str) -> float:
    """Thickness drawn for the external waveguide flange (enough for the tapped holes of its screws)."""
    return round(max(4.0, 1.6 * SCREWS[screw][0]), 1)


def guide_holes(wg: str, pol: str, screw: str, tapped: bool) -> list[tuple[float, float, float, str]]:
    """Holes of the standard waveguide flange: (x, y, diameter, kind) with kind "tap" | "clear" | "dowel",
    from the flange table (independent of the plate and feed holes, so the check below means something)."""
    fl = FLANGES[wg]
    if fl.shape == "square":
        xy = [(sx * fl.F, sy * fl.E) for sx in (1, -1) for sy in (1, -1)]
        dw = []
    else:
        r = fl.pcd / 2
        xy = [(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in (0, 90, 180, 270)]
        dw = [(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in (45, 135, 225, 315)]
    out = []
    for x, y in xy:
        x, y = _rot(x, y, pol)
        out.append((x, y, SCREWS[screw][1] if tapped else (fl.hole or MIL_HOLE), "tap" if tapped else "clear"))
    for x, y in dw:
        x, y = _rot(x, y, pol)
        out.append((x, y, 1.65, "dowel"))
    return out


def stack(plv, gfeed) -> dict:
    """Parts, screws, tapped holes and pins of the assembly (all in the assembly frame)."""
    pm = plv.mount
    fm = getattr(gfeed, "mount", None)
    T = float(plv.body_t or plv.thickness)
    tb = float(gfeed.params.get("flange_thickness", 3.0))
    tb_tap = max(tb, float(gfeed.params.get("solid_hole_depth") or 0.0))   # blind holes in the solid cylinder
    out = {"T": T, "tb": tb, "screws": [], "threads": [], "pins": [], "guide": None, "pm": pm, "fm": fm}
    if pm is None or fm is None:
        return out
    wg, pol = plv.wg, plv.polarization
    plate_tap = any(h.kind == "tap" for h in pm.plate_holes if hole_role(h) == "flange")
    base_tap = fm.base_holes == "tap"
    feed_side = not plate_tap and not base_tap            # screws from the feed side, threaded in the waveguide flange
    g_screw = fm.thread if base_tap else fm.screw
    from .geometry import MOUNT
    G = float(MOUNT.get("guide_t") or guide_thickness(fm.screw))     # the user's waveguide flange, if measured
    out["guide"] = {"wg": wg, "pol": pol, "G": G, "screw": fm.screw,
                    "holes": guide_holes(wg, pol, fm.screw, tapped=feed_side)}
    zg = -T - G                                           # bottom face of the waveguide flange
    d = SCREWS[g_screw][0]
    in_plate = plate_tap and not base_tap                 # the waveguide screws into the plate (base: no hole/relief)
    if in_plate:
        # drawn at the recommended commercial length (blind in the plate, or into the relief holes of the base)
        from .flanges import guide_screw_length
        room = tb if any(hole_role(h) == "flange" for h in fm.feed_holes) else 0.0
        gl = guide_screw_length(g_screw, G, T, room, "imperial" if "UNC" in g_screw else "metric")
        out["guide_screw"] = gl
        tip = zg + gl[0] - (gl[3] if len(gl) > 3 else 0.0) if gl else -0.3     # washer under the head
        wt = gl[3] if gl and len(gl) > 3 else 0.0
        for h in pm.plate_holes:
            if hole_role(h) == "flange":
                out["screws"].append(Screw(g_screw, h.x, h.y, zg, tip, "allen", "flange", "guide", gl[1] if gl else "", wt))
                out["threads"].append(Thread(g_screw, h.x, h.y, -T, 0.0, "plate"))
    for h in fm.feed_holes:
        role = hole_role(h)
        if role == "flange":
            if in_plate:
                continue                                  # relief hole only: screw and thread are in the plate
            from .flanges import base_tap_screw_length, feed_side_screw_length
            sysu = "imperial" if "UNC" in g_screw else "metric"
            if feed_side:                                 # drawn at the recommended commercial length
                bear = tb - (h.cb_depth if h.kind == "cbore_back" else 0.0)
                gl = feed_side_screw_length(g_screw, bear, T, G, sysu)
                out["guide_screw"] = gl
                tip = bear - gl[0] + gl[3] if gl else -T - min(G - 0.5, max(4.0, 1.5 * d))     # washer under the head
                out["screws"].append(Screw(g_screw, h.x, h.y, bear, tip, "allen", role, "feed", gl[1] if gl else "",
                                           gl[3] if gl and len(gl) > 3 else 0.0))
                out["threads"].append(Thread(g_screw, h.x, h.y, zg, -T, "guide"))
            elif base_tap:
                gl = base_tap_screw_length(g_screw, G, T, tb, sysu)
                out["guide_screw"] = gl
                out["screws"].append(Screw(g_screw, h.x, h.y, zg, zg + gl[0] - gl[3] if gl else tb - 0.3, "allen", role, "guide",
                                           gl[1] if gl else "", gl[3] if gl and len(gl) > 3 else 0.0))
                out["threads"].append(Thread(g_screw, h.x, h.y, 0.0, tb, "feed"))
        elif role == "plate" and h.kind == "tap":
            ps = fm.plate_screw or pm.plate_screw
            ph = next((p for p in pm.plate_holes if abs(p.x - h.x) < 1e-6 and abs(p.y - h.y) < 1e-6), None)
            tap_len = fm.tap_depth or (h.depth or tb)
            out["threads"].append(Thread(ps, h.x, h.y, 0.0, min(tap_len, h.depth or tb, tb_tap), "feed", "plate"))
            if ph is not None:
                flat = ph.kind == "csk"
                bear = -T if flat else -T + ph.cb_depth
                L = fm.screw_len or pm.screw_len
                tip = bear + L if L else bear + (T - ph.cb_depth) + (fm.engagement or 2 * SCREWS[ps][0])
                tip = min(tip, (h.depth or tb) - 0.2)
                lab = (fm.screw_len_label or pm.screw_len_label) if L and abs(tip - bear - L) < 0.05 else ""
                hd_ = "flat" if flat else "pan" if (fm.plate_head or pm.plate_head) == "pan" else "allen"
                out["screws"].append(Screw(ps, h.x, h.y, bear, tip, hd_, role, "plate", lab))
        elif role == "pin":
            depth = h.depth or tb
            # waveguide dowels sit 3 mm (at most) in the flange; plate–feed pins start a hair above the plate's
            # waveguide face, so that their end never lies in the plane of the flange face
            z0 = -T - min(3.0, G - 0.5) + 0.05 if h.kind == "dowel" else -T + 0.05
            # MIL round flanges: the pins stick out of the flange face only ~2.54 mm (Ivan, 2026-12-04)
            prot = getattr(fm, "pin_protrusion", 0.0) or getattr(pm, "pin_protrusion", 0.0)
            z1 = min(depth - 0.2, -T + prot) if (h.kind == "dowel" and prot) else depth - 0.2
            out["pins"].append((h.x, h.y, h.dia, z0, z1))
    # pins too short to reach the feed base (thick plate): they end in the plate, still drawn
    prot = getattr(fm, "pin_protrusion", 0.0) or getattr(pm, "pin_protrusion", 0.0)
    for h in pm.plate_holes:
        if h.kind == "dowel" and prot and not any(abs(p[0] - h.x) < 1e-6 and abs(p[1] - h.y) < 1e-6 for p in out["pins"]):
            out["pins"].append((h.x, h.y, h.dia, -T - min(3.0, G - 0.5) + 0.05, -T + prot))
    return out


# ------------------------------------------------------------------ hole check
def _dia(mm: float, system: str = "metric") -> str:
    """Hole diameter for the hole table: always mm, with UNC screws the inch value too (Ivan's rule: both units
    only on holes and screws); the same 2 decimals in every column (the table showed «Ø3.05» for the flange and
    «Ø3.048» for the plate, without unit, check 1.0.4)."""
    t = f"Ø{mm:.2f} mm"
    return f'{t} ({mm / 25.4:.3f}")' if system == "imperial" else t


def _desc(h, name: str = "", tap_len: float | None = None, system: str = "metric") -> str:
    if h is None:
        return "—"
    if h.kind == "tap":
        return f"{name} filettato" + (" passante" if tap_len is None else f" prof. {tap_len:.1f} mm")
    if h.kind in ("dowel", "pin"):
        return f"{_dia(h.dia, system)} pin"
    s = f"{_dia(h.dia, system)} passante"
    if h.kind == "csk":
        s += f", svasatura {_dia(h.cb_dia, system)}"
    elif h.cb_dia and h.cb_depth:
        s += f", lamatura {_dia(h.cb_dia, system)}"
    return s


def hole_check(plv, gfeed, system: str | None = None) -> tuple[list[dict], float, list[str]]:
    """Rows (one per hole position) comparing waveguide flange, plate and feed base; the largest position
    offset (mm) and the problems found (holes missing in a part, through holes too small for the screw)."""
    st = stack(plv, gfeed)
    pm, fm = st["pm"], st["fm"]
    if pm is None or fm is None:
        return [], 0.0, []
    rows, problems, worst = [], [], 0.0
    if system is None:
        system = "imperial" if "UNC" in (fm.screw or "") else "metric"
    guide = st["guide"]["holes"] if st["guide"] else []
    screws = {(round(s.x, 3), round(s.y, 3)): s for s in st["screws"]}

    def near(lst, x, y, key=lambda h: (h.x, h.y)):
        best = min(lst, key=lambda h: math.hypot(key(h)[0] - x, key(h)[1] - y), default=None)
        if best is None:
            return None, math.inf
        bx, by = key(best)
        return best, math.hypot(bx - x, by - y)

    for ph in pm.plate_holes:
        role = hole_role(ph)
        fh, df = near(fm.feed_holes, ph.x, ph.y)
        if df > 0.5:
            fh = None
        off = df if fh is not None else math.inf
        gh = None
        if role in ("flange", "pin"):
            gh, dg = near(guide, ph.x, ph.y, key=lambda g: (g[0], g[1]))
            if dg > 0.5:
                gh = None
            else:
                off = max(off, dg)
        sc = screws.get((round(ph.x, 3), round(ph.y, 3)))
        name = sc.designation if sc else ""
        no_base = fh is None and role == "flange" and fm.base_holes == "none"   # screws end in the plate
        if no_base:
            off = dg if gh is not None else math.inf
        ok = (fh is not None or no_base) and (role == "plate" or gh is not None) and off < 0.01
        why = ""
        if (fh is None and not no_base) or (role != "plate" and gh is None):
            why = "manca il foro corrispondente"
        elif off >= 0.01:
            why = f"fori spostati di {off:.2f} mm"
        elif sc is not None:
            dmaj = SCREWS[sc.name][0]
            # every through hole the screw crosses must be larger than its thread
            crossed = [h for h in (ph, fh) if h is not None and h.kind not in ("tap", "dowel", "pin")]
            if role == "flange" and gh is not None and gh[3] == "clear":
                crossed.append(type(ph)(gh[0], gh[1], gh[2], "clear", ""))
            small = [h.dia for h in crossed if h.dia <= dmaj]
            if small:
                ok, why = False, f"foro {_dia(min(small), system)} troppo piccolo per la vite {sc.name}"
        if not ok:
            problems.append(why)
        worst = max(worst, off if math.isfinite(off) else 0.0)
        g_txt = "—"
        if gh is not None:
            g_txt = (f"{st['guide']['screw']} filettato passante" if gh[3] == "tap" else
                     f"{_dia(gh[2], system)} pin" if gh[3] == "dowel" else f"{_dia(gh[2], system)} passante")
        f_name = (fm.thread if fm.base_holes == "tap" else "") if role == "flange" else (fm.plate_screw or "")
        f_len = None if (fh is None or fh.depth is None) else (fm.tap_depth or fh.depth)
        rows.append({"Foro": ROLE_NAME[role], "x (mm)": round(ph.x, 2), "y (mm)": round(ph.y, 2),
                     "Flangia della guida": g_txt if role != "plate" else "—",
                     "Piastrina": _desc(ph, fm.screw, system=system),
                     "Base del feed": "nessun foro (vite nella piastrina)" if no_base else _desc(fh, f_name, f_len, system),
                     "Vite": name or "—",
                     "Esito": "✓ coincidono" if ok else "⚠ " + why})
    return rows, worst, problems


# ------------------------------------------------------------------ meshes
class _Acc:
    """Triangles collected per group (one plotly trace each)."""

    def __init__(self):
        self.v, self.f, self.n = [], [], 0

    def add(self, v, f):
        if len(f) == 0:
            return
        self.v.append(np.asarray(v, float))
        self.f.append(np.asarray(f, int) + self.n)
        self.n += len(v)

    def arrays(self):
        if not self.v:
            return None
        return np.vstack(self.v), np.vstack(self.f)


def _grid_faces(nz, nt, wrap):
    """Quads of an nz × nt vertex grid (row-major), split in triangles; wrap closes the θ seam."""
    cols = nt if wrap else nt - 1
    f = []
    for i in range(nz - 1):
        for j in range(cols):
            a, b = i * nt + j, i * nt + (j + 1) % nt
            c, d = a + nt, b + nt
            f += [(a, b, d), (a, d, c)]
    return np.array(f, int).reshape(-1, 3)


# small clearances (mm) so that no two surfaces of the view coincide: coincident surfaces flicker (z-fighting)
# when the view is rotated
GAP_THREAD = 0.05     # internal thread root inside the bore opened to the major diameter
GAP_SCREW = 0.16      # screw crest inside the internal thread root (> the chord error of the sampled profiles)
GAP_HEAD = 0.04       # screw head just off its bearing face (counterbore floor, flange face)


def _thread_r(theta, z, pitch, r_hi, r_lo, internal=False):
    """ISO-like 60° thread: radius between r_lo and r_hi along a helix of the given pitch (right hand).
    Internal and external threads use the same phase, so a screw sits inside its tapped hole (its crest in the
    root of the hole) instead of crossing it."""
    u = np.mod(z / pitch - theta / (2 * math.pi), 1.0)
    tri = 1.0 - np.abs(2 * u - 1.0)
    s = np.clip((tri - 0.125) / 0.75, 0.0, 1.0)            # flats at crest and root
    return r_lo + (r_hi - r_lo) * s


def _revolve(acc, cx, cy, z0, z1, rfun, cut, nz, nth=48, solid=True, r_out=None, caps=True):
    """Surface r = rfun(θ, z) around (cx, cy) between z0 and z1. cut = φ (radians) keeps only the half
    sin(θ − φ) ≤ 0 and closes it with the section faces in the cut plane: through the axis for a solid,
    between r and r_out for an annular part (internal thread). cut None: whole surface."""
    if cut is None:
        th = np.linspace(0, 2 * math.pi, nth, endpoint=False)
        wrap = True
    else:
        th = np.linspace(cut - math.pi, cut, nth // 2 + 1)
        wrap = False
    zz = np.linspace(z0, z1, max(nz, 2))
    Z, TH = np.meshgrid(zz, th, indexing="ij")
    R = rfun(TH, Z)
    V = np.stack([cx + R * np.cos(TH), cy + R * np.sin(TH), Z], -1).reshape(-1, 3)
    acc.add(V, _grid_faces(len(zz), len(th), wrap))
    nt = len(th)
    if cut is not None:                                    # section faces in the cut plane
        for j in (0, nt - 1):
            r_in = R[:, j]
            ang = th[j]
            if solid:
                continue
            ro = np.full_like(r_in, r_out)
            P = np.concatenate([np.stack([cx + r_in * math.cos(ang), cy + r_in * math.sin(ang), zz], -1),
                                np.stack([cx + ro * math.cos(ang), cy + ro * math.sin(ang), zz], -1)])
            n = len(zz)
            acc.add(P, np.array([(i, i + 1, n + i + 1) for i in range(n - 1)] + [(i, n + i + 1, n + i) for i in range(n - 1)]))
        if solid:                                          # strip across the axis: left edge to right edge
            rl, rr = R[:, 0], R[:, -1]
            P = np.concatenate([np.stack([cx + rl * math.cos(th[0]), cy + rl * math.sin(th[0]), zz], -1),
                                np.stack([cx + rr * math.cos(th[-1]), cy + rr * math.sin(th[-1]), zz], -1)])
            n = len(zz)
            acc.add(P, np.array([(i, i + 1, n + i + 1) for i in range(n - 1)] + [(i, n + i + 1, n + i) for i in range(n - 1)]))
    if solid and caps:                                     # end discs (fans from the axis)
        for k in (0, len(zz) - 1):
            ring = np.stack([cx + R[k] * np.cos(th), cy + R[k] * np.sin(th), np.full(nt, zz[k])], -1)
            P = np.vstack([[cx, cy, zz[k]], ring])
            m = nt if wrap else nt - 1
            acc.add(P, np.array([(0, 1 + j, 1 + (j + 1) % nt) for j in range(m)]))


def _clip(pts, cut):
    """Part of a convex polygon on the visible side of the cut plane (through the z axis)."""
    if cut is None:
        return pts
    n = np.array([-math.sin(cut), math.cos(cut)])
    out = []
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        da, db = float(n @ a), float(n @ b)
        if da <= 0:
            out.append(a)
        if (da < 0 < db) or (db < 0 < da):
            out.append(a + (b - a) * da / (da - db))
    return np.array(out)


def _polygon(acc, pts, z, cut=None):
    """Flat convex polygon (fan) at height z, clipped by the cut plane."""
    pts = _clip(np.asarray(pts, float), cut)
    if len(pts) < 3:
        return
    c = np.mean(pts, axis=0)
    P = np.vstack([[c[0], c[1], z], np.column_stack([pts, np.full(len(pts), z)])])
    n = len(pts)
    acc.add(P, np.array([(0, 1 + j, 1 + (j + 1) % n) for j in range(n)]))


def _thread_dims(name):
    d = SCREWS[name][0]
    p = PITCH.get(name, 0.5)
    return d / 2, d / 2 - 0.6134 * p, d / 2 - 0.5413 * p, p   # major, external minor, internal minor, pitch


def _screw_mesh(sh, hd, sk, s: Screw, cut, dz, lite: bool = False):
    r_maj, r_min, _, p = _thread_dims(s.name)
    up = s.z_tip > s.z_bear                                # shank goes up from the head
    # head a hair off its bearing face (no coincident faces with the counterbore floor or the flange)
    wt = float(getattr(s, "washer", 0.0) or 0.0)
    if wt > 0:                                             # flat washer: ring on the bearing face, head on top of it
        w_od = WASHER_OD.get(s.name, 2.2 * 2 * r_maj)
        zw0 = s.z_bear
        zw1 = s.z_bear - wt if up else s.z_bear + wt
        lo_w, hi_w = sorted((zw0, zw1))
        _revolve(hd, s.x, s.y, lo_w + dz, hi_w + dz, lambda th, z: w_od / 2 + 0 * th, cut, 2, 40)
        s = Screw(s.name, s.x, s.y, zw1, s.z_tip, s.head, s.role, s.shift)
    s = Screw(s.name, s.x, s.y, s.z_bear + (-GAP_HEAD if up else GAP_HEAD), s.z_tip, s.head, s.role, s.shift)
    z0, z1 = sorted((s.z_bear, s.z_tip))
    if lite:                                               # whole view: plain shank (light mesh, smooth rotation)
        _revolve(sh, s.x, s.y, z0 + dz, z1 + dz, lambda th, z: r_maj - GAP_SCREW + 0 * th, cut, 2, 48)
    else:
        nz = int(abs(z1 - z0) / p * 10) + 2
        _revolve(sh, s.x, s.y, z0 + dz, z1 + dz, lambda th, z: _thread_r(th, z - dz, p, r_maj - GAP_SCREW, r_min),
                 cut, nz, 40)
    sgn = -1 if up else 1                                  # the head is on the other side of the bearing face
    if s.head == "flat":
        dk, k, _ = CSK.get(s.name, (2 * r_maj * 1.9, r_maj, 90))
        zb, zt = s.z_bear, s.z_bear - sgn * k              # z_bear = surface of the countersink (head top)
        lo, hi = sorted((zb, zt))
        top = zb
        _revolve(hd, s.x, s.y, lo + dz, hi + dz,
                 lambda th, z: r_maj + (dk / 2 - r_maj) * (1 - np.abs(z - dz - top) / k) + 0 * th, cut, 6, 40)
        face = top
        w, a = 0.5 * dk, 0.12 * dk
        for ang in (0.0, math.pi / 2):                     # Phillips cross
            ca, sa = math.cos(ang), math.sin(ang)
            pts = np.array([(-w / 2, -a / 2), (w / 2, -a / 2), (w / 2, a / 2), (-w / 2, a / 2)])
            pts = np.column_stack([s.x + pts[:, 0] * ca - pts[:, 1] * sa, s.y + pts[:, 0] * sa + pts[:, 1] * ca])
            _polygon(sk, pts, face + dz + sgn * 0.02, cut)
        return
    dh, kh = (PAN if s.head == "pan" else HEADS).get(s.name, (1.7 * 2 * r_maj, 2 * r_maj))
    zf = s.z_bear + sgn * kh                               # free face of the head
    lo, hi = sorted((s.z_bear, zf))
    _revolve(hd, s.x, s.y, lo + dz, hi + dz, lambda th, z: dh / 2 + 0 * th, cut, 2, 40)
    if s.head == "pan":                                    # Phillips cross on the pan head
        w, a = 0.5 * dh, 0.12 * dh
        for ang in (0.0, math.pi / 2):
            ca, sa = math.cos(ang), math.sin(ang)
            pts = np.array([(-w / 2, -a / 2), (w / 2, -a / 2), (w / 2, a / 2), (-w / 2, a / 2)])
            pts = np.column_stack([s.x + pts[:, 0] * ca - pts[:, 1] * sa, s.y + pts[:, 0] * sa + pts[:, 1] * ca])
            _polygon(sk, pts, zf + dz + sgn * 0.02, cut)
        return
    sw = 0.8 * 2 * r_maj / math.sqrt(3)                    # hex socket (across flats ≈ 0.8 d)
    hexa = np.array([(s.x + sw * math.cos(math.pi / 6 + k * math.pi / 3), s.y + sw * math.sin(math.pi / 6 + k * math.pi / 3))
                     for k in range(6)])
    _polygon(sk, hexa, zf + dz + sgn * 0.02, cut)


def _ang(x, y, a):
    """Angle of (x, y) measured counter-clockwise from a, in [0, 2π)."""
    return (math.atan2(y, x) - a) % (2 * math.pi)


def _wall(cut, x, y):
    """Local cut plane (φ for _revolve) of an item lying on a wall of the removed wedge, else None.
    cut = (a, b): the wedge a < θ < b (counter-clockwise) is removed."""
    if cut is None or math.hypot(x, y) < 1e-9:
        return None
    a, b = cut
    da = _ang(x, y, a)
    if min(da, 2 * math.pi - da) < 1e-6:
        return a                                           # removed side: towards increasing angle
    db = _ang(x, y, b)
    if min(db, 2 * math.pi - db) < 1e-6:
        return b + math.pi                                 # removed side: towards decreasing angle
    return None


def _keep(cut, x, y, r=0.0):
    """True when an item at (x, y) is outside the removed wedge (or on one of its walls)."""
    if cut is None or _wall(cut, x, y) is not None:
        return True
    a, b = cut
    return not (0 < _ang(x, y, a) < (b - a) % (2 * math.pi))


# ------------------------------------------------------------------ CAD parts (OpenCascade)
def _wedge(cq, cut, R, z0, h):
    """Prism removing the wedge a < θ < b around the z axis."""
    a, b = cut
    if b <= a:
        b += 2 * math.pi
    pts = [(0.0, 0.0)] + [(4 * R * math.cos(t), 4 * R * math.sin(t)) for t in np.linspace(a, b, 24)]
    return cq.Workplane("XY").workplane(offset=z0).polyline(pts).close().extrude(h)


def _parts(plv, gfeed, cut, above, tol, fine=False):
    """Meshes of feed base, plate and waveguide flange (tapped holes opened to the major diameter: the
    thread is drawn as its own surface)."""
    import cadquery as cq

    from . import cad, plate as plate_mod
    from .waveguide import RECT_WG
    s = stack(plv, gfeed)
    T, tb = s["T"], s["tb"]
    # how much horn above the base and waveguide below the flange: about half / one broad wall of the
    # waveguide (Ivan, 2026-12-03: longer stubs make the assembly easier to read)
    a_ref = max(RECT_WG[plv.wg].a_mm if plv.wg in RECT_WG else 10.0, 0.5 * plv.outer)
    if above is None:
        above = max(3.0, FEED_STUB * a_ref)
        above = max(above, float(gfeed.params.get("solid_hole_depth") or 0.0) - tb + 2.0)   # whole blind holes
    R = max(plv.outer, 2 * float(getattr(gfeed, "outer_radius", 0) or 30.0)) + 20.0
    # only the base and the first millimetres of the horn, no wider than the base (a corrugated horn's big
    # flanges or chokes would otherwise hide the detail)
    w = max(plv.outer, float(gfeed.params.get("flange_diam") or 0.0), float(gfeed.params.get("base_square") or 0.0)) + 2.0
    # cropped by a square for a square base, by a circle for a round one: a square crop made the round head of a
    # corrugated horn look square in the cut-away and round in the whole view (Ivan, 2026-12-04, 76 GHz)
    _crop = cq.Workplane("XY").workplane(offset=-1.0)
    _crop = (_crop.rect(w, w) if gfeed.params.get("base_square") else _crop.circle(w / 2)).extrude(tb + above + 1.0)
    feed = cad.solid(gfeed) if fine else cad.solid(gfeed).intersect(_crop)
    # plate_solid has the feed side at z = 0 and the WR side (λ/4 aperture, counterbores) at z = T: mirror it so
    # that the WR side faces the waveguide (z = −T) and the feed side touches the base (z = 0)
    pl = plate_mod.plate_solid(plv).mirror("XY")
    gd = None
    if s["guide"]:
        g = s["guide"]
        fl = FLANGES[g["wg"]]
        G = g["G"]
        w = RECT_WG[g["wg"]]
        a, b = (w.a_mm, w.b_mm) if g["pol"] == "V" else (w.b_mm, w.a_mm)
        wall = max(1.0, 0.1 * w.a_mm)
        z0 = -T - G
        gd = (cq.Workplane("XY").workplane(offset=z0).circle(fl.A / 2) if fl.shape == "round" else
              cq.Workplane("XY").workplane(offset=z0).rect(fl.A, fl.A)).extrude(G)
        L = GUIDE_STUB * a_ref                             # waveguide section below the flange
        tube = cq.Workplane("XY").workplane(offset=z0 - L).rect(a + 2 * wall, b + 2 * wall).extrude(L)
        gd = gd.union(tube).cut(cq.Workplane("XY").workplane(offset=z0 - L - 1).rect(a, b).extrude(L + G + 2))
        for x, y, dia, kind in g["holes"]:
            dd = 2 * _thread_dims(g["screw"])[0] if kind == "tap" else dia
            if kind == "dowel":                            # blind, from the face against the plate (z = −T)
                hd = min(3.0, G - 0.5) + 0.1
                gd = gd.cut(cq.Workplane("XY").workplane(offset=-T - hd).center(x, y).circle(dd / 2).extrude(hd + 0.1))
            else:
                gd = gd.cut(cq.Workplane("XY").workplane(offset=z0 - 0.1).center(x, y).circle(dd / 2).extrude(G + 0.2))
    for th in s["threads"]:                                # open the tapped holes to the major diameter
        r = _thread_dims(th.name)[0]
        cyl = cq.Workplane("XY").workplane(offset=th.z0 - 0.01).center(th.x, th.y).circle(r).extrude(th.z1 - th.z0 + 0.02)
        if th.part == "feed":
            feed = feed.cut(cyl)
        elif th.part == "plate":
            pl = pl.cut(cyl)
        elif gd is not None:
            gd = gd.cut(cyl)
    out = {}
    for key, body in (("feed", feed), ("plate", pl), ("guide", gd)):
        if body is None:
            continue
        if cut is not None:
            body = body.cut(_wedge(cq, cut, R, -T - 60.0 - 2 * a_ref, tb + above + 140.0 + 2 * a_ref))
        # fine (whole view): the whole horn, curved faces in ~0.07 rad segments and the edges of every face, so
        # the parts read as machined metal and not as flat blocks (Ivan, 2026-12-03)
        v, f = body.val().tessellate(tol, view3d.FINE_ANGLE)
        out[key] = (np.array([(p.x, p.y, p.z) for p in v]), np.array(f, dtype=int))
        if fine:
            out[key + "_edges"] = _edge_lines(body.val())
    return out


def _edge_lines(shape) -> np.ndarray:
    """Polylines of the edges of a solid (NaN rows between edges), for the outline of the parts."""
    rows = []
    for e in shape.Edges():
        n = 2 if e.geomType() == "LINE" else max(8, int(e.Length() / 0.4) + 2)
        n = min(n, 96)
        rows.append(np.array([(p.x, p.y, p.z) for p in e.positions(np.linspace(0.0, 1.0, n))]))
        rows.append(np.full((1, 3), np.nan))
    return np.vstack(rows) if rows else np.zeros((0, 3))


# lengths relative to a_ref = the larger of the broad wall a of the waveguide and half the plate width
FEED_STUB = 0.6      # horn above the feed base (at least 3 mm)
GUIDE_STUB = 1.0     # waveguide below its flange


def parts_mesh(plv, gfeed, cut=None, above=None, tol=None, fine=False):
    from .cad import _memo
    tol = tol or max(0.02, min(0.08, plv.outer / 600))
    return _memo("asm", lambda o, c, a, t, fi: _parts(o[0], o[1], c, a, t, fi), (plv, gfeed), cut, above, tol, fine)


# ------------------------------------------------------------------ figure
CUT_AWAY = "Spaccato: fori della flangia + viti piastrina → feed o pin"
CUT_FLANGE = "Sezione attraverso i fori della flangia"
CUT_OTHER = "Sezione attraverso le viti piastrina → feed o i pin"


def cut_angles(plv) -> dict:
    """Cuts offered, label → removed wedge (a, b). The same three labels for every scheme (the widget keeps its
    choice): a cut-away through a flange hole and a plate → feed screw (or a pin) at the same time, and half
    sections through each kind of hole; a cut that does not exist for the scheme falls back to another one."""
    m = plv.mount
    pol = (math.pi / 2, 3 * math.pi / 2)
    if m is None:
        return {CUT_AWAY: pol, CUT_FLANGE: pol, CUT_OTHER: pol}
    ang = {}
    for role in ("flange", "plate", "pin"):
        hs = [math.atan2(h.y, h.x) for h in m.plate_holes if hole_role(h) == role]
        if hs:
            ang[role] = hs
    half = {r: (v[0], v[0] + math.pi) for r, v in ang.items()}
    flange = half.get("flange", pol)
    other = half.get("plate") or half.get("pin") or flange
    away = None
    if "flange" in ang:
        a = ang["flange"][0]
        # second wall: a screw/pin 80°…180° further on, so that the opening is wide enough to look in
        opts = sorted(((t - a) % (2 * math.pi), t) for t in ang.get("plate", []) + ang.get("pin", []))
        ok = [t for d, t in opts if math.radians(80) <= d <= math.pi + 1e-9]
        if ok:
            away = (a, ok[0])
    return {CUT_AWAY: away or flange, CUT_FLANGE: flange, CUT_OTHER: other}


def assembly_fig(plv, gfeed, cut: tuple | None = None, screws: bool = True, guide: bool = True,
                 explode: float = 0.0, height: int | None = None, feed_color: str | None = None, below: bool = False,
                 transparent: bool = False, whole: bool = False, frame_w: int = 1040):
    """whole=True: the WHOLE feed horn mounted on the plate (and waveguide flange), not cut, opaque, with light
    screws and no thread surfaces or hole axes: a smooth view to rotate next to the cut-away (Ivan, 2026-12-03).
    `assembly_pair` builds the two with the same view direction and frame height."""
    import plotly.graph_objects as go

    s = stack(plv, gfeed)
    T = s["T"]
    if whole:
        cut, transparent = None, False
        parts = parts_mesh(plv, gfeed, None, fine=True)     # the whole horn, smooth curved faces, edges
    else:
        parts = parts_mesh(plv, gfeed, cut)
    dz = {"feed": 0.0, "plate": -explode, "guide": -2.6 * explode}
    fig = go.Figure()
    # smooth metal surfaces, light from the upper left (view3d.surface; Ivan 2026-12-04: no stripes)
    eye = _eye(cut, ZOOM + 0.02 * explode)              # pulled apart: taller stack, camera further back
    if below:                                              # from the waveguide side: counterbores of the plate
        eye = dict(x=eye["x"] * 0.8, y=eye["y"] * 0.8, z=-1.3 * (ZOOM + 0.02 * explode))
    _e3 = (eye["x"], eye["y"], eye["z"])                 # shading seen from this view (view3d.shade)
    # plotly's default light position: with the orthographic camera a light "at the viewer" left every face dark
    names = {"feed": "Feed" if whole else "Base del feed", "plate": "Piastrina λ/4", "guide": "Flangia della guida"}
    # see-through parts (Ivan, 2026-12-03): screws, heads and their counterbores show inside the metal
    part_op = PART_OPACITY if transparent else 1.0
    for key in ("feed", "plate", "guide"):
        if key not in parts or (key == "guide" and not guide):
            continue
        v, f = parts[key]
        col = feed_color if (key == "feed" and feed_color) else COL[key]
        fig.add_trace(go.Mesh3d(x=v[:, 0], y=v[:, 1], z=v[:, 2] + dz[key], i=f[:, 0], j=f[:, 1], k=f[:, 2],
                                opacity=part_op, **view3d.surface(v, f, col, _e3),
                                name=names[key], showlegend=True, hoverinfo="name"))
        e = parts.get(key + "_edges")
        if whole and e is not None and len(e):
            fig.add_trace(go.Scatter3d(x=e[:, 0], y=e[:, 1], z=e[:, 2] + dz[key], mode="lines", hoverinfo="skip",
                                       showlegend=False, name="", line=dict(color=_darker(col), width=2)))
    thr = {"flange": _Acc(), "plate": _Acc()}
    sh = {"flange": _Acc(), "plate": _Acc()}
    hd = {"flange": _Acc(), "plate": _Acc()}
    sk, pins = _Acc(), _Acc()
    for t in ([] if whole else s["threads"]):
        if t.part == "guide" and not guide:
            continue
        if not _keep(cut, t.x, t.y, 0):
            continue
        r_maj, _, r_in, p = _thread_dims(t.name)
        c = _wall(cut, t.x, t.y)
        o = dz[t.part]
        _revolve(thr[t.role], t.x, t.y, t.z0 + o, t.z1 + o, lambda th, z, o=o: _thread_r(th, z - o, p, r_maj - GAP_THREAD, r_in, True),
                 c, int((t.z1 - t.z0) / p * 10) + 2, 40, solid=False, r_out=r_maj)
    if screws:
        for sc in s["screws"]:
            if not _keep(cut, sc.x, sc.y, 0):
                continue
            c = _wall(cut, sc.x, sc.y)
            o = {"feed": explode * 1.2, "guide": -3.8 * explode, "plate": -1.6 * explode}[sc.shift]
            _screw_mesh(sh[sc.role], hd[sc.role], sk, sc, c, o, lite=whole)
        for x, y, d, z0, z1 in s["pins"]:
            if not _keep(cut, x, y, 0):
                continue
            c = _wall(cut, x, y)
            _revolve(pins, x, y, z0 - explode, z1 - explode * 0.5, lambda th, z, d=d: d / 2 - GAP_THREAD + 0 * th, c, 2,
                     24 if whole else 32)
    groups = []
    for role in ("flange", "plate"):
        groups += [(thr[role], ROLE_COL[role]["thread"], ROLE_LEG[role][0], role),
                   (sh[role], ROLE_COL[role]["screw"], ROLE_LEG[role][1], role),
                   (hd[role], ROLE_COL[role]["head"], ROLE_LEG[role][1], role + "_h")]
    groups += [(sk, COL["socket"], None, None), (pins, COL["pin"], "Pin", None)]
    shown = set()
    # tooltip of screws and heads: their designation with the length (all screws of a role are the same)
    desig = {sc.role: sc.designation for sc in s["screws"]} if screws else {}
    for acc, col, name, grp in groups:
        a = acc.arrays()
        if a is None:
            continue
        v, f = a
        leg = name is not None and name not in shown           # heads share the legend entry of their screws
        shown.add(name)
        role = (grp or "").replace("_h", "")
        is_screw = acc is sh.get(role) or acc is hd.get(role)
        hov = dict(hovertemplate=f"{desig[role]}<extra></extra>") if is_screw and role in desig else \
            dict(hoverinfo="skip" if name is None else "name")
        fig.add_trace(go.Mesh3d(x=v[:, 0], y=v[:, 1], z=v[:, 2], i=f[:, 0], j=f[:, 1], k=f[:, 2],
                                **view3d.surface(v, f, col, _e3), name=name or "", showlegend=leg,
                                legendgroup=name or "", **hov))
    # hole axes: dashed lines through the whole stack, one per hole position of the plate
    if s["pm"] is not None and not whole:
        top = s["tb"] + 6.0 + (explode * 1.2 if screws else 0)
        bot = -T - (s["guide"]["G"] if s["guide"] else 0) - 3.8 * explode - 6.0
        first = True
        for role in ("flange", "plate", "pin"):
            xs, ys, zs = [], [], []
            for h in s["pm"].plate_holes:
                if hole_role(h) != role or not _keep(cut, h.x, h.y, 0):
                    continue
                xs += [h.x, h.x, None]
                ys += [h.y, h.y, None]
                zs += [bot, top, None]
            if xs:
                fig.add_trace(go.Scatter3d(x=xs, y=ys, z=zs, mode="lines", hoverinfo="skip", name="Assi dei fori",
                                           legendgroup="axes", showlegend=first,
                                           line=dict(color=ROLE_COL[role]["axis"], width=3, dash="dash")))
                first = False
    W_FRAME, TOP = frame_w, 30              # frame width in a 1500 px window; legend strip above the scene
    if height is None:                      # frame height follows the shape of the part: no empty bands
        hr = view3d.shape_ratio(fig, (eye["x"], eye["y"], eye["z"]))
        height = int(min(820, max(360, 0.75 * W_FRAME * hr / 0.8 + TOP)))
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=TOP, b=0),
                      legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0.0, font=dict(size=11)),
                      showlegend=not whole,      # the whole view sits next to the cut-away and shares its legend
                      # no axes: in this squat close-up the y and z tick labels fell on top of each other
                      scene=dict(aspectmode="data", xaxis_visible=False, yaxis_visible=False, zaxis_visible=False,
                                 camera=dict(eye=eye)))
    # 80 % of the frame (Ivan: the detail a little smaller than the other views), whole
    view3d.fit(fig, (eye["x"], eye["y"], eye["z"]), ratio=W_FRAME / (height - TOP), fill=0.90 if whole else 0.80)
    fig.update_layout(meta={"eye": [eye["x"], eye["y"], eye["z"]]})      # view direction, for assembly_pair
    return fig


def assembly_pair(plv, gfeed, cut=None, transparent=False, fill: float = 0.92, **kw):
    """Cut-away and, beside it, the whole feed mounted on the plate: same view direction and frame height, each
    fitted to its own frame (the whole horn can be much taller than the cut-away detail). fill 0.92: in this
    frame (half width, 80 px legend strip) the part comes out at about 90 % of the frame, whole."""
    a = assembly_fig(plv, gfeed, cut=cut, transparent=transparent, **kw)
    b = assembly_fig(plv, gfeed, whole=True, **kw)
    eye = _pair_eye(a)
    # legend strip of the cut-away up to 3 rows in a half-width frame: the same fixed top margin on both (no
    # autoexpand), otherwise the legend shrinks the cut-away's scene
    W, TOP = kw.get("frame_w", 1040), 80
    hr = max(view3d.shape_ratio(a, eye), view3d.shape_ratio(b, eye))
    # a little taller than the single view: with the 80 px legend strip the bottom was clipped
    h = int(min(880, max(380, 1.08 * 0.75 * W * hr / 0.8 + TOP)))
    for f in (a, b):
        f.update_layout(height=h, margin=dict(l=0, r=0, t=TOP, b=0, autoexpand=False), legend_font_size=10)
        view3d.fit(f, eye, ratio=W / (h - TOP), fill=fill)
    return a, b


def _pair_eye(fig):
    m = fig.layout.meta or {}
    return tuple(m["eye"])


def _darker(hex_col: str, k: float = 0.55) -> str:
    h = hex_col.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r * k), int(g * k), int(b * k))


PART_OPACITY = 0.3    # "transparent parts": light enough to see the screws in the counterbores, colours still readable
ZOOM = 1.1            # camera this much further back than plotly's default distance: the whole stack fits


def _eye(cut, k: float = ZOOM):
    """Camera looking into the removed wedge (along its bisector), a little from above."""
    if cut is None:
        return dict(x=1.3 * k, y=-1.3 * k, z=0.75 * k)
    a, b = cut
    mid = a + ((b - a) % (2 * math.pi)) / 2
    return dict(x=1.5 * k * math.cos(mid), y=1.5 * k * math.sin(mid), z=0.6 * k)
