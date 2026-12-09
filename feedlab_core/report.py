# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Project outputs of FeedLab: PDF documents (simulations, feed, dish, plate, feed + plate, data table, openEMS,
complete report) built from the project dictionary (feedlab_core.project), plus CSV and ZIP."""
from __future__ import annotations

import csv
import io
import math
import zipfile
from pathlib import Path

import numpy as np

from . import product
from .geometry import short_title

A4 = (8.27, 11.69)


def _tr(s):
    from . import i18n
    return i18n.tr(s)


def _fig():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt.figure(figsize=A4, dpi=100)


def _header(fig, proj, title):
    i = proj["inputs"]
    fig.text(0.06, 0.965, (proj.get("app") or product.NAME) + " — " + _tr(title), fontsize=13, weight="bold")
    fig.text(0.06, 0.945, f"{short_title(i.get('feed_name', ''), i.get('f_ghz'))} · "
             f"{_tr('parabola')} {i['dish']['kind']} D {i['dish']['D_mm']:.0f} mm f/D {i['dish']['fD']:.3f} · "
             f"{_tr(i.get('material') or '')}", fontsize=8, color="0.3")
    fig.text(0.06, 0.02, f"{proj.get('app') or product.NAME} {proj.get('app_version', '')} · {proj.get('created_utc', '')} UTC · © Ivan De Cesaris IZ0JNY",
             fontsize=6.5, color="0.45")
    _by = _designer(proj)
    if _by:                                  # «Progettato da»: who made the project (feedlab_core.author)
        fig.text(0.94, 0.02, f"{_tr('Progettato da')}: {_by}", ha="right", fontsize=7, color="0.15")


def _designer(proj) -> str:
    """Name and callsign stored in the project («designer»), else the user's own (settings); "" when none."""
    from . import author
    return author.project_designer(proj) or author.designed_by()


def _table(ax, rows, col_w=(0.55, 0.45), fs=8):
    ax.axis("off")
    if not rows:
        return
    t = ax.table(cellText=[[_tr(str(r[0]))] + list(r[1:]) for r in rows], colWidths=list(col_w), loc="upper left",
                 cellLoc="left")
    t.auto_set_font_size(False)
    t.set_fontsize(fs)
    t.scale(1, 1.25)
    for (r, c), cell in t.get_celld().items():
        n = cell.get_text().get_text().count("\n") + 1      # wrapped cell (long scheme names): taller row
        if n > 1:
            for cc in range(len(col_w)):
                t[r, cc].set_height(t[r, cc].get_height() * n)
        cell.set_edgecolor("0.85")
        if c == 0:
            cell.set_facecolor("#f3f5f8")


def _fmt(v, nd=3):
    if v is None:
        return "—"
    if isinstance(v, bool):
        return _tr("sì") if v else _tr("no")
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    if isinstance(v, (list, tuple)):
        return ", ".join(_fmt(x, nd) for x in v)
    if isinstance(v, dict):
        return "; ".join(f"{k}={_fmt(x, nd)}" for k, x in v.items() if x is not None)
    return str(v)


def results_rows(proj):
    r = proj.get("results") or {}
    sc = proj["inputs"].get("scenario") or {}
    ts = r.get("tsys") or {}
    rows = [("Guadagno della parabola (dBi)", _fmt(r.get("gain_dbi"), 2)), ("G/T (dB/K)", _fmt(r.get("g_over_t"), 2)),
            ("Efficienza totale (%)", _fmt(100 * r["eta"], 1) if r.get("eta") is not None else "—"),
            ("Spillover (%)", _fmt(100 * r["spill"], 1) if r.get("spill") is not None else "—"),
            ("Illuminazione (%)", _fmt(100 * r["illum"], 1) if r.get("illum") is not None else "—"),
            ("Fase (%)", _fmt(100 * r["phase"], 2) if r.get("phase") is not None else "—"),
            ("Polarizzazione (%)", _fmt(100 * r["pol"], 2) if r.get("pol") is not None else "—"),
            ("Taper al bordo (dB)", _fmt(r.get("edge_taper_db"), 1)), ("S11 a f0 (dB)", _fmt(r.get("s11_db"), 1)),
            ("Centro di fase (mm, + davanti all'apertura)", _fmt(r.get("phase_center_mm"), 2)),
            ("Perdite ohmiche del feed (dB)", _fmt(r.get("ohmic_db"), 3)),
            ("Temperatura d'antenna (K)", _fmt(r.get("t_ant_K"), 1)), ("Tsys (K)", _fmt(ts.get("sys"), 1)),
            ("Elevazione (°)", _fmt(sc.get("elev_deg"), 0)), ("NF del preamplificatore (dB)", _fmt(sc.get("nf_db"), 2)),
            ("Perdite feed → LNA (dB)", _fmt(sc.get("line_loss_db"), 2)), ("Superficie RMS (mm)", _fmt(sc.get("rms_mm"), 2)),
            ("Attenuazione allo zenit (dB)", _fmt(sc.get("zenith_db"), 2))]
    return rows


def _sim_pages(pdf, proj):
    """Fast-simulation pages: results, S11 over the band, E/H pattern with the dish edge."""
    from . import reflector
    fig = _fig()
    _header(fig, proj, "Simulazioni veloci (mode matching)")
    _table(fig.add_axes([0.06, 0.52, 0.88, 0.40]), results_rows(proj))
    sw = proj.get("s11_sweep")
    ax = fig.add_axes([0.10, 0.08, 0.38, 0.30])
    if sw:
        ax.plot(sw["f_ghz"], sw["s11_db"], lw=1.6)
        ax.axhline(-20, ls=":", color="0.5")
        ax.set_xlabel("GHz"); ax.set_ylabel("S11 (dB)"); ax.set_title(_tr("Adattamento S11"), fontsize=9)
        ax.grid(alpha=0.3)
    else:
        ax.axis("off")
    pat = (proj.get("results") or {}).get("pattern")
    ax = fig.add_axes([0.58, 0.08, 0.38, 0.30])
    if pat:
        ax.plot(pat["theta_deg"], pat["E_db"], label=_tr("piano E"))
        ax.plot(pat["theta_deg"], pat["H_db"], label=_tr("piano H"), ls="--")
        edge = reflector.half_angle_from_fD(proj["inputs"]["dish"]["fD"])
        ax.axvline(edge, color="r", ls=":", lw=1)
        ax.text(edge + 1, -3, _tr("bordo"), color="r", fontsize=7)
        ax.set_xlim(0, 120); ax.set_ylim(-40, 1); ax.grid(alpha=0.3)
        ax.set_xlabel("θ (°)"); ax.set_ylabel("dB"); ax.set_title(_tr("Lobo del feed"), fontsize=9); ax.legend(fontsize=7)
    else:
        ax.axis("off")
    pdf.savefig(fig)


def _dish_pages(pdf, proj):
    from . import reflector
    i = proj["inputs"]
    d = i["dish"]
    r = proj.get("results") or {}
    fig = _fig()
    _header(fig, proj, "Parabola")
    half = reflector.half_angle_from_fD(d["fD"])
    rows = [("Tipo", "offset" if d["kind"] == "offset" else "prime focus"), ("Diametro (mm)", _fmt(d["D_mm"], 0)),
            ("f/D (equivalente per offset)", _fmt(d["fD"], 3)), ("Focale (mm)", _fmt(d.get("f_mm"), 1)),
            ("Angolo di apertura visto dal feed (°)", _fmt(2 * half, 1)),
            ("f/D di progetto del feed", _fmt(i.get("fd_design_used"), 3)),
            ("Illuminazione", _fmt(i.get("ill_mode"))), ("Taper al bordo scelto (dB)", _fmt(i.get("ill_taper"), 1)),
            ("Note", (d.get("note") or "")[:110])]
    _table(fig.add_axes([0.06, 0.60, 0.88, 0.32]), rows, (0.42, 0.58))
    ax = fig.add_axes([0.36, 0.12, 0.56, 0.38])
    parts = [("spill", "Spillover"), ("illum", "Illuminazione"), ("phase", "Fase"), ("pol", "Polarizzazione")]
    vals = [100 * (r.get(k) or 0) for k, _ in parts] + [100 * (r.get("eta") or 0)]
    labs = [_tr(l) for _, l in parts] + [_tr("Totale (con superficie e perdite)")]
    ax.barh(labs, vals, color=["#4c78a8"] * 4 + ["#f58518"])
    for y, v in enumerate(vals):
        ax.text(v + 0.5, y, f"{v:.1f} %", va="center", fontsize=8)
    ax.set_xlim(0, 110); ax.invert_yaxis(); ax.set_title(_tr("Efficienza della parabola con questo feed"), fontsize=9)
    ax.grid(axis="x", alpha=0.3)
    pdf.savefig(fig)


def _rows_flat(d, prefix=""):
    rows = []
    for k, v in (d or {}).items():
        if isinstance(v, dict):
            rows += _rows_flat(v, f"{prefix}{k}.")
        elif isinstance(v, list) and len(v) > 8:
            continue
        else:
            rows.append((f"{prefix}{k}", _fmt(v, 4) if isinstance(v, float) else _fmt(v)))
    return rows


def data_rows(proj):
    """Every value of the project as (name, value) rows: inputs, feed dimensions, plate, results."""
    rows = [("— " + _tr("Dati inseriti") + " —", "")]
    inp = {k: v for k, v in proj["inputs"].items() if k not in ("mount_ui",)}
    rows += _rows_flat(inp)
    rows += [("— " + _tr("Quote del feed (mm, °)") + " —", "")] + _rows_flat(proj.get("geometry", {}).get("params"))
    g = proj.get("geometry", {})
    rows += [("length_mm", _fmt(g.get("length_mm"), 3)), ("aperture_diam_mm", _fmt(g.get("aperture_diam_mm"), 3)),
             ("outer_diam_mm", _fmt(g.get("outer_diam_mm"), 3))]
    if proj.get("plate"):
        rows += [("— " + _tr("Piastrina λ/4") + " —", "")] + _rows_flat(proj["plate"])
    rows += [("— " + _tr("Risultati (simulatore veloce)") + " —", "")] + _rows_flat(
        {k: v for k, v in (proj.get("results") or {}).items() if k != "pattern"})
    for n, o in enumerate(proj.get("openems") or []):
        rows += [("— " + _SOLVER_NAME.get(o.get("solver") or "openems", "openEMS") + " " + str(o.get("label") or n + 1)
                  + " —", "")] + _rows_flat({k: v for k, v in o.items() if k not in ("dir", "label")})
    return rows


def _data_pages(pdf, proj):
    rows = data_rows(proj)
    per = 46
    for k in range(0, len(rows), per):
        fig = _fig()
        _header(fig, proj, "Tabella di tutte le quote e i dati del progetto")
        _table(fig.add_axes([0.06, 0.05, 0.88, 0.87]), rows[k:k + per], (0.45, 0.55), fs=7)
        pdf.savefig(fig)


_SOLVER_NAME = {"openems": "openEMS", "palace": "Palace"}
_SOLVER_LONG = {"openems": "T-Solver · openEMS (nel tempo)", "palace": "F-Solver · Palace (in frequenza)"}


def _fw_title(runs) -> str:
    """«Simulazioni openEMS» (the free programs, and PRO without Palace runs) or «Simulazioni full-wave: openEMS e
    Palace» (FeedLab PRO 0.9: Palace in the project report, Ivan 9/12/2026)."""
    return ("Simulazioni full-wave: openEMS e Palace" if any((o.get("solver") or "openems") == "palace" for o in runs)
            else "Simulazioni openEMS")


def _openems_pages(pdf, proj):
    from . import deep_analysis
    runs = proj.get("openems") or []
    if not runs:
        fig = _fig()
        _header(fig, proj, "Simulazioni openEMS")
        fig.text(0.06, 0.85, _tr("Nessuna simulazione openEMS completata per questo feed e questa banda."), fontsize=10)
        pdf.savefig(fig)
        return
    title = _fw_title(runs)
    for o in runs:
        sol = o.get("solver") or "openems"
        fig = _fig()
        _header(fig, proj, title)
        fig.text(0.06, 0.915, str(o.get("label") or ""), fontsize=10, weight="bold")
        if title != "Simulazioni openEMS":
            fig.text(0.94, 0.915, _tr(_SOLVER_LONG[sol]), fontsize=8.5, ha="right",
                     color="#ff7f0e" if sol == "palace" else "#1f77b4")
        rows = [("Guadagno della parabola (dBi)", _fmt(o.get("gain_dbi"), 2)), ("G/T (dB/K)", _fmt(o.get("g_over_t"), 2)),
                ("Efficienza totale (%)", _fmt(100 * o["eta"], 1) if o.get("eta") is not None else "—"),
                ("Centro di fase (mm, + davanti all'apertura)", _fmt(o.get("phase_center_mm"), 2)),
                ("Fascio a −3 dB (°)", _fmt(o.get("hpbw_deg"), 3)), ("Tsys (K)", _fmt(o.get("t_sys"), 1)),
                (("Maglia", _tr(o.get("quality") or "—")) if sol == "palace" else
                 ("Celle per λ", _fmt(o.get("cells_per_lambda")))), ("S11 a f0 (dB)", _fmt((o.get("s11") or {}).get("s11_f0_db") if isinstance(o.get("s11"), dict)
                                         else o.get("s11"), 2))]
        _table(fig.add_axes([0.06, 0.58, 0.88, 0.32]), rows, (0.45, 0.55))
        try:
            r = deep_analysis.load(Path(o["dir"]) / "results.json")
            ax = fig.add_axes([0.10, 0.10, 0.38, 0.36])
            ax.plot(r.freq_ghz, r.s11_db); ax.set_xlabel("GHz"); ax.set_ylabel("S11 (dB)"); ax.grid(alpha=0.3)
            ax.set_title(_tr("Adattamento S11"), fontsize=9)
            ff = r.ff_at(r.f0).pattern()
            ax = fig.add_axes([0.58, 0.10, 0.38, 0.36])
            for arr, lab, ls in ((ff.E, _tr("piano E"), "-"), (ff.H, _tr("piano H"), "--")):
                ax.plot(ff.theta_deg, 20 * np.log10(np.abs(arr) / np.max(np.abs(arr)) + 1e-12), ls=ls, label=lab)
            ax.set_xlim(0, 120); ax.set_ylim(-40, 1); ax.grid(alpha=0.3); ax.legend(fontsize=7)
            ax.set_title(_tr("Lobo del feed ({s})").format(s=_SOLVER_NAME[sol]), fontsize=9)
        except Exception:
            pass
        pdf.savefig(fig)
    _solver_compare_page(pdf, proj, runs)


def _solver_compare_page(pdf, proj, runs) -> None:
    """openEMS and Palace on the same feed (the newest run of each): the dish figures side by side with the
    difference, S11 and the E/H-plane patterns overlaid. Only when both solvers have a finished run."""
    from . import deep_analysis
    oe = [o for o in runs if (o.get("solver") or "openems") == "openems" and not o.get("error")]
    pa = [o for o in runs if o.get("solver") == "palace" and not o.get("error")]
    if not oe or not pa:
        return
    a, b = oe[0], pa[0]
    fig = _fig()
    _header(fig, proj, "openEMS e Palace a confronto")
    fig.text(0.06, 0.915, "openEMS: %s   ·   Palace: %s" % (a.get("label") or "", b.get("label") or ""), fontsize=8.5)

    def d(k, sc=1.0, nd=2):
        x, y = a.get(k), b.get(k)
        if x is None or y is None:
            return (_fmt(x, nd), _fmt(y, nd), "—")
        return (_fmt(sc * x, nd), _fmt(sc * y, nd), "%+.*f" % (nd, sc * (y - x)))
    items = [("Guadagno della parabola (dBi)", "gain_dbi", 1.0, 2), ("G/T (dB/K)", "g_over_t", 1.0, 2),
             ("Efficienza totale (%)", "eta", 100.0, 1), ("Centro di fase (mm, + davanti all'apertura)", "phase_center_mm", 1.0, 2),
             ("Fascio a −3 dB (°)", "hpbw_deg", 1.0, 2), ("Tsys (K)", "t_sys", 1.0, 1)]
    rows = [(_tr("Grandezza"), "openEMS", "Palace", _tr("Differenza"))]
    rows += [(n,) + d(k, sc, nd) for n, k, sc, nd in items]
    s11 = [(o.get("s11") or {}).get("s11_f0_db") if isinstance(o.get("s11"), dict) else o.get("s11") for o in (a, b)]
    if None not in s11:
        rows.append(("S11 a f0 (dB)", _fmt(s11[0], 2), _fmt(s11[1], 2), "%+.2f" % (s11[1] - s11[0])))
    _table(fig.add_axes([0.06, 0.60, 0.88, 0.30]), rows, (0.43, 0.19, 0.19, 0.19))
    try:
        ra = deep_analysis.load(Path(a["dir"]) / "results.json")
        rb = deep_analysis.load(Path(b["dir"]) / "results.json")
        ax = fig.add_axes([0.10, 0.10, 0.38, 0.40])
        ax.plot(ra.freq_ghz, ra.s11_db, label="openEMS", color="#1f77b4")
        ax.plot(rb.freq_ghz, rb.s11_db, "o--" if len(rb.freq_ghz) < 15 else "--", label="Palace", color="#ff7f0e", ms=3)
        ax.set_xlabel("GHz"); ax.set_ylabel("S11 (dB)"); ax.grid(alpha=0.3); ax.legend(fontsize=7)
        ax.set_title(_tr("Adattamento S11"), fontsize=9)
        ax = fig.add_axes([0.58, 0.10, 0.38, 0.40])
        for r, lab, col in ((ra, "openEMS", "#1f77b4"), (rb, "Palace", "#ff7f0e")):
            ff = r.ff_at(rb.f0).pattern()
            for arr, pl, ls in ((ff.E, _tr("piano E"), "-"), (ff.H, _tr("piano H"), "--")):
                ax.plot(ff.theta_deg, 20 * np.log10(np.abs(arr) / np.max(np.abs(arr)) + 1e-12), ls=ls, color=col,
                        label="%s %s" % (lab, pl))
        ax.set_xlim(0, 120); ax.set_ylim(-40, 1); ax.grid(alpha=0.3); ax.legend(fontsize=6.5)
        ax.set_title(_tr("Lobo del feed a {f:g} GHz").format(f=float(rb.f0)), fontsize=9)
    except Exception:
        pass
    pdf.savefig(fig)


def _round_flange(wg) -> bool:
    """True for the round MIL flanges (WR-22 and smaller, 47 GHz and up)."""
    from .flanges import FLANGES
    return bool(wg) and wg in FLANGES and FLANGES[wg].shape == "round"


def _assembly_pages(pdf, proj, S):
    from . import mounting
    fig = _fig()
    _header(fig, proj, "Feed + piastrina (montaggio)")
    import textwrap

    from . import flanges
    mu = S.get("mount_ui") or {}
    scheme = mu.get("scheme") or "none"
    system = mu.get("system") or "metric"
    wg = proj["inputs"].get("wr_wg")
    # screws named in the system chosen in the app (with UNC: 4-40 UNC, 3-48 UNC…), as in the Feed + plate tab:
    # the page showed «M2.5» for the plate screws with UNC chosen and «—» for the waveguide screws (check 1.0.4)
    g_screw = ""
    if scheme != "none" and wg in flanges.FLANGES:
        g_screw = (mu.get("thread") if mu.get("base_holes") == "tap" and mu.get("thread") else
                   mu.get("guide_screw") or flanges.screw_for(wg, system))
    p_screw = flanges.plate_screw_name(mu["plate_screw"], system) if mu.get("plate_screw") else ""
    title = "\n".join(textwrap.wrap(_tr(mounting.SCHEMES.get(scheme, ("—",))[0]), 62)) or "—"
    rows = [("Schema di montaggio", title),
            ("Guida d'onda, flangia rotonda" if _round_flange(wg) else "Guida d'onda rettangolare", _fmt(wg)),
            ("Viti della flangia", g_screw or "—"),
            ("Viti piastrina → feed", p_screw or "—"), ("Spessore della piastrina (mm)", _fmt((proj.get("plate") or {}).get("body_t"), 3)),
            ("Spessore della base del feed (mm)", _tr("— (fondo del cilindro pieno)")
             if proj["geometry"]["params"].get("base_merged") else
             _fmt(proj["geometry"]["params"].get("flange_thickness"), 3)),
            ("Lunghezza del feed (mm)", _fmt(proj["geometry"].get("length_mm"), 2))]
    _table(fig.add_axes([0.06, 0.66, 0.88, 0.26]), rows, (0.36, 0.64))
    try:
        sf = mounting.section_fig(scheme, _tr, g_screw, p_screw)
        buf = io.BytesIO()
        sf.savefig(buf, format="png", dpi=160)
        import matplotlib.image as mpimg
        buf.seek(0)
        ax = fig.add_axes([0.08, 0.08, 0.84, 0.55])
        ax.imshow(mpimg.imread(buf)); ax.axis("off")
    except Exception:
        pass
    pdf.savefig(fig)
    _production_page(pdf, proj, S)


def _production_page(pdf, proj, S):
    """«Ready for production» check of the Feed + plate assembly tab (computed there, for the current mounting)."""
    import textwrap
    pc = S.get("production_check")
    if not pc or pc.get("cfg") != S.get("mount_cfg"):
        return
    fig = _fig()
    _header(fig, proj, "Controllo: pronto per la produzione?")
    v = pc["verdict"]
    head = {"ok": ("PRONTO PER LA PRODUZIONE", "#2b8a3e"), "warn": ("SI PUÒ PRODURRE, CON AVVISI", "#e67700"),
            "fail": ("NON ANCORA PRONTO: PROBLEMI DA CORREGGERE", "#c92a2a")}[v]
    fig.text(0.06, 0.905, _tr(head[0]), fontsize=12, weight="bold", color=head[1])
    y = 0.87
    mark = {"ok": ("OK", "#2b8a3e"), "warn": ("!", "#e67700"), "fail": ("X", "#c92a2a")}
    for it in pc["items"]:
        if y < 0.08:
            break
        m, c = mark[it["status"]]
        fig.text(0.06, y, m, fontsize=9, weight="bold", color=c)
        fig.text(0.10, y, _tr(it["title"]), fontsize=9, weight="bold")
        y -= 0.018
        lines = [(f"{p}  ->  {_tr('Correzione')}: {f}", "#c92a2a" if lv == "fail" else "#e67700")
                 for lv, p, f in it["problems"]] + [(t, "0.25") for t in it["checked"]]
        for t, col in lines:
            for k, ln in enumerate(textwrap.wrap(t, 118)):
                fig.text(0.11 if k == 0 else 0.125, y, ("• " if k == 0 else "") + ln, fontsize=7, color=col)
                y -= 0.0145
        y -= 0.008
    fig.text(0.06, 0.045, "\n".join(textwrap.wrap(_tr(
        "Soglie: fori coassiali entro 0.01 mm · gioco nei fori passanti ≥ 0.05 mm · filetto ≥ 1 × d (sotto 0.6 × d si "
        "spana) · metallo ≥ 0.8 mm verso il bordo, ≥ 0.6 mm tra due fori, ≥ 0.8 mm verso la guida circolare e sotto i "
        "fori ciechi · lamatura < 70 % dello spessore della piastrina (a 24 GHz almeno 1 mm sotto la testa)."), 150)), fontsize=6.5, color="0.35")
    pdf.savefig(fig)


def _pages_pdf(proj, builders) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for b in builders:
            b(pdf)
    plt.close("all")
    return buf.getvalue()


def _merge(parts: list[bytes]) -> bytes:
    from pypdf import PdfWriter, PdfReader
    w = PdfWriter()
    for p in parts:
        if p:
            for page in PdfReader(io.BytesIO(p)).pages:
                w.add_page(page)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def _cover(pdf, proj):
    i = proj["inputs"]
    r = proj.get("results") or {}
    fig = _fig()
    fig.text(0.5, 0.80, proj.get("app") or product.NAME, ha="center", fontsize=30, weight="bold", color="#12324f")
    fig.text(0.5, 0.75, _tr("Report di progetto"), ha="center", fontsize=18)
    fig.text(0.5, 0.68, short_title(i.get("feed_name", ""), i.get("f_ghz")), ha="center", fontsize=14)
    fig.text(0.5, 0.645, f"{i.get('f_ghz', 0):.3f} GHz · {_tr(i.get('material') or '')}", ha="center", fontsize=11)
    d = i["dish"]
    fig.text(0.5, 0.61, f"{_tr('parabola')} {d['kind']} D {d['D_mm']:.0f} mm f/D {d['fD']:.3f}", ha="center", fontsize=11)
    if r.get("gain_dbi") is not None:
        fig.text(0.5, 0.54, f"G {r['gain_dbi']:.2f} dBi · G/T {r['g_over_t']:.2f} dB/K · η {100 * r['eta']:.1f} % · "
                 f"{_tr('taper al bordo')} {r['edge_taper_db']:.1f} dB", ha="center", fontsize=10)
    fig.text(0.5, 0.20, f"{proj.get('app') or product.NAME} {proj.get('app_version', '')} · {proj.get('created_utc', '')} UTC", ha="center", fontsize=9, color="0.4")
    fig.text(0.5, 0.17, "© Ivan De Cesaris IZ0JNY · GPL-3.0-or-later", ha="center", fontsize=9, color="0.4")
    if _designer(proj):
        fig.text(0.5, 0.48, f"{_tr('Progettato da')}: {_designer(proj)}", ha="center", fontsize=11, weight="bold")
    pdf.savefig(fig)


# ------------------------------------------------------------------ public builders
def sims_pdf(proj) -> bytes:
    return _pages_pdf(proj, [lambda p: _sim_pages(p, proj)])


def dish_pdf(proj) -> bytes:
    return _pages_pdf(proj, [lambda p: _dish_pages(p, proj)])


def data_pdf(proj) -> bytes:
    return _pages_pdf(proj, [lambda p: _data_pages(p, proj)])


def openems_pdf(proj) -> bytes:
    return _pages_pdf(proj, [lambda p: _openems_pages(p, proj)])


def assembly_pdf(proj, S) -> bytes:
    return _pages_pdf(proj, [lambda p: _assembly_pages(p, proj, S)])


def feed_pdf(proj, geo, work: Path) -> bytes:
    """Feed drawing: the PDF of the Drawing tab (the simulations are a separate document, sims_pdf)."""
    from . import drawing
    path = drawing.drawing_pdf(geo, work / "feed_drawing.pdf", proj["inputs"].get("material") or "", None)
    return Path(path).read_bytes()


def plate_pdf(S, proj, work: Path) -> bytes | None:
    from . import plate, project
    pl = project.plate_obj(S, proj["inputs"]["f_ghz"])
    if pl is None:
        return None
    return Path(plate.drawing_pdf(pl, work / "plate.pdf", proj["inputs"].get("material") or "")).read_bytes()


def plate_step(S, proj, work: Path) -> bytes | None:
    """STEP model of the λ/4 plate (with its holes), None when no plate is designed."""
    from . import plate, project
    pl = project.plate_obj(S, proj["inputs"]["f_ghz"])
    if pl is None:
        return None
    return Path(plate.export_step(pl, work / "plate.step")).read_bytes()


def plate_stl(S, proj, work: Path) -> bytes | None:
    """STL mesh of the λ/4 plate (with its holes), None when no plate is designed."""
    from . import plate, project
    pl = project.plate_obj(S, proj["inputs"]["f_ghz"])
    if pl is None:
        return None
    return Path(plate.export_stl(pl, work / "plate.stl")).read_bytes()


def data_csv(proj) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([_tr("Voce"), _tr("Valore")])
    for a, b in data_rows(proj):
        w.writerow([a, b])
    return buf.getvalue()


def full_pdf(proj, S, geo, work: Path) -> bytes:
    parts = [_pages_pdf(proj, [lambda p: _cover(p, proj), lambda p: _sim_pages(p, proj), lambda p: _dish_pages(p, proj)])]
    try:                                              # feed drawing (the simulation pages are already above)
        from . import drawing
        parts.append(Path(drawing.drawing_pdf(geo, work / "feed_drawing_full.pdf",
                                              proj["inputs"].get("material") or "", None)).read_bytes())
    except Exception:
        pass
    try:
        parts.append(plate_pdf(S, proj, work))
    except Exception:
        pass
    parts += [assembly_pdf(proj, S), openems_pdf(proj), data_pdf(proj)]
    return _merge(parts)


def zip_all(files: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            if data:
                z.writestr(name, data)
    return buf.getvalue()
