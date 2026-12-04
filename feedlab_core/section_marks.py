"""Where each editable dimension sits on the axial section (feed design tab).

marks(geo) -> {param: [(z0, r0, z1, r1), ...]}: the segments (mm, z along the axis, r radius, upper half
positive) that show a dimension on the section drawing. The app draws them as hidden highlight lines: they
light up when the mouse passes over the matching field on the left or over the part in the drawing.
"""
from __future__ import annotations

from . import geometry

_TOL = 0.006


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _diameter_marks(geo, v):
    """Vertical line across the bore (−r … r) in the middle of the part of the profile with Ø = v."""
    zs = [z for z, r in geo.profile if abs(2 * r - v) < _TOL]
    if not zs:
        return []
    z = (min(zs) + max(zs)) / 2
    return [(z, -v / 2, z, v / 2)]


def _profile_chunk(geo, z0, z1):
    """Inner profile between z0 and z1 (upper half), as segments."""
    prof = geo.profile
    out = []
    for (za, ra), (zb, rb) in zip(prof[:-1], prof[1:]):
        if za >= z0 - _TOL and zb <= z1 + _TOL and (zb - za > 1e-9 or abs(rb - ra) > 1e-9):
            if zb - za > 1e-9:                         # skip the vertical steps: they are not lengths
                out.append((za, ra, zb, rb))
    return out


def _length_marks(geo, v):
    """Profile stretch whose axial length is v (closest pair of profile planes)."""
    zs = sorted({round(z, 6) for z, _ in geo.profile})
    best = None
    for i in range(len(zs)):
        for j in range(i + 1, len(zs)):
            if abs(zs[j] - zs[i] - v) < _TOL and (best is None or j - i < best[1] - best[0]):
                best = (i, j)
    if best is None:
        return []
    return _profile_chunk(geo, zs[best[0]], zs[best[1]])


def _sloped(geo):
    """Sloped (cone) segments of the profile, in axial order."""
    p = geo.profile
    return [(za, ra, zb, rb) for (za, ra), (zb, rb) in zip(p[:-1], p[1:]) if zb - za > 1e-9 and abs(rb - ra) > 1e-9]


def _wall(geo):
    """Wall thickness: radial line through the wall at the aperture end of the horn."""
    t = float(geo.params.get("wall", 0) or 0)
    if t <= 0:
        return []
    z, r = geo.profile[-1]
    if geo.kind in geometry.CORRUGATED_KINDS:      # wall of the input guide behind the head
        zh = float(geo.params.get("z_head", 0.0) or 0.0)
        if zh <= 1e-6:
            return []
        a_i = geo.params["Di"] / 2
        return [(0.75 * zh, a_i, 0.75 * zh, a_i + t)]
    zz = z - min(0.5, 0.02 * geo.length)
    return [(zz, r, zz, r + t)]


def _base(geo):
    """Feed base thickness: axial line through the base (flange), halfway between the bore and the rim."""
    fl_t = float(geo.params.get("flange_thickness", 0) or 0)
    if fl_t <= 0 or geo.params.get("base_merged"):     # CNC option 1: the base is the bottom of the solid cylinder
        return []
    z0 = min(float(p_[:, 1].min()) for p_ in geo.polygons)
    rims = [float(r) for p_ in geo.polygons for r, z in p_ if z <= z0 + fl_t + 1e-6]
    r_in, r_out = geo.profile[0][1], max(rims, default=0.0)
    if r_out <= r_in + 1e-6:
        return []
    rm = (r_in + r_out) / 2
    return [(z0, rm, z0 + fl_t, rm)]


def _corrugated(geo):
    p = geo.params
    zh = float(p.get("z_head", 0.0) or 0.0)
    a_i, a_s = p["Di"] / 2, max(p["Ds"], p["Di"]) / 2
    r_in = [a_s + p["delta"] + k * p["pitch"] for k in range(8)]
    z_open = [zh + p["las"] + k * p["axi"] for k in range(8)]
    w, axi = p["w"], p["axi"]
    m = {}
    for k in range(8):                                         # depth: along the middle of each slot
        y = r_in[k] + w / 2
        m[f"d{k + 1}"] = [(z_open[k] - p[f"d{k + 1}"], y, z_open[k], y)]
    m["w"] = [(z_open[k], r_in[k], z_open[k], r_in[k] + w) for k in range(8)]
    m["pitch"] = [(z_open[k] + 0.4 * axi, r_in[k], z_open[k] + 0.4 * axi, r_in[k + 1]) for k in range(7)]
    m["axi"] = [(z_open[k], r_in[k + 1] - 0.15 * w, z_open[k + 1], r_in[k + 1] - 0.15 * w) for k in range(7)]
    if p["delta"] > 1e-6:
        m["delta"] = [(z_open[0], a_s, z_open[0], r_in[0])]
    zi = zh / 2 if zh > 1e-6 else p["las"] / 2
    m["Di"] = [(zi, -a_i, zi, a_i)]
    m["Ds"] = [(zh + p["las"], -a_s, zh + p["las"], a_s)]
    if zh > 1e-6:
        m["L_guide"] = [(0.0, a_i, zh, a_i)]
    return m


def _rings(geo):
    p = geo.params
    t = float(p.get("wall", 0) or 0)
    L = geo.z_aperture
    r0 = p["horn_diam"] / 2 + t
    w, dep, back, tr = p["ring_width"], p["ring_depth"], p["ring_setback"], p.get("ring_wall", t)
    z_open = L - back
    z_bot = z_open - dep
    m = {"ring_width": [], "ring_depth": [], "ring_wall": []}
    r_in = r0
    for _ in range(int(p.get("rings", 1) or 1)):
        r_out = r_in + w
        zm = z_bot + 0.3 * dep
        m["ring_width"].append((zm, r_in, zm, r_out))
        m["ring_depth"].append((z_bot, r_in + 0.7 * w, z_open, r_in + 0.7 * w))
        m["ring_wall"].append((z_open - 0.5 * dep, r_out, z_open - 0.5 * dep, r_out + tr))
        r_in = r_out + tr
    if back > 1e-6:
        m["ring_setback"] = [(z_open, r0 + 0.25 * w, L, r0 + 0.25 * w)]
    return m


def marks(geo) -> dict:
    """{param: [(z0, r0, z1, r1), ...]} for the editable dimensions of an axisymmetric feed (upper half;
    diameters span −r … r). Rectangular horns have no axial section: {}."""
    if isinstance(geo, geometry.RectHornGeometry):
        return {}
    out = {}
    if geo.kind in geometry.CORRUGATED_KINDS:
        out.update(_corrugated(geo))
    else:
        if geo.kind in geometry.CHOKE_KINDS:
            out.update(_rings(geo))
        cones = _sloped(geo)
        for k, v in geo.params.items():
            if k in out or not _num(v) or k in ("wall", "rings", "flange_diam", "flange_thickness", "outer_fillet_R"):
                continue
            if k == "flare_half_deg" and cones:
                out[k] = cones[:1]
            elif k in ("cone1_half_deg", "cone2_half_deg"):       # IZ0JNY: the cone of length L1 / L2
                seg = _length_marks(geo, geo.params.get("L1" if k[4] == "1" else "L2", -1))
                if seg:
                    out[k] = seg
            elif k.endswith("_deg"):
                continue
            elif k.startswith(("D", "d_", "A_", "B_")) or "diam" in k:
                seg = _diameter_marks(geo, v)
                if seg:
                    out[k] = seg
            else:
                seg = _length_marks(geo, v)
                if seg:
                    out[k] = seg
    w = _wall(geo)
    if w:
        out["wall"] = w
    b = _base(geo)
    if b:
        out["base_t"] = b
    return {k: v for k, v in out.items() if v}
