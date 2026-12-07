# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Files for the workshop: DXF profiles, reference G-code and machining advice for the feed and the λ/4 plate.

Feed (a body of revolution, made on the lathe):
  * DXF: the half section in the lathe plane (DXF x = feed axis Z, DXF y = radius X, 1 unit = 1 mm), one layer
    per element (SECTION, BORE, OD, AXIS, GROOVES), plus the flange face with its holes beside it (FACE).
  * G-code (ISO/Fanuc lathe, X in diameter, Z0 = aperture face, part towards -Z): FINISHING passes of the outside
    (OD) and of the bore (ID), each limited to what a standard tool reaches moving towards the chuck; the rest
    (recesses behind a shoulder, axial grooves of chokes and corrugations) is listed in the header with its size,
    for a grooving tool.
Plate (milled):
  * DXF: top view from the waveguide side (outline, λ/4 window(s), feed-side pocket, holes by kind).
  * G-code (ISO/Fanuc mill, tool-centre paths, Z0 = top face, XY0 = plate centre): spot, drill, counterbores,
    window pocket(s), outline; a second set-up for what is cut from the feed side.
Advice: per band and material, tools (smallest bore, nose radius, groove width, end mill for the window corners),
tolerances and the surface finish from the skin depth.

The G-code is a REFERENCE program: every file says to check it in the machine's simulator. FeedLab does not know
the machine, its tool table or the stock; the speeds are the usual values for carbide tools.

Texts: bilingual (it, en) here, chosen with i18n.get_lang(); file contents (DXF, G-code) are plain ASCII English,
as most controls want.
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, field

from . import author, i18n, product

STD_NOSE = (0.4, 0.2, 0.1, 0.05, 0.02)      # mm, standard insert nose radii (micro tools down to 0.02)
EPS = 1e-6


def _L(it: str, en: str) -> str:
    from . import i18n
    return en if i18n.get_lang() == "en" else it


def lam_mm(f_ghz: float) -> float:
    return 299.792458 / f_ghz


# ------------------------------------------------------------------ material classes
@dataclass(frozen=True)
class Cut:
    key: str
    vc_turn: float          # m/min, carbide, finishing
    vc_mill: float          # m/min, carbide end mill
    fz_k: float             # feed per tooth ≈ fz_k × tool Ø (mm), clamped
    ap_k: float             # axial depth per pass ≈ ap_k × tool Ø
    name_it: str
    name_en: str


CUTS = {
    "al": Cut("al", 250, 200, 0.008, 0.5, "alluminio", "aluminium"),
    "brass": Cut("brass", 180, 150, 0.006, 0.5, "ottone", "brass"),
    "cu": Cut("cu", 150, 120, 0.005, 0.3, "rame", "copper"),
    "steel": Cut("steel", 90, 70, 0.004, 0.3, "acciaio/titanio", "steel/titanium"),
}


def cut_class(material: str) -> str | None:
    m = (material or "").lower()
    if "stampa 3d" in m or "3d" in m and "stampa" in m:
        return None                                        # printed: no machining program
    if "allumin" in m:
        return "al"
    if "ottone" in m:
        return "brass"
    if "rame" in m or "bronzo" in m:
        return "cu"
    if "inox" in m or "acciaio" in m or "titanio" in m:
        return "steel"
    return "al"


# ------------------------------------------------------------------ lathe geometry of the feed
def _section(polys, z):
    """Metal intervals [(r0, r1)] of the union of the (r, z) polygons on the plane at height z."""
    iv = []
    for poly in polys:
        P = [(float(r), float(zz)) for r, zz in poly]
        if P[0] != P[-1]:
            P.append(P[0])
        xs = []
        for (r0, z0), (r1, z1) in zip(P[:-1], P[1:]):
            if (z0 - z) * (z1 - z) < 0:
                xs.append(r0 + (r1 - r0) * (z - z0) / (z1 - z0))
        xs.sort()
        iv += [(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2)]
    iv.sort()
    out = []
    for a, b in iv:
        if out and a <= out[-1][1] + 1e-6:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _clean(path):
    """Drop repeated points and middle points of straight runs."""
    p = []
    for q in path:
        q = (round(q[0], 6), round(q[1], 6))
        if not p or abs(q[0] - p[-1][0]) > EPS or abs(q[1] - p[-1][1]) > EPS:
            p.append(q)
    out = p[:2]
    for q in p[2:]:
        (a, b), c = out[-2:], q
        if abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) < 1e-9:
            out[-1] = q
        else:
            out.append(q)
    return out


@dataclass
class LatheProfile:
    z_len: float                                   # part length (flange face z = 0 to aperture face)
    od: list                                       # [(z, r)] outside reached by a turning tool, aperture → flange
    bore: list                                     # [(z, r)] bore reached by a boring bar, aperture → flange
    od_true: list                                  # [(z, r)] real outside (max radius) at each z
    bore_true: list                                # [(z, r)] real bore (min radius)
    extra: list = field(default_factory=list)      # [(kind, z0, z1, r0, r1, width)] left for a grooving tool
    r_max: float = 0.0
    r_min: float = 0.0
    bore_len_min: float = 0.0                      # axial length of the narrowest bore


def lathe_profile(geo) -> LatheProfile:
    polys = [list(map(tuple, p)) for p in geo.polygons]
    zs = sorted({round(float(z), 9) for p in polys for _, z in p})
    z0, z1 = zs[0], zs[-1]
    od, bo, gaps = [], [], []
    for za, zb in zip(zs[:-1], zs[1:]):
        if zb - za < 1e-7:
            continue
        d = min(1e-6, (zb - za) / 4)
        sa, sb = _section(polys, za + d), _section(polys, zb - d)
        if not sa or not sb:
            continue
        od += [(za, sa[-1][1]), (zb, sb[-1][1])]
        bo += [(za, sa[0][0]), (zb, sb[0][0])]
        if len(sa) > 1 and len(sa) == len(sb):
            for i in range(len(sa) - 1):
                gaps.append((za, zb, min(sa[i][1], sb[i][1]), max(sa[i + 1][0], sb[i + 1][0]),
                             min(sa[i + 1][0] - sa[i][1], sb[i + 1][0] - sb[i][1])))
    # reachable from the aperture side moving towards the flange (-Z on the lathe): the OD radius can only grow,
    # the bore radius only shrink
    od_r = od[::-1]                                   # aperture → flange
    bo_r = bo[::-1]
    od_acc, bo_acc, m, n = [], [], 0.0, 1e9
    for z, r in od_r:
        m = max(m, r)
        od_acc.append((z, m))
    for z, r in bo_r:
        n = min(n, r)
        bo_acc.append((z, n))
    extra = []
    extra += _recesses(od_r, od_acc, "od")
    extra += _recesses(bo_r, bo_acc, "id")
    extra += _merge_gaps(gaps)
    rmin = min(r for _, r in bo)
    zl = [z for z, r in bo if abs(r - rmin) < 1e-6]
    return LatheProfile(z1 - z0, _clean(od_acc), _clean(bo_acc), _clean(od_r), _clean(bo_r), extra,
                        max(r for _, r in od), rmin, (max(zl) - min(zl)) if zl else 0.0)


def _recesses(true, acc, kind):
    """Stretches where the real outline lies beyond what the tool reaches: (kind, z0, z1, r0, r1, width)."""
    out, cur = [], None
    for (z, r), (_, ra) in zip(true, acc):
        deep = abs(r - ra) > 1e-4
        if deep:
            lo, hi = (r, ra) if kind == "od" else (ra, r)
            if cur is None:
                cur = [z, z, lo, hi]
            else:
                cur[0], cur[1] = min(cur[0], z), max(cur[1], z)
                cur[2], cur[3] = min(cur[2], lo), max(cur[3], hi)
        elif cur is not None:
            cur[0], cur[1] = min(cur[0], z), max(cur[1], z)
            out.append(cur)
            cur = None
    if cur is not None:
        out.append(cur)
    res = []
    for a, b, lo, hi in out:
        if b - a <= 1e-4:
            continue
        deep = lo if kind == "od" else hi                  # the bottom of the recess
        zz = [z for z, r in true if a - 1e-9 <= z <= b + 1e-9 and abs(r - deep) < 1e-4]
        res.append(("recess_" + kind, a, b, lo, hi, (max(zz) - min(zz)) if len(zz) > 1 else b - a))
    return res


def _merge_gaps(gaps):
    """Axial (face) grooves: gaps between two metal rings, merged along z."""
    gs = sorted(gaps, key=lambda g: (round(g[2], 3), g[0]))
    out = []
    for za, zb, r0, r1, w in gs:
        for g in out:
            if abs(g[2] - r0) < 0.05 * max(w, 0.1) + 1e-3 and abs(g[1] - za) < 1e-6:
                g[1], g[3], g[4] = zb, max(g[3], r1), min(g[4], w)
                break
        else:
            out.append([za, zb, r0, r1, w])
    return [("face_groove", a, b, c, d, w) for a, b, c, d, w in out if w > 1e-4]


# ------------------------------------------------------------------ advice (tools, tolerances, finish)
def nose_radius(f_ghz: float) -> float:
    """Largest standard insert nose radius whose fillet in the inner corners stays ≤ λ/60."""
    lim = max(0.02, lam_mm(f_ghz) / 60)
    return next((r for r in STD_NOSE if r <= lim + 1e-9), STD_NOSE[-1])


def finish_feed(nose: float, ra_um: float) -> float:
    """Feed per revolution (mm/rev) giving the theoretical Ra = f² / (32 rε)."""
    return round(max(0.005, min(0.15, math.sqrt(ra_um / 1000 * 32 * nose))), 3)


def skin_depth_um(f_ghz: float, sigma: float) -> float:
    return 1e6 / math.sqrt(math.pi * f_ghz * 1e9 * 4e-7 * math.pi * sigma)


def ra_target(f_ghz: float, sigma: float) -> float:
    """Ra (µm) that keeps the roughness loss factor ≤ ~1.2 (Hammerstad, Rq ≤ δ/2, Ra ≈ Rq / 1.25), max 0.8."""
    return round(min(0.8, max(0.02, skin_depth_um(f_ghz, sigma) / 2 / 1.25)), 2)


def end_mill_for(p) -> float:
    """End mill Ø for the λ/4 window: 2 × corner radius (exact corners), at most 0.7 × the narrow side."""
    ws = windows(p)
    d = min(min(2 * w["r"], 0.7 * min(w["a"], w["b"])) for w in ws)
    std = [6, 5, 4, 3, 2.5, 2, 1.5, 1.2, 1, 0.8, 0.6, 0.5, 0.4, 0.3, 0.2, 0.15, 0.1]
    return next((s for s in std if s <= d + 1e-9), 0.1)


def windows(p) -> list[dict]:
    """λ/4 windows of the plate from the WR side to the feed side: [{a, b, r, t, side}]; side "wr" is cut from
    the waveguide face, "feed" from the feed face. Reads p.sections / p.build when the plate has them (stepped
    transformer), else the single window of today."""
    secs = getattr(p, "sections", None)
    rot = p.polarization == "H"
    if not secs:
        ws = [dict(a=p.a, b=p.b, r=p.corner_r, t=p.thickness)]
    else:
        ws = [dict(a=float(s["a"] if isinstance(s, dict) else s.a), b=float(s["b"] if isinstance(s, dict) else s.b),
                   r=float(s["r"] if isinstance(s, dict) else s.r), t=float(s["t"] if isinstance(s, dict) else s.t))
              for s in secs]
    build = getattr(p, "build", "one") or "one"
    n = len(ws)
    for i, w in enumerate(ws):
        if hasattr(p, "side_of") and secs:
            w["side"] = p.side_of(i)
        else:
            w["side"] = "feed" if build == "two_sides" and i >= (n + 1) // 2 else "wr"
        w["rot"] = rot
    return ws


def stack_pieces(p) -> list:
    """build "stack": one plate per window, as single-window plates (the feed-side pocket goes with the last one,
    next to the feed); otherwise [p]."""
    import copy
    ws = windows(p)
    if (getattr(p, "build", "one") or "one") != "stack" or len(ws) < 2:
        return [p]
    out = []
    for i, w in enumerate(ws):
        q = copy.copy(p)
        q.sections = [dict(a=w["a"], b=w["b"], r=w["r"], t=w["t"])]
        q.build = "one"
        q.a, q.b, q.corner_r, q.thickness = w["a"], w["b"], w["r"], w["t"]
        q.body_t = w["t"] + (p.pocket_depth if i == len(ws) - 1 else 0.0)
        q.spigot_h = getattr(p, "spigot_h", 0.0) if i == 0 else 0.0      # the centring step: on the WR-side plate
        out.append(q)
    return out


@dataclass
class Advice:
    title: str
    lines: list


def advice(geo, p, material: str, f_ghz: float, tol_general: float | None = None) -> list[Advice]:
    from . import drawing, materials
    mat = materials.MATERIALS.get(material)
    sigma = mat.sigma if mat else 2.5e7
    tol = tol_general or drawing.general_tolerance(f_ghz)
    lam = lam_mm(f_ghz)
    ra = ra_target(f_ghz, sigma)
    out = []
    cc = cut_class(material)
    # tolerances and finish
    t = [_L(f"Tolleranza generale ± {tol:g} mm (λ = {lam:.2f} mm: ± λ/{lam / tol:.0f}).",
            f"General tolerance ± {tol:g} mm (λ = {lam:.2f} mm: ± λ/{lam / tol:.0f}).")]
    if p is not None:
        t.append(_L(f"Finestra λ/4 della piastrina: a, b e spessore ± {p.tolerance:.3f} mm (λg/200).",
                    f"λ/4 window of the plate: a, b and thickness ± {p.tolerance:.3f} mm (λg/200)."))
    t.append(_L("Fori: " + drawing.HOLE_TOLERANCES + ".",
                "Holes: ISO 6H threads · H7 pin holes (m6 pins) · through holes +0.1/0 · counterbores +0.2/0."))
    t.append(_L(f"Interno RF: Ra ≤ {ra:g} µm (profondità di penetrazione {skin_depth_um(f_ghz, sigma):.2f} µm "
                f"nel materiale scelto: rugosità ≤ metà di questa, perdite in più ≤ 20 %).",
                f"RF interior: Ra ≤ {ra:g} µm (skin depth {skin_depth_um(f_ghz, sigma):.2f} µm in the chosen "
                f"material: roughness ≤ half of it, at most 20 % extra loss)."))
    if ra < 0.2:
        t.append(_L("Una finitura così fine si ottiene solo con tornitura a diamante o lappatura dell'interno.",
                    "A finish this fine needs diamond turning or lapping of the inside."))
    if f_ghz >= 100:
        t.append(_L("Misura le quote a 20 °C: a questa frequenza 1 °C su 20 mm di ottone è già 0.4 µm.",
                    "Measure at 20 °C: at this frequency 1 °C over 20 mm of brass is already 0.4 µm."))
    out.append(Advice(_L("Tolleranze e finitura", "Tolerances and finish"), t))
    # lathe
    if hasattr(geo, "polygons") and geo.polygons:
        lp = lathe_profile(geo)
        nr = nose_radius(f_ghz)
        fr = finish_feed(nr, ra)
        dmin = 2 * lp.r_min
        ld = lp.bore_len_min / dmin if dmin > 0 else 0
        L = [_L(f"Foro più stretto Ø {dmin:.3f} mm, lungo {lp.bore_len_min:.2f} mm (L/D = {ld:.1f}).",
                f"Narrowest bore Ø {dmin:.3f} mm, {lp.bore_len_min:.2f} mm long (L/D = {ld:.1f}).")]
        if lp.bore_len_min > 0 and len({round(r, 4) for _, r in lp.bore_true if abs(r - lp.r_min) < 1e-6}) == 1:
            L.append(_L(f"È una guida diritta: foratura a Ø {dmin - 0.1:.2f} mm e alesatore Ø {dmin:.3f} H7 "
                        "danno il diametro più preciso.",
                        f"It is a straight guide: drilling to Ø {dmin - 0.1:.2f} mm and a Ø {dmin:.3f} H7 reamer "
                        "give the most accurate diameter."))
        bar = 0.8 * dmin
        L.append(_L(f"Bareno: Ø stelo ≤ {bar:.2f} mm (foro minimo del bareno ≤ {dmin:.2f} mm); sbalzo ≤ 3 × Ø per "
                    f"stelo in acciaio, ≤ 6 × Ø in metallo duro.",
                    f"Boring bar: shank Ø ≤ {bar:.2f} mm (minimum bore of the bar ≤ {dmin:.2f} mm); overhang ≤ 3 × Ø "
                    f"for a steel shank, ≤ 6 × Ø for carbide."))
        if ld > 5:
            L.append(_L("L/D oltre 5: lavora il foro da entrambi i lati o usa un bareno antivibrante.",
                        "L/D over 5: bore from both ends or use an anti-vibration bar."))
        if dmin < 1.5:
            L.append(_L("Foro sotto 1.5 mm: tornio a fantina mobile (Swiss) con barenatori micro in metallo duro, "
                        "oppure elettroformatura su un mandrino di alluminio tornito (come per le trombe sopra 200 GHz).",
                        "Bore under 1.5 mm: Swiss-type lathe with solid carbide micro boring tools, or electroforming "
                        "on a turned aluminium mandrel (as for horns above 200 GHz)."))
        L.append(_L(f"Raggio di punta dell'inserto ≤ {nr:g} mm (raccordo negli spigoli interni ≤ λ/60); "
                    f"avanzamento di finitura {fr:g} mm/giro per Ra ≈ {ra:g} µm.",
                    f"Insert nose radius ≤ {nr:g} mm (fillet in the inner corners ≤ λ/60); finishing feed "
                    f"{fr:g} mm/rev for Ra ≈ {ra:g} µm."))
        for kind, z0, z1, r0, r1, w in lp.extra:
            if kind == "face_groove":
                L.append(_L(f"Gola frontale (choke/corrugazione) da Ø {2 * r0:.3f} a Ø {2 * r1:.3f} mm, profonda "
                            f"{z1 - z0:.3f} mm: utensile per gole frontali largo ≤ {w:.3f} mm.",
                            f"Face groove (choke/corrugation) from Ø {2 * r0:.3f} to Ø {2 * r1:.3f} mm, "
                            f"{z1 - z0:.3f} mm deep: face grooving tool ≤ {w:.3f} mm wide."))
            else:
                where = _L("esterno", "outside") if kind == "recess_od" else _L("interno", "inside")
                L.append(_L(f"Scarico {where} tra z = {z0:.3f} e {z1:.3f} mm (Ø {2 * r0:.3f}–{2 * r1:.3f}): utensile "
                            f"da gole largo ≤ {w:.3f} mm.",
                            f"Recess {where} between z = {z0:.3f} and {z1:.3f} mm (Ø {2 * r0:.3f}–{2 * r1:.3f}): "
                            f"grooving tool ≤ {w:.3f} mm wide."))
        if cc:
            c = CUTS[cc]
            L.append(_L(f"Velocità di taglio in finitura ≈ {c.vc_turn:g} m/min ({c.name_it}, metallo duro).",
                        f"Finishing cutting speed ≈ {c.vc_turn:g} m/min ({c.name_en}, carbide)."))
        out.append(Advice(_L("Tornio: feed", "Lathe: feed"), L))
    # mill
    if p is not None:
        ws = windows(p)
        dm = end_mill_for(p)
        M = []
        for i, w in enumerate(ws, 1):
            side = _L("lato guida", "waveguide side") if w["side"] == "wr" else _L("lato feed", "feed side")
            M.append(_L(f"Finestra {i}: {w['a']:.3f} × {w['b']:.3f} mm, raggio d'angolo {w['r']:.3f} mm, profonda "
                        f"{w['t']:.3f} mm ({side}).",
                        f"Window {i}: {w['a']:.3f} × {w['b']:.3f} mm, corner radius {w['r']:.3f} mm, {w['t']:.3f} mm "
                        f"deep ({side})."))
        rmin = min(w["r"] for w in ws)
        M.append(_L(f"Fresa a candela Ø {dm:g} mm in metallo duro (Ø ≤ 2 × raggio d'angolo = {2 * rmin:.3f} mm), "
                    f"lunghezza utile ≥ {max(w['t'] for w in ws) + 0.5:.1f} mm.",
                    f"Carbide end mill Ø {dm:g} mm (Ø ≤ 2 × corner radius = {2 * rmin:.3f} mm), flute length "
                    f"≥ {max(w['t'] for w in ws) + 0.5:.1f} mm."))
        if rmin < 0.05 or dm < 0.3:
            M.append(_L("Raggio d'angolo molto piccolo: elettroerosione a filo (filo Ø 0.1 mm, raggio minimo ≈ 0.06 mm) "
                        "o microfresatura.",
                        "Very small corner radius: wire EDM (0.1 mm wire, minimum radius ≈ 0.06 mm) or micro milling."))
        if getattr(p, "spigot_h", 0.0) > 0:
            M.append(_L(f"Scalino di centraggio lato guida Ø {p.spigot_d:.2f} mm alto {p.spigot_h:.2f} mm: si fresa "
                        f"via l'anello esterno fino al disco ({p.disc_t:.2f} mm), prima dei fori; la finestra passa "
                        "anche nello scalino.",
                        f"Centring step on the waveguide side, Ø {p.spigot_d:.2f} mm, {p.spigot_h:.2f} mm high: mill "
                        f"away the outer ring down to the disc ({p.disc_t:.2f} mm) before the holes; the window runs "
                        "through the step as well."))
        if p.pocket_depth > 0.01:
            M.append(_L(f"Tasca lato feed Ø {p.circ_diam:.3f} mm profonda {p.pocket_depth:.3f} mm: secondo piazzamento, "
                        "centrata sulla finestra.",
                        f"Feed-side pocket Ø {p.circ_diam:.3f} mm, {p.pocket_depth:.3f} mm deep: second set-up, centred "
                        "on the window."))
        if p.mount is not None:
            seen = {}
            for h in p.mount.plate_holes:
                seen.setdefault((round(h.dia, 3), h.callout), 0)
                seen[(round(h.dia, 3), h.callout)] += 1
            from . import i18n
            for (d, co), n in sorted(seen.items()):
                co = i18n.tr(co)
                M.append(_L(f"{n} × punta Ø {d:.3f} mm ({d / 25.4:.4f}\"): {co}.",
                            f"{n} × drill Ø {d:.3f} mm ({d / 25.4:.4f}\"): {co}."))
        out.append(Advice(_L("Fresa: piastrina λ/4", "Mill: λ/4 plate"), M))
    return out


def advice_text(items: list[Advice], title: str) -> str:
    lines = [title, "=" * len(title), ""]
    for a in items:
        lines += [a.title, "-" * len(a.title)] + [f"- {x}" for x in a.lines] + [""]
    return "\n".join(lines)


# ------------------------------------------------------------------ DXF
def _new_dxf():
    import ezdxf
    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.MM
    doc.header["$MEASUREMENT"] = 1
    doc.header["$INSUNITS"] = 4
    return doc


def _layer(doc, name, color):
    if name not in doc.layers:
        doc.layers.add(name, color=color)


def _dxf_bytes(doc) -> bytes:
    s = io.StringIO()
    doc.write(s)
    return s.getvalue().encode("ascii", "replace")


def feed_dxf(geo, title: str = "") -> bytes:
    """Half section of the feed in the lathe plane (x = axis, y = radius) and the flange face with its holes."""
    doc = _new_dxf()
    msp = doc.modelspace()
    for n, c in (("SECTION", 7), ("BORE", 1), ("OD", 5), ("AXIS", 8), ("GROOVES", 3), ("FACE", 7), ("HOLES", 2),
                 ("TEXT", 8)):
        _layer(doc, n, c)
    lp = lathe_profile(geo)
    for poly in geo.polygons:
        msp.add_lwpolyline([(float(z), float(r)) for r, z in poly], close=True, dxfattribs={"layer": "SECTION"})
    msp.add_lwpolyline([(z, r) for z, r in lp.bore_true], dxfattribs={"layer": "BORE"})
    msp.add_lwpolyline([(z, r) for z, r in lp.od_true], dxfattribs={"layer": "OD"})
    msp.add_line((-2, 0), (lp.z_len + 2, 0), dxfattribs={"layer": "AXIS", "linetype": "CENTER"})
    for kind, z0, z1, r0, r1, _w in lp.extra:
        msp.add_lwpolyline([(z0, r0), (z1, r0), (z1, r1), (z0, r1)], close=True, dxfattribs={"layer": "GROOVES"})
    # flange face (seen from the flange side), beside the section
    cx = -(lp.r_max + 5)
    msp.add_circle((cx, 0), geo.r_input, dxfattribs={"layer": "FACE"})
    side = geo.params.get("base_square")
    if side:
        h = side / 2
        msp.add_lwpolyline([(cx - h, -h), (cx + h, -h), (cx + h, h), (cx - h, h)], close=True,
                           dxfattribs={"layer": "FACE"})
        cx_off = h
    else:
        rf = max((max(float(r) for r, z in poly if float(z) <= 1e-6) for poly in geo.polygons
                  if any(float(z) <= 1e-6 for _, z in poly)), default=lp.r_max)
        msp.add_circle((cx, 0), rf, dxfattribs={"layer": "FACE"})
        cx_off = rf
    if cx_off + 5 > lp.r_max + 5:                     # keep the face clear of the section
        for e in msp.query("CIRCLE LWPOLYLINE[layer=='FACE']"):
            e.translate(-(cx_off - lp.r_max), 0, 0)
        cx -= cx_off - lp.r_max
    mnt = getattr(geo, "mount", None)
    if mnt is not None:
        for hh in mnt.feed_holes:
            msp.add_circle((cx + hh.x, hh.y), hh.dia / 2, dxfattribs={"layer": "HOLES"})
            if hh.cb_dia:
                msp.add_circle((cx + hh.x, hh.y), hh.cb_dia / 2, dxfattribs={"layer": "HOLES"})
    txt = (title or product.NAME) + f"  -  {geo.f_ghz:g} GHz  -  mm  -  half section: x = axis Z, y = radius"
    msp.add_text(_ascii(txt), height=max(0.5, lp.r_max / 20),
                 dxfattribs={"layer": "TEXT"}).set_placement((cx - cx_off, -lp.r_max - 3))
    _by = author.dxf_line(i18n.get_lang())          # «Progettato da: Mario Rossi IZ0ABC» (feedlab_core.author)
    if _by:
        msp.add_text(_by, height=max(0.5, lp.r_max / 20), dxfattribs={"layer": "TEXT"}).set_placement((cx - cx_off, -lp.r_max - 3 - 1.6 * max(0.5, lp.r_max / 20)))
    return _dxf_bytes(doc)


def _rrect(cx, cy, a, b, r, rot=False):
    """Rounded rectangle a × b (a along x, b along y; rot swaps them) as LWPOLYLINE points with bulges."""
    if rot:
        a, b = b, a
    r = max(0.0, min(r, a / 2, b / 2))
    ha, hb = a / 2, b / 2
    if r < 1e-6:
        return [(cx - ha, cy - hb, 0), (cx + ha, cy - hb, 0), (cx + ha, cy + hb, 0), (cx - ha, cy + hb, 0)]
    bl = math.tan(math.radians(90) / 4)                 # bulge of a 90° CCW arc
    return [(cx - ha + r, cy - hb, 0), (cx + ha - r, cy - hb, bl), (cx + ha, cy - hb + r, 0),
            (cx + ha, cy + hb - r, bl), (cx + ha - r, cy + hb, 0), (cx - ha + r, cy + hb, bl),
            (cx - ha, cy + hb - r, 0), (cx - ha, cy - hb + r, bl)]


def plate_dxf(p, title: str = "") -> bytes:
    """Top view of the plate from the waveguide side (XY0 = window centre); a stacked plate: one view per plate,
    side by side, WR side first."""
    doc = _new_dxf()
    msp = doc.modelspace()
    pcs = stack_pieces(p)
    for i, q in enumerate(pcs):
        n0 = len(msp)
        _plate_view(doc, msp, q, title + (f"  -  plate {i + 1} of {len(pcs)}" if len(pcs) > 1 else ""))
        if i:
            for e in list(msp)[n0:]:
                e.translate(i * (p.outer + 10), 0, 0)
    return _dxf_bytes(doc)


def _plate_view(doc, msp, p, title):
    for n, c in (("OUTLINE", 7), ("STEP_WR_SIDE", 200), ("WINDOW_WR_SIDE", 1), ("WINDOW_FEED_SIDE", 6), ("POCKET_FEED_SIDE", 4),
                 ("HOLES_THROUGH", 2), ("HOLES_TAPPED", 3), ("PIN_HOLES", 5), ("COUNTERBORES", 30), ("TEXT", 8)):
        _layer(doc, n, c)
    if p.shape == "round":
        msp.add_circle((0, 0), p.outer / 2, dxfattribs={"layer": "OUTLINE"})
    else:
        msp.add_lwpolyline(_rrect(0, 0, p.outer, p.outer, p.outer_r), format="xyb", close=True,
                           dxfattribs={"layer": "OUTLINE"})
    if getattr(p, "spigot_h", 0.0) > 0:            # centring step: its edge, height in the layer's text below
        msp.add_circle((0, 0), p.spigot_d / 2, dxfattribs={"layer": "STEP_WR_SIDE"})
    for w in windows(p):
        lay = "WINDOW_WR_SIDE" if w["side"] == "wr" else "WINDOW_FEED_SIDE"
        msp.add_lwpolyline(_rrect(0, 0, w["a"], w["b"], w["r"], w["rot"]), format="xyb", close=True,
                           dxfattribs={"layer": lay})
    if p.pocket_depth > 0.01:
        msp.add_circle((0, 0), p.circ_diam / 2, dxfattribs={"layer": "POCKET_FEED_SIDE"})
    if p.mount is not None:
        for h in p.mount.plate_holes:
            lay = ("PIN_HOLES" if h.kind in ("dowel", "pin") else "HOLES_TAPPED" if h.kind == "tap"
                   else "HOLES_THROUGH")
            msp.add_circle((h.x, h.y), h.dia / 2, dxfattribs={"layer": lay})
            if h.kind in ("cbore", "csk") and h.cb_dia:
                msp.add_circle((h.x, h.y), h.cb_dia / 2, dxfattribs={"layer": "COUNTERBORES"})
    txt = (title or product.NAME) + f"  -  {p.f_ghz:g} GHz  -  {p.wg}  -  mm  -  view from the waveguide side"
    if getattr(p, "spigot_h", 0.0) > 0:
        txt += f"  -  step D{p.spigot_d:.2f} x {p.spigot_h:.2f} high, disc {p.disc_t:.2f}"
    msp.add_text(_ascii(txt), height=max(0.5, p.outer / 30),
                 dxfattribs={"layer": "TEXT"}).set_placement((-p.outer / 2, -p.outer / 2 - 3))
    _by = author.dxf_line(i18n.get_lang())          # «Progettato da: Mario Rossi IZ0ABC» (feedlab_core.author)
    if _by:
        msp.add_text(_by, height=max(0.5, p.outer / 30), dxfattribs={"layer": "TEXT"}).set_placement((-p.outer / 2, -p.outer / 2 - 3 - 1.6 * max(0.5, p.outer / 30)))


# ------------------------------------------------------------------ G-code
def _ascii(s: str) -> str:
    rep = {"λ": "LAMBDA", "Ø": "D", "±": "+/-", "×": "X", "–": "-", "—": "-", "µ": "U", "°": " DEG", "≤": "<=",
           "≥": ">=", "→": "->", "è": "e", "à": "a", "ù": "u", "ò": "o", "ì": "i", "é": "e"}
    return "".join(rep.get(ch, ch) for ch in s).encode("ascii", "replace").decode()


def _en(s: str) -> str:
    from . import i18n
    return i18n.tr(s, "en")


def _c(s: str) -> str:
    """G-code comment: upper case ASCII, no parentheses inside."""
    return "(" + _ascii(s).upper().replace("(", "[").replace(")", "]") + ")"


def _n(v: float, nd: int = 4) -> str:
    s = f"{v:.{nd}f}".rstrip("0")
    s = s + "0" if s.endswith(".") else s
    return "0.0" if s in ("-0.0", "-0") else s


def feed_gcode(geo, material: str, title: str = "", max_rpm: int = 4000, ra_um: float | None = None) -> str:
    """Finishing program for the lathe (ISO/Fanuc, G18, X diameter, G96/G99): OD then ID."""
    from . import materials
    lp = lathe_profile(geo)
    cc = cut_class(material) or "al"
    c = CUTS[cc]
    mat = materials.MATERIALS.get(material)
    ra = ra_um or ra_target(geo.f_ghz, mat.sigma if mat else 2.5e7)
    nr = nose_radius(geo.f_ghz)
    fr = finish_feed(nr, ra)
    L = lp.z_len
    Z = lambda z: z - L                                          # noqa: E731  machine Z: 0 at the aperture face
    g = ["%", "O1001 " + _c(f"FEEDLAB MM {title} {geo.f_ghz:g} GHZ LATHE FINISHING")]
    g += [_c(f"MATERIAL {material}"),
          _c("UNITS MM, X = DIAMETER, Z0 = APERTURE FACE, PART TOWARDS -Z, FLANGE FACE AT Z" + _n(-L, 3)),
          _c(f"PART LENGTH {L:.3f} MM, MAX OD {2 * lp.r_max:.3f}, MIN BORE {2 * lp.r_min:.3f}"),
          _c("REFERENCE PROGRAM: FINISHING PASSES ONLY. ROUGH FIRST LEAVING 0.1-0.2 MM."),
          _c("CHECK IN THE MACHINE SIMULATOR BEFORE CUTTING. TOOL NOSE RADIUS IN THE OFFSET TABLE."),
          _c(f"INSERT NOSE RADIUS <= {nr:g} MM, FINISH FEED {fr:g} MM/REV, TARGET RA {ra:g} UM")]
    for kind, z0, z1, r0, r1, w in lp.extra:
        what = {"face_groove": "FACE GROOVE", "recess_od": "OD RECESS", "recess_id": "ID RECESS"}[kind]
        g.append(_c(f"NOT IN THIS PROGRAM: {what} Z{_n(Z(z1), 3)} TO Z{_n(Z(z0), 3)} "
                    f"D{2 * r0:.3f}-{2 * r1:.3f}, TOOL WIDTH <= {w:.3f}"))
    g += ["G21 G18 G40 G80 G99", "G28 U0.", ""]
    # OD
    g += [_c(f"OP1 OD FINISH, EXTERNAL TOOL, NOSE R{nr:g}"), "T0101", f"G50 S{max_rpm}", f"G96 S{c.vc_turn:g} M03",
          f"G00 X{_n(2 * lp.r_max + 4, 3)} Z2.", "M08"]
    pts = lp.od                                                  # aperture → flange
    g += [f"G42 G00 X{_n(2 * pts[0][1], 4)} Z1.", f"G01 Z{_n(Z(pts[0][0]), 4)} F{_n(fr / 2, 3)}"]
    for z, r in pts[1:]:
        g.append(f"G01 X{_n(2 * r, 4)} Z{_n(Z(z), 4)} F{_n(fr, 3)}")
    g += [f"G01 X{_n(2 * lp.r_max + 2, 3)}", "G40 G00 X" + _n(2 * lp.r_max + 10, 3), "G00 Z10.", "M09", "G28 U0.", ""]
    # ID
    bmin = 2 * lp.r_min
    g += [_c(f"OP2 BORE FINISH, BORING BAR SHANK <= D{0.8 * bmin:.2f}, NOSE R{nr:g}"),
          _c(f"PRE-DRILL D{max(0.1, bmin - 0.3):.2f} THROUGH BEFORE THIS OPERATION"),
          "T0202", f"G50 S{max_rpm}", f"G96 S{c.vc_turn:g} M03", f"G00 X{_n(max(0.0, bmin - 0.4), 3)} Z2.", "M08"]
    pts = lp.bore
    g += [f"G41 G00 X{_n(2 * pts[0][1], 4)} Z1.", f"G01 Z{_n(Z(pts[0][0]), 4)} F{_n(fr / 2, 3)}"]
    for z, r in pts[1:]:
        g.append(f"G01 X{_n(2 * r, 4)} Z{_n(Z(z), 4)} F{_n(fr, 3)}")
    g += [f"G01 Z{_n(Z(0) - 0.3, 4)}", f"G01 U-{_n(min(0.4, bmin * 0.3), 3)}", "G40 G00 Z2.", "M09", "G28 U0. W0.",
          "M05", "M30", "%", ""]
    return "\n".join(g)


def _rrect_path(a, b, r, R, rot=False, x0=0.0, y0=0.0):
    """Tool-centre path (G01/G03 CCW, climb milling inside) of a rounded rectangle pocket wall, tool radius R."""
    if rot:
        a, b = b, a
    ha, hb, rc = a / 2 - R, b / 2 - R, max(0.0, r - R)
    if ha < -1e-9 or hb < -1e-9:
        return None
    ha, hb = max(ha, 0.0), max(hb, 0.0)
    rc = min(rc, ha, hb)
    out = [("G01", x0 + 0.0, y0 - hb)]
    seq = [((ha - rc, -hb), (ha, -hb + rc), (ha - rc, -hb + rc)), ((ha, hb - rc), (ha - rc, hb), (ha - rc, hb - rc)),
           ((-ha + rc, hb), (-ha, hb - rc), (-ha + rc, hb - rc)), ((-ha, -hb + rc), (-ha + rc, -hb), (-ha + rc, -hb + rc))]
    for (lx, ly), (ex, ey), (cx, cy) in seq:
        out.append(("G01", x0 + lx, y0 + ly))
        if rc > 1e-6:
            out.append(("G03", x0 + ex, y0 + ey, cx - lx, cy - ly))
        else:
            out.append(("G01", x0 + ex, y0 + ey))
    out.append(("G01", x0 + 0.0, y0 - hb))
    return out


def _emit(path, F, start=None):
    g, last = [], start
    for m in path:
        if last is not None and abs(m[1] - last[0]) < 5e-5 and abs(m[2] - last[1]) < 5e-5:
            continue
        last = (m[1], m[2])
        if m[0] == "G03":
            g.append(f"G03 X{_n(m[1])} Y{_n(m[2])} I{_n(m[3])} J{_n(m[4])} F{F}")
        else:
            g.append(f"G01 X{_n(m[1])} Y{_n(m[2])} F{F}")
    return g


def _mill_params(D, cc, max_rpm):
    c = CUTS[cc]
    rpm = min(max_rpm, int(c.vc_mill * 1000 / (math.pi * D)))
    fz = max(0.001, min(0.05, c.fz_k * D))
    F = max(5, int(rpm * 2 * fz))                         # 2 flutes
    ap = max(0.02, round((0.2 if D < 1 else c.ap_k) * D, 3))
    return rpm, F, ap


def _pocket_rrect(a, b, r, depth, D, cc, max_rpm, rot):
    """Rounded rectangle pocket: depth passes, inside-out offsets every 0.4 D."""
    R = D / 2
    rpm, F, ap = _mill_params(D, cc, max_rpm)
    g = [f"S{rpm} M03", "G00 X0. Y0.", "G00 Z1."]
    offs, k = [], 0
    while k < 200:
        o = k * 0.4 * D                                   # inward offset of this ring
        p = _rrect_path(a - 2 * o, b - 2 * o, max(0.0, r - o), R, rot)
        if p is None:
            break
        offs.append(p)
        k += 1
    if not offs:                                          # window narrower than the tool: one slot along the axis
        offs = [_rrect_path(max(a, D), max(b, D), 0.0, R, rot)]
    offs = offs[::-1]                                     # inside → outside
    nz = max(1, math.ceil(depth / ap))
    for i in range(1, nz + 1):
        z = -depth * i / nz
        g.append(f"G00 X{_n(offs[0][0][1])} Y{_n(offs[0][0][2])}")
        g.append(f"G01 Z{_n(z)} F{max(5, F // 3)}")
        last = (offs[0][0][1], offs[0][0][2])
        for p in offs:
            g += _emit(p, F, last)
            last = (p[-1][1], p[-1][2])
        g.append("G00 Z1.")
    return g


def _pocket_circle(dia, depth, D, cc, max_rpm, x=0.0, y=0.0):
    R = D / 2
    rpm, F, ap = _mill_params(D, cc, max_rpm)
    g = [f"S{rpm} M03", f"G00 X{_n(x)} Y{_n(y)}", "G00 Z1."]
    rads = []
    rr = dia / 2 - R
    while rr > 1e-6:
        rads.append(rr)
        rr -= 0.4 * D
    rads = rads[::-1] or [0.0]
    nz = max(1, math.ceil(depth / ap))
    for i in range(1, nz + 1):
        z = -depth * i / nz
        g += [f"G00 X{_n(x)} Y{_n(y)}", f"G01 Z{_n(z)} F{max(5, F // 3)}"]
        for rr in rads:
            if rr > 1e-6:
                g += [f"G01 X{_n(x + rr)} Y{_n(y)} F{F}", f"G03 X{_n(x + rr)} Y{_n(y)} I{_n(-rr)} J0. F{F}"]
        g.append("G00 Z1.")
    return g


def _ring_face(r_in, r_out, depth, D, cc, max_rpm):
    """Mills away the ring r_in … r_out down to −depth (the plate around its centring step): concentric climb
    passes, the last one on r_in + tool radius so the step keeps its Ø."""
    R = D / 2
    rpm, F, ap = _mill_params(D, cc, max_rpm)
    rads, rr = [], r_out + R
    while rr > r_in + R + 1e-6:
        rads.append(rr)
        rr -= 0.6 * D
    rads.append(r_in + R)
    g = [f"S{rpm} M03", "G00 Z1."]
    nz = max(1, math.ceil(depth / ap))
    for i in range(1, nz + 1):
        z = -depth * i / nz
        g += [f"G00 X{_n(rads[0] + 2)} Y0.", f"G01 Z{_n(z)} F{max(5, F // 3)}"]
        for rr in rads:
            g += [f"G01 X{_n(rr)} Y0. F{F}", f"G02 X{_n(rr)} Y0. I{_n(-rr)} J0. F{F}"]
        g += [f"G01 X{_n(rads[-1] + 0.5)}", "G00 Z1."]
    return g


def plate_gcode(p, material: str, title: str = "", max_rpm: int = 12000) -> str:
    """Milling program of the plate (ISO/Fanuc, G17): set-up 1 from the waveguide side, set-up 2 from the feed side
    when something is cut there. A stacked plate gets one program per plate, WR side first."""
    pcs = stack_pieces(p)
    if len(pcs) > 1:
        progs = []
        for i, q in enumerate(pcs, 1):
            pg = _plate_gcode(q, material, f"{title} PLATE {i} OF {len(pcs)} FROM THE WAVEGUIDE", max_rpm)
            progs.append(pg.replace("O2001 ", f"O{2000 + i} ", 1))
        return "".join(progs)
    return _plate_gcode(p, material, title, max_rpm)


def _plate_gcode(p, material: str, title: str = "", max_rpm: int = 12000) -> str:
    cc = cut_class(material) or "al"
    T = p.body_t or p.thickness
    D = end_mill_for(p)
    ws = windows(p)
    g = ["%", "O2001 " + _c(f"FEEDLAB MM {title} {p.f_ghz:g} GHZ {p.wg} PLATE MILLING")]
    g += [_c(f"MATERIAL {material}"),
          _c(f"UNITS MM, XY0 = PLATE CENTRE = WINDOW CENTRE, Z0 = TOP FACE, PLATE {T:.3f} MM THICK"),
          _c("REFERENCE PROGRAM, TOOL-CENTRE PATHS FOR THE TOOLS LISTED. CHECK IN THE SIMULATOR BEFORE CUTTING."),
          _c(f"STOCK: FACED TO {T:.3f} MM +/-{p.tolerance:.3f}, HELD ON PARALLELS, CLEAR UNDER THE WINDOW"),
          "G21 G17 G40 G49 G80 G90", "G54", ""]
    tool = 1
    holes = list(p.mount.plate_holes) if p.mount is not None else []
    sp = float(getattr(p, "spigot_h", 0.0) or 0.0)
    # set-up 1, waveguide side up
    g.append(_c("SET-UP 1: WAVEGUIDE SIDE UP"))
    if sp > 0:                       # centring step: the ring outside it comes down to the disc, before the holes
        Ds = 6.0 if p.outer > 20 else 3.0
        g += [_c(f"T{tool} END MILL D{Ds:g}: CENTRING STEP D{p.spigot_d:.2f} HEIGHT {sp:.2f}, RING DOWN TO Z-{sp:.2f}"),
              f"T{tool} M06", f"G43 H{tool}", "M08"]
        g += _ring_face(p.spigot_d / 2, p.outer / 2, sp, Ds, cc, max_rpm)
        g += ["G00 Z20. M09", ""]
        tool += 1
    if holes:
        g += [_c(f"T{tool} SPOT DRILL 90 DEG"), f"T{tool} M06", f"G43 H{tool}", f"S{min(max_rpm, 6000)} M03",
              "G00 Z5. M08", f"G98 G81 R{_n(1.0 - sp)} Z-{_n(sp + 0.15)} F60"]
        g += [f"X{_n(h.x)} Y{_n(h.y)}" for h in holes]
        g += ["G80", "G00 Z20. M09", ""]
        tool += 1
        for d in sorted({round(h.dia, 3) for h in holes}):
            hs = [h for h in holes if abs(h.dia - d) < 1e-6]
            rpm, F, _ = _mill_params(d, cc, max_rpm)
            depth = min(T + 0.3 * d + 0.2, hs[0].depth) if hs[0].depth else T + 0.3 * d + 0.2
            g += [_c(f"T{tool} DRILL D{d:.3f} [{d / 25.4:.4f} IN]: {_en(hs[0].callout)}"), f"T{tool} M06", f"G43 H{tool}",
                  f"S{rpm} M03", "G00 Z5. M08", f"G98 G83 R1. Z-{_n(depth)} Q{_n(max(0.05, d))} F{max(5, F // 2)}"]
            g += [f"X{_n(h.x)} Y{_n(h.y)}" for h in hs]
            g += ["G80", "G00 Z20. M09"]
            if any(h.kind == "tap" for h in hs):
                g.append(_c("THEN TAP THESE HOLES: " + _en(hs[0].callout)))
            g.append("")
            tool += 1
        cb = [h for h in holes if h.kind == "cbore" and h.cb_depth > 0 and h.cb_dia > 0]
        for h in cb:
            Dc = min(D * 4, h.cb_dia * 0.6)
            Dc = next((s for s in (6, 5, 4, 3, 2.5, 2, 1.5, 1.2, 1, 0.8, 0.6, 0.5) if s <= Dc + 1e-9), 0.5)
            g += [_c(f"T{tool} END MILL D{Dc:g}: COUNTERBORE D{h.cb_dia:.3f} DEPTH {h.cb_depth:.3f}"),
                  f"T{tool} M06", f"G43 H{tool}"]
            body = _pocket_circle(h.cb_dia, h.cb_depth, Dc, cc, max_rpm, h.x, h.y)
            g += [_shift_z(line, -sp) for line in body] if sp else body
            g += ["G00 Z20.", ""]
        if cb:
            tool += 1
        csk = [h for h in holes if h.kind == "csk" and h.cb_dia > 0]
        if csk:
            g += [_c(f"T{tool} COUNTERSINK 90 DEG TO D{csk[0].cb_dia:.3f}"), f"T{tool} M06", f"G43 H{tool}",
                  f"S{min(max_rpm, 3000)} M03", "G00 Z5.", f"G98 G82 R{_n(1.0 - sp)} Z-{_n(sp + csk[0].cb_dia / 2)} P200 F60"]
            g += [f"X{_n(h.x)} Y{_n(h.y)}" for h in csk]
            g += ["G80", "G00 Z20.", ""]
            tool += 1
    # windows from the waveguide side (cumulative depth)
    wr = [w for w in ws if w["side"] == "wr"]
    z_top = 0.0
    g += [_c(f"T{tool} CARBIDE END MILL D{D:g}, CENTRE CUTTING: LAMBDA/4 WINDOW"), f"T{tool} M06", f"G43 H{tool}", "M08"]
    for i, w in enumerate(wr):
        depth = w["t"] + (0.05 if (i == len(wr) - 1 and p.pocket_depth <= 0.01 and len(wr) == len(ws)) else 0.0)
        g.append(_c(f"WINDOW {w['a']:.3f} X {w['b']:.3f} R{w['r']:.3f} FROM Z{_n(-z_top, 3)} DEPTH {w['t']:.3f}"))
        body = _pocket_rrect(w["a"], w["b"], w["r"], depth, D, cc, max_rpm, w["rot"])
        if z_top:
            body = [_shift_z(line, -z_top) for line in body]
        g += body
        z_top += w["t"]
    g += ["G00 Z20. M09", ""]
    tool += 1
    # outline
    Do = 6.0 if p.outer > 20 else 3.0
    rpm, F, ap = _mill_params(Do, cc, max_rpm)
    g += [_c(f"T{tool} END MILL D{Do:g}: OUTLINE, CLIMB, LAST OPERATION OF SET-UP 1"), f"T{tool} M06",
          f"G43 H{tool}", f"S{rpm} M03", "M08"]
    nz = max(1, math.ceil((T + 0.2) / ap))
    R = Do / 2
    for i in range(1, nz + 1):
        z = -(T + 0.2) * i / nz
        if p.shape == "round":
            rr = p.outer / 2 + R
            g += [f"G00 X{_n(rr + 2)} Y0.", f"G01 Z{_n(z)} F{F // 3}", f"G01 X{_n(rr)} F{F}",
                  f"G02 X{_n(rr)} Y0. I{_n(-rr)} J0. F{F}", f"G01 X{_n(rr + 2)}"]
        else:
            h = p.outer / 2
            rc = p.outer_r + R
            g += [f"G00 X{_n(h + R + 2)} Y0.", f"G01 Z{_n(z)} F{F // 3}", f"G01 X{_n(h + R)} F{F}"]
            g += _cw_square(h, R, p.outer_r, F)
            g += [f"G01 X{_n(h + R + 2)}"]
        g.append("G00 Z2.")
    g += ["G00 Z20. M09", ""]
    tool += 1
    # set-up 2: feed side
    fs = [w for w in ws if w["side"] == "feed"]
    if fs or p.pocket_depth > 0.01:
        g += [_c("SET-UP 2: TURN THE PLATE OVER, FEED SIDE UP, Z0 = TOP FACE, XY0 ON THE WINDOW CENTRE"),
              _c("MIRROR: X IS MIRRORED FROM SET-UP 1 (THE PATHS BELOW ARE ALREADY FOR THIS SIDE)")]
        if p.pocket_depth > 0.01:
            Dp = next((s for s in (6, 5, 4, 3, 2.5, 2, 1.5, 1.2, 1, 0.8, 0.6, 0.5) if s <= 0.6 * p.circ_diam + 1e-9), 0.5)
            g += [_c(f"T{tool} END MILL D{Dp:g}: POCKET D{p.circ_diam:.3f} DEPTH {p.pocket_depth:.3f}"),
                  f"T{tool} M06", f"G43 H{tool}", "M08"]
            g += _pocket_circle(p.circ_diam, p.pocket_depth, Dp, cc, max_rpm)
            g += ["G00 Z20. M09", ""]
            tool += 1
        if fs:
            z_top = 0.0
            g += [_c(f"T{tool} CARBIDE END MILL D{D:g}: FEED-SIDE WINDOWS"), f"T{tool} M06", f"G43 H{tool}", "M08"]
            for i, w in enumerate(fs[::-1]):
                depth = w["t"] + (0.05 if i == len(fs) - 1 else 0.0)
                body = _pocket_rrect(w["a"], w["b"], w["r"], depth, D, cc, max_rpm, w["rot"])
                if z_top:
                    body = [_shift_z(line, -z_top) for line in body]
                g += body
                z_top += w["t"]
            g += ["G00 Z20. M09", ""]
    g += ["G91 G28 Z0.", "M05", "M30", "%", ""]
    return "\n".join(g)


def _shift_z(line: str, dz: float) -> str:
    """Moves a G01 Z-depth line down by dz (G00 Z clearances stay)."""
    if line.startswith("G01 Z"):
        parts = line.split()
        z = float(parts[1][1:]) + dz
        return " ".join(["G01", f"Z{_n(z)}"] + parts[2:])
    return line


def _cw_square(h, R, rc0, F):
    """Clockwise (climb, outside) tool-centre path round a square of half side h with corner radius rc0,
    starting and ending at (h + R, 0)."""
    rc = rc0 + R
    e = h + R
    k = h - rc0                                          # straight half length
    g = [f"G01 X{_n(e)} Y{_n(-k)} F{F}",
         f"G02 X{_n(k)} Y{_n(-e)} I{_n(-rc)} J0.",
         f"G01 X{_n(-k)}",
         f"G02 X{_n(-e)} Y{_n(-k)} I0. J{_n(rc)}",
         f"G01 Y{_n(k)}",
         f"G02 X{_n(-k)} Y{_n(e)} I{_n(rc)} J0.",
         f"G01 X{_n(k)}",
         f"G02 X{_n(e)} Y{_n(k)} I0. J{_n(-rc)}",
         "G01 Y0."]
    return g


# ------------------------------------------------------------------ package
def package(geo, p, material: str, f_ghz: float, feed_name: str, plate_name: str, title: str = "",
            lathe_rpm: int = 4000, mill_rpm: int = 12000) -> dict[str, bytes]:
    """All the workshop files: {file name: bytes}. Rectangular horns have no lathe files (STEP only)."""
    files = {}
    if hasattr(geo, "polygons") and geo.polygons:
        files[f"{feed_name}_lathe.dxf"] = feed_dxf(geo, title)
        files[f"{feed_name}_lathe.nc"] = feed_gcode(geo, material, title, lathe_rpm).encode("ascii")
    if p is not None:
        files[f"{plate_name}_mill.dxf"] = plate_dxf(p, title)
        files[f"{plate_name}_mill.nc"] = plate_gcode(p, material, title, mill_rpm).encode("ascii")
    sheet = advice_text(advice(geo, p, material, f_ghz),
                        _L(f"{product.NAME} - lavorazione CNC - {title} {f_ghz:g} GHz",
                           f"{product.NAME} - CNC machining - {title} {f_ghz:g} GHz"))
    files[f"{feed_name}_cnc_{_L('consigli', 'advice')}.txt"] = sheet.encode("utf-8")
    return files
