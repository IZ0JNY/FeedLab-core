# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Holes of the plate and of the feed base in their 3D views (mounting tab), Ivan 2026-12-03.

Hovering a hole shows its diameter in the units of the chosen screws (mm for metric, inch for UNC), the screw,
the counterbore and, for a tapped hole, the thread and its pitch. Tapped holes show their thread with the true
pitch, coloured as in the assembly detail (orange: holes of the waveguide flange, magenta: plate → feed)."""
from __future__ import annotations

import numpy as np

from .assembly3d import ROLE_COL, _Acc, _revolve, _thread_dims, _thread_r, stack
from .flanges import hole_role

EPS = 0.05          # mm: a vertex closer than this to a hole surface belongs to the hole


def length(mm: float, system: str) -> str:
    """Always mm (Ivan, 2026-12-03); with UNC screws the inch value too, in brackets: '3 mm (0.118")'."""
    t = f"{mm:.2f}".rstrip("0").rstrip(".") + " mm"
    return f'{t} ({mm / 25.4:.3f}")' if system == "imperial" else t


def drill(mm: float, system: str, wg: str | None = None) -> str:
    """Hole diameter: mm with metric screws; with UNC screws the standard drill, «#43 (0.089" / 2.26 mm)», when
    flanges.clear_drill_in is available (same format as the drawing callouts), else mm (inch)."""
    if system == "imperial":
        try:
            from .flanges import clear_drill_in
            name, inch, d = clear_drill_in(mm, wg)
            if name:
                return f'{name} ({inch:.3f}" / {d:.2f} mm)'
        except Exception:
            pass
    return length(mm, system)


def pitch(name: str, tr=lambda s: s) -> str:
    """Thread pitch: mm for metric threads; threads per inch for UNC, with the pitch in mm in brackets."""
    _, _, _, p = _thread_dims(name)
    if "UNC" in name:
        return tr("{n} filetti per pollice ({p})").format(n=name.split("-")[1].split()[0], p=f"{p:.3f} mm")
    return f"{p:g} mm"


def _label(h, screw: str, system: str, tr, depth: float | None = None, wg: str | None = None) -> str:
    role = hole_role(h)
    title = {"flange": tr("Foro della flangia della guida"), "plate": tr("Foro di fissaggio piastrina → feed"),
             "pin": tr("Foro del pin di allineamento")}[role]
    d = drill(h.dia, system, wg)
    rows = []
    if h.kind == "tap":
        rows.append(tr("Filettato {s}, passo {p}").format(s=screw, p=pitch(screw, tr)))
        rows.append(tr("preforo Ø {d}").format(d=d))
    else:
        rows.append(tr("Ø {d} passante").format(d=d) if not depth else
                    tr("Ø {d}, profondità {k}").format(d=d, k=length(depth, system)))
        if role != "pin" and screw:
            rows.append(tr("vite {s}").format(s=screw))
    if depth and h.kind == "tap":
        rows.append(tr("profondità {k}").format(k=length(depth, system)))
    if h.kind in ("cbore", "cbore_back") and h.cb_dia:
        rows.append(tr("lamatura Ø {c}, profondità {k}").format(c=length(h.cb_dia, system), k=length(h.cb_depth, system)))
    elif h.kind == "csk" and h.cb_dia:
        rows.append(tr("svasatura Ø {c}").format(c=length(h.cb_dia, system)))
    return f"<b>{title}</b><br>" + "<br>".join(rows)


def _holes(part, plv, gfeed):
    """(hole, screw, z range in the part's own mesh frame, depth or None) of the plate or of the feed base."""
    pm, fm = plv.mount, getattr(gfeed, "mount", None)
    out = []
    if part == "plate" and pm is not None:
        T = float(plv.body_t or plv.thickness)
        for h in pm.plate_holes:
            sc = pm.plate_screw if hole_role(h) == "plate" else pm.screw
            out.append((h, sc, (-EPS, T + EPS), None))
    elif part == "feed" and fm is not None:
        tb = float(gfeed.params.get("flange_thickness", 3.0))
        for h in fm.feed_holes:
            role = hole_role(h)
            sc = (fm.plate_screw or (pm.plate_screw if pm else "")) if role == "plate" else \
                (fm.thread if (h.kind == "tap" and fm.base_holes == "tap") else fm.screw)
            depth = h.depth if h.depth and h.depth < tb - 1e-6 else None
            out.append((h, sc, (-EPS, (depth or tb) + EPS), depth))
    return out


def _threads(part, plv, gfeed):
    """Tapped holes of the part in its own frame (the assembly mirrors the plate: z → −z)."""
    out = []
    try:
        th = stack(plv, gfeed)["threads"]
    except Exception:
        return out
    for t in th:
        if t.part != part:
            continue
        z0, z1 = (-t.z1, -t.z0) if part == "plate" else (t.z0, t.z1)
        out.append((t, z0, z1))
    return out


def _ring(acc, cx, cy, z, r0, r1, n=40):
    """Flat annulus (both faces) at height z."""
    th = np.linspace(0, 2 * np.pi, n, endpoint=False)
    V = np.vstack([np.column_stack([cx + r * np.cos(th), cy + r * np.sin(th), np.full(n, z)]) for r in (r0, r1)])
    f = [(j, (j + 1) % n, n + j) for j in range(n)] + [((j + 1) % n, n + (j + 1) % n, n + j) for j in range(n)]
    f += [(a, c, b) for a, b, c in f]
    acc.add(V, np.array(f))


def annotate(part: str, plv, gfeed, system: str = "metric", tr=lambda s: s):
    """Function (v, f) → {"plain": face mask, "hole": face mask, "text": hover text per vertex,
    "threads": [(V, F, colour, text)]} for app._mesh_fig."""
    holes = _holes(part, plv, gfeed)
    threads = _threads(part, plv, gfeed)

    def run(v, f):
        v, f = np.asarray(v, float), np.asarray(f, int)
        text = np.full(len(v), "", dtype=object)
        hid = np.full(len(v), -1)
        wall = np.zeros(len(v), bool)            # vertex on the bore of a tapped hole, inside its thread
        out_thr = []
        ring = max(0.6, 0.012 * float(np.ptp(v, axis=0).max())) if len(v) else 0.6
        for k, (h, sc, (za, zb), depth) in enumerate(holes):
            rad = np.hypot(v[:, 0] - h.x, v[:, 1] - h.y)
            r_out = max(h.dia, h.cb_dia if h.kind in ("cbore", "cbore_back", "csk") else 0.0) / 2
            near = (rad <= r_out + EPS) & (v[:, 2] >= za) & (v[:, 2] <= zb)
            if not near.any():
                continue
            lab = _label(h, sc, system, tr, depth, getattr(plv, "wg", None))
            text[near], hid[near] = lab, k
            if h.kind == "tap":
                for t, z0, z1 in threads:
                    if abs(t.x - h.x) > 1e-3 or abs(t.y - h.y) > 1e-3:
                        continue
                    wall |= near & (np.abs(rad - h.dia / 2) <= EPS) & (v[:, 2] >= z0 - EPS) & (v[:, 2] <= z1 + EPS)
                    r_maj, _, r_in, p = _thread_dims(t.name)
                    acc = _Acc()
                    # internal thread between the tap drill and the major diameter, true pitch
                    _revolve(acc, t.x, t.y, z0, z1, lambda th, z, p=p, a=r_maj, b=r_in: _thread_r(th, z, p, a, b, True),
                             None, int((z1 - z0) / p * 10) + 2, 40, solid=False)
                    # coloured ring on the face around each mouth of the tapped hole: on a big feed (corrugated,
                    # 100+ mm) a 2 mm thread is a few pixels, the ring shows it without zooming (Ivan)
                    for zf, dz in ((z0, -0.03), (z1, 0.03)):
                        _ring(acc, t.x, t.y, zf + dz, r_maj, r_maj + ring)
                    V, F = acc.arrays()
                    out_thr.append((V, F, ROLE_COL[hole_role(h) if hole_role(h) in ROLE_COL else "flange"]["thread"], lab))
        hf = hid[f]
        hole = (hf[:, 0] >= 0) & (hf[:, 0] == hf[:, 1]) & (hf[:, 0] == hf[:, 2])
        drop = wall[f].all(axis=1)               # the bore wall under the thread is replaced by the thread
        return {"plain": ~hole & ~drop, "hole": hole & ~drop, "text": list(text), "threads": out_thr}

    return run
