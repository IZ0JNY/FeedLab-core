"""The charts shown on a page, in one colour PDF (mm-FeedLab, build 0.9.6, Ivan 10/12/2026: «sotto, esporta simulazioni
in pdf, a colori»). The page collects its plotly figures while it draws them (start / collect / note); `pdf_bytes`
redraws each one with matplotlib, one figure per A4 landscape page: no browser or kaleido needed on the PC.

Only what the result charts use is converted: lines and markers (Scatter, also on a second y axis), polar lines
(Scatterpolar), axis titles and ranges, legends. Colours: the trace's own, otherwise Streamlit's palette, the one
seen on screen.
"""
from __future__ import annotations

import io
import math
import re
import time

_FIGS: list = []
_NOTES: list = []

# Streamlit's categorical palette (theme="streamlit"): the colours of traces without one of their own
PALETTE = ["#0068c9", "#83c9ff", "#ff2b2b", "#ffabab", "#29b09d", "#7defa1", "#ff8700", "#ffd16a", "#6d3fc0",
           "#d5dae5"]
_DASH = {"dash": "--", "dot": ":", "dashdot": "-.", "longdash": (0, (8, 3)), "longdashdot": (0, (8, 3, 2, 3))}


def start() -> None:
    _FIGS.clear()
    _NOTES.clear()


def collect(title: str, fig) -> None:
    try:
        _FIGS.append((_plain(title), fig.to_plotly_json()))   # numpy arrays kept (to_dict encodes them)
    except Exception:                              # noqa: BLE001 - the PDF just misses that chart
        pass


def note(text: str) -> None:
    _NOTES.append(_plain(text))


def collected() -> int:
    return len(_FIGS)


def _plain(s) -> str:
    s = re.sub(r"<br\s*/?>", " · ", str(s or ""))
    s = re.sub(r"<[^>]+>", "", s)
    return s.replace("**", "").strip()


def _get(d: dict, *path, default=None):
    for p in path:
        if not isinstance(d, dict) or p not in d:
            return default
        d = d[p]
    return d


def _title(lay: dict, ax: str) -> str:
    t = _get(lay, ax, "title")
    return _plain(t.get("text") if isinstance(t, dict) else t)


def _style(tr: dict, i: int) -> dict:
    line = tr.get("line") or {}
    mk = tr.get("marker") or {}
    col = line.get("color") or (mk.get("color") if isinstance(mk.get("color"), str) else None) \
        or PALETTE[i % len(PALETTE)]
    mode = tr.get("mode") or "lines"
    st = {"color": col, "linewidth": max(0.8, float(line.get("width") or 2) * 0.75),
          "linestyle": _DASH.get(line.get("dash"), "-") if "lines" in mode else "none"}
    if "markers" in mode:
        st["marker"] = "o"
        st["markersize"] = max(2.5, float(mk.get("size") or 6) * 0.55)
    if tr.get("name") and tr.get("showlegend", True) is not False:
        st["label"] = _plain(tr["name"])
    return st


def _num(v):
    if isinstance(v, dict) and "bdata" in v:       # plotly 6 typed arrays: {"dtype": "f8", "bdata": base64}
        import base64
        import numpy as np
        v = np.frombuffer(base64.b64decode(v["bdata"]), dtype=np.dtype(v.get("dtype", "f8"))).ravel().tolist()
    try:
        return [float("nan") if x is None else float(x) for x in v]
    except (TypeError, ValueError):
        return None


def _draw(f, fig: dict, title: str) -> None:
    lay = fig.get("layout") or {}
    data = fig.get("data") or []
    polar = [t for t in data if t.get("type") == "scatterpolar"]
    if polar:
        ax = f.add_subplot(111, projection="polar")
        ang = _get(lay, "polar", "angularaxis") or {}
        ax.set_theta_offset(math.radians(float(ang.get("rotation") or 0)))
        ax.set_theta_direction(-1 if ang.get("direction") == "clockwise" else 1)
        for i, t in enumerate(polar):
            th, r = _num(t.get("theta") or []), _num(t.get("r") or [])
            if th and r:
                ax.plot([math.radians(x) for x in th], r, **_style(t, i))
        rr = _get(lay, "polar", "radialaxis", "range")
        if rr:
            ax.set_ylim(float(rr[0]), float(rr[1]))
        tv, tt = _get(lay, "polar", "radialaxis", "tickvals"), _get(lay, "polar", "radialaxis", "ticktext")
        if tv and tt and len(tv) == len(tt):        # the dB labels of the scale (polar_fig)
            ax.set_yticks([float(x) for x in tv])
            ax.set_yticklabels([str(x) for x in tt], fontsize=7)
        ax.set_rlabel_position(135)
    else:
        ax = f.add_subplot(111)
        ax2 = None
        for i, t in enumerate(data):
            if t.get("type", "scatter") not in ("scatter", "scattergl"):
                continue
            x, y = _num(t.get("x") or []), _num(t.get("y") or [])
            if not x or not y:
                continue
            tgt = ax
            if str(t.get("yaxis") or "y") == "y2":
                ax2 = ax2 or ax.twinx()
                tgt = ax2
            tgt.plot(x, y, **_style(t, i))
        for a, name in ((ax, "xaxis"), (ax, "yaxis"), (ax2, "yaxis2")):
            if a is None:
                continue
            rng = _get(lay, name, "range")
            setlim = a.set_xlim if name == "xaxis" else a.set_ylim
            if rng and None not in rng:
                setlim(float(rng[0]), float(rng[1]))
            if _get(lay, name, "type") == "log":
                (a.set_xscale if name == "xaxis" else a.set_yscale)("log")
            lab = _title(lay, name)
            if lab:
                (a.set_xlabel if name == "xaxis" else a.set_ylabel)(lab)
        ax.grid(True, color="#dddddd", linewidth=0.6)
        if ax2 is not None:
            h2, l2 = ax2.get_legend_handles_labels()
            h1, l1 = ax.get_legend_handles_labels()
            if l1 or l2:
                ax.legend(h1 + h2, l1 + l2, fontsize=7, loc="best")
            title_done = True
        else:
            title_done = False
        if not title_done and ax.get_legend_handles_labels()[1]:
            ax.legend(fontsize=7, loc="best")
    if polar and ax.get_legend_handles_labels()[1]:
        ax.legend(fontsize=7, loc="lower left", bbox_to_anchor=(1.02, 0.0))
    sub = _plain(_get(lay, "title", "text") or "")
    f.suptitle(title + (("\n" + sub) if sub and sub != title else ""), fontsize=12)


def pdf_bytes(head: str, lines: list | None = None, app: str = "mm-FeedLab") -> bytes:
    """All the collected charts in one PDF: a first page with head, the lines given and the notes, then one chart
    per page (A4 landscape)."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_pdf import PdfPages
    import matplotlib.pyplot as plt
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        f = plt.figure(figsize=(11.69, 8.27))
        f.text(0.06, 0.92, head, fontsize=18, weight="bold")
        f.text(0.06, 0.88, "%s · %s" % (app, time.strftime("%d/%m/%Y %H:%M")), fontsize=10, color="#555555")
        y = 0.82
        for ln in [_plain(x) for x in (lines or [])] + [""] + list(_NOTES):
            for part in _wrap(ln, 150):
                if y < 0.05:
                    break
                f.text(0.06, y, part, fontsize=9)
                y -= 0.028
        pdf.savefig(f)
        plt.close(f)
        for title, fig in _FIGS:
            f = plt.figure(figsize=(11.69, 8.27))
            try:
                _draw(f, fig, title)
            except Exception as e:                 # noqa: BLE001 - one chart that does not convert: said on its page
                f.clf()
                f.text(0.06, 0.5, "%s: %s" % (title, e), fontsize=10)
            f.subplots_adjust(left=0.08, right=0.86 if any(t.get("type") == "scatterpolar"
                                                         for t in fig.get("data") or []) else 0.95,
                              top=0.88, bottom=0.09)
            pdf.savefig(f)
            plt.close(f)
    return buf.getvalue()


def _wrap(s: str, n: int) -> list:
    out, cur = [], ""
    for w in s.split(" "):
        if len(cur) + len(w) + 1 > n and cur:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    return out + [cur]
