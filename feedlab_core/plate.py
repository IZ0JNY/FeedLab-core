"""λ/4 matching plate from the feed's circular input guide to standard rectangular waveguide (WR).

Method: OE2IGL 'quarter-waveguide-adapter' design guide (openEMS-verified, S11 < -25…-30 dB):
  Z0 = sqrt(Z_TE10(rect) * Z_TE11(circ)),   Z_TE = eta0 * k / beta
  intermediate rectangular aperture: a = pi / sqrt(k^2 - (k eta0 / Z0)^2), b = a/2 (basic)
  optimized (HB9PZK) with corner radius r: b = 0.97 sqrt(D * b_rect), a_opt = a + 0.808 r^2 / b,
  thickness = lambda_g/4 (basic) or 0.828 * lambda_g/4 (optimized), tolerance ± lambda_g/200.
The orientation of the WR sets the linear polarisation radiated by the (circularly symmetric) feed:
E-field is parallel to the narrow side 'b'. Vertical polarisation = WR broad wall horizontal.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .waveguide import RECT_WG, C0

ETA0 = 376.730313


@dataclass
class MatchingPlate:
    f_ghz: float
    wg: str
    circ_diam: float
    a: float               # aperture width (mm), along the WR broad wall
    b: float               # aperture height (mm)
    corner_r: float
    thickness: float
    tolerance: float
    z0: float
    polarization: str      # "V" | "H"
    outer: float           # plate outer side (mm)
    basic: dict
    mount: object = None   # flanges.Mount when the fixing holes are drilled
    body_t: float = 0.0    # total plate thickness (> thickness only when the user wants it: feed-side pocket)
    outer_r: float = 0.0   # corner radius of the square outline
    std: dict | None = None  # a, thickness of the standard plate when this one was sized with the feed (openEMS)
    # stepped transformer (Ivan 2026-12-05): 1, 2 or 3 rectangular windows {a, b, r, t}, listed from the WR side to
    # the feed side; one step = the classic λ/4 plate (sections[0] = a, b, corner_r, thickness)
    sections: list = field(default_factory=list)
    build: str = "one"       # "one" (one piece), "two_sides" (2 steps, one milled from each side), "stack" (a plate
                             # per step, centred on the flange pins)
    tool_r: float = 0.0      # smallest end-mill radius the windows' corners allow (mm)
    machining: list = field(default_factory=list)   # machining warnings (corner radius, thin plate, deep pocket)
    # centring step on the WR side (Ivan 2026-12-06, his 47 GHz plate: Ø12.70 × 0.50 on a 1.30 mm disc): a round boss
    # of the flange's contact-boss Ø, spigot_h high, that the windows go through. body_t counts it, so the windows'
    # length (thickness, sized with the feed) is disc + step; the disc around it is body_t − spigot_h thick
    spigot_h: float = 0.0
    spigot_d: float = 0.0

    @property
    def disc_t(self) -> float:
        """Thickness of the plate outside the centring step (the flange screws and pins go through it)."""
        return (self.body_t or self.thickness) - self.spigot_h

    @property
    def steps(self) -> int:
        return max(len(self.sections), 1)

    def side_of(self, i: int) -> str:
        """Side from which window i is milled: "wr" or "feed" (two_sides: the last window from the feed side)."""
        return "feed" if self.build == "two_sides" and i == len(self.sections) - 1 and i > 0 else "wr"

    def pieces(self) -> list[tuple[float, float, list[int]]]:
        """The pieces of the plate: (z0, z1, windows) with z = 0 on the feed side; "stack" = one plate per window
        (the feed-side pocket of a thicker body goes with the plate next to the feed)."""
        T = self.body_t or self.thickness
        if self.build != "stack" or self.steps < 2:
            return [(0.0, T, list(range(self.steps)))]
        out, z1 = [], T
        for i, s in enumerate(self.sections):
            z0 = 0.0 if i == self.steps - 1 else z1 - s["t"]
            out.append((z0, z1, [i]))
            z1 = z0
        return out

    @property
    def pocket_depth(self) -> float:
        """Feed-side pocket of the circular guide diameter: extends the feed's circular guide."""
        return max(self.body_t - self.thickness, 0.0)

    @property
    def shape(self) -> str:
        """Outline of the plate = outline of the standard flange of the WR: square (WR-90, WR-75, WR-42…)
        or round (MIL UG-383/385/387: WR-22 and smaller). outer is the side or the diameter."""
        from .flanges import FLANGES
        fl = FLANGES.get(self.wg)
        return "round" if fl is not None and fl.shape == "round" else "square"

    def rotation_deg(self) -> float:
        """Rotation of the WR broad wall from horizontal (0 = H-wall horizontal → vertical polarisation)."""
        return 0.0 if self.polarization == "V" else 90.0


class CutoffError(ValueError):
    """The band is below the cutoff of the feed's circular guide or of the WR: says which guide, its size and its
    cutoff (mm and inch), and the size it would need."""

    def __init__(self, f_ghz: float, guide: str, size_mm: float, fc_ghz: float, need_mm: float, circ: bool):
        self.f_ghz, self.guide, self.size_mm, self.fc_ghz, self.need_mm, self.circ = \
            f_ghz, guide, size_mm, fc_ghz, need_mm, circ
        super().__init__(self.text())

    def text(self, imperial: bool = False) -> str:
        from . import i18n

        def L(mm):                                # chosen unit first, the other in brackets (Ivan's rule)
            return f'{mm / 25.4:.3f}" ({mm:.2f} mm)' if imperial else f'{mm:.2f} mm ({mm / 25.4:.3f}")'
        if self.circ:
            tpl = ("{f:g} GHz è sotto il cutoff della guida circolare del feed: Ø{d} ha il cutoff TE11 a {fc:.2f} GHz. "
                   "A {f:g} GHz serve un Ø di almeno {n}: controlla il «Ø guida circolare del feed» nella scheda "
                   "Piastrina WR o la banda scelta.")
        else:
            tpl = ("{f:g} GHz è sotto il cutoff della guida {g}: lato largo a = {d}, cutoff TE10 a {fc:.2f} GHz. "
                   "A {f:g} GHz serve una guida con a di almeno {n}: scegli un'altra guida nella barra laterale.")
        return i18n.tr(tpl).format(f=self.f_ghz, g=self.guide, d=L(self.size_mm), fc=self.fc_ghz, n=L(self.need_mm))


SPIGOT_F_MIN = 40.0          # GHz: the centring step is offered from 47 GHz up (round MIL flanges)
SPIGOT_H_DEFAULT = 0.5       # mm, as IZ0JNY's 47 GHz plate


def spigot_allowed(f_ghz: float, wg: str) -> bool:
    """The centring step exists for the round MIL / IEEE 1785.2 flanges from 47 GHz (not at 10 and 24 GHz)."""
    from .flanges import FLANGES
    fl = FLANGES.get(wg)
    return f_ghz >= SPIGOT_F_MIN and fl is not None and fl.shape == "round" and fl.boss > 0


def body_min(f_ghz: float, plate_t: float | None, spigot_h: float = 0.0) -> float:
    """Thinnest plate body (mm) the user's settings ask for, step included: the disc set by the user (or the thinnest
    plate that stays flat for this band) plus the centring step. Without the step: the user's thickness or 0."""
    if spigot_h <= 0:
        return float(plate_t or 0.0)
    return round(max(float(plate_t or 0.0), machining(f_ghz)["t_min"]) + float(spigot_h), 3)


def _zte(k, kc):
    beta = math.sqrt(k * k - kc * kc)
    return ETA0 * k / beta


STEPS = (1, 2, 3)


def machining(f_ghz: float) -> dict:
    """Machining limits of the plate windows for a band (mm):
    tool_r  smallest end-mill radius (corner radius of the windows): Ø0.2 mm above 200 GHz, Ø0.3 mm above 80 GHz,
            Ø0.5 mm above 30 GHz, Ø1 mm below;
    t_min   thinnest plate of a stack that stays flat when lapped and screwed (and the thinnest wall left between the
            two pockets of a plate milled from both sides);
    depth   deepest pocket for that end mill: 4 × its diameter (longer micro mills bend and chatter);
    tol     tolerance of each window's depth (thickness): λg/200, never looser than ±0.005 above 200 GHz."""
    if f_ghz >= 200:
        r, tmin = 0.10, 0.20
    elif f_ghz >= 80:
        r, tmin = 0.15, 0.25
    elif f_ghz >= 30:
        r, tmin = 0.25, 0.40
    else:
        r, tmin = 0.50, 0.80
    return {"tool_r": r, "t_min": tmin, "depth_per_dia": 4.0, "tol_cap": 0.005 if f_ghz >= 200 else None}


def _binomial_fracs(n: int) -> list[float]:
    """Fraction of ln(Z_circ / Z_WR) reached by each of the n sections of a binomial (maximally flat) transformer:
    ln(Z_k+1 / Z_k) = 2^-n C(n, k) ln(ZL / Z0). n = 1 → [0.5] (the geometric mean of the λ/4 plate)."""
    out, acc = [], 0.0
    for k in range(n):
        acc += math.comb(n, k) / 2 ** n
        out.append(acc)
    return out


def step_sections(f_ghz: float, wg: str, circ_diam_mm: float, n: int, corner_r_mm: float, optimized: bool = True):
    """Windows of an n-step transformer WR → circular guide, WR side first: wave impedance Z_TE = η k / β of each
    window on a binomial ladder from Z_TE10(WR) to Z_TE11(circ) (n = 1: their geometric mean, the OE2IGL plate);
    width a from that impedance, height b on a geometric ladder from the WR's b to the circular Ø (× 0.97 as
    HB9PZK's plate), corner correction a += 0.808 r² / b and length λg/4 (× 0.828 when optimised, as HB9PZK).
    openEMS then sizes a and t of every window together with the feed (feedlab_core.plate_opt)."""
    w = RECT_WG[wg]
    k = 2 * math.pi * f_ghz * 1e9 / C0
    z_r = _zte(k, math.pi / (w.a_mm * 1e-3))
    z_c = _zte(k, 1.841 * 2 / (circ_diam_mm * 1e-3))
    out = []
    for x in _binomial_fracs(n):
        z = z_r * (z_c / z_r) ** x
        a = 1000 * math.pi / math.sqrt(k * k - (k * ETA0 / z) ** 2)
        lg = 2 * math.pi / math.sqrt(k * k - (math.pi / a * 1000) ** 2) * 1000
        if optimized:
            b = w.b_mm ** (1 - x) * circ_diam_mm ** x * 0.97
            a_o, t = a + 0.808 / b * corner_r_mm ** 2, lg / 4 * 0.828
        else:
            b = w.b_mm + (circ_diam_mm - w.b_mm) * x if n > 1 else a / 2
            a_o, t = a, lg / 4
        out.append({"a": a_o, "b": b, "r": corner_r_mm, "t": t, "z": z, "lg": lg})
    return out


def machining_warnings(p) -> list[str]:
    """What the workshop cannot make, or makes badly, with the band's tools (feedlab_core.plate.machining)."""
    from . import i18n
    m = machining(p.f_ghz)
    out = []
    for i, s in enumerate(p.sections):
        tag = i18n.tr("gradino {n}").format(n=i + 1) if p.steps > 1 else i18n.tr("finestra")
        if s["r"] < m["tool_r"] - 1e-9:
            out.append(tag + ": " + i18n.tr("raggio negli angoli R{r} sotto la fresa più piccola per questa banda "
                                            "(Ø{d} mm, R{rt}): l'officina lascia R{rt}").format(
                r=f"{s['r']:.2f}", d=f"{2 * m['tool_r']:.1f}", rt=f"{m['tool_r']:.2f}"))
        if s["r"] > 0.5 * min(s["a"], s["b"]) - 1e-9:
            out.append(tag + ": " + i18n.tr("raggio negli angoli R{r} più grande di metà finestra ({w} mm)").format(
                r=f"{s['r']:.2f}", w=f"{min(s['a'], s['b']):.3f}"))
        dia = 2 * max(s["r"], m["tool_r"])
        if s["t"] > m["depth_per_dia"] * dia + 1e-9:          # every window is cut through its own depth t
            out.append(tag + ": " + i18n.tr("profondità {t} mm, oltre 4 volte il Ø della fresa ({d} mm): meglio a filo "
                                            "(elettroerosione) o un raggio negli angoli più grande").format(
                t=f"{s['t']:.2f}", d=f"{dia:.2f}"))
        if i == 0 and p.spigot_h > 0 and p.build == "stack" and s["t"] < p.spigot_h + m["t_min"] - 1e-9:
            out.append(tag + ": " + i18n.tr("piastrina di {t} mm, troppo sottile per lo scalino di centraggio alto {h} mm "
                                            "(serve almeno {n} mm)").format(t=f"{s['t']:.3f}", h=f"{p.spigot_h:.2f}",
                                                                           n=f"{p.spigot_h + m['t_min']:.2f}"))
        if p.build == "stack" and s["t"] < m["t_min"] - 1e-9:
            out.append(tag + ": " + i18n.tr("piastrina di {t} mm, sotto {tm} mm: si deforma; meglio un pezzo unico "
                                            "fresato dai due lati").format(t=f"{s['t']:.3f}", tm=f"{m['t_min']:.2f}"))
    return out


def stack_note(p) -> str:
    """How the plates of a stack are lined up (not a warning: the way they are made)."""
    from . import i18n
    return i18n.tr("Piastrine impilate: centrarle sulle spine della flangia (stesso foro alesato in tutte), "
                   "spostamento tra le piastrine entro ±{t} mm").format(t=f"{p.tolerance:.3f}")


def design_plate(f_ghz: float, wg: str, circ_diam_mm: float, polarization: str = "V",
                 corner_r_mm: float | None = None, optimized: bool = True, holes: str | None = None,
                 plate_screw: str | None = None, base_holes: str = "flange", hole_dia: float | None = None,
                 thread: str | None = None, cbore: bool = False, cb_depth: float | None = None,
                 cb_dia: float | None = None, pins: bool = True, plate_t: float | None = None,
                 plate_head: str = "allen", plate_tap: bool = False, outer_mm: float | None = None,
                 outer_r: float = 0.0, plate_hole_dia: float | None = None, plate_cb_dia: float | None = None,
                 plate_cb_depth: float | None = None, guide_screw: str | None = None,
                 joint: dict | None = None, steps: int = 1, build: str | None = None, drill: str = "both",
                 spigot_h: float | None = None) -> MatchingPlate:
    """holes: None (plain plate) or "metric" / "imperial": drill the standard flange pattern of `wg`
    (feedlab_core.flanges.mount: same 4 holes in plate and feed base, optional plate→feed screws, optional pins).
    joint: {"a", "thickness"} of the plate sized together with the feed by openEMS (feedlab_core.plate_opt): they
    replace the aperture width and the λ/4 thickness of the formula, which assumes a perfectly matched feed.
    steps: 1, 2 or 3 windows (stepped transformer, feedlab_core.plate.step_sections); build: "two_sides" (default for
    2 steps) or "stack" (default for 3); joint then carries "sections": [{"a", "t"}, ...] sized by openEMS.
    spigot_h: height of the centring step on the WR side (round flanges from 47 GHz, feedlab_core.plate.spigot_allowed),
    Ø = the flange's contact boss; plate_t is then the thickness of the disc around it (empty: the windows' length
    minus the step, never thinner than the band's thinnest flat plate)."""
    w = RECT_WG[wg]
    k = 2 * math.pi * f_ghz * 1e9 / C0                    # 1/m
    kc_r = math.pi / (w.a_mm * 1e-3)
    kc_c = 1.841 * 2 / (circ_diam_mm * 1e-3)
    if k <= kc_c:          # TE11 of the feed's circular guide: fc = 1.841 c / (π D)
        raise CutoffError(f_ghz, "circ", circ_diam_mm, 1.841 * C0 / (math.pi * circ_diam_mm * 1e-3) / 1e9,
                          1.841 * C0 / (math.pi * f_ghz * 1e9) * 1e3, True)
    if k <= kc_r:          # TE10 of the WR: fc = c / (2 a)
        raise CutoffError(f_ghz, wg, w.a_mm, C0 / (2 * w.a_mm * 1e-3) / 1e9, C0 / (2 * f_ghz * 1e9) * 1e3, False)
    z0 = math.sqrt(_zte(k, kc_r) * _zte(k, kc_c))
    a = 1000 * math.pi / math.sqrt(k * k - (k * ETA0 / z0) ** 2)
    lg = 2 * math.pi / math.sqrt(k * k - (math.pi / a * 1000) ** 2) * 1000
    basic = {"a": a, "b": a / 2, "thickness": lg / 4}
    r = corner_r_mm if corner_r_mm is not None else round(min(2.0, 0.15 * a), 2)
    if optimized:
        b = math.sqrt(circ_diam_mm * w.b_mm) * 0.97
        a_opt = a + 0.808 / b * r * r
        t = lg / 4 * 0.828
    else:
        b, a_opt, t = a / 2, a, lg / 4
    std = None
    steps = int(steps or 1) if int(steps or 1) in STEPS else 1
    if steps == 1:
        build = "one"
        if joint and joint.get("a") and joint.get("thickness") and not joint.get("sections"):
            std = {"a": a_opt, "thickness": t}
            a_opt, t = float(joint["a"]), float(joint["thickness"])
        secs = [{"a": a_opt, "b": b, "r": r, "t": t}]
    else:
        build = build if build in ("two_sides", "stack") else ("two_sides" if steps == 2 else "stack")
        if build == "two_sides" and steps != 2:
            build = "stack"
        secs = [{k: q[k] for k in ("a", "b", "r", "t")} for q in step_sections(f_ghz, wg, circ_diam_mm, steps, r, optimized)]
        js = (joint or {}).get("sections")
        if js and len(js) == steps:
            std = {"a": secs[0]["a"], "thickness": sum(q["t"] for q in secs),
                   "sections": [dict(q) for q in secs]}
            for q, j in zip(secs, js):
                q["a"], q["t"] = float(j["a"]), float(j["t"])
        a_opt, b, t = secs[0]["a"], secs[0]["b"], sum(q["t"] for q in secs)
    tol = lg / 200
    mch = machining(f_ghz)
    sp_h = float(spigot_h or 0.0) if spigot_allowed(f_ghz, wg) else 0.0
    if sp_h > 0:          # disc + step: the windows run through both, a thicker body gets the feed-side pocket
        plate_t = max(float(plate_t) if plate_t else t - sp_h, mch["t_min"]) + sp_h
    if mch["tol_cap"]:
        tol = min(tol, mch["tol_cap"])
    outer_ap = max(q["a"] for q in secs)
    outer = max(circ_diam_mm, w.a_mm, outer_ap) + 2 * max(6.0, 0.5 * w.a_mm)
    mnt = None
    if holes:
        from .flanges import mount
        kw = dict(base_holes=base_holes, hole_dia=hole_dia, thread=thread, cbore=cbore, cb_depth=cb_depth,
                  cb_dia=cb_dia, pins=pins, plate_head=plate_head, plate_tap=plate_tap, plate_hole_dia=plate_hole_dia,
                  plate_cb_dia=plate_cb_dia, plate_cb_depth=plate_cb_depth, guide_screw=guide_screw, drill=drill)
        # the plate keeps the λ/4 thickness unless the user sets a thicker body (feed-side pocket)
        body_t = round(max(t, float(plate_t or 0.0)), 2)
        from .geometry import GUIDE_DIAMS as _GD
        # the plate → feed screws clear the larger of the two guides, like the feed does (flanges.mount)
        mnt = mount(wg, holes, polarization, circ_diam_mm, f_ghz, plate_screw, plate_t=body_t,
                    screw_clear_diam=_GD.get("feed"), **kw)
        outer = max(outer, mnt.flange.A)
    from .flanges import FLANGES
    fl = FLANGES.get(wg)
    if fl is not None:
        # outline of the waveguide's standard flange (square WR-90/75/42…, round MIL from WR-22), larger when the
        # plate→feed screws need it (1 mm of metal outside their counterbore/countersink), or the user's size
        outer = fl.A
        from .flanges import hole_role
        fix = [h for h in (mnt.plate_holes if mnt is not None else []) if hole_role(h) == "plate"]
        if fix:                       # only the plate→feed screws can make the plate grow
            if fl.shape == "round":
                need = max(math.hypot(h.x, h.y) + max(h.dia, h.cb_dia) / 2 for h in fix)
            else:
                need = max(max(abs(h.x), abs(h.y)) + max(h.dia, h.cb_dia) / 2 for h in fix)
            outer = max(outer, math.ceil(2 * (need + 1.0) * 10 - 1e-6) / 10)
        if outer_mm:
            if mnt is not None and float(outer_mm) < outer - 1e-9:
                mnt.warnings.append(f"misura della piastrina {float(outer_mm):.2f} mm troppo piccola per i fori: minimo {outer:.2f} mm")
            else:
                outer = float(outer_mm)
    body_t = max(t, float(plate_t or 0.0))
    sq = fl is None or fl.shape == "square"
    pl = MatchingPlate(f_ghz, wg, circ_diam_mm, a_opt, b, r, t, tol, z0, polarization, outer, basic, mnt,
                       round(body_t, 2), min(float(outer_r or 0.0), outer / 4) if sq else 0.0,
                       std, secs, build, mch["tool_r"])
    if sp_h > 0:
        pl.spigot_h, pl.spigot_d = sp_h, FLANGES[wg].boss
    pl.machining = machining_warnings(pl)
    return pl


def _window(p: MatchingPlate, sec: dict, z0: float, depth: float):
    import cadquery as cq
    w = (cq.Workplane("XY").workplane(offset=z0).sketch().rect(sec["a"], sec["b"]).vertices()
         .fillet(max(min(sec["r"], 0.49 * min(sec["a"], sec["b"])), 0.01)).finalize().extrude(depth))
    return w.rotate((0, 0, 0), (0, 0, 1), 90) if p.polarization == "H" else w


def window_z(p: MatchingPlate) -> list[tuple[float, float]]:
    """(z0, z1) of each window, z = 0 feed side: window 0 next to the WR (z = body_t), the last one towards the feed;
    the feed-side pocket of a thicker body fills 0 … body_t − thickness."""
    T = p.body_t or p.thickness
    out, z1 = [], T
    for s in p.sections:
        out.append((z1 - s["t"], z1))
        z1 -= s["t"]
    return out


def plate_solids(p: MatchingPlate) -> list:
    """The pieces of the plate (feedlab_core.plate.MatchingPlate.pieces), each a CadQuery solid: one piece, or one plate
    per window for a stack. Flange holes and pins go through every piece; counterbores and countersinks of the
    plate→feed screws are cut only where they are (WR side), so in the piece next to the WR."""
    import cadquery as cq
    T = p.body_t or p.thickness
    wz = window_z(p)
    out = []
    for z0, z1, idx in p.pieces():
        h = z1 - z0
        sp = p.spigot_h if (p.spigot_h > 0 and z1 > T - 1e-9 and h > p.spigot_h + 1e-6) else 0.0
        body = (cq.Workplane("XY").workplane(offset=z0).circle(p.outer / 2) if p.shape == "round" else
                cq.Workplane("XY").workplane(offset=z0).rect(p.outer, p.outer)).extrude(h - sp)
        if p.shape != "round" and p.outer_r > 0.01:
            body = body.edges("|Z").fillet(p.outer_r)
        if sp:                                  # centring step on the WR face
            body = body.union(cq.Workplane("XY").workplane(offset=z1 - sp).circle(p.spigot_d / 2).extrude(sp))
        for i in idx:
            a0, a1 = wz[i]
            body = body.cut(_window(p, p.sections[i], a0, a1 - a0))
        if z0 < T - p.thickness - 1e-6:
            body = body.cut(cq.Workplane("XY").workplane(offset=z0).circle(p.circ_diam / 2)
                            .extrude(T - p.thickness - z0))
        if p.mount is not None:
            for hl in p.mount.plate_holes:
                body = body.cut(cq.Workplane("XY").workplane(offset=z0).center(hl.x, hl.y).circle(hl.dia / 2).extrude(h))
                Tf = T - sp                                 # WR face of the disc (the holes are outside the step)
                if hl.kind == "cbore" and Tf - hl.cb_depth < z1:
                    zc = max(Tf - hl.cb_depth, z0)
                    body = body.cut(cq.Workplane("XY").workplane(offset=zc).center(hl.x, hl.y)
                                    .circle(hl.cb_dia / 2).extrude(z1 - zc))
                elif hl.kind == "csk" and z1 > T - 1e-9:       # countersink for the flat head, on the WR side
                    cone = cq.Solid.makeCone(hl.cb_dia / 2, hl.dia / 2, hl.cb_depth, cq.Vector(hl.x, hl.y, Tf),
                                             cq.Vector(0, 0, -1))
                    body = body.cut(cq.Workplane("XY").add(cone))
        out.append(body)
    return out


def plate_solid(p: MatchingPlate):
    """z = 0 feed side, z = body_t WR side. The windows occupy the last `thickness` on the WR side (window 0 next to
    the WR); a thicker body gets a feed-side pocket of the circular guide diameter. A stack comes as one compound
    of its plates (feedlab_core.plate.plate_solids for each one)."""
    import cadquery as cq
    parts = plate_solids(p)
    if len(parts) == 1:
        return parts[0]
    return cq.Workplane("XY").add(cq.Compound.makeCompound([q.val() for q in parts]))


def mesh(p: MatchingPlate, tol: float = 0.02):
    """Triangle mesh (vertices Nx3, faces Mx3) of the plate for the 3D preview."""
    from .cad import _memo
    return _memo("plate", _plate_mesh, p, tol)


def _plate_mesh(p, tol):
    import numpy as np
    from .view3d import FINE_ANGLE
    shape = plate_solid(p).val()
    verts, tris = shape.tessellate(tol, FINE_ANGLE)
    return np.array([(v.x, v.y, v.z) for v in verts]), np.array(tris, dtype=int)


def steps_detail(p: MatchingPlate, tol: float = 0.003):
    """The windows in 3D (Ivan 2026-12-05): each piece cut to a disc around the windows (1.1 × the largest of the
    windows, the WR guide and the circular Ø) and opened by a quarter (x > 0, y < 0 removed) to show the steps.
    Returns (R, [(vertices, triangles), ...]) with the pieces WR side first, z = 0 feed side."""
    from .cad import _memo
    return _memo("plate_steps", _steps_detail, p, tol)


def _steps_detail(p, tol):
    import numpy as np
    import cadquery as cq
    from .view3d import FINE_ANGLE
    w = RECT_WG[p.wg]
    R = 1.1 * max(max(max(q["a"], q["b"]) for q in p.sections), p.circ_diam, w.a_mm)
    T = p.body_t or p.thickness
    out = []
    for wp in plate_solids(p):
        disc = cq.Workplane("XY").workplane(offset=-1).circle(R).extrude(T + 2)
        quarter = cq.Workplane("XY").workplane(offset=-1).center(R, -R).rect(2 * R, 2 * R).extrude(T + 2)
        verts, tris = wp.intersect(disc).cut(quarter).val().tessellate(tol, FINE_ANGLE)
        out.append((np.array([(v.x, v.y, v.z) for v in verts]), np.array(tris, dtype=int)))
    return R, out


def export_step(p: MatchingPlate, path):
    import cadquery as cq
    cq.exporters.export(plate_solid(p), str(path), exportType="STEP")
    return path


def export_stl(p: MatchingPlate, path, tol: float = 0.02):
    import cadquery as cq
    cq.exporters.export(plate_solid(p), str(path), exportType="STL", tolerance=tol, angularTolerance=0.1)
    return path


def drawing_pdf(p: MatchingPlate, path, material: str = "Ottone / Alluminio"):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch, Rectangle, Circle
    import textwrap
    from . import i18n
    from .drawing import HOLE_TOLERANCES, general_tolerance
    fig = plt.figure(figsize=(11.69, 8.27))
    ax = fig.add_axes([0.01, 0.06, 0.58, 0.86] if p.steps == 1 and not p.spigot_h else [0.01, 0.3, 0.58, 0.62])
    ax.set_aspect("equal"); ax.set_axis_off()
    ax._declutter = True
    h = p.outer / 2
    if p.shape == "round":
        ax.add_patch(Circle((0, 0), h, fill=False, lw=1.2))
    else:
        if p.outer_r > 0.01:
            ax.add_patch(FancyBboxPatch((-h + p.outer_r, -h + p.outer_r), p.outer - 2 * p.outer_r, p.outer - 2 * p.outer_r,
                                        boxstyle=f"round,pad={p.outer_r}", fill=False, lw=1.2))
        else:
            ax.add_patch(Rectangle((-h, -h), p.outer, p.outer, fill=False, lw=1.2))
    aa, bb = (p.a, p.b) if p.polarization == "V" else (p.b, p.a)
    styles = ["-", "--", "-."]
    for i, sec in reversed(list(enumerate(p.sections))):      # window 0 (WR side) drawn last, on top
        sa, sb = (sec["a"], sec["b"]) if p.polarization == "V" else (sec["b"], sec["a"])
        rr = min(sec["r"], 0.49 * min(sa, sb))
        ax.add_patch(FancyBboxPatch((-sa / 2 + rr, -sb / 2 + rr), sa - 2 * rr, sb - 2 * rr,
                                    boxstyle=f"round,pad={rr}", fill=p.steps == 1, fc="0.85",
                                    ec="k" if p.steps == 1 else ("k", "tab:green", "tab:orange")[i],
                                    ls=styles[i] if p.steps > 1 else "-", lw=1))
    ax.add_patch(Circle((0, 0), p.circ_diam / 2, fill=False, ls="--", lw=0.8))
    if p.spigot_h > 0:                                  # centring step: its edge, seen from the WR side
        ax.add_patch(Circle((0, 0), p.spigot_d / 2, fill=False, lw=1.0, ec="tab:purple"))
        _q = math.radians(-35)
        ax.annotate(f"Ø{p.spigot_d:.2f}", xy=(p.spigot_d / 2 * math.cos(_q), p.spigot_d / 2 * math.sin(_q)),
                    xytext=(0.62 * p.outer / 2, -0.82 * p.outer / 2), fontsize=6.5, color="tab:purple",
                    arrowprops=dict(arrowstyle="-", lw=0.4, color="tab:purple"))
    w = RECT_WG[p.wg]
    wa, wb = (w.a_mm, w.b_mm) if p.polarization == "V" else (w.b_mm, w.a_mm)
    ax.add_patch(Rectangle((-wa / 2, -wb / 2), wa, wb, fill=False, ls=":", lw=0.8, ec="b"))
    g = max(1.8, 0.09 * p.outer)                        # spacing of the dimension lines
    _plate_dims(ax, p, aa, bb, h, g)
    ax.arrow(0, -bb / 2 * 0.6, 0, bb * 0.5, width=0.05 * bb, color="r") if p.polarization == "V" else \
        ax.arrow(-aa * 0.3, 0, aa * 0.5, 0, width=0.05 * aa, color="r")
    if p.mount is not None:
        for hl in p.mount.plate_holes:
            from .flanges import ROLE_COLOR, hole_role
            ax.add_patch(Circle((hl.x, hl.y), hl.dia / 2, fill=False, lw=0.9, ec=ROLE_COLOR[hole_role(hl)]))
            if hl.kind == "tap":                 # flange holes threaded in the plate
                from .flanges import SCREWS
                from matplotlib.patches import Arc
                dM = SCREWS[p.mount.screw][0]
                ax.add_patch(Arc((hl.x, hl.y), dM, dM, theta1=0, theta2=270, lw=0.6))
            if hl.kind in ("cbore", "csk"):
                ax.add_patch(Circle((hl.x, hl.y), hl.cb_dia / 2, fill=False, lw=0.7, ec="m"))
            ax.plot([hl.x - hl.dia * 0.7, hl.x + hl.dia * 0.7], [hl.y, hl.y], lw=0.3, color="0.4")
            ax.plot([hl.x, hl.x], [hl.y - hl.dia * 0.7, hl.y + hl.dia * 0.7], lw=0.3, color="0.4")
    if p.mount is not None:
        from .drawing import hole_labels
        hole_labels(ax, p.mount.plate_holes, h, fontsize=6.2, x_text=-h - 5.0 * g)
        ax.set_xlim(-h - 5.0 * g - 1.7 * h, h + 2.0 * g); ax.set_ylim(-h - 3.0 * g, h + 4.6 * g)
    else:
        ax.set_xlim(-h - 5 * g, h + 2.2 * g); ax.set_ylim(-h - 3.4 * g, h + 4.2 * g)
    from .flanges import role_legend
    ax.set_title(i18n.tr("Piastrina λ/4 — vista frontale (rosso = campo E)" if p.steps == 1 else
                         "Trasformatore a gradini — vista frontale dal lato WR (rosso = campo E)") + "\n" +
                 i18n.tr("tratteggio: Ø guida circolare del feed · punteggiato blu: WR") +
                 ("\n" + i18n.tr("viola: scalino di centraggio (lato WR)") if p.spigot_h > 0 else "") +
                 ("\n" + "\n".join(textwrap.wrap(role_legend(p.mount.plate_holes, i18n.tr), 70))
                  if p.mount is not None else ""), fontsize=8)
    ax2 = fig.add_axes([0.6, 0.12, 0.38, 0.8]); ax2.set_axis_off()
    txt = ((f"PIASTRINA DI ADATTAMENTO λ/4\n\n" if p.steps == 1 else
            i18n.tr("TRASFORMATORE A {n} GRADINI").format(n=p.steps) + "\n\n") +
           f"Frequenza           {p.f_ghz:g} GHz\n"
           + (f"Guida d'onda        {p.wg} ({w.a_mm} × {w.b_mm} mm), flangia rotonda\n" if p.shape == "round" else
              f"Guida rettangolare  {p.wg} ({w.a_mm} × {w.b_mm} mm)\n") +
           f"Guida circolare     Ø {p.circ_diam:.3f} mm\n"
           f"Polarizzazione      {'VERTICALE' if p.polarization == 'V' else 'ORIZZONTALE'}\n\n"
           + (f"Apertura a × b      {p.a:.3f} × {p.b:.3f} mm\n"
              f"Raggio angoli       {p.corner_r:.2f} mm\n"
              f"Spessore            {p.thickness:.3f} mm  (± {p.tolerance:.3f})\n" if p.steps == 1 else
              _steps_text(p))
           + (_spigot_text(p) if p.spigot_h > 0 else "")
           + (f"Spessore corpo      {p.body_t:.2f} mm: tasca lato feed Ø{p.circ_diam:.3f}\n"
              f"                    prof. {p.pocket_depth:.2f} mm (prolunga la guida circolare)\n"
              if p.pocket_depth > 0.005 else "") +
           (f"Ø esterno           {p.outer:.2f} mm (flangia rotonda)\n" if p.shape == "round" else
              f"Lato esterno        {p.outer:.2f} mm" + (f", angoli R{p.outer_r:g}" if p.outer_r > 0.01 else "") + "\n") +
           f"Z0 intermedia       {p.z0:.1f} Ω\n\n"
           f"Versione base: a {p.basic['a']:.3f}, b {p.basic['b']:.3f}, t {p.basic['thickness']:.3f} mm\n"
           + (f"Ottimizzata con il feed (openEMS): a e spessore\n"
              f"                    (formula: a {p.std['a']:.3f}, t {p.std['thickness']:.3f} mm)\n" if p.std else "")
           + "\n"
           f"Materiale: {material}\nTolleranza generale ±{general_tolerance(p.f_ghz):g} mm\n"
           + (f"Spessore λ/4: ±{p.tolerance:.3f} mm (critico)\n" if p.steps == 1 else
              i18n.tr("Profondità di ogni gradino: ±{t} mm (critico)").format(t=f"{p.tolerance:.3f}") + "\n")
           + "".join("\n".join(textwrap.wrap("! " + w, 62)) + "\n" for w in p.machining)
           + ("\n".join(textwrap.wrap(i18n.tr("Tolleranze fori") + ": " + i18n.tr(HOLE_TOLERANCES), 62)) + "\n"
              if p.mount is not None else "")
           + (_holes_text(p) if p.mount is not None else
              "Fori di fissaggio: secondo la flangia standard del WR\n"
              "e del feed (allineare con spine di centraggio).\n\n") +
           "Metodo: design guide OE2IGL (openEMS), ottimizzazione HB9PZK.\n"
           + ("Apertura a e spessore: guida WR + piastrina + feed simulati\ninsieme con openEMS (S11 totale a f0).\n"
              if p.std else "Verificare S11 con openEMS prima della produzione."))
    from . import author
    _by = author.designed_by()               # «Progettato da»: name and callsign of the user, never translated
    if _by:
        txt += "\n" + i18n.tr("Progettato da") + ": " + _by + "\n"
    ax2.text(0, 1, txt, va="top", family="monospace", fontsize=6.8 if p.mount is not None else 9)
    if p.steps > 1 or p.spigot_h > 0:
        _section_view(fig, p)
    from . import i18n
    i18n.translate_figure_mpl(fig)
    from .drawing import declutter
    declutter(fig)
    fig.savefig(path)
    plt.close(fig)
    return path


_BUILD = {"two_sides": "pezzo unico fresato dai due lati (gradino 1 dal lato WR, gradino 2 dal lato feed)",
          "stack": "una piastrina per gradino, impilate e centrate sulle spine della flangia"}


def _steps_text(p: MatchingPlate) -> str:
    from . import i18n
    import textwrap
    T = i18n.tr
    rows = [T("Gradini") + f"            {p.steps}, " + T("dal lato WR al lato feed")]
    rows += ["  " + x for x in textwrap.wrap(T(_BUILD.get(p.build, "")), 58)]
    rows.append("  n   a × b (mm)        R      " + T("prof. (mm)"))
    for i, q in enumerate(p.sections):
        rows.append(f"  {i + 1}   {q['a']:.3f} × {q['b']:.3f}   {q['r']:.2f}   {q['t']:.3f} ± {p.tolerance:.3f}")
    rows.append(T("Spessore finestre") + f"  {p.thickness:.3f} mm")
    rows.append(T("Fresa minima       Ø{d} mm (R{r} negli angoli)").format(d=f"{2 * p.tool_r:.1f}", r=f"{p.tool_r:.2f}"))
    if p.build == "stack":
        rows += textwrap.wrap(stack_note(p), 60)
    return "\n".join(rows) + "\n"


def _spigot_text(p: MatchingPlate) -> str:
    """Rows of the centring step in the drawing's table."""
    from . import i18n
    from .flanges import FLANGES
    T = i18n.tr
    return (T("Scalino centraggio") + f"  Ø{p.spigot_d:.2f} × {p.spigot_h:.2f} mm ({p.spigot_d / 25.4:.3f}\") "
            + T("lato WR") + "\n"
            + "                    " + T("Ø del risalto della flangia {f}").format(f=FLANGES[p.wg].name) + "\n"
            + T("Spessore disco") + f"      {p.disc_t:.2f} mm, " + T("finestre lunghe") + f" {p.thickness:.3f} mm\n")


def _section_view(fig, p: MatchingPlate) -> None:
    """Detail of the windows (front view from the WR side, enlarged) and a cut along the E-field (b) through the
    plate, WR on the left: the steps with their depths and, for a stack, the plates."""
    from matplotlib.patches import FancyBboxPatch, Rectangle, Circle
    from . import i18n
    T = p.body_t or p.thickness
    w = RECT_WG[p.wg]
    cols, styles = ("k", "tab:green", "tab:orange"), ("-", "--", "-.")
    # front detail
    ax = fig.add_axes([0.02, 0.02, 0.17, 0.24]); ax.set_aspect("equal"); ax.set_axis_off()
    for i, q in reversed(list(enumerate(p.sections))):
        sa, sb = (q["a"], q["b"]) if p.polarization == "V" else (q["b"], q["a"])
        rr = min(q["r"], 0.49 * min(sa, sb))
        ax.add_patch(FancyBboxPatch((-sa / 2 + rr, -sb / 2 + rr), sa - 2 * rr, sb - 2 * rr, boxstyle=f"round,pad={rr}",
                                    fill=False, ec=cols[i], ls=styles[i], lw=1.1))
    wa, wb = (w.a_mm, w.b_mm) if p.polarization == "V" else (w.b_mm, w.a_mm)
    ax.add_patch(Rectangle((-wa / 2, -wb / 2), wa, wb, fill=False, ls=":", lw=0.8, ec="b"))
    ax.add_patch(Circle((0, 0), p.circ_diam / 2, fill=False, ls="--", lw=0.6, ec="0.4"))
    L = 0.62 * max(max(max(q["a"], q["b"]) for q in p.sections), p.circ_diam, wa, wb)
    for i, q in enumerate(p.sections):
        ax.text(-L, L * (1.55 - 0.2 * i), f"{i + 1}: {q['a']:.3f} × {q['b']:.3f}  R{q['r']:.2f}", color=cols[i],
                fontsize=5.5, va="top")
    ax.set_xlim(-L, L); ax.set_ylim(-L, L * 1.6)
    ax.set_title(i18n.tr("Dettaglio finestre (lato WR)"), fontsize=6.5)
    # cut along b
    if p.spigot_h > 0:      # thin plate, wide step: thicknesses drawn larger than the diameters (not to scale)
        ax = fig.add_axes([0.24, 0.02, 0.3, 0.26]); ax.set_axis_off()
    else:
        ax = fig.add_axes([0.21, 0.02, 0.2, 0.24]); ax.set_aspect("equal"); ax.set_axis_off()
    H = max(max(q["b"] for q in p.sections), p.circ_diam, wb) * 0.5 + 0.25 * p.circ_diam
    sp = p.spigot_h
    if sp > 0:
        H = max(H, 0.5 * p.spigot_d + 0.3 * p.circ_diam)
    for z0, z1, _ in p.pieces():                  # x of the drawing grows from the WR (0) to the feed (T)
        if sp > 0 and z1 > T - 1e-9 and z1 - z0 > sp + 1e-6:     # piece with the centring step on the WR side
            ax.add_patch(Rectangle((sp, -H), z1 - z0 - sp, 2 * H, fc="0.8", ec="k", lw=0.6, zorder=1))
            ax.add_patch(Rectangle((0, -p.spigot_d / 2), sp, p.spigot_d, fc="0.8", ec="k", lw=0.6, zorder=1))
            continue
        ax.add_patch(Rectangle((T - z1, -H), z1 - z0, 2 * H, fc="0.8", ec="k", lw=0.6, zorder=1))
    for i, ((z0, z1), q) in enumerate(zip(window_z(p), p.sections)):
        x0, x1 = T - z1, T - z0
        ax.add_patch(Rectangle((x0, -q["b"] / 2), x1 - x0, q["b"], fc="white", ec="none", zorder=2))
        ax.annotate("", (x0, -H * 1.08), (x1, -H * 1.08),
                    arrowprops=dict(arrowstyle="<|-|>", lw=0.4, mutation_scale=4, shrinkA=0, shrinkB=0))
        ax.text((x0 + x1) / 2, -H * 1.12, f"{q['t']:.3f}", ha="center", va="top", fontsize=5.5, color=cols[i])
    if T - p.thickness > 1e-6:
        ax.add_patch(Rectangle((p.thickness, -p.circ_diam / 2), T - p.thickness, p.circ_diam, fc="white", ec="none",
                               zorder=2))
    for y in (wb / 2, -wb / 2):
        ax.plot([-0.3 * T, 0], [y, y], "b:", lw=0.8)
    for y in (p.circ_diam / 2, -p.circ_diam / 2):
        ax.plot([T, 1.3 * T], [y, y], "k--", lw=0.6)
    if sp > 0:                                    # step: height and disc above, Ø on the left
        yd = H * 1.07
        for x0, x1, txt, col in ((0, sp, f"{sp:.2f}", "tab:purple"), (sp, T, f"{p.disc_t:.2f}", "k")):
            ax.annotate("", (x0, yd), (x1, yd), arrowprops=dict(arrowstyle="<|-|>", lw=0.4, mutation_scale=4,
                                                                shrinkA=0, shrinkB=0, color=col))
            ax.text((x0 + x1) / 2, yd + 0.02 * H, txt, ha="center", va="bottom", fontsize=5.5, color=col)
        for x in (0, sp, T):
            ax.plot([x, x], [p.spigot_d / 2 if x == 0 else H, yd + 0.02 * H], lw=0.3, color="0.4")
        xd = -0.3 * T
        ax.annotate("", (xd, -p.spigot_d / 2), (xd, p.spigot_d / 2),
                    arrowprops=dict(arrowstyle="<|-|>", lw=0.4, mutation_scale=4, shrinkA=0, shrinkB=0,
                                    color="tab:purple"))
        for y in (p.spigot_d / 2, -p.spigot_d / 2):
            ax.plot([xd - 0.05 * T, 0], [y, y], lw=0.3, color="tab:purple")
        ax.text(xd - 0.06 * T, 0, f"Ø{p.spigot_d:.2f}", ha="right", va="center", fontsize=5.5, color="tab:purple",
                rotation=90)
    yl = H * 1.25 if sp > 0 else H * 1.05
    ax.text(-0.15 * T, yl, "WR", ha="center", fontsize=6, color="b")
    ax.text(1.15 * T, yl, "feed", ha="center", fontsize=6)
    if sp > 0:
        ax.set_xlim(-0.75 * T, 1.35 * T); ax.set_ylim(-H * 1.35, H * 1.42)
    else:
        ax.set_xlim(-0.35 * T, 1.35 * T); ax.set_ylim(-H * 1.35, H * 1.25)
    ax.set_title(i18n.tr("Sezione lungo b (campo E)") +
                 (" — " + i18n.tr("spessori non in scala") if p.spigot_h > 0 else ""), fontsize=6.5)


def _dim_h(ax, x0, x1, y, yref, txt, fs=6.5, below=False):
    """Horizontal dimension x0…x1 at height y, extension lines from yref (ISO style: arrows, text above)."""
    for x in (x0, x1):
        ax.plot([x, x], [yref, y + (0.6 if y > yref else -0.6)], lw=0.35, color="0.25")
    ax.annotate("", (x0, y), (x1, y), arrowprops=dict(arrowstyle="<|-|>", lw=0.5, color="k", mutation_scale=5,
                                                      shrinkA=0, shrinkB=0))
    ax.text((x0 + x1) / 2, y - 0.25 if below else y + 0.25, txt, ha="center", va="top" if below else "bottom",
            fontsize=fs, bbox=dict(fc="white", ec="none", pad=0.3))


def _dim_v(ax, y0, y1, x, xref, txt, fs=6.5):
    """Vertical dimension y0…y1 at abscissa x, extension lines from xref (text rotated, left of the line)."""
    for y in (y0, y1):
        ax.plot([xref, x + (0.6 if x > xref else -0.6)], [y, y], lw=0.35, color="0.25")
    ax.annotate("", (x, y0), (x, y1), arrowprops=dict(arrowstyle="<|-|>", lw=0.5, color="k", mutation_scale=5,
                                                      shrinkA=0, shrinkB=0))
    ax.text(x - 0.25, (y0 + y1) / 2, txt, ha="right", va="center", rotation=90, fontsize=fs,
            bbox=dict(fc="white", ec="none", pad=0.3))


def _plate_dims(ax, p: MatchingPlate, aa: float, bb: float, h: float, g: float) -> None:
    """Dimensions of the plate as in IZ0JNY's CAD drawing: outline (with halves), positions of the flange holes
    and of the plate→feed screws from the centre, aperture a × b, corner radii."""
    from .flanges import hole_role
    holes = p.mount.plate_holes if p.mount is not None else []
    fl = [q for q in holes if hole_role(q) == "flange"]
    fx = [q for q in holes if hole_role(q) == "plate"]
    # aperture a (below the plate) and b (right of the plate)
    _dim_h(ax, -aa / 2, aa / 2, -bb / 2 - 0.55 * g, -bb / 2, f"{aa:.2f}", below=True)   # inside, under the aperture
    _dim_v(ax, -bb / 2, bb / 2, h + 1.0 * g, aa / 2, f"{bb:.2f}")
    ax.text(h + 1.0 * g + 0.4, 0, "", fontsize=6)
    if p.shape == "round":
        _dim_h(ax, -h, h, h + 2.2 * g, 0, f"Ø{p.outer:.2f}")
        if fl:
            r = math.hypot(fl[0].x, fl[0].y)
            _dim_h(ax, -r, r, h + 1.0 * g, 0, f"Ø{2 * r:.2f}")
        return
    # outline: overall and halves (top, left)
    _dim_h(ax, -h, h, h + 3.4 * g, h, f"{p.outer:.2f}")
    _dim_h(ax, -h, 0, h + 2.2 * g, h, f"{h:.2f}")
    _dim_h(ax, 0, h, h + 2.2 * g, h, f"{h:.2f}")
    _dim_v(ax, -h, h, -h - 4.4 * g, -h, f"{p.outer:.2f}")
    _dim_v(ax, -h, 0, -h - 3.3 * g, -h, f"{h:.2f}")
    _dim_v(ax, 0, h, -h - 3.3 * g, -h, f"{h:.2f}")
    # flange holes from the centre (top: x, left: y)
    if fl:
        xs = sorted({round(abs(q.x), 3) for q in fl}); ys = sorted({round(abs(q.y), 3) for q in fl})
        top = max(q.y for q in fl)
        for x in xs[-1:]:
            if x > 0.05:
                _dim_h(ax, -x, 0, h + 1.0 * g, top, f"{x:.2f}")
                _dim_h(ax, 0, x, h + 1.0 * g, top, f"{x:.2f}")
        left = min(q.x for q in fl)
        for y in ys[-1:]:
            if y > 0.05:
                _dim_v(ax, -y, 0, -h - 2.2 * g, left, f"{y:.2f}")
                _dim_v(ax, 0, y, -h - 2.2 * g, left, f"{y:.2f}")
    # plate→feed screws from the centre (bottom: on the x axis, left: on the y axis)
    if fx:
        rx = max((abs(q.x) for q in fx if abs(q.y) < 0.05), default=0.0)
        ry = max((abs(q.y) for q in fx if abs(q.x) < 0.05), default=0.0)
        if rx > 0:
            _dim_h(ax, -rx, 0, -h - 2.2 * g, 0, f"{rx:.2f}")
            _dim_h(ax, 0, rx, -h - 2.2 * g, 0, f"{rx:.2f}")
        if ry > 0:
            _dim_v(ax, -ry, 0, -h - 1.1 * g, 0, f"{ry:.2f}")
            _dim_v(ax, 0, ry, -h - 1.1 * g, 0, f"{ry:.2f}")
        if not rx and not ry:                       # diagonal pattern: coordinates of one screw
            q = max(fx, key=lambda k: (k.x, k.y))
            _dim_h(ax, 0, q.x, -h - 2.2 * g, q.y, f"{q.x:.2f}")
            _dim_v(ax, 0, q.y, -h - 1.1 * g, q.x, f"{q.y:.2f}")
    # corner radii
    if p.outer_r > 0.01:
        c = p.outer_r * (1 - 1 / math.sqrt(2))
        ax.annotate(f"R{p.outer_r:g}", xy=(h - c, -h + c), xytext=(h + 0.4 * g, -h - 0.8 * g), fontsize=6.5,
                    arrowprops=dict(arrowstyle="-", lw=0.4))
    if p.corner_r > 0.01:
        c = p.corner_r * (1 - 1 / math.sqrt(2))
        ax.annotate(f"R{p.corner_r:g}", xy=(-aa / 2 + c, bb / 2 - c), xytext=(-aa / 2 - 0.6 * g, bb / 2 + 0.9 * g),
                    fontsize=6.5, ha="right", arrowprops=dict(arrowstyle="-", lw=0.4))


def _holes_text(p: MatchingPlate) -> str:
    from . import i18n
    import textwrap

    def T(tpl, **kw):
        return i18n.tr(tpl).format(**kw)
    m = p.mount
    lines = ["", T("FORATURA flangia {wg} {name}", wg=m.flange.wg, name=m.flange.name)]
    lines += textwrap.wrap(T("(fori della flangia solo nella piastrina, nessuno nella base del feed; coordinate dal centro)")
                           if m.base_holes == "none" else
                           T("(stessi 4 fori della flangia nella piastrina e nella base del feed; coordinate dal centro)"), 58)
    for h in m.plate_holes:
        cw = textwrap.wrap(i18n.tr(h.callout), 38) or [""]
        x_, y_ = (0.0 if abs(v) < 0.005 else v for v in (h.x, h.y))     # «0.00», not «-0.00» / «+0.00»
        lines.append(f"  x {x_:+7.2f}  y {y_:+7.2f}  {cw[0]}".replace("+0.00", " 0.00"))
        lines += [" " * 22 + c for c in cw[1:]]
    if m.base_holes == "tap":
        lines += ["  " + x for x in textwrap.wrap(T("base del feed: fori filettati {th} passanti; viti della guida: flangia "
                                                    "guida + {t:.1f} mm di piastrina + {s:.1f} mm nella base",
                                                    th=m.thread, t=p.body_t, s=m.guide_in), 58)]
    elif not m.feed_cbore:
        lines += ["  " + x for x in textwrap.wrap(
            T("base del feed: nessun foro della flangia; viti della guida {sc} avvitate in questa piastrina (la punta "
              "resta nella piastrina, {t:.1f} mm)", sc=m.screw, t=p.body_t) if m.base_holes == "none" else
            T("base del feed: fori passanti di sfogo; viti della guida {sc} avvitate in questa piastrina",
              sc=m.screw), 58)]
    elif m.guide_in:
        lines += ["  " + x for x in textwrap.wrap(T("base del feed: fori passanti, viti {sc} dal lato del feed: base {s:.1f} mm "
                                                    "sotto la testa + {t:.1f} mm di piastrina + filetto nella flangia della guida",
                                                    sc=m.screw, s=m.guide_in, t=p.body_t), 58)]
    else:
        lines += ["  " + x for x in textwrap.wrap(T("base del feed: fori passanti, viti {sc} dal lato del feed: base sotto la "
                                                    "testa + {t:.1f} mm di piastrina + filetto nella flangia della guida",
                                                    sc=m.screw, t=p.body_t), 58)]
    if m.plate_screw:
        drill = max((h.depth or 0.0 for h in m.feed_holes if h.kind == "tap" and h.depth), default=0.0)
        for x in ((T("viti piastra→feed: 4 × {ps} × {ln} a testa piana Phillips (svasate, a filo)", ps=m.plate_screw,
                     ln=m.screw_len_label) if m.plate_head == "flat" else
                   T("viti piastra→feed: 4 × {ps} × {ln} a testa cilindrica Phillips ISO 7045 (testa nella lamatura)",
                     ps=m.plate_screw, ln=m.screw_len_label) if m.plate_head == "pan" else
                   T("viti piastra→feed: 4 × {ps} × {ln} a brugola ISO 4762 (testa nella lamatura)", ps=m.plate_screw,
                     ln=m.screw_len_label)),
                  T("(2 × spessore {t:.2f} → {ln}); nel feed: vite {s:.1f}, foro prof. {d:.0f} (pari), filetto prof. {tp:.1f}",
                    t=p.body_t, ln=m.screw_len_label, s=m.screw_in, d=drill, tp=m.tap_depth)):
            lines += ["  " + y for y in textwrap.wrap(x, 58)]
    for w in m.warnings:
        lines += ["  " + x for x in textwrap.wrap(i18n.tr(w), 58)]
    return "\n".join(lines) + "\n\n"

