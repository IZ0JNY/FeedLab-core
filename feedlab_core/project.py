# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""FeedLab project file (.json): everything typed in the design and everything FeedLab computed from it.

It is the exchange format between FeedLab installations and with EMELab: EMELab reads the results stored here
(gain, G/T, efficiency, spillover, edge taper, Tsys, pattern) and never recomputes them. FeedLab can open it again
to restore the design. All lengths in mm, angles in degrees, frequencies in GHz, times in UTC."""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone

import numpy as np

from . import i18n

FORMAT = "FeedLab project"
SCHEMA = 1
AUTO_FILE = "feedlab_project.json"         # the open design, kept up to date for EMELab

INPUT_KEYS = ["f_ghz", "feed_kind", "material", "wall", "base_t", "base_shape", "wr_wg", "mount_cfg", "mount_ui",
              "plate_rf", "fd_design", "ill_mode", "ill_taper", "ill_goal", "outer_mode", "outer_fillet", "lab_scenario",
              "measurements", "plate_joint", "plate_w_joint", "plate_w_steps", "plate_w_build",
              "plate_w_spigot", "plate_w_spigot_h"]


def _clean(o):
    """JSON-safe copy: numpy → python, NaN → None, complex → [re, im]."""
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.ndarray):
        return _clean(o.tolist())
    if isinstance(o, (np.floating, float)):
        v = float(o)
        return None if math.isnan(v) or math.isinf(v) else v
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, complex):
        return [o.real, o.imag]
    if isinstance(o, (str, int, bool)) or o is None:
        return o
    return str(o)


def default_scenario(f_ghz: float) -> dict:
    """Receive scenario used when the Laboratory has not set one (same defaults as the Laboratory)."""
    return {"elev_deg": 30.0, "nf_db": 1.0 if f_ghz < 30 else 3.0 if f_ghz < 80 else 8.0, "line_loss_db": 0.1,
            "rms_mm": 0.1, "zenith_db": 0.1 if f_ghz < 20 else 0.3 if f_ghz < 60 else 1.0 if f_ghz < 200 else 2.0}


def build(S, geo, fd_design: float, with_sweep: bool = True) -> dict:
    """Project dictionary from the app state S and the current feed geometry."""
    from . import author, explore, geometry, i18n, modematch, noise, product
    f = float(S["f_ghz"])
    d = S["dish"]
    kind = S["feed_kind"]
    sc_d = {**default_scenario(f), **(S.get("lab_scenario") or {})}
    sc = explore.Scenario(d.kind, d.D_mm, d.fD, max(sc_d["elev_deg"], 1), noise.receiver_temp(sc_d["nf_db"]),
                          sc_d["zenith_db"], 290.0, sc_d["rms_mm"], sc_d["line_loss_db"], material=S["material"])
    over = dict((S.get("overrides") or {}).get(kind, {}))
    out = {"format": FORMAT, "schema": SCHEMA, "app_version": product.VERSION, "app": product.NAME,
           "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "designer": author.project_meta(),     # «Progettato da»: name and callsign of who made it (or None)
           "inputs": {**{k: S.get(k) for k in INPUT_KEYS}, "overrides": over,
                      "dish": {"kind": d.kind, "D_mm": d.D_mm, "fD": d.fD, "f_mm": d.f_mm, "note": d.note},
                      "feed_name": i18n.tr(geometry.feed_name(kind)), "scenario": sc_d,
                      "fd_design_used": fd_design}}
    if kind in geometry.IMPORTED_FEED_TYPES:        # the STEP file goes inside the project: it opens anywhere
        from . import step_import
        sha = over.get("step", "")
        if sha in step_import.REGISTRY:
            import base64
            data, fname = step_import.REGISTRY[sha]
            out["inputs"]["step_file"] = {"name": fname, "sha1": sha, "data_b64": base64.b64encode(data).decode("ascii")}
    out["geometry"] = {"params": {k: v for k, v in geo.params.items() if isinstance(v, (int, float, str))},
                       "length_mm": geo.length, "aperture_diam_mm": 2 * getattr(geo, "r_aperture", 0.0),
                       "input_diam_mm": 2 * getattr(geo, "r_input", 0.0),
                       "outer_diam_mm": 2 * getattr(geo, "outer_radius", 0.0),
                       "profile": [list(p) for p in getattr(geo, "profile", [])]}
    try:
        r = explore.evaluate(kind, f, sc, over, S.get("wall"), fd_design, fast=False)
        out["results"] = {"gain_dbi": r.gain_dbi, "g_over_t": r.g_over_t, "eta": r.eta, "spill": r.spill,
                          "illum": r.illum, "phase": r.phase, "pol": r.pol, "block": r.block,
                          "edge_taper_db": r.edge_taper_db, "t_ant_K": r.t_ant, "s11_db": r.s11_db,
                          "phase_center_mm": r.pc_mm, "ohmic_db": r.ohmic_db, "tsys": r.tsys,
                          "pattern": {"theta_deg": r.pattern.theta_deg[::2],
                                      "E_db": 20 * np.log10(np.abs(r.pattern.E[::2]) / np.max(np.abs(r.pattern.E)) + 1e-12),
                                      "H_db": 20 * np.log10(np.abs(r.pattern.H[::2]) / np.max(np.abs(r.pattern.H)) + 1e-12)}}
    except Exception as e:
        out["results"] = {"error": str(e)}
    if with_sweep and kind in geometry.MODEMATCH_OK:
        try:
            fl = np.linspace(0.95 * f, 1.05 * f, 21)
            mm = modematch.simulate(geo.staircase(geo.lam / 30), fl, n_modes=12)
            out["s11_sweep"] = {"f_ghz": fl, "s11_db": mm.s11_db}
        except Exception:
            pass
    pl = plate_of(S, f)
    if pl is not None:
        out["plate"] = pl
    out["openems"] = openems_runs(kind, f, d, sc_d)
    return _clean(out)


def plate_joint(S, f, any_switch: bool = False):
    """{"a", "thickness", ...} of the plate sized together with the feed by openEMS, when the WR plate tab uses it
    and it was made for this band, guide, circular guide, corner radius, version and plate body; else None."""
    j = S.get("plate_joint")
    rf = S.get("plate_rf")
    if not j or not rf or not (any_switch or S.get("plate_w_joint", True)):
        return None
    return j if list(j.get("sig") or []) == joint_sig(S, f) else None


def plate_steps(S) -> tuple[int, str | None]:
    """(number of windows 1/2/3, build) of the plate as set in the WR plate tab (stepped transformer)."""
    try:
        n = int(S.get("plate_w_steps") or 1)
    except (TypeError, ValueError):
        n = 1
    n = n if n in (1, 2, 3) else 1
    return n, (S.get("plate_w_build") if n == 2 else "stack" if n == 3 else None)


def plate_spigot(S, f) -> float:
    """Height (mm) of the plate's centring step as set in the WR plate tab: 0 when it is off or the band/guide has none
    (feedlab_core.plate.spigot_allowed: round flanges from 47 GHz)."""
    from . import plate
    if not S.get("plate_w_spigot") or not plate.spigot_allowed(float(f), S.get("wr_wg") or ""):
        return 0.0
    try:
        h = float(S.get("plate_w_spigot_h") or plate.SPIGOT_H_DEFAULT)
    except (TypeError, ValueError):
        h = plate.SPIGOT_H_DEFAULT
    return h if h > 0 else 0.0


def plate_body_min(S, f) -> float:
    """Thinnest plate body for the plate sized together with the feed (openEMS «body_min»): the user's plate thickness,
    plus the centring step when it is on (feedlab_core.plate.body_min)."""
    from . import plate
    return plate.body_min(float(f), (S.get("mount_ui") or {}).get("plate_t"), plate_spigot(S, f))


def joint_sig(S, f) -> list:
    """What a plate sized with the feed must match: band, guide, Ø, corner radius, version, plate body and, for a
    stepped plate, steps and build (a one-step plate keeps the signature it always had)."""
    rf = S.get("plate_rf") or (None, 0.0, 0.0, False)
    sig = [S.get("wr_wg"), round(float(f), 6), round(float(rf[1]), 4), round(float(rf[2]), 4), bool(rf[3]),
           round(float(((S.get("mount_ui") or {}).get("plate_t")) or 0.0), 3)]
    n, build = plate_steps(S)
    sp = plate_spigot(S, f)
    return sig + (["steps", n, build or ""] if n > 1 else []) + (["spigot", round(sp, 3)] if sp > 0 else [])


def plate_obj(S, f, standard: bool = False):
    """The λ/4 matching plate object as set in the WR plate tab (None if not designed yet). standard: the plate of
    the formula even when the tab uses the one sized together with the feed by openEMS."""
    from . import plate
    wg = S.get("wr_wg")
    rf = S.get("plate_rf")
    if not wg or not rf:
        return None
    pol, dcirc, rr, opt = rf
    mu = S.get("mount_ui") or {}
    n, build = plate_steps(S)
    return plate.design_plate(f, wg, dcirc, pol, rr, opt, steps=n, build=build, spigot_h=plate_spigot(S, f),
                              joint=None if standard else plate_joint(S, f), holes=mu.get("system", "metric") if mu.get("holes") else None,
                                plate_screw=mu.get("plate_screw"), base_holes=mu.get("base_holes", "flange"),
                                hole_dia=mu.get("hole_dia"), thread=mu.get("thread"), cbore=bool(mu.get("cbore")),
                                cb_depth=mu.get("cb_depth"), cb_dia=mu.get("cb_dia"), pins=bool(mu.get("pins", True)),
                                plate_t=mu.get("plate_t"), plate_head=mu.get("plate_head", "allen"),
                                plate_tap=bool(mu.get("plate_tap")), outer_mm=mu.get("outer_mm"), outer_r=mu.get("outer_r", 0.0),
                                plate_hole_dia=mu.get("plate_hole_dia"), plate_cb_dia=mu.get("plate_cb_dia"),
                                plate_cb_depth=mu.get("plate_cb_depth"), guide_screw=mu.get("guide_screw"))


def plate_of(S, f):
    """The plate as a dictionary for the project file."""
    wg = S.get("wr_wg")
    if not wg:
        return None
    try:
        pl = plate_obj(S, f)
        if pl is None:
            return {"wg": wg}
        pol, dcirc, rr, opt = S["plate_rf"]
        j = plate_joint(S, f)
        return {"wg": wg, "pol": pol, "circ_diam_mm": dcirc, "corner_r_mm": rr, "optimised": opt,
                **{k: v for k, v in pl.__dict__.items() if isinstance(v, (int, float, str, bool))},
                **({"steps": pl.steps, "build": pl.build, "sections": pl.sections,
                    "machining_warnings": pl.machining} if pl.steps > 1 else {}),
                **({"sized_with_feed": {k: j[k] for k in ("a", "thickness", "s11_f0_db", "std_s11_f0_db", "sig",
                                                          "sections")
                                        if k in j}, "standard": pl.std} if j else {})}
    except Exception as e:
        return {"wg": wg, "error": str(e)}


_AN: dict = {}
_AN_LOCK = __import__("threading").Lock()


def _analyze(path, spec):
    """deep_analysis.analyze of one finished simulation, remembered by file and dish: the open project is built
    again by the autosave and by «Misure vs simulazione» at every change, and each analysis costs up to 3 s
    (mm-FeedLab, build 0.9.6: with many simulations of the same feed the page stayed busy for tens of seconds)."""
    from . import deep_analysis
    key = (str(path), path.stat().st_mtime, tuple(vars(spec).values()))
    with _AN_LOCK:                     # a second caller waits for the first instead of computing it twice
        if key not in _AN:
            if len(_AN) > 64:
                _AN.clear()
            _AN[key] = deep_analysis.analyze(deep_analysis.load(path), spec)
        return _AN[key]


def openems_runs(kind: str, f: float, dish=None, sc: dict | None = None) -> list[dict]:
    """Finished openEMS simulations of this feed type and band found on this PC, with the dish results
    computed from their full-wave pattern (same formulas as the fast simulator)."""
    try:
        from . import deep_analysis, openems_local
        from pathlib import Path
        out = []
        for j in openems_local.list_jobs():
            if not (j.get("kind") == kind and j.get("f_ghz") and abs(float(j["f_ghz"]) - f) < 0.5 and j.get("has_results")):
                continue
            row = {"label": j.get("label"), "dir": j.get("dir"), "cells_per_lambda": j.get("cells_per_lambda"),
                   "params": j.get("params"), "solver": j.get("solver") or "openems", "quality": j.get("quality") or ""}
            if dish is not None:
                try:
                    sc = sc or default_scenario(f)
                    spec = deep_analysis.DishSpec(dish.kind, dish.D_mm, dish.fD, sc["elev_deg"], sc["nf_db"],
                                                  sc["zenith_db"], sc["rms_mm"], sc["line_loss_db"])
                    a = _analyze(Path(j["dir"]) / "results.json", spec)
                    det = a["f0_detail"]
                    row.update(f0_ghz=a["f0"], s11=a["s11"], gain_dbi=det["gain_dbi"], g_over_t=det["g_over_t_db"],
                               eta=det["eta_total"], eff=det["eff"], phase_center_mm=det["phase_center"]["d_mm"],
                               hpbw_deg=det["hpbw_deg"], t_sys=det["t_sys"], warnings=a.get("warnings"))
                except Exception as e:
                    row["error"] = str(e)
            out.append(row)
        return out
    except Exception:
        return []


def to_json(p: dict) -> str:
    return json.dumps(p, indent=1, ensure_ascii=False)


def load(text: str | bytes) -> dict:
    p = json.loads(text)
    if p.get("format") != FORMAT:
        raise ValueError("non è un file di progetto FeedLab")
    return p


def auto_path():
    from . import openems_local
    return openems_local.config_dir() / AUTO_FILE


def save_auto(p: dict) -> None:
    """Keep the open design for EMELab (only when it changed)."""
    path = auto_path()
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        if old.get("inputs") == p.get("inputs") and old.get("results") == p.get("results"):
            return
    except Exception:
        pass
    path.write_text(to_json(p), encoding="utf-8")


def load_auto() -> dict | None:
    try:
        return load(auto_path().read_text(encoding="utf-8"))
    except Exception:
        return None


# Session keys of the open design that are not saved in the project file: widgets (dimension fields, mounting
# options, laboratory sliders, measurements, dish chosen in the wizard…) and results computed for that design.
# Opening another project drops them, so nothing of the previous design survives in the new one.
DESIGN_KEYS = ("wall_in", "base_t_in", "mount_sys", "mount_drill", "base_shape_band", "base_prev", "band_sel", "f_other",
               "material_sel", "dish_src", "dish_maker", "cands", "fullwave", "ill_info", "opt",
               "pdf", "step", "stl", "plate_pdf", "plate_step", "cmp_cur_data", "cmp_cur_sig")
DESIGN_PREFIXES = ("in_", "adv_", "mount_scheme_", "lab_", "meas_", "wr_wg_", "dish_model_", "plate_w_")


def reset_design(S) -> None:
    """Forget the open design: its inputs, its widgets and its results (the session starts clean)."""
    for k in [k for k in list(S.keys()) if k in INPUT_KEYS or k in DESIGN_KEYS or k == "overrides"
              or str(k).startswith(DESIGN_PREFIXES)]:
        del S[k]


def _seed_widgets(S) -> None:
    """Put the restored mounting, plate and laboratory settings back in their widgets, so the tabs show
    (and keep) the values of the project just opened instead of their defaults."""
    mu = S.get("mount_ui") or {}
    wg = S.get("wr_wg")
    if mu.get("system"):
        S["mount_sys"] = mu["system"]
        S["_mount_sys_auto"] = False                    # the project's choice, not the band default
    if wg and mu.get("scheme"):
        k_ = f"{mu['scheme']}_{wg}_{mu.get('system', 'metric')}"
        for w, f in (("thread", "thread"), ("bdia", "hole_dia"), ("cb", "cbore"), ("cbd", "cb_dia"), ("cbk", "cb_depth"),
                     ("ptap", "plate_tap"), ("pdia", "plate_hole_dia"), ("psz", "plate_screw"), ("ph", "plate_head"),
                     ("pins", "pins")):
            if mu.get(f) is not None:
                S[f"adv_{w}_{k_}"] = mu[f]
        if "plate_screw" in mu:
            S[f"adv_ps_{k_}"] = bool(mu["plate_screw"])
        for w, f in (("outer", "outer_mm"), ("outr", "outer_r"), ("pt", "plate_t")):
            if mu.get(f) is not None:
                S[f"adv_{w}_{wg}"] = mu[f]
    rf = S.get("plate_rf")
    if rf:
        pol, dcirc, rr, opt = rf
        S["plate_w_pol"] = "Verticale" if pol == "V" else "Orizzontale"
        S["plate_w_dcirc"], S["plate_w_rr"], S["plate_w_opt"] = float(dcirc), float(rr), bool(opt)
        S.pop("plate_w_dcirc_src", None)            # keep the project's Ø (the plate tab records its feed again)
        S["plate_w_rr_wg"] = S.get("wr_wg")          # and its corner radius, made for this waveguide
    sc = S.get("lab_scenario") or {}
    for w, f in (("elev", "elev_deg"), ("nf", "nf_db"), ("line", "line_loss_db"), ("rms", "rms_mm"), ("azen", "zenith_db")):
        if sc.get(f) is not None:
            S[f"lab_sc_{w}"] = int(round(sc[f])) if w == "elev" else float(sc[f])


class RetiredFeedError(ValueError):
    """Project file made with a feed type that is no longer in FeedLab's list (geometry.RETIRED_FEED_TYPES)."""

    def __init__(self, kind: str):
        from .geometry import RETIRED_FEED_TYPES
        self.kind, self.name = kind, RETIRED_FEED_TYPES[kind]
        super().__init__(self.message())

    def message(self, lang: str | None = None) -> str:
        return i18n.tr("Il feed «{name}» non è più nella lista dei feed di FeedLab: questo progetto non si può "
                       "aprire. Scegli un altro feed nella scheda Progetto feed.", lang).format(name=i18n.tr(self.name, lang))


def retired_check(kind) -> None:
    from .geometry import RETIRED_FEED_TYPES
    if kind in RETIRED_FEED_TYPES:
        raise RetiredFeedError(kind)


def apply(S, p: dict) -> None:
    """Restore a project in FeedLab's session (dish, feed, dimensions, material, illumination, mounting).
    The session starts clean: what the file does not contain goes back to the default, it is never kept
    from the design that was open before."""
    from .wizard import Dish
    i = p["inputs"]
    d = i["dish"]
    retired_check(i.get("feed_kind"))     # before touching the session: the open design stays as it is
    sf = i.get("step_file")
    if sf:                                # feed imported from a STEP file: its bytes are in the project
        import base64
        from . import step_import
        step_import.register(base64.b64decode(sf["data_b64"]), sf.get("name", "feed.step"))
    reset_design(S)
    S["dish"] = Dish(d["kind"], d["D_mm"], d["fD"], d.get("f_mm"), d.get("note", ""))
    S["measurements"] = {}                 # measurements belong to the project being opened
    for k in INPUT_KEYS:
        if i.get(k) is not None:
            S[k] = i[k]
    for k in ("f_ghz", "feed_kind", "material", "wall"):     # always present in the session (app defaults)
        S.setdefault(k, None)
    if isinstance(S.get("plate_rf"), list):                   # JSON turns the tuple into a list
        S["plate_rf"] = tuple(S["plate_rf"])
    from .geometry import LEGACY_KINDS
    kind, over = i["feed_kind"], dict(i.get("overrides") or {})
    if kind in LEGACY_KINDS:            # feed type no longer in the list: its base type with its dimensions
        base, dims = LEGACY_KINDS[kind]
        kind, over = base, {**dims(float(i["f_ghz"])), **over}
        S["feed_kind"] = kind
    S["overrides"] = {kind: over}
    _seed_widgets(S)
