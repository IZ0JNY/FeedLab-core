# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Indicative production cost of the feed and of the λ/4 plate (CNC), computed offline from the 3D model.

No file is sent anywhere: the estimate uses the triangle mesh of each part (finished volume, surface, bounding
size), its holes (drilled, tapped, counterbored, reamed for pins), the band tolerance, the material and the
quantity. Three price levels are given: online CNC services in Asia, Europe and the USA. The constants below were set
from public price lists and quotes of the common online services (2026); the result is an order of magnitude
(about ±40 %), shipping, VAT and customs excluded.

Model, for every part:  machine time = handling + removed volume / MRR + surface / finishing rate + holes,
times the tolerance and material factors (and a learning factor for quantities);
price per part = order setup / quantity + material of the stock + time × rate + finish (plating).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

# ---------------------------------------------------------------- tunable constants
# One entry per price level. eur_h: effective rate (machine + operator + margin); setup: programming and fixturing
# per part number and per order (shared by the quantity); min_order: smallest order line; mat_kg: € per kg of stock
# for aluminium (other metals scale with MATERIAL_COST); plating: € per part for a silver / gold finish.
LEVELS = {
    "asia": dict(eur_h=32.0, setup=14.0, min_order=8.0, mat_kg=4.0, plating=18.0),
    "europe": dict(eur_h=70.0, setup=55.0, min_order=35.0, mat_kg=7.0, plating=35.0),
    "usa": dict(eur_h=85.0, setup=70.0, min_order=45.0, mat_kg=9.0, plating=40.0),
}
SPREAD = (0.7, 1.4)          # low / high end of the range around the central value
MRR_CM3_MIN = 10.0           # roughing of aluminium on small parts (cm³/min)
FINISH_CM2_MIN = 14.0        # finishing passes, inside bores included (cm²/min)
HANDLING_MIN = {"turned": 10.0, "milled": 6.0}     # loading, two set-ups, deburring, inspection (min per part)
HOLE_MIN = {"drill": 0.4, "tap": 1.0, "cbore": 0.9, "ream": 1.1}   # minutes per hole
STOCK_ALLOW = 2.0            # mm added to every stock dimension (facing, holding)
LEARNING = 0.12              # unit time × quantity^-LEARNING (≈ 92 % learning curve)


def tolerance_factor(tol_mm: float) -> float:
    """Tighter tolerances: slower finishing and more inspection. ±0.1 → 1.0, ±0.05 → 1.15, ±0.02 → 1.4,
    ±0.01 → 1.8, ±0.005 → 2.4 (241 GHz; interpolated on log scale)."""
    pts = [(0.1, 1.0), (0.05, 1.15), (0.02, 1.4), (0.01, 1.8), (0.005, 2.4)]
    t = min(max(tol_mm, 0.005), 0.1)
    for (t0, f0), (t1, f1) in zip(pts, pts[1:]):
        if t1 <= t <= t0:
            u = math.log(t0 / t) / math.log(t0 / t1)
            return f0 + u * (f1 - f0)
    return 1.0


def material_class(name: str) -> str | None:
    """Price class of the app material; None when it is not machined (3D print)."""
    n = (name or "").lower()
    if "stampa 3d" in n or "3d print" in n:
        return None
    if "inox" in n or "acciaio" in n or "steel" in n:
        return "steel"
    if "rame" in n or "copper" in n:
        return "copper"
    if "ottone" in n or "brass" in n:
        return "brass"
    if "7075" in n:
        return "al7075"
    return "aluminium"


# per class: (stock cost × aluminium €/kg, machining time ×)
MATERIAL_COST = {"aluminium": (1.0, 1.0), "al7075": (1.6, 1.05), "brass": (2.2, 0.95),
                 "copper": (3.2, 1.6), "steel": (1.3, 2.3)}
DENSITY = {"aluminium": 2.70, "al7075": 2.81, "brass": 8.47, "copper": 8.94, "steel": 8.0}


def plated(name: str) -> bool:
    n = (name or "").lower()
    return "argentat" in n or "dorat" in n or "silver" in n or "gold" in n


# ---------------------------------------------------------------- geometry of a part
@dataclass
class Part:
    name: str                    # Italian label (translated by the caller)
    kind: str                    # "turned" | "milled"
    volume_cm3: float            # finished part
    stock_cm3: float             # raw bar / block
    area_cm2: float              # whole surface (inside included)
    size_mm: tuple               # bounding box (x, y, z)
    holes: dict = field(default_factory=dict)      # {"drill": n, "tap": n, "cbore": n, "ream": n}


def mesh_volume_area(v: np.ndarray, f: np.ndarray) -> tuple[float, float]:
    """Volume (mm³) and surface (mm²) of a closed triangle mesh."""
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    vol = abs(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6.0
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()
    return float(vol), float(area)


def count_holes(holes) -> dict:
    """Machining operations for the holes of flanges.Hole objects."""
    n = {"drill": 0, "tap": 0, "cbore": 0, "ream": 0}
    for h in holes or []:
        k = getattr(h, "kind", "")
        if k == "tap":
            n["tap"] += 1
        elif k in ("dowel", "pin"):
            n["ream"] += 1
        else:
            n["drill"] += 1
        if getattr(h, "cb_dia", 0.0):
            n["cbore"] += 1
    return n


def part_from_mesh(name: str, v: np.ndarray, f: np.ndarray, turned: bool, holes=None) -> Part:
    vol, area = mesh_volume_area(v, f)
    size = tuple(float(x) for x in (v.max(axis=0) - v.min(axis=0)))
    if turned:                   # round bar: the largest radius from the axis (square base corners included)
        d = 2.0 * float(np.hypot(v[:, 0], v[:, 1]).max()) + STOCK_ALLOW
        stock = math.pi / 4 * d * d * (size[2] + STOCK_ALLOW)
    else:
        stock = (size[0] + STOCK_ALLOW) * (size[1] + STOCK_ALLOW) * (size[2] + STOCK_ALLOW)
    return Part(name, "turned" if turned else "milled", vol / 1e3, max(stock, vol) / 1e3, area / 1e2, size,
                count_holes(holes))


# ---------------------------------------------------------------- price
def minutes(p: Part, tol_mm: float, mclass: str = "aluminium") -> float:
    """Machine minutes for one part (quantity 1)."""
    removed = max(p.stock_cm3 - p.volume_cm3, 0.0)
    tf = tolerance_factor(tol_mm)              # finishing and inspection slow down with the tolerance
    t = HANDLING_MIN[p.kind] * tf + removed / MRR_CM3_MIN + p.area_cm2 / FINISH_CM2_MIN * tf
    t += sum(HOLE_MIN[k] * n for k, n in p.holes.items())
    return t * MATERIAL_COST[mclass][1]


def unit_price(p: Part, level: str, qty: int, tol_mm: float, material: str) -> float:
    """Central price (€) of one part when `qty` are ordered."""
    mc = material_class(material) or "aluminium"
    L = LEVELS[level]
    qty = max(int(qty), 1)
    t_h = minutes(p, tol_mm, mc) * qty ** -LEARNING / 60.0
    kg = p.stock_cm3 * DENSITY[mc] / 1e3
    price = L["setup"] / qty + kg * L["mat_kg"] * MATERIAL_COST[mc][0] + t_h * L["eur_h"]
    if plated(material):
        price += L["plating"]
    return max(price, L["min_order"] / qty)


@dataclass
class Estimate:
    qty: int
    parts: list                  # [(Part, {level: (low, mid, high) per part})]
    total: dict                  # {level: (low, mid, high) for the whole order}
    minutes: dict                # {part name: machine minutes per part, qty 1}


def estimate(parts: list[Part], qty: int, tol_mm: float, material: str) -> Estimate | None:
    """Ranges per part and for the whole order (qty sets of all parts). None for 3D-printed materials."""
    if material_class(material) is None:
        return None
    rows, total = [], {lv: [0.0, 0.0, 0.0] for lv in LEVELS}
    for p in parts:
        r = {}
        for lv in LEVELS:
            mid = unit_price(p, lv, qty, tol_mm, material)
            r[lv] = (mid * SPREAD[0], mid, mid * SPREAD[1])
            for i in range(3):
                total[lv][i] += r[lv][i] * qty
        rows.append((p, r))
    mc = material_class(material)
    return Estimate(qty, rows, {k: tuple(v) for k, v in total.items()},
                    {p.name: minutes(p, tol_mm, mc) for p in parts})


def round_eur(x: float) -> int:
    """Prices shown rounded: to 1 € below 20, 5 € below 200, 10 € above."""
    step = 1 if x < 20 else 5 if x < 200 else 10
    return int(max(step, round(x / step) * step))
