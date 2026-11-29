# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Feed patterns exported by other simulators, read into a FeedLab `Pattern` (E- and H-plane, complex co-pol).

Supported files (the format is recognised from the content, not from the extension):

* **CST Studio** ASCII far-field export (``Farfield → Export → ASCII``, .txt): columns ``Theta [deg.]``,
  ``Phi [deg.]`` and either ``Abs(Theta)``/``Phase(Theta)``/``Abs(Phi)``/``Phase(Phi)`` (spherical components)
  or ``Abs(Copol)``/``Phase(Copol)`` (Ludwig-3). Amplitudes in dB or linear (V/m).
* **HFSS** report exported as .csv: ``Theta [deg]`` with one quantity column per φ trace (header
  ``... Phi='0deg'``), or long format with ``Phi [deg]`` and ``Theta [deg]`` columns. Quantities
  ``dB(rETheta)``, ``dB(rEPhi)``, ``dB(GainTotal)``, ``dB(DirTotal)``… and, if exported, ``ang_deg(rETheta)``,
  ``ang_deg(rEPhi)`` for the phase.
* **HFSS** .ffd far-field data file (header ``theta_start theta_stop n``, ``phi_start phi_stop n``,
  ``Frequencies``, ``Frequency f``, then Re/Im of Eθ and Eφ, θ in the outer loop, φ in the inner one).
* **TICRA GRASP** .cut file: polar cuts (ICUT = 1) at φ = 0° and 90°, field components Eθ/Eφ (ICOMP = 1)
  or Ludwig-3 co/cross (ICOMP = 3).

The feed is taken as polarised along x: the E-plane is the φ = 0° cut and its co-polar field is Eθ, the H-plane
is the φ = 90° cut and its co-polar field is Eφ (Ludwig-3 co-pol on these planes). If the feed is polarised
along y the two planes are swapped, which the caller can do with `swap_planes`. Without phase data the phase is 0:
the phase efficiency is then 100 % (ideal phase centre) and the phase centre cannot be computed.
"""
from __future__ import annotations

import io
import math
import re

import numpy as np

from .patterns import Pattern

DEG = math.pi / 180
FORMATS = {"cst": "CST Studio (ASCII)", "hfss_csv": "HFSS (.csv)", "hfss_ffd": "HFSS (.ffd)",
           "grasp": "TICRA GRASP (.cut)"}
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


class FarFieldError(ValueError):
    pass


def _floats(line: str) -> list[float]:
    return [float(x) for x in _NUM.findall(line)]


def _text(data) -> str:
    if isinstance(data, bytes):
        for enc in ("utf-8-sig", "utf-16", "latin-1"):
            try:
                t = data.decode(enc)
                if "\x00" not in t:
                    return t
            except UnicodeDecodeError:
                continue
        return data.decode("latin-1", errors="replace")
    return data


def detect(text: str) -> str:
    head = text[:4000]
    low = head.lower()
    if "theta [deg.]" in low and "phi" in low:
        return "cst"
    lines = [l for l in head.splitlines() if l.strip()]
    if len(lines) > 3 and re.search(r"\bfrequenc", low) and len(_floats(lines[0])) == 3 and len(_floats(lines[1])) == 3:
        return "hfss_ffd"
    if "theta [deg]" in low or "theta[deg]" in low:
        return "hfss_csv"
    if len(lines) > 3:
        h = _floats(lines[1])
        if len(h) == 7 and float(h[2]).is_integer() and int(h[5]) in (1, 2) and int(h[4]) in (1, 2, 3):
            return "grasp"
    raise FarFieldError("formato del file non riconosciuto (CST ASCII, HFSS .csv/.ffd, GRASP .cut)")


def _db_or_lin(v: np.ndarray, is_db: bool) -> np.ndarray:
    """Amplitude (linear field) from a dB or linear column."""
    return 10 ** (v / 20) if is_db else np.abs(v)


def _cut(theta, phi, amp, ph, phi0) -> tuple[np.ndarray, np.ndarray]:
    """θ ≥ 0 cut at φ = phi0 (or φ0 + 180° folded on negative θ when only that one exists)."""
    phi = np.mod(phi, 360.0)
    m = np.isclose(phi, phi0 % 360, atol=1e-3)
    if not m.any():
        raise FarFieldError(f"nel file manca il taglio a φ = {phi0:g}°")
    t, a, p = theta[m], amp[m], ph[m]
    if (t < 0).any():                    # a cut from −180 to 180°: keep θ ≥ 0
        k = t >= 0
        t, a, p = t[k], a[k], p[k]
    o = np.argsort(t)
    t, a, p = t[o], a[o], p[o]
    t, u = np.unique(t, return_index=True)
    return t, a[u] * np.exp(1j * p[u] * DEG)


def _pattern(cuts, name, meta) -> Pattern:
    (te, ve), (th, vh) = cuts
    hi = min(te.max(), th.max())
    t = np.arange(0.0, hi + 1e-9, 0.5)
    def interp(a, v):
        mag = np.interp(t, a, np.abs(v))
        ph = np.interp(t, a, np.unwrap(np.angle(v)))
        return mag * np.exp(1j * ph)
    E, H = interp(te, ve), interp(th, vh)
    if hi < 180:                        # beyond the exported range: −60 dB, no energy
        tt = np.arange(t[-1] + 0.5, 180.0 + 1e-9, 0.5)
        floor = 1e-3 * max(np.abs(E).max(), np.abs(H).max())
        t = np.concatenate([t, tt])
        E = np.concatenate([E, np.full(tt.size, floor, complex)])
        H = np.concatenate([H, np.full(tt.size, floor, complex)])
    meta = {**meta, "theta_max_deg": float(hi)}
    return Pattern(t, E, H, name, meta)


# ---------------------------------------------------------------- CST
def _read_cst(text: str):
    lines = text.splitlines()
    hi = next(i for i, l in enumerate(lines) if "theta" in l.lower() and "phi" in l.lower())
    header = lines[hi]
    names = re.findall(r"([A-Za-z][\w.]*(?:\([^)]*\))?)\s*\[([^\]]*)\]", header)
    cols = [n.lower() for n, _ in names]
    units = [u.lower() for _, u in names]
    rows = [_floats(l) for l in lines[hi + 1:]]
    rows = [r for r in rows if len(r) >= len(cols)]
    if len(rows) < 5:
        raise FarFieldError("file CST senza dati")
    a = np.array([r[:len(cols)] for r in rows])

    def col(name):
        for i, c in enumerate(cols):
            if c.replace(" ", "") == name:
                return i
        return None

    it, ip = col("theta"), col("phi")
    out, info = [], {}
    for phi0, comp in ((0.0, "theta"), (90.0, "phi")):
        ia, iph = col(f"abs({comp})"), col(f"phase({comp})")
        if ia is None:                                  # Ludwig-3 export
            ia, iph = col("abs(copol)") or col("abs(co-pol)"), col("phase(copol)") or col("phase(co-pol)")
        if ia is None:
            ia = col("abs(dir.)") or col("abs(gain)") or col("abs(realizedgain)")
        if ia is None:
            raise FarFieldError("nel file CST mancano le colonne Abs(Theta)/Abs(Phi) o Abs(Copol)")
        is_db = "db" in units[ia]
        amp = _db_or_lin(a[:, ia], is_db)
        ph = a[:, iph] if iph is not None else np.zeros(len(a))
        info["phase"] = info.get("phase", True) and iph is not None
        out.append(_cut(a[:, it], a[:, ip], amp, ph, phi0))
    return out, info


# ---------------------------------------------------------------- HFSS csv
_PHI_TRACE = re.compile(r"phi\s*=\s*'?\s*([-+\d.]+)\s*deg", re.I)


def _read_hfss_csv(text: str):
    import csv
    rd = list(csv.reader(io.StringIO(text)))
    rd = [r for r in rd if r and any(c.strip() for c in r)]
    head = [h.strip() for h in rd[0]]
    data = []
    for r in rd[1:]:
        try:
            data.append([float(c) if c.strip() else np.nan for c in r[:len(head)]])
        except ValueError:
            continue
    if len(data) < 5:
        raise FarFieldError("file HFSS senza dati")
    a = np.array(data, float)
    low = [h.lower().replace(" ", "") for h in head]
    it = next((i for i, h in enumerate(low) if h.startswith("theta")), None)
    ip = next((i for i, h in enumerate(low) if h.startswith("phi[")), None)
    if it is None:
        raise FarFieldError("nel file HFSS manca la colonna Theta [deg]")

    def pick(comp, kind, phi0):
        """Column index for (component, 'db'|'ang') and, for the wide format, its φ trace."""
        for i, h in enumerate(low):
            if i in (it, ip):
                continue
            hb = h.split("-")[0] if "phi=" in h else h
            ok_comp = f"re{comp}" in hb or (comp == "any" and re.search(r"(gain|dir|retotal)", hb))
            ok_kind = hb.startswith("db") if kind == "db" else hb.startswith("ang_deg") if kind == "ang" else \
                hb.startswith("mag")
            if not (ok_comp and ok_kind):
                continue
            m = _PHI_TRACE.search(head[i])
            if ip is None and m is not None and not np.isclose(float(m.group(1)) % 360, phi0 % 360):
                continue
            return i
        return None

    out, info = [], {"phase": True}
    for phi0, comp in ((0.0, "theta"), (90.0, "phi")):
        ia, kind = pick(comp, "db", phi0), "db"
        if ia is None:
            ia, kind = pick(comp, "mag", phi0), "mag"
        if ia is None:
            ia, kind = pick("any", "db", phi0), "db"
        if ia is None:
            raise FarFieldError(f"nel file HFSS manca dB(rE{comp.title()}) (o dB(GainTotal)) per φ = {phi0:g}°")
        iph = pick(comp, "ang", phi0)
        info["phase"] = info["phase"] and iph is not None
        amp = _db_or_lin(a[:, ia], kind == "db")
        ph = a[:, iph] if iph is not None else np.zeros(len(a))
        ok = ~np.isnan(amp)
        phi = a[:, ip] if ip is not None else np.full(len(a), phi0)
        out.append(_cut(a[ok, it], phi[ok], amp[ok], np.nan_to_num(ph[ok]), phi0))
    return out, info


# ---------------------------------------------------------------- HFSS ffd
def _read_ffd(text: str):
    lines = [l for l in text.splitlines() if l.strip()]
    t0, t1, nt = _floats(lines[0])
    p0, p1, npf = _floats(lines[1])
    nt, npf = int(nt), int(npf)
    i = 2
    freq = None
    while i < len(lines) and not (len(_floats(lines[i])) >= 4 and "freq" not in lines[i].lower()):
        if lines[i].lower().startswith("frequency ") and _floats(lines[i]):
            freq = _floats(lines[i])[0]
        i += 1
    vals = np.array([_floats(l)[:4] for l in lines[i:i + nt * npf]], float)
    if vals.shape != (nt * npf, 4):
        raise FarFieldError("file .ffd incompleto")
    th = np.repeat(np.linspace(t0, t1, nt), npf)
    ph = np.tile(np.linspace(p0, p1, npf), nt)
    et = vals[:, 0] + 1j * vals[:, 1]
    ep = vals[:, 2] + 1j * vals[:, 3]
    out = [_cut(th, ph, np.abs(et), np.degrees(np.angle(et)), 0.0),
           _cut(th, ph, np.abs(ep), np.degrees(np.angle(ep)), 90.0)]
    return out, {"phase": True, "f_hz": freq}


# ---------------------------------------------------------------- GRASP
def _read_grasp(text: str):
    lines = text.splitlines()
    i, found = 0, {}
    while i + 1 < len(lines):
        h = _floats(lines[i + 1])
        if len(h) != 7:
            i += 1
            continue
        v0, dv, n, c, icomp, icut, ncomp = h
        n, icomp, icut, ncomp = int(n), int(icomp), int(icut), int(ncomp)
        rows = [_floats(l) for l in lines[i + 2:i + 2 + n]]
        i += 2 + n
        if icut != 1 or len(rows) < n:
            continue
        a = np.array([r[:2 * ncomp] for r in rows], float)
        theta = v0 + dv * np.arange(n)
        c1 = a[:, 0] + 1j * a[:, 1]
        c2 = a[:, 2] + 1j * a[:, 3] if ncomp > 1 else c1
        found[round(c % 360, 3)] = (theta, c1, c2, icomp)
    out = []
    for phi0 in (0.0, 90.0):
        if phi0 not in found:
            raise FarFieldError(f"nel file GRASP manca il taglio polare a φ = {phi0:g}°")
        theta, c1, c2, icomp = found[phi0]
        # ICOMP 1: (Eθ, Eφ) → co-pol Eθ on φ=0, Eφ on φ=90; ICOMP 3: (co, cross) → co on both
        v = c1 if (icomp == 3 or phi0 == 0.0) else c2
        out.append(_cut(theta, np.full(theta.size, phi0), np.abs(v), np.degrees(np.angle(v)), phi0))
    return out, {"phase": True}


_READERS = {"cst": _read_cst, "hfss_csv": _read_hfss_csv, "hfss_ffd": _read_ffd, "grasp": _read_grasp}


def read(data, name: str = "") -> Pattern:
    """Pattern from the content of an exported file (str or bytes). meta: format, phase (bool), theta_max_deg."""
    text = _text(data)
    fmt = detect(text)
    try:
        cuts, info = _READERS[fmt](text)
    except FarFieldError:
        raise
    except Exception as e:                     # malformed numbers, missing lines…
        raise FarFieldError(f"{FORMATS[fmt]}: file non leggibile ({e})") from e
    return _pattern(cuts, name or FORMATS[fmt], {"format": fmt, **info})


def swap_planes(p: Pattern) -> Pattern:
    """Feed polarised along y: the φ = 90° cut is the E-plane."""
    return Pattern(p.theta_deg, p.H, p.E, p.name, dict(p.meta))


def width_at(p: Pattern, level_db: float = -10.0) -> tuple[float | None, float | None]:
    """Full width (°) at `level_db` of the E and H planes."""
    out = []
    for d in p.db():
        k = np.nonzero(d <= level_db)[0]
        out.append(None if not k.size else 2 * float(np.interp(level_db, [d[k[0]], d[k[0] - 1]],
                                                                [p.theta_deg[k[0]], p.theta_deg[k[0] - 1]]))
                   if k[0] > 0 else None)
    return out[0], out[1]
