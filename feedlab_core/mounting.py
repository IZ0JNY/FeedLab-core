# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""How the feed and the λ/4 matching plate are fixed to the external waveguide section (WR-90, WR-75, WR-42,
round MIL flanges from WR-22): ready-made schemes that set every hole of the feed base and of the plate, and a
cross-section sketch of each one. The details (diameters, thread, counterbores, plate screws…) stay editable.
"""
from __future__ import annotations

from .flanges import FLANGES, base_thread_options, plate_screw_options

# key → (title, short explanation); the flange shape decides which schemes are offered
SCHEMES = {
    "feed_side": ("Viti dal lato del feed",
                  "Il feed + la piastrina si avvitano sul tronchetto di guida esterno (relè, LNA): le viti entrano dal "
                  "lato del feed, con la testa nella lamatura della base, attraversano base e piastrina e si avvitano "
                  "nella flangia della guida."),
    "guide_side": ("Viti dal lato della guida",
                   "Le viti della guida attraversano la flangia e la piastrina e si avvitano nei fori filettati della "
                   "base del feed."),
    "plate_screwed": ("Piastrina avvitata alla base del feed con viti in lamatura (guida avvitata alla piastrina)",
                      "La guida si avvita alla piastrina (fori della flangia filettati nella piastrina); 4 viti a "
                      "brugola con la testa nella lamatura della piastrina (lato guida) la fissano alla base del feed."),
    "round_feed_side": ("Viti dal lato del feed + pin di allineamento",
                        "Flangia rotonda MIL: fori passanti in base e piastrina, viti dal lato del feed avvitate nella "
                        "flangia della guida; i pin della flangia allineano guida, piastrina e feed."),
    "round_guide_side": ("Viti della guida filettate nella base + pin",
                         "Flangia rotonda MIL: le viti della guida (4-40 UNC, M2.5 con le metriche) attraversano la piastrina e si avvitano nella "
                         "base del feed (filettata passante); i pin della flangia allineano il tutto."),
    "none": ("Nessun foro", "Base del feed e piastrina senza fori (fissaggio a cura tua)."),
}


def schemes_for(wg: str | None) -> list[str]:
    """Schemes offered for this waveguide (square flanges 10/24 GHz, round MIL flanges from 47 GHz)."""
    fl = FLANGES.get(wg or "")
    if fl is None:
        return ["none"]
    if fl.shape == "round":
        return ["round_feed_side", "round_guide_side", "none"]
    return ["feed_side", "guide_side", "plate_screwed", "none"]


RECOMMEND_WHY = {
    "plate_screwed": "la guida si avvita alla piastrina e la piastrina al feed con viti cieche: nessuna testa di vite "
                     "sotto la tromba, la faccia verso la guida resta piana e il feed si smonta senza staccare la guida "
                     "(schema IZ0JNY).",
    "guide_side": "le viti della guida si avvitano nella base del feed: nessuna testa sotto la tromba (non c'è spazio "
                  "per le 4 viti piastrina→feed).",
    "round_guide_side": "le viti della guida si avvitano nella base del feed e i pin della flangia allineano guida, "
                        "piastrina e feed: nessuna testa sotto la tromba (schema IZ0JNY).",
}


def recommend(wg: str | None, f_ghz: float | None = None, feed_input_diam: float = 0.0) -> str | None:
    """Best scheme for this waveguide: square flanges → plate screwed to the feed (IZ0JNY), or the waveguide
    screws threaded in the base when the 4 plate → feed screws find no free spot; round MIL flanges → waveguide
    screws threaded in the base with the flange dowels."""
    fl = FLANGES.get(wg or "")
    if fl is None:
        return None
    if fl.shape == "round":
        return "round_guide_side"
    from .flanges import mount
    try:
        m = mount(wg, "metric", "V", feed_input_diam, f_ghz, plate_screw=plate_screw_options(f_ghz)[0],
                  base_holes="none", plate_tap=True)
    except Exception:
        return "guide_side"
    return "plate_screwed" if m.plate_screw else "guide_side"


def defaults(scheme: str, wg: str, f_ghz: float | None, system: str = "metric") -> dict:
    """Mount settings (flanges.mount / plate.design_plate keywords) chosen by the scheme."""
    d = dict(holes=scheme != "none", base_holes="flange", hole_dia=None, plate_hole_dia=None, thread=None,
             cbore=False, cb_dia=None, cb_depth=None, pins=True, plate_screw=None, plate_head="allen", plate_tap=False)
    if scheme == "feed_side":
        d.update(cbore=True)
    elif scheme == "guide_side":
        d.update(base_holes="tap", thread=base_thread_options(wg, f_ghz, system)[0])
    elif scheme == "plate_screwed":
        # the waveguide screws end in the plate: no hole in the feed base at the flange positions (Ivan, 2026-12-03)
        d.update(plate_tap=True, base_holes="none", plate_screw=plate_screw_options(f_ghz)[0])
    elif scheme == "round_guide_side":
        d.update(base_holes="tap", thread=base_thread_options(wg, f_ghz, system)[0])   # 4-40 UNC, metric M2.5
    return d


def section_notes(scheme: str, tr=lambda s: s) -> list[str]:
    """Short notes explaining the cross-section sketch of a scheme."""
    if scheme in ("feed_side", "round_feed_side"):
        notes = [tr("vite dal lato del feed, testa nella lamatura della base; filetto nella flangia della guida")]
    elif scheme in ("guide_side", "round_guide_side"):
        notes = [tr("vite dal lato della guida; filetto nella base del feed")]
    elif scheme == "plate_screwed":
        notes = [tr("vite della guida filettata nella piastrina; vite piastrina→feed con la testa nella lamatura della piastrina")]
    else:
        notes = [tr("nessun foro")]
    if scheme.startswith("round"):
        notes.append(tr("pin di allineamento (argento)"))
    return notes


def section_fig(scheme: str, tr=lambda s: s, screw: str = "", plate_screw: str = "", notes: bool = True):
    """Cross-section sketch (not to scale) of the stack external waveguide | λ/4 plate | feed base for a scheme.

    Every part of the fixing (screw, through hole, threaded hole, counterbore, alignment pin) carries a numbered
    marker explained in the legend on the right, so the scheme reads without guessing. Built on a bare matplotlib
    Figure (no pyplot): the page can draw it from two runs at once after quick clicks without mixing them up
    (labels on top of the drawing, Ivan 2026-12-03). notes=False leaves the note out (the app shows it as caption)."""
    import textwrap

    from matplotlib.figure import Figure
    from matplotlib.patches import Circle, Polygon, Rectangle

    fig = Figure(figsize=(5.6, 2.95 if notes else 2.6), dpi=150)
    ax = fig.add_axes((0.01, 0.01, 0.98, 0.98))
    ax.set_xlim(-11.6, 30.5); ax.set_ylim(-7.6 if notes else -5.0, 12.6); ax.set_aspect("equal"); ax.axis("off")
    EC, LW, TXT = "#33414f", 0.7, "#1f2a36"
    SCREW, PSCREW, PIN = "#5b6570", "#a0429a", "#c3c8ce"
    layers = [("guide", -3.0, 0.0, "#b4c8e0", tr("flangia della guida esterna")),
              ("plate", 0.0, 2.0, "#ecd892", tr("piastrina λ/4")),
              ("base", 2.0, 4.6, "#d9b443", tr("base del feed"))]
    for _, y0, y1, col, lab in layers:
        for x0, x1 in ((-11, -2.0), (2.0, 11)):                    # the waveguide opening in the middle
            ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc=col, ec=EC, lw=LW, zorder=1))
        ym = (y0 + y1) / 2
        ax.plot([11.2, 12.6], [ym, ym], color="0.45", lw=0.5)
        ax.text(12.9, ym, lab, va="center", fontsize=9, color=TXT)
    # feed horn above the base (thin wall, opening flare)
    for sgn in (-1, 1):
        ax.add_patch(Polygon([(sgn * 2.0, 4.6), (sgn * 2.0, 8.0), (sgn * 5.6, 11.4), (sgn * 6.5, 11.4),
                              (sgn * 2.8, 7.9), (sgn * 2.8, 4.6)], fc="#d9b443", ec=EC, lw=LW))
    ax.text(0, 10.6, tr("feed"), ha="center", fontsize=9, color=TXT, bbox=dict(fc="white", ec="none", pad=0.6))
    ax.plot([0, 0], [-4.4, 11.9], ls=(0, (6, 2, 1, 2)), lw=0.5, color="0.45")

    legend: list[str] = []

    def mark(x, y, text):
        """Numbered marker at (x, y); the same number explains it in the legend."""
        if text not in legend:
            legend.append(text)
        n = legend.index(text) + 1
        ax.add_patch(Circle((x, y), 0.68, fc="white", ec=EC, lw=0.6, zorder=6))
        ax.text(x, y - 0.03, str(n), ha="center", va="center", fontsize=6.8, color=TXT, zorder=7, fontweight="bold")

    def hole(x, y0, y1, w=1.5):                       # through (clearance) hole: white around the shank
        ax.add_patch(Rectangle((x - w / 2, y0), w, y1 - y0, fc="white", ec=EC, lw=0.5, zorder=2))

    def tapped(x, y0, y1, w=1.5):                     # threaded hole: thread lines across the whole hole
        ax.add_patch(Rectangle((x - w / 2, y0), w, y1 - y0, fc="white", ec=EC, lw=0.5, zorder=2))
        n = max(int((y1 - y0) / 0.34), 1)
        for i in range(n + 1):
            y = y0 + (y1 - y0) * i / n
            ax.plot([x - w / 2 - 0.15, x + w / 2 + 0.15], [y, min(y + 0.2, y1)], lw=0.45, color=TXT, zorder=5)

    def cbore(x, y0, y1, w=2.7):
        ax.add_patch(Rectangle((x - w / 2, y0), w, y1 - y0, fc="white", ec=EC, lw=0.6, zorder=2))

    def draw_screw(x, y_head, y_tip, up=True, head_w=2.2, head_h=1.0, col=SCREW):
        """head at y_head, shank to y_tip; up=True: head below, shank going up."""
        if up:
            ax.add_patch(Rectangle((x - head_w / 2, y_head - head_h), head_w, head_h, fc=col, ec=EC, lw=0.6, zorder=4))
            ax.add_patch(Rectangle((x - 0.5, y_head), 1.0, y_tip - y_head, fc=col, ec=EC, lw=0.6, zorder=4))
        else:
            ax.add_patch(Rectangle((x - head_w / 2, y_head), head_w, head_h, fc=col, ec=EC, lw=0.6, zorder=4))
            ax.add_patch(Rectangle((x - 0.5, y_tip), 1.0, y_head - y_tip, fc=col, ec=EC, lw=0.6, zorder=4))

    gs = (" " + screw) if screw else ""
    ps = (" " + plate_screw) if plate_screw else ""
    T_SCREW = tr("vite della flangia della guida") + gs
    T_HOLE, T_TAP, T_CB = tr("foro passante"), tr("foro filettato"), tr("lamatura per la testa")
    if scheme in ("feed_side", "round_feed_side"):
        hole(7.0, 0.0, 3.6); cbore(7.0, 3.6, 4.6); tapped(7.0, -2.6, 0.0)
        draw_screw(7.0, 3.6, -2.6, up=False)
        mark(9.8, 5.5, T_SCREW); ax.plot([8.1, 9.2], [4.6, 5.2], color=EC, lw=0.5)
        mark(9.6, 4.1, T_CB)
        mark(9.6, 1.0, T_HOLE)
        mark(9.6, -1.5, T_TAP)
    elif scheme in ("guide_side", "round_guide_side"):
        hole(7.0, -3.0, 2.0); tapped(7.0, 2.0, 4.6)
        draw_screw(7.0, -3.0, 4.4, up=True)
        mark(9.6, -3.9, T_SCREW)
        mark(9.6, -1.5, T_HOLE)
        mark(9.6, 3.3, T_TAP)
    elif scheme == "plate_screwed":
        hole(7.5, -3.0, 0.0); tapped(7.5, 0.0, 1.8)
        draw_screw(7.5, -3.0, 1.8, up=True)
        mark(9.9, -3.9, T_SCREW)
        mark(9.9, -1.5, T_HOLE)
        mark(9.9, 1.0, T_TAP)
        cbore(-7.0, 0.0, 1.0, w=2.3); hole(-7.0, 1.0, 2.0, w=1.3); tapped(-7.0, 2.0, 4.1, w=1.3)
        draw_screw(-7.0, 1.0, 4.1, up=True, head_w=1.8, head_h=0.9, col=PSCREW)
        mark(-9.4, 3.3, tr("vite piastrina → feed") + ps)
        mark(-9.4, 0.5, T_CB)
        mark(-4.6, 3.3, T_TAP)
    if scheme.startswith("round"):
        hole(-7.6, -1.6, 3.4, w=0.95)
        ax.add_patch(Rectangle((-7.95, -1.4), 0.7, 4.6, fc=PIN, ec=EC, lw=0.5, zorder=4))
        ax.add_patch(Rectangle((-7.85, -1.3), 0.18, 4.4, fc="white", ec="none", alpha=0.7, zorder=4))  # metal shine
        mark(-9.6, 1.0, tr("pin di allineamento"))
    if scheme == "none":
        legend.append(tr("nessun foro: il fissaggio è a cura tua"))
    y = 11.9
    for i, text in enumerate(legend):                    # legend above the layer names, on the right
        lines = textwrap.wrap(text, 31)
        num = f"{i + 1}  " if scheme != "none" else ""
        ax.text(12.9, y, num + "\n    ".join(lines) if num else "\n".join(lines), va="top", fontsize=7.8, color=TXT)
        y -= 1.35 + 1.05 * (len(lines) - 1)
    if notes:
        txt = "\n".join(textwrap.wrap(" · ".join(section_notes(scheme, tr)), 90))
        ax.text(-11.5, -5.0, txt, fontsize=7, va="top", color="#33414f")
    return fig
