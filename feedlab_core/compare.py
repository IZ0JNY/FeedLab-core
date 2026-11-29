# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Side-by-side comparison of FeedLab project files (.feedlab.json).

Nothing is recomputed: the project file already holds what FeedLab computed (gain, G/T, efficiency and its
factors, edge taper, T antenna, S11, phase centre, E/H pattern and, when present, the S11 sweep). So projects
made with other FeedLab versions, at other f/D or on another PC can be put next to each other.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import project as _project

# (key in results, label, unit, scale, format, better: +1 higher is better, -1 lower is better, 0 neutral)
ROWS = [
    ("gain_dbi", "Guadagno", "dBi", 1.0, "{:.2f}", +1),
    ("g_over_t", "G/T", "dB/K", 1.0, "{:.2f}", +1),
    ("eta", "Efficienza d'apertura", "%", 100.0, "{:.1f}", +1),
    ("spill", "Spillover", "%", 100.0, "{:.1f}", +1),
    ("illum", "Illuminazione", "%", 100.0, "{:.1f}", +1),
    ("phase", "Fase", "%", 100.0, "{:.1f}", +1),
    ("pol", "Cross-pol", "%", 100.0, "{:.1f}", +1),
    ("block", "Blocking", "%", 100.0, "{:.1f}", +1),
    ("edge_taper_db", "Livello al bordo", "dB", 1.0, "{:.1f}", 0),
    ("t_ant_K", "T antenna", "K", 1.0, "{:.1f}", -1),
    ("s11_db", "S11 a f0", "dB", 1.0, "{:.1f}", -1),
    ("phase_center_mm", "Centro di fase", "mm", 1.0, "{:.1f}", 0),
    ("ohmic_db", "Perdite ohmiche", "dB", 1.0, "{:.3f}", -1),
]


@dataclass
class Entry:
    name: str                            # short label shown in legends and table headers
    data: dict                           # the whole project dictionary
    inputs: dict = field(default_factory=dict)
    results: dict = field(default_factory=dict)

    @property
    def f_ghz(self) -> float | None:
        return self.inputs.get("f_ghz")

    @property
    def dish(self) -> dict:
        return self.inputs.get("dish") or {}


def _short_name(file_name: str) -> str:
    n = file_name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    for ext in (".feedlab.json", ".json"):
        if n.lower().endswith(ext):
            return n[: -len(ext)]
    return n


def entry(data: dict | str | bytes, name: str = "") -> Entry:
    """Entry from a project dictionary or the text of a project file (ValueError if it is not one)."""
    p = _project.load(data) if isinstance(data, (str, bytes)) else data
    if p.get("format") != _project.FORMAT:
        raise ValueError("non è un file di progetto FeedLab")
    i = p.get("inputs") or {}
    if not name:
        f = i.get("f_ghz")
        name = f"{i.get('feed_name') or i.get('feed_kind') or '?'} {f:g} GHz" if f else str(i.get("feed_name") or "?")
    return Entry(_short_name(name), p, i, p.get("results") or {})


def unique_names(entries: list[Entry]) -> list[Entry]:
    """Same name twice (e.g. the same file loaded twice): append #2, #3…"""
    seen: dict[str, int] = {}
    for e in entries:
        n = seen.get(e.name, 0) + 1
        seen[e.name] = n
        if n > 1:
            e.name = f"{e.name} #{n}"
    return entries


def _num(v):
    try:
        v = float(v)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def table(entries: list[Entry]) -> tuple[list[str], list[list[str]], list[list[int]]]:
    """(header, rows, marks): one column per project. marks[r][c] = 1 best, -1 worst, 0 otherwise
    (only on rows where higher / lower is better and the values differ)."""
    head = ["", ""] + [e.name for e in entries]
    rows: list[list[str]] = []
    marks: list[list[int]] = []

    def info(label, values):
        rows.append([label, ""] + values)
        marks.append([0] * len(entries))

    info("Feed", [str(e.inputs.get("feed_name") or e.inputs.get("feed_kind") or "–") for e in entries])
    info("Frequenza (GHz)", [f"{e.f_ghz:g}" if e.f_ghz else "–" for e in entries])
    info("Parabola", [f"{'offset' if e.dish.get('kind') == 'offset' else 'prime focus'} · D {e.dish.get('D_mm', 0):.0f} mm · "
                      f"f/D {e.dish.get('fD', 0):.3f}" if e.dish else "–" for e in entries])
    info("Materiale", [str(e.inputs.get("material") or "–") for e in entries])
    info("Fonte dei risultati", [str(e.results.get("source") or "FeedLab") for e in entries])
    for key, label, unit, scale, fmt, better in ROWS:
        vals = [_num(e.results.get(key)) for e in entries]
        if all(v is None for v in vals):
            continue
        rows.append([label, unit] + [fmt.format(v * scale) if v is not None else "–" for v in vals])
        m = [0] * len(entries)
        vals = [float(fmt.format(v * scale)) if v is not None else None for v in vals]   # as shown in the table
        nums = [v for v in vals if v is not None]
        if better and len(nums) > 1 and max(nums) - min(nums) > 1e-9:
            hi, lo = max(nums), min(nums)
            for c, v in enumerate(vals):
                if v is None:
                    continue
                if v == (hi if better > 0 else lo):
                    m[c] = 1
                elif v == (lo if better > 0 else hi):
                    m[c] = -1
        marks.append(m)
    return head, rows, marks


def deltas(entries: list[Entry]) -> list[str]:
    """Plain-language differences of every project against the first one (gain, G/T, efficiency, S11)."""
    if len(entries) < 2:
        return []
    from .i18n import tr
    ref = entries[0]
    out = []
    for e in entries[1:]:
        parts = []
        for key, label, unit, scale in (("gain_dbi", "guadagno", "dB", 1.0), ("g_over_t", "G/T", "dB", 1.0),
                                         ("eta", "efficienza", "punti %", 100.0), ("s11_db", "S11", "dB", 1.0)):
            a, b = _num(ref.results.get(key)), _num(e.results.get(key))
            if a is not None and b is not None:
                parts.append(f"{tr(label)} {(b - a) * scale:+.2f} {tr(unit)}")
        if parts:
            out.append(f"{e.name} vs {ref.name}: " + ", ".join(parts))
    return out


def pattern(e: Entry):
    """(theta_deg, E_db, H_db) from the project file, or None."""
    p = e.results.get("pattern") or {}
    th, E, H = p.get("theta_deg"), p.get("E_db"), p.get("H_db")
    if not th or not E or not H:
        return None
    return (np.asarray(th, float), np.asarray([v if v is not None else -120 for v in E], float),
            np.asarray([v if v is not None else -120 for v in H], float))


def s11_curve(e: Entry):
    """(f_ghz, s11_db) of the stored sweep, or None."""
    s = e.data.get("s11_sweep") or {}
    f, d = s.get("f_ghz"), s.get("s11_db")
    if not f or not d or len(f) != len(d):
        return None
    return np.asarray(f, float), np.asarray([v if v is not None else np.nan for v in d], float)


def efficiency_factors(e: Entry) -> dict[str, float]:
    """The efficiency factors in %, for the stacked comparison chart."""
    out = {}
    for key, label in (("spill", "Spillover"), ("illum", "Illuminazione"), ("phase", "Fase"),
                       ("pol", "Cross-pol"), ("block", "Blocking")):
        v = _num(e.results.get(key))
        if v is not None:
            out[label] = 100.0 * v
    return out


def csv_text(entries: list[Entry]) -> str:
    head, rows, _ = table(entries)
    def q(s):
        s = str(s)
        return '"' + s.replace('"', '""') + '"' if any(c in s for c in ',;"\n') else s
    lines = [";".join(q(h) for h in ["", "unit"] + head[2:])]
    lines += [";".join(q(c) for c in r) for r in rows]
    return "\n".join(lines) + "\n"
