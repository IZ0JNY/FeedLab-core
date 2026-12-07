# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Adapter ring for the LNB holder: a 3D-printed ring that goes around the neck of a round feed so the feed can be
clamped in the LNB holder (LNB bracket) of a dish (Ivan, 7/12/2026).

The user sets only the outer Ø (the holder's collar, 40 mm on most satellite dishes) and the height; the inner Ø is
the neck of the feed (the outer Ø of the round input guide). The ring opens: it is printed as two halves, split along
a diameter, that close around the neck with two tangential screws and nuts (one on each side) when the wall has
room for them; otherwise the holder's clamp holds the two halves together.

    from feedlab_core import lnb_ring
    nk = lnb_ring.neck(geo)                         # Ø and z range of the neck
    r = lnb_ring.design(geo, d_out=40, height=25)   # the ring, its screws and its place on the neck
    lnb_ring.export_step(r, "ring.stp")             # both halves, closed (assembly)
    lnb_ring.export_stl(r, "ring.stl")              # both halves side by side, ready to print
    lnb_ring.render(st, geo, ...)                   # the whole tab (Streamlit)

Shared by cm-FeedLab (23-3 cm) and mm-FeedLab (round feeds at 10 and 24 GHz only).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

KERF = 0.6                 # mm, gap between the two halves: tightening the screws clamps the ring on the neck
LNB_COLLAR = 40.0          # mm, collar of the standard Ku-band LNB (the holder of most satellite dishes)
CLEAR_KEEP = 2.0           # mm of free neck kept around a coaxial connector flange
MIN_HEIGHT, MAX_HEIGHT = 5.0, 200.0
PRINT_GAP = 10.0           # mm between the two halves in the STL (separate parts for the slicer)

# metric screw (ISO 4762 socket head + ISO 4032 nut): clearance hole, head counterbore Ø and depth, nut across flats
# of the pocket (with print clearance), nut height, pilot hole to thread the screw straight into the plastic (when the
# wall has no room for the nut)
SCREWS = {
    "M3": dict(hole=3.4, head=6.2, head_h=3.2, nut_af=5.8, nut_h=2.6, pilot=2.5),
    "M2.5": dict(hole=2.9, head=5.2, head_h=2.7, nut_af=5.3, nut_h=2.2, pilot=2.1),
    "M2": dict(hole=2.4, head=4.4, head_h=2.2, nut_af=4.3, nut_h=1.8, pilot=1.7),
}
SCREW_LENGTHS = (6, 8, 10, 12, 14, 16, 18, 20, 22, 25, 30, 35, 40, 45, 50, 55, 60, 70, 80)
MIN_MEAT = 1.2             # mm of plastic around a hole / pocket


@dataclass
class Neck:
    d: float               # outer Ø of the neck (mm) = inner Ø of the ring
    z0: float              # neck from z0 to z1 (z = 0 at the input / back of the feed)
    z1: float
    free: list = field(default_factory=list)     # [(z0, z1)] parts of the neck not taken by connectors

    @property
    def length(self) -> float:
        return self.z1 - self.z0


@dataclass
class Ring:
    d_in: float
    d_out: float
    height: float
    z: float                         # bottom face of the ring on the feed (feed coordinates, for the 3D)
    screw: str | None = None         # "M3", "M2.5", "M2" or None (held by the holder's clamp)
    screw_len: int = 0
    s: float = 0.0                   # head seat / nut seat at ±s from the split plane
    nut: bool = True                 # False: the screw threads straight into a pilot hole of half B (thin wall)
    warnings: list = field(default_factory=list)    # message keys (TEXTS) with their values

    @property
    def wall(self) -> float:
        return (self.d_out - self.d_in) / 2


# ----------------------------------------------------------------------------------------------- geometry of the neck
def _envelope(polygons, zs) -> np.ndarray:
    """Outer radius of the metal at each z (max over all the revolved cross-sections), 0 where there is none."""
    env = np.zeros(len(zs))
    for poly in polygons:
        P = np.asarray(poly, float)
        if len(P) < 3:
            continue
        a, b = P, np.roll(P, -1, axis=0)
        for (r0, z0), (r1, z1) in zip(a, b):
            lo, hi = min(z0, z1), max(z0, z1)
            m = (zs >= lo) & (zs <= hi)
            if not m.any():
                continue
            if abs(z1 - z0) < 1e-12:
                r = np.full(m.sum(), max(r0, r1))
            else:
                r = r0 + (r1 - r0) * (zs[m] - z0) / (z1 - z0)
            env[m] = np.maximum(env[m], r)
    return env


def is_round(geo) -> bool:
    """Round feeds only (revolved cross-sections): not the pyramidal / diagonal horns nor the square septum."""
    return bool(getattr(geo, "polygons", None)) and hasattr(geo, "z_aperture") and not hasattr(geo, "aperture_H") \
        and getattr(geo, "kind", "") not in ("rect_horn", "diagonal_horn")


def neck(geo) -> Neck:
    """The neck of a round feed: the thinnest outer cylinder of the body (the round input guide behind the horn, the
    choke or the flare), its Ø and z range. The base plate / flange at z = 0 and the horn are not part of it."""
    zap = float(geo.z_aperture)
    zs = np.linspace(0.0, zap, max(400, int(zap / 0.1) + 1))
    env = _envelope(geo.polygons, zs)
    look = (zs > 0.01 * zap) & (zs < 0.85 * zap) & (env > 0)
    rn = float(env[look].min())
    on = (np.abs(env - rn) < 0.02) & (zs > 0)
    # the longest run of z with the neck radius
    best, start = (0, 0), None
    for i, v in enumerate(np.append(on, False)):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if i - start > best[1] - best[0]:
                best = (start, i)
            start = None
    z0, z1 = float(zs[best[0]]), float(zs[best[1] - 1])
    nk = Neck(d=round(2 * rn, 2), z0=z0, z1=z1)
    nk.free = _free(nk, keepouts(geo))
    return nk


def keepouts(geo) -> list[tuple[float, float]]:
    """z ranges of the neck taken by the coaxial connectors (flange + a little room for the hand and the nuts)."""
    out = []
    for h in getattr(geo, "coax_holes", None) or []:
        try:
            half = float(h.get("flange_side", 0) or 0) / 2 + CLEAR_KEEP
            out.append((float(h["z"]) - half, float(h["z"]) + half))
        except Exception:
            continue
    return out


def _free(nk: Neck, keep) -> list[tuple[float, float]]:
    free = [(nk.z0, nk.z1)]
    for a, b in sorted(keep):
        nxt = []
        for lo, hi in free:
            if b <= lo or a >= hi:
                nxt.append((lo, hi))
                continue
            if a > lo:
                nxt.append((lo, a))
            if b < hi:
                nxt.append((b, hi))
        free = nxt
    return [(lo, hi) for lo, hi in free if hi - lo > 0.5]


def place(nk: Neck, height: float) -> tuple[float, bool]:
    """Bottom z of the ring: centred in the longest free part of the neck. (z, fits)."""
    if not nk.free:
        return nk.z0, False
    lo, hi = max(nk.free, key=lambda p: p[1] - p[0])
    fits = hi - lo >= height - 1e-6
    return (lo + hi) / 2 - height / 2 if fits else lo, fits


# ------------------------------------------------------------------------------------------------------- the design
def default_d_out(neck_d: float) -> float:
    """40 mm (standard LNB collar) when it leaves at least 2 mm of wall, else the neck + 20 mm (10 mm wall: room for
    M3 screws and nuts)."""
    return LNB_COLLAR if neck_d <= LNB_COLLAR - 4.0 else float(math.ceil(neck_d + 20.0))


def _pick(ok):
    """A common length: the longest up to 20 mm, else the shortest that fits."""
    short = [L for L in ok if L <= 20]
    return max(short) if short else min(ok)


def _screw(d_in, d_out, h) -> tuple[str | None, int, float, bool]:
    """Largest screw that fits in the wall: (size, length, seat distance s from the split plane, with nut). Screw and
    nut first; if the wall has no room for the nut pocket, a screw threaded straight into the plastic."""
    ri, ro = d_in / 2, d_out / 2
    w = ro - ri
    rm = (ri + ro) / 2
    c = math.sqrt(max(ro * ro - rm * rm, 0.0))       # half chord of the screw line in the outer circle
    with_nut = _screw_nut(w, h, c)
    if with_nut[0]:
        return (*with_nut, True)
    for name, sp in SCREWS.items():                   # threaded in the plastic: only the head counterbore
        d = float(name.lstrip("M"))
        need = sp["head"] + 2 * 1.0          # no nut pocket: 1 mm of plastic each side of the counterbore is enough
        if w < need or h < need:
            continue
        s = min(c - sp["head_h"] - 0.5, max(2.0, 0.45 * c))
        ok = [L for L in SCREW_LENGTHS if max(2.5 * d, 4.0) <= L - s <= c - 1.0]
        if s >= 2.0 and ok:
            return name, _pick(ok), s, False
    return None, 0, 0.0, True


def _screw_nut(w, h, c) -> tuple[str | None, int, float]:
    for name, sp in SCREWS.items():
        need = max(sp["head"], sp["nut_af"] * 2 / math.sqrt(3)) + 2 * MIN_MEAT
        if w < need or h < need:
            continue
        s_max = c - max(sp["head_h"], sp["nut_h"]) - 0.5
        ok = [L for L in SCREW_LENGTHS if max(MIN_MEAT + KERF / 2, 2.0) <= (L - sp["nut_h"]) / 2 <= s_max]
        if ok:
            L = _pick(ok)
            return name, L, (L - sp["nut_h"]) / 2
    return None, 0, 0.0


def design(geo, d_out: float, height: float, d_in: float | None = None) -> Ring:
    """The ring for this feed: inner Ø = neck Ø, the screws that fit, its place on the neck and the warnings."""
    nk = neck(geo)
    d_in = float(d_in or nk.d)
    height = float(min(max(height, MIN_HEIGHT), MAX_HEIGHT))
    z, fits = place(nk, height)
    r = Ring(d_in=d_in, d_out=float(d_out), height=height, z=z)
    if r.wall < 1.0:
        r.warnings.append(("too_thin", dict(d=d_in, m=d_in + 2.0)))
        return r
    if r.wall < 2.0:
        r.warnings.append(("thin", dict(w=r.wall)))
    if not fits:
        free = max((hi - lo for lo, hi in nk.free), default=0.0)
        r.warnings.append(("too_tall", dict(L=free, h=height, x=math.ceil(height - free + 1.0))))
    r.screw, r.screw_len, r.s, r.nut = _screw(d_in, r.d_out, height)
    if r.screw is None:
        r.warnings.append(("no_screw", {}))
    return r


# ------------------------------------------------------------------------------------------------------- CAD solids
def _cq():
    import cadquery as cq  # heavy import, keep lazy
    return cq


def halves(r: Ring):
    """The two halves (CadQuery Workplanes), closed around the axis Z, bottom face at z = 0. Split plane y = 0,
    KERF wide; half A (y > 0) has the screw heads, half B (y < 0) the nut pockets."""
    cq = _cq()
    ro, ri, h = r.d_out / 2, r.d_in / 2, r.height
    ring = cq.Workplane("XY").circle(ro).circle(ri).extrude(h)
    big = 2 * ro + 10
    a = ring.intersect(cq.Workplane("XY").center(0, big / 2 + KERF / 2).rect(big, big).extrude(h))
    b = ring.intersect(cq.Workplane("XY").center(0, -big / 2 - KERF / 2).rect(big, big).extrude(h))
    if r.screw:
        sp = SCREWS[r.screw]
        rm = (ri + ro) / 2
        zc = h / 2
        for x in (rm, -rm):
            hole = cq.Workplane("XY").add(cq.Solid.makeCylinder(sp["hole"] / 2, 2 * ro + 2,
                                                                cq.Vector(x, -ro - 1, zc), cq.Vector(0, 1, 0)))
            head = cq.Workplane("XY").add(cq.Solid.makeCylinder(sp["head"] / 2, ro + 1,
                                                                cq.Vector(x, r.s, zc), cq.Vector(0, 1, 0)))
            a = a.cut(hole).cut(head)
            if r.nut:
                pl = cq.Plane(origin=(x, -r.s, zc), xDir=(1, 0, 0), normal=(0, -1, 0))
                nut = cq.Workplane(pl).polygon(6, sp["nut_af"] * 2 / math.sqrt(3)).extrude(ro + 1)
                b = b.cut(hole).cut(nut)
            else:                     # pilot hole, blind: the screw cuts its own thread in the plastic
                pilot = cq.Solid.makeCylinder(sp["pilot"] / 2, r.screw_len - r.s + 1.0, cq.Vector(x, 0.5, zc),
                                              cq.Vector(0, -1, 0))
                b = b.cut(cq.Workplane("XY").add(pilot))
    return a, b


def export_step(r: Ring, path: str | Path) -> Path:
    """STEP with the two halves closed (an assembly of two solids, the way the ring sits on the neck)."""
    cq = _cq()
    path = Path(path)
    a, b = halves(r)
    asm = cq.Assembly(name="lnb_ring")
    asm.add(a, name="half_A_screw_heads", color=cq.Color(0.95, 0.6, 0.2))
    asm.add(b, name="half_B_nuts", color=cq.Color(0.85, 0.5, 0.15))
    asm.export(str(path), exportType="STEP") if hasattr(asm, "export") else asm.save(str(path), exportType="STEP")
    return path


def print_layout(r: Ring):
    """The two halves lying flat on the bed (an end face down, as on the feed), PRINT_GAP apart. Flat, the layers run
    around the ring: the clamping pull of the screws goes along the layers, never across them (the weak direction),
    and the bore needs no supports; the small screw holes and nut pockets bridge by themselves."""
    a, b = halves(r)
    return a.translate((0, PRINT_GAP / 2, 0)), b.translate((0, -PRINT_GAP / 2, 0))


def export_stl(r: Ring, path: str | Path, tol: float = 0.05) -> Path:
    """STL of the two halves laid flat side by side, ready for the slicer."""
    cq = _cq()
    path = Path(path)
    a, b = print_layout(r)
    comp = cq.Compound.makeCompound([a.val(), b.val()])
    cq.exporters.export(cq.Workplane("XY").add(comp), str(path), exportType="STL", tolerance=tol,
                        angularTolerance=0.1)
    return path


def meshes(r: Ring, opened: float = 0.0, tol: float = 0.08):
    """Triangle meshes (v, f) of the two halves for the 3D view, placed on the feed (z = r.z); opened > 0 moves the
    halves apart by that many mm (the ring shown open)."""
    out = []
    for k, half in enumerate(halves(r)):
        dy = (opened / 2) * (1 if k == 0 else -1)
        shape = half.translate((0, dy, r.z)).val()
        verts, tris = shape.tessellate(tol, 0.05)
        out.append((np.array([(p.x, p.y, p.z) for p in verts]), np.array(tris, dtype=int)))
    return out


def hardware_meshes(r: Ring, opened: float = 0.0, tol: float = 0.05):
    """Meshes (v, f) of the two screws (with half A) and the two nuts (with half B), for the 3D view: [] without
    screws."""
    if not r.screw:
        return []
    cq = _cq()
    sp = SCREWS[r.screw]
    d = float(r.screw.lstrip("M"))
    rm = (r.d_in + r.d_out) / 4
    zc = r.z + r.height / 2
    ya, yb = opened / 2, -opened / 2
    screws, nuts = None, None
    for x in (rm, -rm):
        head = cq.Solid.makeCylinder(sp["head"] / 2 - 0.35, sp["head_h"] - 0.2, cq.Vector(x, r.s + ya, zc),
                                     cq.Vector(0, 1, 0))
        shank = cq.Solid.makeCylinder(d / 2, r.screw_len, cq.Vector(x, r.s + ya, zc), cq.Vector(0, -1, 0))
        sc = cq.Workplane("XY").add(head).union(cq.Workplane("XY").add(shank))
        screws = sc if screws is None else screws.union(sc)
        if r.nut:
            pl = cq.Plane(origin=(x, -r.s + yb, zc), xDir=(1, 0, 0), normal=(0, -1, 0))
            nut = (cq.Workplane(pl).polygon(6, (sp["nut_af"] - 0.3) * 2 / math.sqrt(3)).extrude(sp["nut_h"] - 0.1)
                   .cut(cq.Workplane(pl).circle(d / 2).extrude(sp["nut_h"])))
            nuts = nut if nuts is None else nuts.union(nut)
    out = []
    for w in (screws, nuts):
        if w is None:
            continue
        verts, tris = w.val().tessellate(tol, 0.1)
        out.append((np.array([(p.x, p.y, p.z) for p in verts]), np.array(tris, dtype=int)))
    return out


# --------------------------------------------------------------------------------------------------------- texts
TEXTS = {
    "header": {"it": "🖨️ Anello adattatore per il porta LNB", "en": "🖨️ Adapter ring for the LNB holder"},
    "intro": {
        "it": "Un anello stampato in 3D che si chiude attorno al collo del feed, così il feed si fissa nel porta LNB "
              "della parabola come un normale LNB. Imposti solo il diametro esterno (quello del collare del porta "
              "LNB, 40 mm nelle parabole satellitari) e l'altezza; il diametro interno è quello del collo del feed. "
              "L'anello è **apribile**: due metà che si chiudono sul collo con due viti e due dadi.",
        "en": "A 3D-printed ring that closes around the neck of the feed, so the feed is clamped in the dish's LNB "
              "holder like an ordinary LNB. You set only the outer diameter (the collar of the LNB holder, 40 mm on "
              "satellite dishes) and the height; the inner diameter is the neck of the feed. The ring **opens**: two "
              "halves that close on the neck with two screws and two nuts.",
    },
    "not_round": {
        "it": "L'anello adattatore è per i feed a collo tondo. Questo feed non ha un collo tondo (tromba rettangolare, "
              "diagonale o septum a guida quadrata).",
        "en": "The adapter ring is for feeds with a round neck. This feed has no round neck (rectangular or diagonal "
              "horn, or square-guide septum).",
    },
    "neck": {"it": "Collo del feed: Ø {d:.2f} mm, da z = {z0:.0f} a {z1:.0f} mm; tratto libero più lungo (lontano "
                   "dai connettori): {L:.0f} mm",
             "en": "Feed neck: Ø {d:.2f} mm, from z = {z0:.0f} to {z1:.0f} mm; longest free stretch (away from the "
                   "connectors): {L:.0f} mm"},
    "d_out": {"it": "Diametro esterno dell'anello (mm)", "en": "Outer diameter of the ring (mm)"},
    "d_out_help": {"it": "Il diametro del collare del porta LNB: 40 mm nelle parabole satellitari (Ku). Misuralo col "
                         "calibro se il tuo è diverso.",
                   "en": "The diameter of the LNB holder's collar: 40 mm on satellite (Ku) dishes. Measure it with "
                         "a caliper if yours is different."},
    "height": {"it": "Altezza dell'anello (mm)", "en": "Height of the ring (mm)"},
    "height_help": {"it": "Quanto è lungo il collare del porta LNB lungo il feed (di solito 20–30 mm).",
                    "en": "How long the LNB holder's collar is along the feed (usually 20–30 mm)."},
    "d_in": {"it": "Diametro interno = collo del feed: **{d:.2f} mm**", "en": "Inner diameter = feed neck: **{d:.2f} mm**"},
    "too_thin": {"it": "Il diametro esterno deve essere più grande del collo del feed (Ø {d:.2f} mm): metti almeno "
                       "{m:.0f} mm. Se il collare del tuo porta LNB è più piccolo del collo, l'anello non serve: "
                       "serve un porta LNB più grande.",
                 "en": "The outer diameter must be larger than the feed neck (Ø {d:.2f} mm): set at least {m:.0f} mm. "
                       "If your LNB holder's collar is smaller than the neck, a ring cannot help: you need a larger "
                       "LNB holder."},
    "thin": {"it": "Parete dell'anello sottile ({w:.1f} mm): stampala piena (100 % di riempimento) e stringi con "
                   "delicatezza.",
             "en": "Thin ring wall ({w:.1f} mm): print it solid (100 % infill) and tighten gently."},
    "too_tall": {"it": "Il collo libero è lungo solo {L:.0f} mm e l'anello è alto {h:.0f} mm: così copre il connettore "
                       "o l'inizio della tromba. **Allunga il collo del feed di almeno {x} mm** (guida d'ingresso, "
                       "scheda 📐 Progetto feed), così l'anello ci sta tutto.",
                 "en": "The free neck is only {L:.0f} mm long and the ring is {h:.0f} mm tall: it covers the connector "
                       "or the start of the horn. **Make the feed neck at least {x} mm longer** (input guide, "
                       "📐 Feed design tab), so the whole ring fits."},
    "no_screw": {"it": "La parete è troppo sottile per viti e dadi: le due metà sono lisce e le tiene chiuse il "
                       "morsetto del porta LNB (un giro di nastro o una fascetta aiutano a montarle).",
                 "en": "The wall is too thin for screws and nuts: the two halves are plain and the LNB holder's "
                       "clamp holds them closed (a turn of tape or a cable tie helps while fitting them)."},
    "screws_tap": {"it": "Chiusura: 2 viti a brugola **{s} × {L} mm** (ISO 4762), una per lato, avvitate direttamente "
                         "nella plastica: la parete è troppo sottile per il dado, quindi nell'altra metà c'è un foro da "
                         "{p:.1f} mm in cui la vite si fa il filetto da sola (avvitala piano la prima volta). Tra le "
                         "due metà resta una fessura di {k:.1f} mm: stringendo le viti l'anello serra il collo.",
                   "en": "Closing: 2 socket head screws **{s} × {L} mm** (ISO 4762), one on each side, driven straight "
                         "into the plastic: the wall is too thin for the nut, so the other half has a {p:.1f} mm hole "
                         "where the screw cuts its own thread (drive it slowly the first time). A {k:.1f} mm gap is "
                         "left between the halves: tightening the screws clamps the ring on the neck."},
    "screws": {"it": "Chiusura: 2 viti a brugola **{s} × {L} mm** (ISO 4762) + 2 dadi **{s}** (ISO 4032), una per "
                     "lato. La testa entra nella lamatura di una metà, il dado nella sede esagonale dell'altra. Tra "
                     "le due metà resta una fessura di {k:.1f} mm: stringendo le viti l'anello serra il collo.",
               "en": "Closing: 2 socket head screws **{s} × {L} mm** (ISO 4762) + 2 **{s}** nuts (ISO 4032), one "
                     "on each side. The head sits in the counterbore of one half, the nut in the hex pocket of the "
                     "other. A {k:.1f} mm gap is left between the halves: tightening the screws clamps the ring on "
                     "the neck."},
    "placed": {"it": "Nel 3D l'anello è al centro del tratto libero del collo (z = {z0:.0f}–{z1:.0f} mm). Nella "
                     "parabola lo fai scorrere sul collo finché il centro di fase del feed è nel fuoco.",
               "en": "In the 3D the ring is in the middle of the free part of the neck (z = {z0:.0f}–{z1:.0f} mm). On "
                     "the dish you slide it along the neck until the feed's phase centre is at the focus."},
    "open": {"it": "Mostra l'anello aperto", "en": "Show the ring open"},
    "fig_title": {"it": "Anello adattatore sul collo del feed", "en": "Adapter ring on the feed neck"},
    "half_a": {"it": "Anello: metà con le teste delle viti", "en": "Ring: half with the screw heads"},
    "half_b": {"it": "Anello: metà con i dadi", "en": "Ring: half with the nuts"},
    "half_b_tap": {"it": "Anello: metà con i fori filettati dalle viti", "en": "Ring: half the screws thread into"},
    "half_b_plain": {"it": "Anello: seconda metà", "en": "Ring: second half"},
    "half_a_plain": {"it": "Anello: prima metà", "en": "Ring: first half"},
    "feed": {"it": "Feed", "en": "Feed"},
    "hw_screws": {"it": "Viti {s} dell'anello", "en": "Ring screws {s}"},
    "hw_nuts": {"it": "Dadi {s} dell'anello", "en": "Ring nuts {s}"},
    "gen_step": {"it": "🧊 Genera STEP", "en": "🧊 Make STEP"},
    "gen_stl": {"it": "🖨️ Genera STL", "en": "🖨️ Make STL"},
    "dl_step": {"it": "Scarica .stp", "en": "Download .stp"},
    "dl_stl": {"it": "Scarica .stl", "en": "Download .stl"},
    "files": {"it": "Lo **STEP** ha le due metà chiuse, come stanno sul collo (per il CAD). Lo **STL** ha le due metà "
                    "distese sul piatto e distanziate, pronte per lo slicer: niente supporti, e gli strati girano "
                    "attorno all'anello, così il tiro delle viti non li separa.",
              "en": "The **STEP** has the two halves closed, the way they sit on the neck (for CAD). The **STL** has "
                    "the two halves lying flat on the bed, apart, ready for the slicer: no supports, and the layers "
                    "run around the ring, so the pull of the screws does not split them."},
    "mat_title": {"it": "🧵 Quale materiale: PETG, ABS o PLA?", "en": "🧵 Which material: PETG, ABS or PLA?"},
    "mat_body": {
        "it": """\
**Il migliore è il PETG.** L'anello sta all'aperto tutto l'anno, al sole, nel fuoco della parabola, e deve tenere \
stretto il feed senza cedere.

| | PETG ✅ consigliato | ABS | PLA ❌ da evitare |
|---|---|---|---|
| Temperatura di rammollimento (circa) | 75–80 °C | 95–100 °C | 55–60 °C |
| Sole e pioggia (UV, acqua) | buono | ingiallisce e diventa fragile al sole | si degrada all'aperto |
| Sotto carico (le viti che stringono) | tiene | tiene | si deforma col tempo (scorrimento) |
| Facilità di stampa | facile, piatto aperto | difficile: si imbarca, vuole camera chiusa e fa fumi | facilissimo |

- **PLA**: si stampa benissimo, ma d'estate una parabola al sole, soprattutto se scura, supera i 55–60 °C attorno al \
feed: il PLA si ammorbidisce, l'anello stretto dalle viti si schiaccia e il feed scivola fuori fuoco. Dopo qualche \
mese all'aperto diventa anche fragile. Va bene solo per una prova veloce.
- **ABS**: regge bene il caldo, ma al sole (UV) ingiallisce e si infragilisce, e in stampa si imbarca e si crepa se \
la stampante non è chiusa. Si può usare se lo vernici.
- **PETG**: regge il caldo della parabola, i raggi UV e l'acqua molto meglio del PLA, è un po' elastico (non si \
spacca quando stringi le viti) e si stampa quasi come il PLA. Per questo è la scelta giusta.
- Se hai l'**ASA** (l'ABS fatto per l'esterno), è ancora meglio del PETG al sole, ma si stampa come l'ABS.

**Come stamparlo:** colore chiaro (bianco o grigio: si scalda meno al sole), 4 perimetri, 40–50 % di riempimento \
(100 % se la parete è sottile), strato 0,2 mm, le metà distese sul piatto come nello STL (mai in piedi \
sulla faccia di taglio: stringendo le viti gli strati si aprirebbero). \
L'anello sta dietro la bocca del feed, fuori dal campo: la plastica non cambia il lobo né l'adattamento.
""",
        "en": """\
**The best one is PETG.** The ring lives outdoors all year round, in the sun, at the focus of the dish, and must \
hold the feed tight without giving way.

| | PETG ✅ recommended | ABS | PLA ❌ avoid |
|---|---|---|---|
| Softening temperature (about) | 75–80 °C | 95–100 °C | 55–60 °C |
| Sun and rain (UV, water) | good | yellows and turns brittle in the sun | degrades outdoors |
| Under load (the screws clamping) | holds | holds | slowly deforms (creep) |
| Ease of printing | easy, open printer | hard: warps, needs an enclosure, gives off fumes | very easy |

- **PLA**: it prints beautifully, but in summer a dish in the sun, a dark one above all, goes beyond 55–60 °C around \
the feed: PLA softens, the ring clamped by the screws gets squashed and the feed slides out of focus. After a few \
months outdoors it also turns brittle. Fine only for a quick test.
- **ABS**: it stands the heat well, but in the sun (UV) it yellows and gets brittle, and it warps and cracks while \
printing unless the printer is enclosed. Usable if you paint it.
- **PETG**: it stands the heat of the dish, UV and water much better than PLA, it is a little elastic (it does not \
crack when you tighten the screws) and it prints almost like PLA. That is why it is the right choice.
- If you have **ASA** (ABS made for outdoors), it is even better than PETG in the sun, but it prints like ABS.

**How to print it:** light colour (white or grey: it heats up less in the sun), 4 perimeters, 40–50 % infill \
(100 % if the wall is thin), 0.2 mm layers, the halves lying flat on the bed as in the STL (never \
standing on the cut face: the layers would split when you tighten the screws). The ring sits behind \
the mouth of the feed, out of the field: the plastic changes neither the pattern nor the match.
""",
    },
}


def text(key: str, lang: str | None = None, **kw) -> str:
    if lang is None:
        try:
            from .i18n import get_lang
            lang = get_lang()
        except Exception:
            lang = "it"
    t = TEXTS[key].get(lang) or TEXTS[key]["it"]
    return t.format(**kw) if kw else t


# ------------------------------------------------------------------------------------------------------- 3D figure
RING_COLORS = ("#f0a040", "#d9822b")       # PETG orange, the two halves a little different


def figure(feed_v, feed_f, r: Ring, opened: float = 0.0, feed_color: str = "#b5a642", extra=(), lang=None,
           height: int = 720):
    """Plotly figure: the feed (mesh v, f) with the ring around its neck."""
    import plotly.graph_objects as go
    from . import view3d
    fig = go.Figure()
    fig.add_trace(go.Mesh3d(x=feed_v[:, 0], y=feed_v[:, 1], z=feed_v[:, 2], i=feed_f[:, 0], j=feed_f[:, 1],
                            k=feed_f[:, 2], name=text("feed", lang), showlegend=True,
                            **view3d.surface(feed_v, feed_f, feed_color)))
    names = ("half_a", "half_b" if r.nut else "half_b_tap") if r.screw else ("half_a_plain", "half_b_plain")
    for (v, f), col, nm in zip(meshes(r, opened), RING_COLORS, names):
        fig.add_trace(go.Mesh3d(x=v[:, 0], y=v[:, 1], z=v[:, 2], i=f[:, 0], j=f[:, 1], k=f[:, 2],
                                name=text(nm, lang), showlegend=True, **view3d.surface(v, f, col)))
        e = view3d.edge_trace(v, f, color="#6b3d10", width=2)
        if e is not None:
            fig.add_trace(e)
    for (v, f), nm in zip(hardware_meshes(r, opened), ("hw_screws", "hw_nuts")):     # without nuts: the screws only
        fig.add_trace(go.Mesh3d(x=v[:, 0], y=v[:, 1], z=v[:, 2], i=f[:, 0], j=f[:, 1], k=f[:, 2],
                                name=text(nm, lang, s=r.screw), showlegend=True,
                                **view3d.surface(v, f, "#3a3f45")))
    for t in extra:
        fig.add_trace(t)
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=40, b=0), title=text("fig_title", lang),
                      legend=dict(orientation="h", y=-0.02),
                      scene=dict(aspectmode="data", xaxis_title="x mm", yaxis_title="y mm", zaxis_title="z mm",
                                 camera=dict(eye=dict(x=1.5, y=-1.3, z=0.7))))
    return fig


# ------------------------------------------------------------------------------------------------------- the tab
def render(st, geo, feed_mesh, workdir: str | Path, file_base: str = "anello_lnb", key: str = "lnbr",
           feed_color: str = "#b5a642", extra=(), file_name=None, lang=None) -> Ring | None:
    """The whole «Anello porta LNB» tab. feed_mesh() → (v, f) of the feed for the 3D; extra: more plotly traces
    (connectors); file_name(st, default) → name chosen by the user (else file_base)."""
    st.header(text("header", lang))
    st.markdown(text("intro", lang))
    if not is_round(geo):
        st.info(text("not_round", lang))
        return None
    nk = neck(geo)
    free_L = max((hi - lo for lo, hi in nk.free), default=0.0)
    st.caption(text("neck", lang, d=nk.d, L=free_L, z0=nk.z0, z1=nk.z1))
    c = st.columns(3, vertical_alignment="bottom")
    d_out = c[0].number_input(text("d_out", lang), min_value=float(math.floor(nk.d)) + 1.0, max_value=1000.0,
                              value=float(default_d_out(nk.d)), step=0.5, format="%.1f",
                              key=f"{key}_dout_{nk.d:.2f}", help=text("d_out_help", lang))
    h_def = 25.0                     # a typical LNB holder collar: a shorter neck gets the advice to lengthen it
    height = c[1].number_input(text("height", lang), min_value=MIN_HEIGHT, max_value=MAX_HEIGHT, value=h_def,
                               step=1.0, format="%.0f", key=f"{key}_h_{nk.d:.2f}", help=text("height_help", lang))
    c[2].markdown(text("d_in", lang, d=nk.d))
    r = design(geo, d_out, height)
    for k, kw in r.warnings:
        (st.error if k == "too_thin" else st.warning)(text(k, lang, **kw))
    if r.wall < 1.0:
        return r
    if r.screw:
        st.success(text("screws", lang, s=r.screw, L=r.screw_len, k=KERF) if r.nut else
                   text("screws_tap", lang, s=r.screw, L=r.screw_len, k=KERF, p=SCREWS[r.screw]["pilot"]))
    st.caption(text("placed", lang, z0=r.z, z1=r.z + r.height))
    opened = st.toggle(text("open", lang), False, key=f"{key}_open")
    try:
        v, f = feed_mesh()
        st.plotly_chart(figure(v, f, r, opened=max(12.0, 0.4 * r.d_out) if opened else 0.0, feed_color=feed_color,
                               extra=extra, lang=lang), width="stretch", key=f"{key}_fig")
    except Exception as e:                                          # the 3D is a help: the files work anyway
        st.warning(f"3D: {e}")
    st.markdown(text("files", lang))
    base = file_name(st, file_base) if file_name else file_base
    wd = Path(workdir)
    wd.mkdir(parents=True, exist_ok=True)
    sig = f"{r.d_in:.2f}_{r.d_out:.2f}_{r.height:.2f}"
    c = st.columns(2, vertical_alignment="bottom")
    if c[0].button(text("gen_step", lang), key=f"{key}_gstep"):
        with st.spinner("OpenCascade…"):
            st.session_state[f"{key}_step"] = (sig, export_step(r, wd / "lnb_ring.step").read_bytes())
    got = st.session_state.get(f"{key}_step")
    if got and got[0] == sig:
        c[0].download_button(text("dl_step", lang), got[1], file_name=base + ".stp", mime="model/step",
                             key=f"{key}_dstep")
    if c[1].button(text("gen_stl", lang), key=f"{key}_gstl"):
        with st.spinner("OpenCascade…"):
            st.session_state[f"{key}_stl"] = (sig, export_stl(r, wd / "lnb_ring.stl").read_bytes())
    got = st.session_state.get(f"{key}_stl")
    if got and got[0] == sig:
        c[1].download_button(text("dl_stl", lang), got[1], file_name=base + ".stl", mime="model/stl",
                             key=f"{key}_dstl")
    with st.expander(text("mat_title", lang), expanded=True):
        st.markdown(text("mat_body", lang))
    return r
