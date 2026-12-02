# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Camera fit for the plotly 3D views: the part fills 90 % of the frame and stays whole (Ivan, 2026-12-02).

Orthographic camera (Ivan, 2026-12-02: with the perspective camera close up, round plates looked bent). In
orthographic projection plotly's size on screen does not depend on the camera distance nor on the frame width:
an axis with aspectratio 1 spans K_ORTHO of the frame height (measured). The part keeps its true proportions and
is scaled through aspectratio until the larger of its two projected extents is `fill` of the frame (width counted
with the frame aspect `ratio` = width / height); the camera looks at the middle of the part.
"""
from __future__ import annotations

import numpy as np

K_ORTHO = 0.463


def _pts(fig):
    xs, ys, zs = [], [], []
    for tr in fig.data:
        x, y, z = getattr(tr, "x", None), getattr(tr, "y", None), getattr(tr, "z", None)
        if x is None or y is None or z is None:
            continue
        a = np.array([x, y, z], dtype=float).T
        a = a[np.isfinite(a).all(axis=1)]
        if len(a):
            xs.append(a)
    return np.vstack(xs) if xs else np.zeros((1, 3))


def _norm(fig):
    v = _pts(fig)
    lo, hi = v.min(0), v.max(0)
    rng = hi - lo
    asp = np.maximum(rng / max(rng.max(), 1e-9), 0.02)
    return (v - lo) / np.where(rng > 0, rng, 1.0) * asp - asp / 2


def _basis(direction):
    d0 = np.asarray(direction, float)
    d0 = d0 / np.linalg.norm(d0)
    r = np.cross(-d0, np.array([0.0, 0.0, 1.0]))
    if np.linalg.norm(r) < 1e-6:
        r = np.array([1.0, 0.0, 0.0])
    r /= np.linalg.norm(r)
    return d0, r, np.cross(r, -d0)


def shape_ratio(fig, direction) -> float:
    """Vertical / horizontal extent of the part as seen from `direction` (orthographic): sizes the frame."""
    c = _norm(fig)
    _, r, u = _basis(direction)
    return float(np.ptp(c @ u) / max(np.ptp(c @ r), 1e-9))


def fit(fig, direction, ratio: float, fill: float = 0.90):
    """Set aspectratio (true proportions) and the camera eye of `fig` (plotly figure with one 3D scene)."""
    c = _norm(fig)
    asp = np.maximum(np.ptp(c, axis=0), 0.02)
    d0, r, u = _basis(direction)
    pu, pr = c @ u, c @ r
    k = fill / (K_ORTHO * max(np.ptp(pu), np.ptp(pr) / ratio, 1e-9))
    sh = k * ((pu.max() + pu.min()) / 2 * u + (pr.max() + pr.min()) / 2 * r)
    e = sh + d0 * 4.0 * k                   # far enough not to clip the part (the distance does not change the size)
    a = asp * k
    fig.update_layout(scene_aspectmode="manual", scene_aspectratio=dict(x=a[0], y=a[1], z=a[2]),
                      scene_camera=dict(eye=dict(x=e[0], y=e[1], z=e[2]), center=dict(x=sh[0], y=sh[1], z=sh[2]),
                                        projection=dict(type="orthographic")))
    return fig
