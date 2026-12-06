# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Explanatory figures of the glossary (feedlab_core.glossary), drawn as small SVG strings in Italian or English.

No program name, no external file: the same SVG goes in the interface (as a data URI) and in the manuals
(written to a file with `glossary.write_figures`). The efficiency and pattern curves are computed here with a
textbook cos^q feed, so they are real numbers, not sketches.
"""
from __future__ import annotations

import math

import numpy as np

NAVY = "#12324f"
GOLD = "#f2a900"
RED = "#c0392b"
GREEN = "#2e7d32"
GREY = "#7a8794"
LIGHT = "#e9eef3"
FONT = "font-family='Helvetica, Arial, sans-serif'"


def _svg(w: int, h: int, body: str) -> str:
    return (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {w} {h}' width='{w}' height='{h}' {FONT}>"
            f"<rect x='0' y='0' width='{w}' height='{h}' rx='10' fill='white' stroke='{LIGHT}'/>{body}</svg>")


def _t(x, y, s, size=13, color=NAVY, anchor="start", weight="normal", italic=False):
    st = " font-style='italic'" if italic else ""
    return (f"<text x='{x:.1f}' y='{y:.1f}' font-size='{size}' fill='{color}' text-anchor='{anchor}' "
            f"font-weight='{weight}'{st}>{s}</text>")


def _arrow(x1, y1, x2, y2, color=NAVY, w=2.0, both=False):
    a = math.atan2(y2 - y1, x2 - x1)
    def head(x, y, ang):
        p1 = (x - 9 * math.cos(ang - 0.4), y - 9 * math.sin(ang - 0.4))
        p2 = (x - 9 * math.cos(ang + 0.4), y - 9 * math.sin(ang + 0.4))
        return f"<polygon points='{x:.1f},{y:.1f} {p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}' fill='{color}'/>"
    s = f"<line x1='{x1:.1f}' y1='{y1:.1f}' x2='{x2:.1f}' y2='{y2:.1f}' stroke='{color}' stroke-width='{w}'/>"
    s += head(x2, y2, a)
    if both:
        s += head(x1, y1, a + math.pi)
    return s


def _poly(pts, color=NAVY, w=2.0, dash=None, fill="none"):
    d = f" stroke-dasharray='{dash}'" if dash else ""
    p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    return f"<polyline points='{p}' fill='{fill}' stroke='{color}' stroke-width='{w}'{d}/>"


def _dec(v: float, lang: str, nd: int = 1) -> str:
    s = f"{v:.{nd}f}".replace("-", "−")
    return s.replace(".", ",") if lang == "it" else s


# ------------------------------------------------------------------ 1. S11: what comes back
def fig_s11(lang: str) -> str:
    L = {"it": ("Potenza dal trasmettitore", "Potenza riflessa (S11)", "guida d'onda", "feed",
                "S11", "potenza riflessa", "ROS (VSWR)", "perdita di disadattamento"),
         "en": ("Power from the transmitter", "Reflected power (S11)", "waveguide", "feed",
                "S11", "reflected power", "VSWR", "mismatch loss")}[lang]
    b = ""
    # waveguide + horn
    b += f"<rect x='40' y='52' width='230' height='44' fill='{LIGHT}' stroke='{NAVY}' stroke-width='2'/>"
    b += f"<polygon points='270,52 380,20 380,128 270,96' fill='{LIGHT}' stroke='{NAVY}' stroke-width='2'/>"
    b += _t(155, 118, L[2], 12, GREY, "middle") + _t(325, 145, L[3], 12, GREY, "middle")
    b += _arrow(50, 66, 255, 66, NAVY, 4) + _t(50, 44, L[0], 12, NAVY)
    b += _arrow(250, 84, 120, 84, RED, 1.6) + _t(250, 112, "", 1)
    b += _t(40, 145, L[1], 12, RED)
    b += _arrow(385, 74, 470, 74, NAVY, 3)
    # table
    x0, y0 = 26, 178
    cols = (L[4], L[5], L[6], L[7])
    xs = (x0, x0 + 80, x0 + 205, x0 + 300)
    for x, c in zip(xs, cols):
        b += _t(x, y0, c, 12, NAVY, weight="bold")
    for i, s in enumerate((-10, -15, -20, -30)):
        g = 10 ** (s / 20)
        y = y0 + 22 * (i + 1)
        if i % 2 == 0:
            b += f"<rect x='{x0 - 6}' y='{y - 15}' width='488' height='21' fill='{LIGHT}'/>"
        b += _t(xs[0], y, f"−{-s} dB", 12)
        b += _t(xs[1], y, f"{_dec(100 * g * g, lang, 1 if g * g >= 0.01 else 2)} %", 12)
        b += _t(xs[2], y, _dec((1 + g) / (1 - g), lang, 2), 12)
        b += _t(xs[3], y, f"{_dec(-10 * math.log10(1 - g * g), lang, 3)} dB", 12)
    return _svg(500, 280, b)


# ------------------------------------------------------------------ 2. f/D and the edge angle
def fig_fd(lang: str) -> str:
    L = {"it": ("fuoco (feed)", "vertice", "f = distanza focale", "D = diametro", "ψ₀ = angolo al bordo",
                "f/D = f ÷ D", "ψ₀ = 2·arctan(1 / (4·f/D))"),
         "en": ("focus (feed)", "vertex", "f = focal length", "D = diameter", "ψ₀ = rim angle",
                "f/D = f ÷ D", "ψ₀ = 2·arctan(1 / (4·f/D))")}[lang]
    fD, D = 0.4, 220.0
    f = fD * D
    vx, vy = 60.0, 135.0                        # vertex, axis to the right
    ys = np.linspace(-D / 2, D / 2, 61)
    pts = [(vx + y * y / (4 * f), vy + y) for y in ys]
    b = _poly(pts, NAVY, 3)
    fx = vx + f
    b += f"<line x1='{vx}' y1='{vy}' x2='{fx + 120}' y2='{vy}' stroke='{GREY}' stroke-dasharray='4 4'/>"
    b += f"<circle cx='{fx}' cy='{vy}' r='6' fill='{GOLD}' stroke='{NAVY}'/>"
    b += _t(fx + 8, vy - 10, L[0], 12)
    b += _t(vx + 6, vy + 16, L[1], 11, GREY)
    ex, ey = pts[0]
    b += f"<line x1='{fx}' y1='{vy}' x2='{ex:.1f}' y2='{ey:.1f}' stroke='{GOLD}' stroke-width='2'/>"
    psi0 = 2 * math.atan(1 / (4 * fD))
    # arc for psi0 (measured from the axis pointing back to the dish)
    r = 34
    a0, a1 = math.pi, math.pi + psi0
    arc = [(fx + r * math.cos(a), vy + r * math.sin(a)) for a in np.linspace(a0, a1, 20)]
    b += _poly(arc, GOLD, 2)
    b += _t(fx - 52, vy - 40, "ψ₀", 14, GOLD, weight="bold")
    yf = vy + D / 2 + 22
    b += f"<line x1='{vx}' y1='{vy}' x2='{vx}' y2='{yf + 6}' stroke='{GREY}' stroke-dasharray='2 3'/>"
    b += f"<line x1='{fx}' y1='{vy}' x2='{fx}' y2='{yf + 6}' stroke='{GREY}' stroke-dasharray='2 3'/>"
    b += _arrow(vx, yf, fx, yf, NAVY, 1.5, both=True) + _t((vx + fx) / 2, yf + 17, "f", 13, NAVY, "middle", "bold")
    xr = vx + D * D / (16 * f)
    xD = vx - 26
    b += f"<line x1='{xD - 4}' y1='{vy - D / 2}' x2='{xr}' y2='{vy - D / 2}' stroke='{GREY}' stroke-dasharray='2 3'/>"
    b += f"<line x1='{xD - 4}' y1='{vy + D / 2}' x2='{xr}' y2='{vy + D / 2}' stroke='{GREY}' stroke-dasharray='2 3'/>"
    b += _arrow(xD, vy - D / 2, xD, vy + D / 2, NAVY, 1.5, both=True) + _t(xD - 7, vy - 30, "D", 13, NAVY, "end", "bold")
    tx = 250
    b += _t(tx, 60, L[2], 13) + _t(tx, 82, L[3], 13) + _t(tx, 104, L[4], 13)
    b += _t(tx, 140, L[5], 14, NAVY, weight="bold") + _t(tx, 162, L[6], 13, NAVY)
    for i, v in enumerate((0.3, 0.4, 0.6, 0.8)):
        p = math.degrees(2 * math.atan(1 / (4 * v)))
        b += _t(tx, 196 + 20 * i, f"f/D {_dec(v, lang, 1)} → ψ₀ = {p:.0f}°", 12, GREY)
    return _svg(500, 300, b)


# ------------------------------------------------------------------ cos^q feed on a prime-focus dish
def _cosq_effs(q: float, fD: float):
    """Spillover, illumination, edge taper (dB, with the space attenuation) of a cos^q feed (power ∝ cos^q θ)."""
    psi0 = 2 * math.atan(1 / (4 * fD))
    th = np.linspace(0, math.pi / 2, 4001)
    G = np.cos(th) ** q
    tot = np.trapezoid(G * np.sin(th), th)
    m = th <= psi0
    inside = np.trapezoid(G[m] * np.sin(th[m]), th[m])
    eta_s = inside / tot
    # aperture field: feed field / distance, distance rho = 2f/(1+cos θ); radius r = rho sin θ
    t = th[m]
    rho = 2 / (1 + np.cos(t))
    r = rho * np.sin(t)
    A = np.cos(t) ** (q / 2) / rho
    R = r[-1]
    num = np.trapezoid(A * r, r) ** 2
    den = 0.5 * R * R * np.trapezoid(A * A * r, r)
    eta_i = num / den
    taper = 20 * math.log10(A[-1] / A[0])
    return eta_s, eta_i, taper


def fig_taper(lang: str) -> str:
    """Feed pattern vs angle with the rim angle: what falls outside is spillover; the level at the rim is the taper."""
    L = {"it": ("angolo dal centro del feed θ (°)", "livello (dB)", "lobo del feed", "bordo della parabola",
                "spillover:|energia che manca|la parabola", "feed al bordo", "parabola f/D 0,4",
                "taper al bordo (con la distanza)"),
         "en": ("angle from the feed axis θ (°)", "level (dB)", "feed pattern", "dish rim",
                "spillover:|energy that misses|the dish", "feed at the rim", "f/D 0.4 dish",
                "edge taper (with the distance)")}[lang]
    x0, y0, w, h = 60, 30, 400, 190
    X = lambda d: x0 + w * d / 120
    Y = lambda db: y0 + h * (-db) / 30
    b = f"<rect x='{x0}' y='{y0}' width='{w}' height='{h}' fill='none' stroke='{LIGHT}'/>"
    for d in range(0, 121, 30):
        b += f"<line x1='{X(d)}' y1='{y0}' x2='{X(d)}' y2='{y0 + h}' stroke='{LIGHT}'/>" + _t(X(d), y0 + h + 16, str(d), 11, GREY, "middle")
    for db in (0, -10, -20, -30):
        b += f"<line x1='{x0}' y1='{Y(db)}' x2='{x0 + w}' y2='{Y(db)}' stroke='{LIGHT}'/>" + _t(x0 - 6, Y(db) + 4, str(db).replace("-", "−"), 11, GREY, "end")
    q = 2.8
    psi0 = math.degrees(2 * math.atan(1 / 1.6))
    th = np.linspace(0, 120, 241)
    db = np.maximum(10 * np.log10(np.maximum(np.cos(np.radians(np.minimum(th, 89.9))) ** q, 1e-9)), -30)
    db[th >= 90] = -30
    out = [(X(t), Y(d)) for t, d in zip(th, db) if t >= psi0]
    shade = out + [(X(120), Y(-30)), (X(psi0), Y(-30))]
    b += f"<polygon points='{' '.join(f'{a:.1f},{c:.1f}' for a, c in shade)}' fill='{RED}' opacity='0.18'/>"
    b += _poly([(X(t), Y(d)) for t, d in zip(th, db)], NAVY, 3)
    b += f"<line x1='{X(psi0)}' y1='{y0}' x2='{X(psi0)}' y2='{y0 + h}' stroke='{GOLD}' stroke-width='2.5'/>"
    b += _t(X(psi0) + 6, y0 + 14, f"{L[3]} ψ₀ = {psi0:.0f}°", 11, NAVY) + _t(X(psi0) + 6, y0 + 28, f"({L[6]})", 11, GREY)
    lev = 10 * math.log10(math.cos(math.radians(psi0)) ** q)
    b += f"<circle cx='{X(psi0)}' cy='{Y(lev)}' r='5' fill='{GOLD}' stroke='{NAVY}'/>"
    space = 20 * math.log10((1 + math.cos(math.radians(psi0))) / 2)
    b += _t(X(psi0) - 8, Y(lev) + 4, f"{L[5]} {_dec(lev, lang)} dB", 12, NAVY, "end")
    b += _t(X(psi0) - 8, Y(lev) + 22, f"{L[7]} {_dec(lev + space, lang)} dB", 12, NAVY, "end", "bold")
    sp = L[4].split("|")
    for i, line in enumerate(sp):
        b += _t(X(88), Y(-14) + 14 * i, line, 11, RED, weight="bold" if i == 0 else "normal")
    b += _arrow(X(87), Y(-15), X(72), Y(-22), RED, 1.2)
    b += _t(X(8), Y(-3), L[2], 12, NAVY)
    b += _t(x0 + w / 2, y0 + h + 34, L[0], 12, NAVY, "middle")
    b += f"<text x='18' y='{y0 + h / 2}' font-size='12' fill='{NAVY}' text-anchor='middle' transform='rotate(-90 18 {y0 + h / 2})'>{L[1]}</text>"
    return _svg(500, 275, b)


def fig_efficiency(lang: str) -> str:
    """The classic compromise: more taper = less spillover but a less uniform dish (illumination)."""
    L = {"it": ("taper al bordo (dB)", "efficienza (%)", "spillover", "illuminazione", "prodotto",
                "massimo intorno a 10–12 dB", "feed cos^q su parabola f/D 0,4 (solo questi due fattori)"),
         "en": ("edge taper (dB)", "efficiency (%)", "spillover", "illumination", "product",
                "maximum around 10–12 dB", "cos^q feed on an f/D 0.4 dish (these two factors only)")}[lang]
    qs = np.linspace(0.6, 30, 160)
    rows = [_cosq_effs(q, 0.4) for q in qs]
    tap = np.array([-r[2] for r in rows]); es = np.array([r[0] for r in rows]); ei = np.array([r[1] for r in rows])
    m = (tap >= 2) & (tap <= 26)
    x0, y0, w, h = 60, 30, 400, 190
    X = lambda t: x0 + w * (t - 2) / 24
    Y = lambda p: y0 + h * (100 - p) / 60
    b = ""
    for t in range(2, 27, 4):
        b += f"<line x1='{X(t)}' y1='{y0}' x2='{X(t)}' y2='{y0 + h}' stroke='{LIGHT}'/>" + _t(X(t), y0 + h + 16, str(t), 11, GREY, "middle")
    for p in (40, 60, 80, 100):
        b += f"<line x1='{x0}' y1='{Y(p)}' x2='{x0 + w}' y2='{Y(p)}' stroke='{LIGHT}'/>" + _t(x0 - 6, Y(p) + 4, str(p), 11, GREY, "end")
    b += _poly([(X(a), Y(100 * c)) for a, c in zip(tap[m], es[m])], RED, 2)
    b += _poly([(X(a), Y(100 * c)) for a, c in zip(tap[m], ei[m])], GREEN, 2)
    prod = es * ei
    b += _poly([(X(a), Y(100 * c)) for a, c in zip(tap[m], prod[m])], NAVY, 3.5)
    k = int(np.argmax(np.where(m, prod, 0)))
    b += f"<circle cx='{X(tap[k])}' cy='{Y(100 * prod[k])}' r='5' fill='{GOLD}' stroke='{NAVY}'/>"
    b += _t(X(tap[k]) - 30, Y(100 * prod[k]) + 40, L[5], 11, NAVY, "start", "bold")
    b += _arrow(X(tap[k]) + 10, Y(100 * prod[k]) + 28, X(tap[k]) + 2, Y(100 * prod[k]) + 8, NAVY, 1.2)
    ly = y0 + h - 60
    for i, (c, s) in enumerate(((RED, L[2]), (GREEN, L[3]), (NAVY, L[4]))):
        b += f"<line x1='{x0 + 250}' y1='{ly + 18 * i}' x2='{x0 + 272}' y2='{ly + 18 * i}' stroke='{c}' stroke-width='3'/>"
        b += _t(x0 + 278, ly + 18 * i + 4, s, 12)
    b += _t(x0 + w / 2, y0 + h + 34, L[0], 12, NAVY, "middle")
    b += f"<text x='18' y='{y0 + h / 2}' font-size='12' fill='{NAVY}' text-anchor='middle' transform='rotate(-90 18 {y0 + h / 2})'>{L[1]}</text>"
    b += _t(x0 + w / 2, 18, L[6], 11, GREY, "middle", italic=True)
    return _svg(500, 275, b)


# ------------------------------------------------------------------ phase centre
def fig_phase_center(lang: str) -> str:
    L = {"it": ("centro di fase", "fronti d'onda sferici", "va messo nel fuoco della parabola"),
         "en": ("phase centre", "spherical wavefronts", "it goes in the focus of the dish")}[lang]
    b = f"<rect x='30' y='88' width='90' height='44' fill='{LIGHT}' stroke='{NAVY}' stroke-width='2'/>"
    b += f"<polygon points='120,88 230,50 230,170 120,132' fill='{LIGHT}' stroke='{NAVY}' stroke-width='2'/>"
    cx, cy = 175, 110
    for r in (75, 105, 135, 165, 195):
        a = math.radians(30)
        x1, y1 = cx + r * math.cos(-a), cy + r * math.sin(-a)
        x2, y2 = cx + r * math.cos(a), cy + r * math.sin(a)
        b += f"<path d='M {x1:.1f} {y1:.1f} A {r} {r} 0 0 1 {x2:.1f} {y2:.1f}' fill='none' stroke='{GOLD}' stroke-width='2'/>"
    for a in (-30, 0, 30):
        b += f"<line x1='{cx}' y1='{cy}' x2='{cx + 215 * math.cos(math.radians(a)):.1f}' y2='{cy + 215 * math.sin(math.radians(a)):.1f}' stroke='{GREY}' stroke-dasharray='3 4'/>"
    b += f"<circle cx='{cx}' cy='{cy}' r='6' fill='{RED}' stroke='white'/>"
    b += _t(cx - 8, 200, L[0], 13, RED, "middle", "bold") + _arrow(cx - 8, 186, cx - 2, 120, RED, 1.5)
    b += _t(cx - 8, 220, L[2], 12, NAVY, "middle", italic=True)
    b += _t(30, 30, L[1], 12, GOLD, weight="bold")
    return _svg(500, 240, b)


# ------------------------------------------------------------------ beam of the dish
def fig_beam(lang: str) -> str:
    L = {"it": ("angolo dall'asse della parabola", "livello (dB)", "lobo principale", "HPBW: larghezza a −3 dB",
                "primo lobo laterale", "HPBW ≈ 70·λ/D gradi (illuminazione tipica)"),
         "en": ("angle from the dish axis", "level (dB)", "main lobe", "HPBW: width at −3 dB",
                "first sidelobe", "HPBW ≈ 70·λ/D degrees (typical illumination)")}[lang]
    u = np.linspace(-14, 14, 801)
    # circular aperture with a (1 - r²) taper: field pattern 8·J2(u)/u²
    from scipy.special import jv
    with np.errstate(divide="ignore", invalid="ignore"):
        e = np.where(np.abs(u) < 1e-6, 1.0, 8 * jv(2, u) / u ** 2)
    db = np.maximum(20 * np.log10(np.abs(e) + 1e-12), -40)
    x0, y0, w, h = 60, 30, 400, 180
    X = lambda v: x0 + w * (v + 14) / 28
    Y = lambda d: y0 + h * (-d) / 40
    b = ""
    for d in (0, -10, -20, -30, -40):
        b += f"<line x1='{x0}' y1='{Y(d)}' x2='{x0 + w}' y2='{Y(d)}' stroke='{LIGHT}'/>" + _t(x0 - 6, Y(d) + 4, str(d).replace("-", "−"), 11, GREY, "end")
    b += _poly([(X(a), Y(c)) for a, c in zip(u, db)], NAVY, 2.5)
    # -3 dB width
    i = np.where(db >= -3)[0]
    ua, ub = u[i[0]], u[i[-1]]
    b += f"<line x1='{X(ua)}' y1='{Y(-3)}' x2='{X(ub)}' y2='{Y(-3)}' stroke='{GOLD}' stroke-width='3'/>"
    b += _t(X(4.2), Y(-3) + 4, L[3], 12, NAVY, weight="bold")
    # first sidelobe (right side)
    r = (u > 5) & (u < 9)
    k = np.argmax(np.where(r, db, -99))
    b += f"<circle cx='{X(u[k])}' cy='{Y(db[k])}' r='5' fill='{RED}'/>"
    b += _t(X(u[k]) + 14, Y(db[k]) - 6, L[4], 12, RED) + _t(X(u[k]) + 14, Y(db[k]) + 9, f"{_dec(db[k], lang)} dB", 12, RED)
    b += _t(X(0), Y(-12), L[2], 12, NAVY, "middle")
    b += _t(x0 + w / 2, y0 + h + 22, L[0], 12, NAVY, "middle") + _t(x0 + w / 2, y0 + h + 42, L[5], 12, GREY, "middle", italic=True)
    b += f"<text x='18' y='{y0 + h / 2}' font-size='12' fill='{NAVY}' text-anchor='middle' transform='rotate(-90 18 {y0 + h / 2})'>{L[1]}</text>"
    return _svg(500, 265, b)


# ------------------------------------------------------------------ E and H planes
def fig_planes(lang: str) -> str:
    L = {"it": ("bocca del feed vista di fronte", "campo elettrico E", "piano E (contiene E)", "piano H (perpendicolare)"),
         "en": ("feed mouth seen from the front", "electric field E", "E-plane (contains E)", "H-plane (perpendicular)")}[lang]
    cx, cy, r = 140, 120, 70
    b = f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='{LIGHT}' stroke='{NAVY}' stroke-width='3'/>"
    b += f"<line x1='{cx}' y1='{cy - r - 30}' x2='{cx}' y2='{cy + r + 30}' stroke='{RED}' stroke-width='2' stroke-dasharray='6 4'/>"
    b += f"<line x1='{cx - r - 30}' y1='{cy}' x2='{cx + r + 30}' y2='{cy}' stroke='{GREEN}' stroke-width='2' stroke-dasharray='6 4'/>"
    for dx in (-30, 0, 30):
        b += _arrow(cx + dx, cy + 45 - abs(dx) * 0.4, cx + dx, cy - 45 + abs(dx) * 0.4, NAVY, 2.5)
    b += _t(cx, 18, L[0], 12, GREY, "middle")
    b += _arrow(262, 86, 262, 68, NAVY, 2.5) + _t(278, 82, L[1], 13, NAVY)
    b += f"<line x1='262' y1='100' x2='262' y2='120' stroke='{RED}' stroke-width='2' stroke-dasharray='5 3'/>" + _t(278, 115, L[2], 13, RED)
    b += f"<line x1='252' y1='143' x2='272' y2='143' stroke='{GREEN}' stroke-width='2' stroke-dasharray='5 3'/>" + _t(278, 148, L[3], 13, GREEN)
    return _svg(500, 240, b)


# ------------------------------------------------------------------ G/T chain
def fig_gt(lang: str) -> str:
    L = {"it": ("cielo freddo", "+ terreno (spillover)", "parabola", "guadagno G", "feed + guida", "perdite → rumore",
                "preamplificatore", "NF → T ricevitore", "Tsys = T antenna / L + (1 − 1/L)·T fisica + T ricevitore",
                "G/T = G (dBi) − 10·log₁₀(Tsys)"),
         "en": ("cold sky", "+ ground (spillover)", "dish", "gain G", "feed + waveguide", "losses → noise",
                "preamplifier", "NF → receiver T", "Tsys = T antenna / L + (1 − 1/L)·T physical + T receiver",
                "G/T = G (dBi) − 10·log₁₀(Tsys)")}[lang]
    b = ""
    boxes = ((20, L[0], L[1], "#dbe9f7"), (140, L[2], L[3], LIGHT), (260, L[4], L[5], "#fdf0d0"), (380, L[6], L[7], "#e3f1e4"))
    for x, a, c, col in boxes:
        b += f"<rect x='{x}' y='40' width='105' height='70' rx='8' fill='{col}' stroke='{NAVY}'/>"
        b += _t(x + 52, 68, a, 12, NAVY, "middle", "bold") + _t(x + 52, 90, c, 10, NAVY, "middle")
    for x in (125, 245, 365):
        b += _arrow(x + 1, 75, x + 14, 75, NAVY, 2)
    b += _t(250, 150, L[8], 14, NAVY, "middle", "bold")
    b += _t(250, 180, L[9], 14, NAVY, "middle", "bold")
    b += _t(250, 200, "L = 10^(dB/10)", 11, GREY, "middle")
    return _svg(500, 225, b)


# ------------------------------------------------------------------ radiation pattern with lobes (2D and 3D)
_KA = 6.0          # k·a of the illustrative horn: main lobe, sidelobes and a back lobe, like a real feed
_RIM = 26.0        # dish rim seen from the feed (°), about f/D 1.1: the sidelobes fall outside the dish
_FLOOR = 35.0      # dB shown


def _lobe_db(theta_deg):
    """Illustrative feed pattern (dB): uniform circular aperture k·a = 6 with an obliquity factor, plus a
    back lobe at −24 dB (diffraction at the mouth edge)."""
    t = np.radians(np.abs(np.asarray(theta_deg, float)))
    from scipy.special import j1
    u = _KA * np.sin(np.minimum(t, math.pi / 2))
    with np.errstate(divide="ignore", invalid="ignore"):
        f = np.where(u < 1e-6, 1.0, 2 * j1(u) / u)
    f = np.abs(f) * (1 + np.cos(np.minimum(t, math.pi / 2))) / 2
    front = 20 * np.log10(np.maximum(f, 1e-6))
    back = -24 + 10 * np.log10(np.maximum(np.cos(math.pi - t), 1e-6) ** 2 + 1e-6)
    db = np.where(t <= math.pi / 2, front, -60)
    db = np.maximum(db, np.where(t > math.pi / 2, back, -60))
    return np.maximum(db, -_FLOOR)


def _pattern_labels(lang):
    return {"it": dict(main="lobo principale", side="lobi secondari", back="lobo posteriore",
                       spill="spillover", dish="parabola", rim="bordo parabola", hp="−3 dB", feed="feed",
                       nulls="zeri", scale="scala in dB: centro = −35 dB, bordo = 0 dB",
                       title2="diagramma polare (taglio 2D)", title3="diagramma 3D"),
            "en": dict(main="main lobe", side="sidelobes", back="back lobe",
                       spill="spillover", dish="dish", rim="dish rim", hp="−3 dB", feed="feed",
                       nulls="nulls", scale="dB scale: centre = −35 dB, edge = 0 dB",
                       title2="polar diagram (2D cut)", title3="3D diagram")}[lang]


def fig_pattern2d(lang: str) -> str:
    """Polar cut of a feed pattern (dB radius) with the dish rim: main lobe, sidelobes, back lobe and the
    spillover (everything outside the rim lines)."""
    L = _pattern_labels(lang)
    cx, cy, R = 200, 178, 128
    rad = lambda db: R * (db + _FLOOR) / _FLOOR
    P = lambda th, r: (cx + r * math.sin(math.radians(th)), cy - r * math.cos(math.radians(th)))
    b = _t(20, 22, L["title2"], 12, GREY, italic=True)
    # spillover sectors (outside the rim) shaded
    for sgn in (1, -1):
        pts = [P(sgn * a, R) for a in np.linspace(_RIM, 180, 60)] + [(cx, cy)]
        b += f"<polygon points='{' '.join(f'{x:.1f},{y:.1f}' for x, y in pts)}' fill='{RED}' opacity='0.07'/>"
    for db in (0, -10, -20, -30):
        b += f"<circle cx='{cx}' cy='{cy}' r='{rad(db):.1f}' fill='none' stroke='{LIGHT}'/>"
        if db > -30:
            b += _t(cx - rad(db) * 0.707 - 4, cy + rad(db) * 0.707 + 4, str(db).replace("-", "−"), 9, GREY, "end")
    for a in range(0, 360, 30):
        x, y = P(a, R)
        b += f"<line x1='{cx}' y1='{cy}' x2='{x:.1f}' y2='{y:.1f}' stroke='{LIGHT}'/>"
    # rim lines
    for sgn in (1, -1):
        x, y = P(sgn * _RIM, R + 12)
        b += f"<line x1='{cx}' y1='{cy}' x2='{x:.1f}' y2='{y:.1f}' stroke='{GOLD}' stroke-width='2.5'/>"
    # dish arc above
    arc = [P(a, R + 14) for a in np.linspace(-_RIM, _RIM, 30)]
    b += _poly(arc, NAVY, 5)
    xd, yd = P(_RIM, R + 14)
    b += _t(xd + 8, yd - 4, L["dish"], 12, NAVY, "start", "bold")
    # pattern, coloured by region
    th = np.linspace(-180, 180, 1441)
    db = _lobe_db(th)
    first_null = math.degrees(math.asin(3.8317 / _KA))
    def seg(mask, color, w):
        out, cur = "", []
        for t, d, m in zip(th, db, mask):
            if m:
                cur.append(P(t, rad(d)))
            elif cur:
                out += _poly(cur, color, w); cur = []
        if cur:
            out += _poly(cur, color, w)
        return out
    a = np.abs(th)
    b += seg(a <= first_null + 0.3, NAVY, 3)
    b += seg((a >= first_null - 0.3) & (a <= 90.3), RED, 2.2)
    b += seg(a >= 89.7, GREY, 2.2)
    # -3 dB beamwidth
    hp = th[(db >= -3) & (np.abs(th) < 40)]
    for t in (hp.min(), hp.max()):
        x, y = P(t, rad(-3))
        b += f"<circle cx='{x:.1f}' cy='{y:.1f}' r='3.5' fill='{GOLD}'/>"
    # feed at the centre
    b += f"<rect x='{cx - 6}' y='{cy - 2}' width='12' height='16' fill='{NAVY}'/>" + _t(cx, cy + 28, L["feed"], 11, NAVY, "middle")
    # labels with arrows (right side)
    lx = 372
    b += _t(lx, 60, L["main"], 13, NAVY, weight="bold") + _arrow(lx - 4, 56, *P(8, rad(-1) - 18), NAVY, 1.3)
    b += _t(lx, 128, L["side"], 13, RED, weight="bold") + _arrow(lx - 4, 124, *P(52, rad(-17.6) + 4), RED, 1.3)
    b += _t(lx, 252, L["back"], 13, GREY, weight="bold") + _arrow(lx - 4, 248, *P(178, rad(-24) - 4), GREY, 1.3)
    b += _t(lx, 196, L["spill"], 13, RED) + _t(lx, 211, f"(> {_RIM:.0f}°, {L['rim']})", 10, RED)
    b += _arrow(lx - 4, 192, *P(75, R * 0.85), RED, 1.0)
    b += _t(lx, 92, f"• {L['hp']}", 12, GOLD, weight="bold")
    b += _t(cx, 322, L["scale"], 10, GREY, "middle", italic=True)
    return _svg(520, 335, b)


def fig_pattern3d(lang: str) -> str:
    """The same pattern in 3D (radius in dB, wireframe in perspective), with the same colours."""
    L = _pattern_labels(lang)
    el, az = math.radians(24), math.radians(-35)
    def proj(x, y, z):
        # rotate about the vertical axis (z = feed axis drawn upward... we draw the axis to the upper right)
        x1 = x * math.cos(az) - y * math.sin(az)
        y1 = x * math.sin(az) + y * math.cos(az)
        # tilt: feed axis z leans toward the viewer
        y2 = y1 * math.cos(el) - z * math.sin(el)
        z2 = y1 * math.sin(el) + z * math.cos(el)
        return 215 + 165 * x1, 190 - 165 * z2, y2
    th = np.linspace(0, 180, 181)
    ph = np.linspace(0, 360, 37)
    r = (_lobe_db(th) + _FLOOR) / _FLOOR
    first_null = math.degrees(math.asin(3.8317 / _KA))
    def col(t):
        return NAVY if t <= first_null else (RED if t <= 90 else GREY)
    # the feed axis points to the right and slightly up: x = r sinθ cosφ, y = r sinθ sinφ, z = r cosθ,
    # then swap so that z (axis) is horizontal
    def xyz(t, p, rr):
        tt, pp = math.radians(t), math.radians(p)
        return rr * math.cos(tt), rr * math.sin(tt) * math.cos(pp), rr * math.sin(tt) * math.sin(pp)
    lines = []
    for p in ph[:-1]:                                     # meridians
        for i in range(len(th) - 1):
            a, c = xyz(th[i], p, r[i]), xyz(th[i + 1], p, r[i + 1])
            pa, pc = proj(*a), proj(*c)
            lines.append(((pa[2] + pc[2]) / 2, pa, pc, col(th[i])))
    for k in range(0, len(th), 9):                        # parallels
        for j in range(len(ph) - 1):
            a, c = xyz(th[k], ph[j], r[k]), xyz(th[k], ph[j + 1], r[k])
            pa, pc = proj(*a), proj(*c)
            lines.append(((pa[2] + pc[2]) / 2, pa, pc, col(th[k])))
    lines.sort(key=lambda q: -q[0])
    b = _t(20, 22, L["title3"], 12, GREY, italic=True)
    for depth, pa, pc, c in lines:
        op = 0.35 + 0.65 * (1 - (depth + 1) / 2) if depth == depth else 0.6
        b += (f"<line x1='{pa[0]:.1f}' y1='{pa[1]:.1f}' x2='{pc[0]:.1f}' y2='{pc[1]:.1f}' stroke='{c}' "
              f"stroke-width='0.9' opacity='{max(0.25, min(1, op)):.2f}'/>")
    # rim cone (edge of the dish seen from the feed)
    ring = [proj(*xyz(_RIM, p, 1.08)) for p in np.linspace(0, 360, 60)]
    b += _poly([(x, y) for x, y, _ in ring], GOLD, 2.2)
    o = proj(0, 0, 0)
    for p in (90, 270):
        e = proj(*xyz(_RIM, p, 1.08))
        b += f"<line x1='{o[0]:.1f}' y1='{o[1]:.1f}' x2='{e[0]:.1f}' y2='{e[1]:.1f}' stroke='{GOLD}' stroke-width='1.5' stroke-dasharray='4 3'/>"
    b += f"<circle cx='{o[0]:.1f}' cy='{o[1]:.1f}' r='4' fill='{NAVY}'/>"
    tip = proj(*xyz(0, 0, 1.0))
    sl = max((proj(*xyz(55, p, (_lobe_db(55) + _FLOOR) / _FLOOR)) for p in range(0, 360, 10)), key=lambda q: q[1])
    bk = proj(*xyz(178, 0, (_lobe_db(178) + _FLOOR) / _FLOOR))
    rim = proj(*xyz(_RIM, 330, 1.08))
    b += _t(400, 50, L["main"], 13, NAVY, weight="bold") + _arrow(410, 54, tip[0] - 20, tip[1] - 4, NAVY, 1.3)
    b += _t(170, 300, L["side"], 13, RED, weight="bold", anchor="end") + _arrow(172, 290, sl[0] - 2, sl[1] + 2, RED, 1.3)
    b += _t(30, 90, L["back"], 13, GREY, weight="bold") + _arrow(70, 96, bk[0] - 4, bk[1] - 4, GREY, 1.3)
    b += _t(410, 250, L["rim"], 12, GOLD, weight="bold") + _arrow(420, 238, rim[0] + 4, rim[1] + 2, GOLD, 1.3)
    b += _t(410, 266, L["spill"] + ":", 11, RED, weight="bold")
    b += _t(410, 280, "fuori dall’anello" if lang == "it" else "outside the ring", 11, RED)
    b += _t(250, 322, L["scale"], 10, GREY, "middle", italic=True)
    return _svg(520, 335, b)


FIGURES = {
    "s11": fig_s11, "fd": fig_fd, "taper": fig_taper, "efficiency": fig_efficiency,
    "pattern2d": fig_pattern2d, "pattern3d": fig_pattern3d, "phase_center": fig_phase_center, "beam": fig_beam, "planes": fig_planes, "gt": fig_gt,
}
