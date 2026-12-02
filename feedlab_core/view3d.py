# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Camera fit for the plotly 3D views: the part fills 90 % of the frame and stays whole (Ivan, 2026-12-02).

plotly draws the scene box (sides = aspectratio) with a perspective camera; the size on screen of a point is
K · (lateral offset / depth) · frame height, with K = 1 / (2 tan 22.5°) ≈ 1.21 (plotly's vertical field of view is 45°; the
same scale in width). With 1.12 the parts came out about 8 % too big and were cut at the frame edges.
The camera keeps its direction and moves along it until the larger of the two projected extents of the part
is `fill` of the frame (width counted with the frame aspect `ratio` = width / height).
"""
from __future__ import annotations

import numpy as np

K_PLOTLY = 1.0 / (2.0 * np.tan(np.radians(22.5)))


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
    v = _pts(fig)
    lo, hi = v.min(0), v.max(0)
    rng = hi - lo
    asp = np.maximum(rng / max(rng.max(), 1e-9), 0.02)
    c = (v - lo) / np.where(rng > 0, rng, 1.0) * asp - asp / 2
    if len(c) > 60000:                                      # plenty for the extremes, keeps the fit fast
        c = c[np.linspace(0, len(c) - 1, 60000).astype(int)]
    d0 = np.asarray(direction, float)
    d0 = d0 / np.linalg.norm(d0)
    up = np.array([0.0, 0.0, 1.0])
    r = np.cross(-d0, up)
    if np.linalg.norm(r) < 1e-6:
        r = np.array([1.0, 0.0, 0.0])
    r /= np.linalg.norm(r)
    u = np.cross(r, -d0)

    def proj(t, sh):
        q = c - sh - d0 * t
        z = -(q @ d0)
        if (z <= 1e-6).any():
            return None
        return (q @ u) / z, (q @ r) / z

    def size(t, sh):
        p = proj(t, sh)
        return 1e9 if p is None else K_PLOTLY * max(np.ptp(p[0]), np.ptp(p[1]) / ratio)

    sh = np.zeros(3)
    for _ in range(3):                      # fit, then move the camera onto the middle of the part and fit again
        lo_t, hi_t = 0.05 + float(np.abs(c @ d0).max()), 50.0
        for _ in range(60):
            mid = (lo_t + hi_t) / 2
            lo_t, hi_t = (mid, hi_t) if size(mid, sh) > fill else (lo_t, mid)
        pu, pr = proj(hi_t, sh)
        sh = sh + ((pu.max() + pu.min()) / 2 * u + (pr.max() + pr.min()) / 2 * r) * hi_t
    e = d0 * hi_t + sh
    for ax, a in zip("xyz", asp):                           # short sides (thin plates): few ticks, no overlap
        if a < 0.35:
            fig.update_layout({f"scene_{ax}axis_nticks": 3})
    fig.update_layout(scene_aspectmode="manual", scene_aspectratio=dict(x=asp[0], y=asp[1], z=asp[2]),
                      scene_camera_eye=dict(x=e[0], y=e[1], z=e[2]),
                      scene_camera_center=dict(x=sh[0], y=sh[1], z=sh[2]))
    return fig
