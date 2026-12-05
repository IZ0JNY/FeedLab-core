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
from dataclasses import dataclass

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


def _zte(k, kc):
    beta = math.sqrt(k * k - kc * kc)
    return ETA0 * k / beta


def design_plate(f_ghz: float, wg: str, circ_diam_mm: float, polarization: str = "V",
                 corner_r_mm: float | None = None, optimized: bool = True, holes: str | None = None,
                 plate_screw: str | None = None, base_holes: str = "flange", hole_dia: float | None = None,
                 thread: str | None = None, cbore: bool = False, cb_depth: float | None = None,
                 cb_dia: float | None = None, pins: bool = True, plate_t: float | None = None,
                 plate_head: str = "allen", plate_tap: bool = False, outer_mm: float | None = None,
                 outer_r: float = 0.0, plate_hole_dia: float | None = None, plate_cb_dia: float | None = None,
                 plate_cb_depth: float | None = None, guide_screw: str | None = None,
                 joint: dict | None = None) -> MatchingPlate:
    """holes: None (plain plate) or "metric" / "imperial": drill the standard flange pattern of `wg`
    (feedlab_core.flanges.mount: same 4 holes in plate and feed base, optional plate→feed screws, optional pins).
    joint: {"a", "thickness"} of the plate sized together with the feed by openEMS (feedlab_core.plate_opt): they
    replace the aperture width and the λ/4 thickness of the formula, which assumes a perfectly matched feed."""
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
    if joint and joint.get("a") and joint.get("thickness"):
        std = {"a": a_opt, "thickness": t}
        a_opt, t = float(joint["a"]), float(joint["thickness"])
    outer = max(circ_diam_mm, w.a_mm, a_opt) + 2 * max(6.0, 0.5 * w.a_mm)
    mnt = None
    if holes:
        from .flanges import mount
        kw = dict(base_holes=base_holes, hole_dia=hole_dia, thread=thread, cbore=cbore, cb_depth=cb_depth,
                  cb_dia=cb_dia, pins=pins, plate_head=plate_head, plate_tap=plate_tap, plate_hole_dia=plate_hole_dia,
                  plate_cb_dia=plate_cb_dia, plate_cb_depth=plate_cb_depth, guide_screw=guide_screw)
        # the plate keeps the λ/4 thickness unless the user sets a thicker body (feed-side pocket)
        body_t = round(max(t, float(plate_t or 0.0)), 2)
        mnt = mount(wg, holes, polarization, circ_diam_mm, f_ghz, plate_screw, plate_t=body_t, **kw)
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
    return MatchingPlate(f_ghz, wg, circ_diam_mm, a_opt, b, r, t, lg / 200, z0, polarization, outer, basic, mnt,
                         round(body_t, 2), min(float(outer_r or 0.0), outer / 4) if sq else 0.0,
                         std)


def plate_solid(p: MatchingPlate):
    """z = 0 feed side, z = body_t WR side. The λ/4 rectangular aperture occupies the last `thickness`
    on the WR side; a thicker body gets a feed-side pocket of the circular guide diameter."""
    import cadquery as cq
    T = p.body_t or p.thickness
    body = (cq.Workplane("XY").circle(p.outer / 2) if p.shape == "round" else
            cq.Workplane("XY").rect(p.outer, p.outer)).extrude(T)
    if p.shape != "round" and p.outer_r > 0.01:
        body = body.edges("|Z").fillet(p.outer_r)
    hole = (cq.Workplane("XY").workplane(offset=T - p.thickness).sketch().rect(p.a, p.b).vertices()
            .fillet(max(p.corner_r, 0.01)).finalize().extrude(p.thickness))
    if p.polarization == "H":
        hole = hole.rotate((0, 0, 0), (0, 0, 1), 90)
    body = body.cut(hole)
    if T - p.thickness > 1e-6:
        body = body.cut(cq.Workplane("XY").circle(p.circ_diam / 2).extrude(T - p.thickness))
    if p.mount is not None:
        for h in p.mount.plate_holes:
            body = body.cut(cq.Workplane("XY").center(h.x, h.y).circle(h.dia / 2).extrude(T))
            if h.kind == "cbore":
                body = body.cut(cq.Workplane("XY").workplane(offset=T - h.cb_depth).center(h.x, h.y)
                                .circle(h.cb_dia / 2).extrude(h.cb_depth))
            elif h.kind == "csk":                # countersink for the flat head, on the WR side (z = T)
                cone = cq.Solid.makeCone(h.cb_dia / 2, h.dia / 2, h.cb_depth, cq.Vector(h.x, h.y, T),
                                         cq.Vector(0, 0, -1))
                body = body.cut(cq.Workplane("XY").add(cone))
    return body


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
    ax = fig.add_axes([0.01, 0.06, 0.58, 0.86]); ax.set_aspect("equal"); ax.set_axis_off()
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
    ax.add_patch(FancyBboxPatch((-aa / 2 + p.corner_r, -bb / 2 + p.corner_r), aa - 2 * p.corner_r, bb - 2 * p.corner_r,
                                boxstyle=f"round,pad={p.corner_r}", fill=True, fc="0.85", ec="k", lw=1))
    ax.add_patch(Circle((0, 0), p.circ_diam / 2, fill=False, ls="--", lw=0.8))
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
    ax.set_title(i18n.tr("Piastrina λ/4 — vista frontale (rosso = campo E)") + "\n" +
                 i18n.tr("tratteggio: Ø guida circolare del feed · punteggiato blu: WR") +
                 ("\n" + "\n".join(textwrap.wrap(role_legend(p.mount.plate_holes, i18n.tr), 70))
                  if p.mount is not None else ""), fontsize=8)
    ax2 = fig.add_axes([0.6, 0.12, 0.38, 0.8]); ax2.set_axis_off()
    txt = (f"PIASTRINA DI ADATTAMENTO λ/4\n\n"
           f"Frequenza           {p.f_ghz:g} GHz\n"
           + (f"Guida d'onda        {p.wg} ({w.a_mm} × {w.b_mm} mm), flangia rotonda\n" if p.shape == "round" else
              f"Guida rettangolare  {p.wg} ({w.a_mm} × {w.b_mm} mm)\n") +
           f"Guida circolare     Ø {p.circ_diam:.3f} mm\n"
           f"Polarizzazione      {'VERTICALE' if p.polarization == 'V' else 'ORIZZONTALE'}\n\n"
           f"Apertura a × b      {p.a:.3f} × {p.b:.3f} mm\n"
           f"Raggio angoli       {p.corner_r:.2f} mm\n"
           f"Spessore            {p.thickness:.3f} mm  (± {p.tolerance:.3f})\n"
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
           f"Spessore λ/4: ±{p.tolerance:.3f} mm (critico)\n"
           + ("\n".join(textwrap.wrap(i18n.tr("Tolleranze fori") + ": " + i18n.tr(HOLE_TOLERANCES), 62)) + "\n"
              if p.mount is not None else "")
           + (_holes_text(p) if p.mount is not None else
              "Fori di fissaggio: secondo la flangia standard del WR\n"
              "e del feed (allineare con spine di centraggio).\n\n") +
           "Metodo: design guide OE2IGL (openEMS), ottimizzazione HB9PZK.\n"
           + ("Apertura a e spessore: guida WR + piastrina + feed simulati\ninsieme con openEMS (S11 totale a f0).\n"
              if p.std else "Verificare S11 con openEMS prima della produzione."))
    ax2.text(0, 1, txt, va="top", family="monospace", fontsize=6.8 if p.mount is not None else 9)
    from . import i18n
    i18n.translate_figure_mpl(fig)
    fig.savefig(path)
    plt.close(fig)
    return path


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

