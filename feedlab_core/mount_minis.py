# -*- coding: utf-8 -*-
"""Small cross-section sketches (inline SVG) beside the advanced mounting choices.

Each choice of the «Advanced» menu of the mounting tab (holes in the feed base, threaded or through holes in the
plate, counterbore under the head, head of the plate → feed screws) gets a row of tiny cards, one per option, with
the option in use framed in green: you see at once what changes from one choice to another (Ivan, 2026-12-04).
Same colours as the scheme cross-section (mounting.section_fig): waveguide flange blue, λ/4 plate light yellow,
feed base gold, waveguide screws grey, plate → feed screws violet. Not to scale.
"""
from __future__ import annotations

import html

GUIDE, PLATE, BASE = "#b4c8e0", "#ecd892", "#d9b443"
EC, TXT = "#33414f", "#1f2a36"
SCREW, PSCREW = "#5b6570", "#a0429a"
W, H = 120, 82


def _rect(x, y, w, h, fill, ec=EC, lw=0.8, extra=""):
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" stroke="{ec}" stroke-width="{lw:g}" {extra}/>'


def _poly(pts, fill, ec=EC, lw=0.8):
    p = " ".join(f"{x:g},{y:g}" for x, y in pts)
    return f'<polygon points="{p}" fill="{fill}" stroke="{ec}" stroke-width="{lw:g}"/>'


def _layers(parts=("base", "plate", "guide")):
    """Horizontal slices of the stack: feed base on top, plate, waveguide flange at the bottom."""
    ys = {"base": (14, 36, BASE), "plate": (36, 58, PLATE), "guide": (58, 76, GUIDE)}
    return "".join(_rect(6, y0, W - 12, y1 - y0, c) for k, (y0, y1, c) in ys.items() if k in parts)


def _hole(x, y0, y1, w=11):
    """Through (clearance) hole: white."""
    return _rect(x - w / 2, y0, w, y1 - y0, "white", lw=0.6)


def _tapped(x, y0, y1, w=13):
    """Threaded hole: white with slanted thread lines across."""
    s = _hole(x, y0, y1, w)
    n = max(int((y1 - y0) / 3.2), 1)
    for i in range(n + 1):
        y = y0 + (y1 - y0) * i / n
        s += (f'<line x1="{x - w / 2 - 1.2:g}" y1="{y:g}" x2="{x + w / 2 + 1.2:g}" y2="{min(y + 2.0, y1):g}" '
              f'stroke="{TXT}" stroke-width="0.9"/>')
    return s


def _screw_up(x, y_head, y_tip, col=SCREW, hw=17, hh=6, shank=6):
    """Screw from below: head under y_head, shank up to y_tip."""
    return _rect(x - hw / 2, y_head, hw, hh, col) + _rect(x - shank / 2, y_tip, shank, y_head - y_tip, col)


def _screw_down(x, y_head, y_tip, col=SCREW, hw=17, hh=6, shank=6):
    """Screw from above: head over y_head, shank down to y_tip."""
    return _rect(x - hw / 2, y_head - hh, hw, hh, col) + _rect(x - shank / 2, y_head, shank, y_tip - y_head, col)


def _svg(body: str) -> str:
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" style="max-width:150px;display:block;margin:0 auto" '
            f'xmlns="http://www.w3.org/2000/svg">{body}</svg>')


# ---------------------------------------------------------------- the sketches
def base_holes(kind: str) -> str:
    """Waveguide screwed into the plate from below; feed base solid ("none") or with a through relief hole ("flange")."""
    x = 60
    b = _layers() + _hole(x, 58, 76) + _tapped(x, 38, 58)
    if kind == "flange":
        b += _hole(x, 14, 36, 12)
    return _svg(b + _screw_up(x, 76, 40))


def plate_tap(tapped: bool) -> str:
    """Flange holes of the plate threaded (the waveguide screws end there) or through (they go on into the base)."""
    x = 60
    b = _layers() + _hole(x, 58, 76)
    if tapped:
        return _svg(b + _tapped(x, 38, 58) + _screw_up(x, 76, 40))
    return _svg(b + _hole(x, 36, 58) + _tapped(x, 18, 36) + _screw_up(x, 76, 20))


def base_cbore(on: bool) -> str:
    """Screw from the feed side: head sunk in a counterbore of the base, or standing on top of it."""
    x = 60
    b = _layers() + _tapped(x, 58, 74)
    if on:
        b += _rect(x - 11, 14, 22, 8, "white", lw=0.6) + _hole(x, 22, 58)
        return _svg(b + _screw_down(x, 22, 72, hh=7))
    b += _hole(x, 14, 58)
    return _svg(b + _screw_down(x, 14, 72, hh=7))


def plate_head(kind: str) -> str:
    """Plate → feed screw from the waveguide side of the plate: socket head or Phillips pan head in a counterbore,
    or Phillips flat head in a countersink (flush)."""
    x = 60
    top, mid, bot = 10, 36, 66                       # feed base 10-36, plate 36-66 (no waveguide flange here)
    b = _rect(6, top, W - 12, mid - top, BASE) + _rect(6, mid, W - 12, bot - mid, PLATE)
    b += _tapped(x, 16, mid, 9) + _hole(x, mid, bot, 9)
    if kind == "flat":
        b += _poly([(x - 4.5, 54), (x + 4.5, 54), (x + 12, bot), (x - 12, bot)], "white", lw=0.6)
        b += _rect(x - 3.5, 18, 7, 36, PSCREW)
        b += _poly([(x - 3.5, 54), (x + 3.5, 54), (x + 11, bot), (x - 11, bot)], PSCREW)
        b += f'<line x1="{x - 4}" y1="{bot - 0.8}" x2="{x + 4}" y2="{bot - 0.8}" stroke="white" stroke-width="1.4"/>'
    else:
        b += _rect(x - 12, 54, 24, bot - 54, "white", lw=0.6)
        b += _rect(x - 3.5, 18, 7, 37, PSCREW)
        if kind == "pan":
            b += (f'<path d="M{x - 10},55 L{x + 10},55 L{x + 10},60 Q{x + 10},{bot - 1} {x},{bot - 1} '
                  f'Q{x - 10},{bot - 1} {x - 10},60 Z" fill="{PSCREW}" stroke="{EC}" stroke-width="0.8"/>')
            b += (f'<line x1="{x - 3.5}" y1="{bot - 2}" x2="{x + 3.5}" y2="{bot - 2}" stroke="white" stroke-width="1.4"/>'
                  f'<line x1="{x}" y1="{bot - 4.5}" x2="{x}" y2="{bot - 0.5}" stroke="white" stroke-width="1.4"/>')
        else:                                                         # socket head: cylinder with hex socket
            b += _rect(x - 9, 55, 18, bot - 55 - 0.5, PSCREW)
            b += _rect(x - 3.5, bot - 4.5, 7, 4, "#3a2a3a", lw=0.4)
    return _svg(b)


# ---------------------------------------------------------------- the row of cards
def cards(options, selected=None, note: str = "") -> str:
    """HTML row of small cards [(key, label, svg), ...]: the option in use framed in green with a ✓."""
    out = ['<div style="display:flex;flex-wrap:wrap;gap:10px;margin:2px 0 12px 0">']
    for key, label, svg in options:
        on = key == selected
        bd = "2px solid #2e9d4f" if on else "1px solid #d0d7de"
        bg = "#eef8f0" if on else "#ffffff"
        tick = "✓ " if on else ""
        out.append(f'<div style="width:158px;border:{bd};border-radius:8px;background:{bg};padding:6px 4px 4px">'
                   f'{svg}<div style="font-size:0.74rem;line-height:1.15;text-align:center;color:{TXT};margin-top:3px;'
                   f'font-weight:{700 if on else 400}">{tick}{html.escape(label)}</div></div>')
    out.append("</div>")
    if note:
        out.append(f'<div style="font-size:0.78rem;color:#6b7785;margin:-8px 0 10px 0">{html.escape(note)}</div>')
    return "".join(out)
