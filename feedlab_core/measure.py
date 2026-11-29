# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Measurements against simulation: S11 from a VNA (Touchstone .s1p/.s2p or CSV), feed radiation pattern
measured in the E and H planes, sun noise and cold sky / ground Y factor.

Everything here is plain numpy, without Streamlit: the tab is feedlab/app_measure.py.
Frequencies in GHz, angles in degrees, levels in dB, temperatures in K."""
from __future__ import annotations

import math
import re

import numpy as np

from . import efficiency, noise, reflector
from .patterns import Pattern

_UNITS = {"hz": 1e-9, "khz": 1e-6, "mhz": 1e-3, "ghz": 1.0}
RSTN_GHZ = (8.8, 15.4)
FLOOR_DB = -30.0                       # S11 differences are taken above this level                 # RSTN / Learmonth / San Vito solar radio flux, highest two frequencies


# ---------------------------------------------------------------- S11 files
def _numbers(line: str) -> list[float]:
    """Numbers of one data line: separators , ; tab or space; with ';' or tabs the comma is a decimal comma."""
    s = line.strip()
    if ";" in s or "\t" in s:
        s = s.replace(",", ".")
        parts = re.split(r"[;\t ]+", s)
    else:
        parts = re.split(r"[,\s]+", s)
    out = []
    for p in parts:
        if not p:
            continue
        try:
            out.append(float(p))
        except ValueError:
            return []
    return out


def parse_touchstone(text: str) -> dict:
    """S11 from a Touchstone file (.s1p, or the first S-parameter of a .s2p) or from a CSV with frequency and
    S11 in dB (frequency in Hz if > 1e6, otherwise GHz). Returns {"f_ghz", "s11_db", "s11" (complex or None)}."""
    unit, fmt, param, z0 = "ghz", "ma", "s", 50.0
    touch = False
    f, a, b = [], [], []
    for raw in text.splitlines():
        line = raw.split("!", 1)[0].strip()
        if not line or line.startswith("["):
            continue
        if line.startswith("#"):
            touch = True
            tok = line[1:].lower().split()
            for i, t in enumerate(tok):
                if t in _UNITS:
                    unit = t
                elif t in ("ma", "db", "ri"):
                    fmt = t
                elif t in ("s", "y", "z", "h", "g"):
                    param = t
                elif t == "r" and i + 1 < len(tok):
                    z0 = float(tok[i + 1])
            continue
        nums = _numbers(line)
        if len(nums) < 2:
            continue                     # header line of a CSV or a continuation we do not need
        f.append(nums[0])
        a.append(nums[1])
        b.append(nums[2] if len(nums) > 2 else float("nan"))
    if len(f) < 2:
        raise ValueError("file senza dati di S11 leggibili")
    f, a, b = np.array(f), np.array(a), np.array(b)
    if not touch:                        # CSV: frequency + S11 dB (third column ignored)
        scale = 1e-9 if np.nanmax(f) > 1e6 else 1.0
        db = a if np.nanmax(a) <= 1.0 else -np.abs(a)          # return loss written as a positive number
        return _sorted(f * scale, db, None)
    if param != "s":
        raise ValueError("il file non contiene parametri S")
    if fmt == "ri":
        g = a + 1j * b
    elif fmt == "ma":
        g = a * np.exp(1j * np.radians(b))
    else:
        g = 10 ** (a / 20) * np.exp(1j * np.radians(b))
    db = 20 * np.log10(np.abs(g) + 1e-15)
    return _sorted(f * _UNITS[unit], db, g)


def _sorted(f, db, g):
    i = np.argsort(f)
    return {"f_ghz": f[i], "s11_db": db[i], "s11": None if g is None else g[i]}


def correct_cable(s11_db, cable_loss_db: float):
    """S11 at the feed from S11 read through a cable/adapter of one-way loss L: the reflection crosses it twice,
    so the VNA sees it 2·L better than it is."""
    return np.minimum(np.asarray(s11_db, float) + 2 * cable_loss_db, 0.0)


def _band(f, db, f_c, level):
    """Frequencies where S11 < level around f_c (contiguous); None if f_c itself is not below the level."""
    i0 = int(np.argmin(np.abs(f - f_c)))
    if db[i0] >= level:
        return None
    lo = hi = i0
    while lo > 0 and db[lo - 1] < level:
        lo -= 1
    while hi < len(f) - 1 and db[hi + 1] < level:
        hi += 1
    return float(f[lo]), float(f[hi])


def s11_compare(f_m, db_m, f_s, db_s, f0: float) -> dict:
    """Measured vs simulated S11 on the common frequency range: RMS and mean difference, value at f0, minimum
    (resonance) and its frequency shift, band below −15 dB."""
    f_m, db_m, f_s, db_s = (np.asarray(x, float) for x in (f_m, db_m, f_s, db_s))
    lo, hi = max(f_m.min(), f_s.min()), min(f_m.max(), f_s.max())
    m = (f_m >= lo) & (f_m <= hi)
    if hi <= lo or m.sum() < 2:
        raise ValueError("misura e simulazione non hanno frequenze in comune")
    fm, dm = f_m[m], db_m[m]
    ds = np.interp(fm, f_s, db_s)
    diff = np.maximum(dm, FLOOR_DB) - np.maximum(ds, FLOOR_DB)       # below −30 dB the depth of a null is noise
    ms = (f_s >= lo) & (f_s <= hi)
    im, is_ = int(np.argmin(dm)), int(np.argmin(np.where(ms, db_s, np.inf)))
    out = {"f_lo": float(lo), "f_hi": float(hi), "n": int(m.sum()),
           "rms_db": float(np.sqrt(np.mean(diff ** 2))), "mean_db": float(np.mean(diff)),
           "max_db": float(np.max(np.abs(diff))),
           "meas_f0_db": float(np.interp(f0, fm, dm)) if lo <= f0 <= hi else None,
           "sim_f0_db": float(np.interp(f0, f_s, db_s)) if lo <= f0 <= hi else None,
           "meas_min_db": float(dm[im]), "meas_min_f": float(fm[im]),
           "sim_min_db": float(db_s[is_]), "sim_min_f": float(f_s[is_])}
    # a resonance only when both minima are inside the common range (not a curve still falling at its edge)
    fs_in = f_s[ms]
    inside = 0 < im < len(fm) - 1 and fs_in.min() < out["sim_min_f"] < fs_in.max()
    out["shift_mhz"] = 1000 * (out["meas_min_f"] - out["sim_min_f"]) if inside else None
    out["shift_pct"] = 100 * (out["meas_min_f"] - out["sim_min_f"]) / out["sim_min_f"] if inside else None
    for k, (f, d) in (("meas", (fm, dm)), ("sim", (f_s[ms], db_s[ms]))):
        out[f"{k}_bw15"] = _band(f, d, f0 if lo <= f0 <= hi else out[f"{k}_min_f"], -15.0)
    return out


def s11_verdict(c: dict) -> tuple[str, list[str]]:
    """'buono' / 'discreto' / 'scarso' and the likely causes (Italian, translated by the tab)."""
    causes = []
    sh = abs(c["shift_pct"]) if c["shift_pct"] is not None else 0.0
    if sh > 1.0:
        causes.append("risonanza spostata: diametri lavorati diversi dal disegno (una tromba più grande risuona più "
                      "in basso) o lunghezza dei tratti a gradini")
    if c["meas_min_db"] > c["sim_min_db"] + 6:
        causes.append("minimo meno profondo: transizione o flangia non perfetta, gradino o fessura alla giunzione "
                      "con la guida, piastrina λ/4 non adattata")
    if c["mean_db"] < -3:
        causes.append("misura molto migliore della simulazione: perdite nel cavo o nell'adattatore non corrette, "
                      "oppure calibrazione fatta prima del cavo")
    if c["max_db"] > 10 and sh <= 1.0:
        causes.append("ondulazioni: riflessioni da oggetti vicini alla bocca del feed o dal soffitto, oppure "
                      "connettore lento")
    lvl = "buono" if c["rms_db"] < 3 and sh < 0.5 else "discreto" if c["rms_db"] < 6 and sh < 1.5 else "scarso"
    return lvl, causes


# ---------------------------------------------------------------- radiation pattern
def parse_pattern(text: str, linear_power: bool = False) -> dict:
    """Measured pattern table: angle (°) and one or two level columns (E, H plane), in dB (dBm, dBFS, relative:
    only differences matter) or linear power. Returns {"theta": [...], "E": [...], "H": [...] or None}."""
    rows = [n for n in (_numbers(l.split("#", 1)[0]) for l in text.splitlines()) if len(n) >= 2]
    if len(rows) < 5:
        raise ValueError("servono almeno 5 righe angolo/livello")
    ncol = min(len(r) for r in rows)
    arr = np.array([r[:ncol] for r in rows], float)
    arr = arr[np.argsort(arr[:, 0])]
    cols = [arr[:, i] for i in range(1, min(ncol, 3))]
    if linear_power:
        cols = [10 * np.log10(np.maximum(c, 1e-30)) for c in cols]
    return {"theta": arr[:, 0], "E": cols[0], "H": cols[1] if len(cols) > 1 else None}


def _crossing(t, y, level, side):
    """Angle where y first falls to `level` going from the peak toward +θ (side=+1) or −θ (side=−1)."""
    ip = int(np.argmax(y))
    rng = range(ip, len(t) - 1) if side > 0 else range(ip, 0, -1)
    for i in rng:
        j = i + side
        if y[j] <= level:
            if y[i] == y[j]:
                return float(t[j])
            return float(t[i] + (level - y[i]) * (t[j] - t[i]) / (y[j] - y[i]))
    return None


def center_offset(theta, level_db) -> float:
    """Boresight error of the positioner: middle of the −3 dB points of the measured cut (0 if not found)."""
    t, y = np.asarray(theta, float), np.asarray(level_db, float) - np.max(level_db)
    a, b = _crossing(t, y, -3.0, -1), _crossing(t, y, -3.0, +1)
    return 0.5 * (a + b) if a is not None and b is not None else 0.0


def pattern_compare(theta_m, db_m, theta_s, db_s, psi0_deg: float, center: bool = True) -> dict:
    """One measured cut (−180…180°) against the simulated one of the same plane (0…180°, symmetric).
    Levels normalised to the peak. RMS difference inside the dish (|θ| ≤ ψ0), −10 dB width left/right
    (asymmetry), feed level at the rim of the dish."""
    t, y = np.asarray(theta_m, float), np.asarray(db_m, float)
    y = y - y.max()
    off = center_offset(t, y) if center else 0.0
    t = t - off
    ts, ys = np.asarray(theta_s, float), np.asarray(db_s, float)
    ys = ys - ys.max()
    sim = np.interp(np.abs(t), ts, ys)
    m = np.abs(t) <= psi0_deg
    d = (y - sim)[m]
    left, right = _crossing(t, y, -10.0, -1), _crossing(t, y, -10.0, +1)
    s10 = _crossing(ts, ys, -10.0, +1)
    rim = [float(np.interp(s * psi0_deg, t, y)) for s in (-1, 1) if t.min() <= s * psi0_deg <= t.max()]
    return {"offset_deg": float(off), "theta": t, "db": y, "sim_db": sim,
            "rms_db": float(np.sqrt(np.mean(d ** 2))) if d.size else None,
            "max_db": float(np.max(np.abs(d))) if d.size else None,
            "w10_left": None if left is None else -left, "w10_right": right,
            "w10_meas": None if left is None or right is None else right - left,
            "w10_sim": None if s10 is None else 2 * s10,
            "asym_deg": None if left is None or right is None else right + left,
            "rim_meas_db": float(np.mean(rim)) if rim else None,
            "rim_sim_db": float(np.interp(psi0_deg, ts, ys)),
            "rim_lr_db": rim[1] - rim[0] if len(rim) == 2 else None}


def measured_pattern(cut_e: dict, cut_h: dict, sim: Pattern) -> Pattern:
    """Amplitude-only Pattern (0…180°) from the measured E and H cuts (average of the two sides), with the
    simulated levels where the measurement does not reach. Phase is not measured: phase efficiency = 1."""
    t = sim.theta_deg
    se, sh = sim.db()
    out = []
    for c, s in ((cut_e, se), (cut_h, sh)):
        th, y = c["theta"], c["db"]
        lim = min(-th.min(), th.max())
        a = 0.5 * (np.interp(t, th, y, left=np.nan, right=np.nan) + np.interp(-t, th, y, left=np.nan, right=np.nan))
        a = np.where(t <= lim, a, s)
        a = np.where(np.isnan(a), s, a)
        out.append(10 ** (a / 20))
    return Pattern(t, out[0], out[1], "misura")


def amplitude_efficiency(p: Pattern, fD: float, blk: float = 0.0) -> float:
    """Spillover × illumination × polarisation × blockage: what a measured amplitude pattern can tell."""
    e = efficiency.dish_efficiency(p, fD, blk)
    return e.spillover * e.illumination * e.polarization * e.blockage


def pattern_verdict(c: dict) -> tuple[str, list[str]]:
    causes = []
    if c["asym_deg"] is not None and abs(c["asym_deg"]) > 4:
        causes.append("lobo asimmetrico: feed inclinato, supporti o cavi davanti alla bocca, riflessioni nel campo "
                      "di misura")
    if c["w10_meas"] and c["w10_sim"] and c["w10_meas"] > 1.15 * c["w10_sim"]:
        causes.append("lobo più largo della simulazione: distanza di misura troppo corta (campo vicino) o apertura "
                      "lavorata più piccola")
    if c["w10_meas"] and c["w10_sim"] and c["w10_meas"] < 0.85 * c["w10_sim"]:
        causes.append("lobo più stretto della simulazione: apertura più grande o modo TM11 diverso dal previsto")
    if c["rim_meas_db"] is not None and abs(c["rim_meas_db"] - c["rim_sim_db"]) > 3:
        causes.append("livello al bordo diverso: cambia lo spillover, verifica la distanza focale e la quota "
                      "del centro di fase")
    r = c["rms_db"] if c["rms_db"] is not None else 99
    lvl = "buono" if r < 1.5 else "discreto" if r < 3 else "scarso"
    return lvl, causes


def far_field_distance_m(D_mm: float, f_ghz: float) -> float:
    """Fraunhofer distance 2D²/λ of an antenna of largest size D (the bigger of the two horns)."""
    lam = 299.792458 / f_ghz
    return 2 * D_mm ** 2 / lam / 1000


# ---------------------------------------------------------------- sun and cold sky
def sun_flux_at(f_ghz: float, s_88: float, s_154: float) -> float:
    """Sun flux (SFU) at f from the RSTN values at 8.8 and 15.4 GHz, power law in frequency (log-log)."""
    a = math.log(s_154 / s_88) / math.log(RSTN_GHZ[1] / RSTN_GHZ[0])
    return s_88 * (f_ghz / RSTN_GHZ[0]) ** a


def t_ant_from_cold_ground(y_db: float, t_rx: float, t_ground: float = 290.0) -> float:
    """Antenna temperature on the cold sky from Y = P(ground or absorber) / P(cold sky)."""
    return (t_ground + t_rx) / 10 ** (y_db / 10) - t_rx


def cold_ground_y_db(t_ant: float, t_rx: float, t_ground: float = 290.0) -> float:
    return 10 * math.log10((t_ground + t_rx) / (t_ant + t_rx))


def eta_from_sun(y_db: float, flux_sfu: float, D_m: float, t_sys: float, hpbw_deg: float,
                 sun_diam_deg: float = 0.54) -> float:
    """Aperture efficiency from the measured sun noise (inverse of noise.sun_noise_expected_db)."""
    dT = t_sys * (10 ** (y_db / 10) - 1) * noise.beam_fill_factor(sun_diam_deg, hpbw_deg)
    return dT * 2 * noise.K_B / (flux_sfu * 1e-22 * math.pi * D_m ** 2 / 4)


def noise_verdict(d_sun_db: float | None, d_tant: float | None) -> tuple[str, list[str]]:
    causes = []
    if d_sun_db is not None and d_sun_db < -1.0:
        causes.append("sun noise più basso dell'atteso: feed fuori fuoco (centro di fase), puntamento, perdite di "
                      "superficie (rms) o della linea, NF del preamplificatore peggiore del dichiarato")
    if d_sun_db is not None and d_sun_db > 1.0:
        causes.append("sun noise più alto dell'atteso: flusso solare sottostimato (attività), oppure NF migliore "
                      "del valore inserito")
    if d_tant is not None and d_tant > 15:
        causes.append("T antenna più alta dell'atteso: spillover verso il terreno, perdite prima del preamplificatore, "
                      "ostacoli caldi vicini (alberi, case) o umidità")
    if d_tant is not None and d_tant < -15:
        causes.append("T antenna più bassa dell'atteso: NF reale migliore del valore inserito o terreno più freddo "
                      "di 290 K")
    worst = max(abs(d_sun_db or 0) / 1.0, abs(d_tant or 0) / 15)
    return ("buono" if worst < 0.5 else "discreto" if worst < 1 else "scarso"), causes
