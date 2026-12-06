# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Scripts to simulate the designed feed in other full-wave programs.

* `openems_zip(geo, ...)`: the self-contained openEMS Python script of `feedlab_core.openems_sim` (geometry and
  settings embedded, no FeedLab needed) + feed.json + a short README. It writes results.json, which FeedLab
  reads back (tab Full-wave openEMS > Results).
* `cst_macro(geo, ...)`: a CST Studio Suite VBA macro that builds the same model in the History List
  (units, frequency range, PEC body of revolution, input guide and waveguide port TE11, or the whole stack
  WR guide + flange | λ/4 plate | feed with a TE10 port at the back of the WR guide, optional prime-focus dish,
  open boundaries, hexahedral mesh, far-field monitors, time-domain solver settings). The solver is not started.
* `assembly_step(geo, ...)`: the same model as one STEP assembly of named parts (port drawn as a thin sheet).
* `cst_zip(geo, ...)`: the macro + the assembly STEP + one STL per part + PORTA_PORT.txt (port, axis, parts) + README.

Both cover the feeds with rotational symmetry (all FeedLab feeds except the rectangular horn).
"""
from __future__ import annotations

import io
import json
import tempfile
import zipfile
from pathlib import Path

import numpy as np

from . import openems_sim, product
from .geometry import FeedGeometry
from .waveguide import wavelength_mm


def supported(geo) -> bool:
    return isinstance(geo, FeedGeometry) and hasattr(geo, "polygons")


def _check(geo):
    if not supported(geo):
        raise ValueError("gli script per i simulatori coprono i feed a simmetria di rotazione "
                         "(non le trombe rettangolari e diagonali)")


def _freqs(f0: float, band_pct: float, n_ff: int) -> tuple[float, float, list[float]]:
    f_lo, f_hi = f0 * (1 - band_pct / 100.0), f0 * (1 + band_pct / 100.0)
    ffs = [float(x) for x in np.linspace(f_lo, f_hi, n_ff)] if n_ff > 1 else [float(f0)]
    if not any(abs(x - f0) < 1e-9 for x in ffs):
        ffs = sorted(ffs + [float(f0)])
    return f_lo, f_hi, ffs


def _title(geo) -> str:
    return f"{product.NAME} {product.VERSION} - {geo.kind} @ {geo.f_ghz:g} GHz"


# ------------------------------------------------------------------------------------------------ openEMS
_OEMS_README = """\
{title}
Script openEMS / openEMS script

IT
  Serve openEMS con i binding Python (CSXCAD + openEMS), https://openems.de
  1) python -u {script}            simulazione completa (S11, lobi, sfera a f0) -> results.json
     python -u {script} --preview  solo il modello in AppCSXCAD, senza simulare
  2) Carica results.json in FeedLab, scheda Full-wave openEMS > Risultati.
  Geometria e impostazioni sono dentro lo script (copia leggibile in feed.json): non serve FeedLab.
  Banda {f_lo:.4g}-{f_hi:.4g} GHz, {cells} celle per lambda, lobi a {ffs} GHz.
  Modello: {model_it}.

EN
  Needs openEMS with its Python bindings (CSXCAD + openEMS), https://openems.de
  1) python -u {script}            full run (S11, patterns, sphere at f0) -> results.json
     python -u {script} --preview  model only in AppCSXCAD, no simulation
  2) Load results.json in FeedLab, tab Full-wave openEMS > Results.
  Geometry and settings are inside the script (readable copy in feed.json): FeedLab is not needed.
  Band {f_lo:.4g}-{f_hi:.4g} GHz, {cells} cells per lambda, patterns at {ffs} GHz.
  Model: {model_en}.
"""


def openems_zip(geo, band_pct: float = 10.0, cells_per_lambda: int = 100, n_ff: int = 3,
                sphere: bool = True, end_db: float = 40.0, plate: dict | None = None) -> bytes:
    """plate: openems_sim.plate_payload(...) to simulate the whole stack WR | λ/4 plate | feed (TE10 port in the WR)."""
    _check(geo)
    f_lo, f_hi, ffs = _freqs(geo.f_ghz, band_pct, n_ff)
    cfg = openems_sim.DeepConfig(f_lo=f_lo, f_hi=f_hi, cells_per_lambda=int(cells_per_lambda), ff_freqs=ffs,
                                 sphere=bool(sphere), end_db=float(end_db), label=geo.kind, plate=dict(plate or {}))
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as td, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        p = openems_sim.make_deep_script(geo, td, cfg)
        z.write(p, p.name)
        z.write(Path(td) / "feed.json", "feed.json")
        z.writestr("LEGGIMI_README.txt", _OEMS_README.format(
            title=_title(geo), script=p.name, f_lo=f_lo, f_hi=f_hi, cells=int(cells_per_lambda),
            ffs=", ".join(f"{x:.4g}" for x in ffs),
            model_it=(f"guida {plate['wg']} con porta TE10 + piastrina lambda/4 + base e feed (S11 visto dalla guida WR)"
                      if plate else "solo il feed, porta TE11 nella guida circolare d'ingresso"),
            model_en=(f"{plate['wg']} waveguide with TE10 port + lambda/4 plate + base and feed (S11 seen from the WR)"
                      if plate else "feed alone, TE11 port in the circular input guide")))
    return buf.getvalue()


# ------------------------------------------------------------------------------------------------ CST
def _n(v: float) -> str:
    """number for the VBA history (always '.' as decimal separator)"""
    s = f"{float(v):.6f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _clean_poly(p) -> list[tuple[float, float]]:
    """(r, z) points without repeats (CST refuses zero-length edges), not closed (closed by the macro)."""
    pts = []
    for r, z in p:
        q = (round(float(r), 6), round(float(z), 6))
        if not pts or abs(q[0] - pts[-1][0]) > 1e-6 or abs(q[1] - pts[-1][1]) > 1e-6:
            pts.append(q)
    while len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) <= 1e-6 and abs(pts[0][1] - pts[-1][1]) <= 1e-6:
        pts.pop()
    return pts


def _history_block(caption: str, lines: list[str]) -> list[str]:
    """VBA that adds one command block to the CST History List (AddToHistory runs it and stores it)."""
    out = ["    sCmd = \"\""]
    for ln in lines:
        out.append("    sCmd = sCmd & \"" + ln.replace("\"", "\"\"") + "\" & vbLf")
    out.append(f"    AddToHistory \"{caption}\", sCmd")
    return out


def _rotate_block(name: str, component: str, pts: list[tuple[float, float]]) -> list[str]:
    ln = ["With Rotate", "     .Reset", f"     .Name \"{name}\"", f"     .Component \"{component}\"",
          "     .Material \"PEC\"", "     .Mode \"Pointlist\"", "     .StartAngle \"0.0\"", "     .Angle \"360\"",
          "     .Height \"0.0\"", "     .RadiusRatio \"1.0\"", "     .NSteps \"0\"", "     .SplitClosedEdges \"True\"",
          "     .SegmentedProfile \"False\"", "     .SimplifySolid \"True\"",
          "     .UseAdvancedSegmentedRotation \"True\"", "     .CutEndOff \"False\"",
          "     .Origin \"0.0\", \"0.0\", \"0.0\"", "     .Rvector \"1.0\", \"0.0\", \"0.0\"",
          "     .Zvector \"0.0\", \"0.0\", \"1.0\"", f"     .Point \"{_n(pts[0][0])}\", \"{_n(pts[0][1])}\""]
    ln += [f"     .LineTo \"{_n(r)}\", \"{_n(z)}\"" for r, z in pts[1:]]
    ln += [f"     .LineTo \"{_n(pts[0][0])}\", \"{_n(pts[0][1])}\"", "     .Create", "End With"]
    return ln


def stack_layout(geo, plate: dict | None = None, dish: dict | None = None) -> dict:
    """Where every part of the CST model / assembly STEP sits (mm, feed axis = z, aperture towards +z, feed base
    face at z = 0, E field of the port along x as in the openEMS model).

    plate: openems_sim.plate_payload(...) -> WR guide with flange + λ/4 plate (z from −T to 0) + feed, rectangular
    TE10 port at the back of the WR guide (broad wall along y). None -> feed alone with a short circular input
    guide and a TE11 port at its back. dish: {"D_mm", "fD", "z_focus"} (prime focus, optional): paraboloid shell
    with its focus at z_focus on the axis (the feed's phase centre), concave side towards the feed."""
    _check(geo)
    lam0 = wavelength_mm(float(geo.f_ghz))
    r_in = float(geo.r_input)
    w_in = max(1.0, 0.05 * lam0)
    out = {"lam0": lam0, "r_in": r_in, "wall": w_in, "z_aperture": float(geo.z_aperture),
           "r_aperture": float(geo.r_aperture), "plate": None, "dish": None}
    if plate:
        T, t_ap = float(plate["body_t"]), float(plate["thickness"])
        fl_t = float(plate.get("flange_t") or openems_sim.WR_FLANGE_T)
        z_back = -T - openems_sim.plate_guide_len(plate, lam0, r_in)
        secs = plate.get("sections") or [{"a": plate["a"], "b": plate["b"], "corner_r": plate.get("corner_r") or 0.0,
                                          "thickness": t_ap}]
        wins, z = [], -T
        for k, q in enumerate(secs):                       # WR side (window 0) towards the feed
            t = (-(T - t_ap) - z) if k == len(secs) - 1 else float(q["thickness"])
            wins.append({"a": float(q["a"]), "b": float(q["b"]), "r": float(q.get("corner_r") or 0.0), "z0": z, "z1": z + t})
            z += t
        out["plate"] = {"wg": plate["wg"], "wr_a": float(plate["wr_a"]), "wr_b": float(plate["wr_b"]), "T": T,
                        "t_ap": t_ap, "flange_t": fl_t, "outer": float(plate["outer"]),
                        "shape": plate.get("shape") or "square", "circ_diam": float(plate["circ_diam"]),
                        "windows": wins, "pocket": T - t_ap > 1e-6}
        out["port"] = {"mode": "TE10", "z": z_back, "a": float(plate["wr_a"]), "b": float(plate["wr_b"]),
                       "face_z": -T, "dist_to_face": -T - z_back}
    else:
        l_in = max(0.5 * lam0, 2 * r_in)
        out["port"] = {"mode": "TE11", "z": -l_in, "r": r_in, "face_z": 0.0, "dist_to_face": l_in}
    if dish:
        D, fD, zf = float(dish["D_mm"]), float(dish["fD"]), float(dish["z_focus"])
        F = fD * D
        out["dish"] = {"D": D, "fD": fD, "F": F, "z_focus": zf, "z_vertex": zf + F,
                       "z_rim": zf + F - (D / 2) ** 2 / (4 * F), "t": max(1.0, 0.1 * lam0)}
    return out


def _dish_profile(d: dict, n: int = 200) -> list[tuple[float, float]]:
    """(r, z) closed profile of the paraboloid shell: z = z_vertex − r²/4F on the inside, thickness t behind it."""
    r = np.linspace(0.0, d["D"] / 2, n)
    z = d["z_vertex"] - r ** 2 / (4 * d["F"])
    inner = list(zip(r, z))
    outer = list(zip(r[::-1], z[::-1] + d["t"]))
    return [(float(a), float(b)) for a, b in inner + outer]


def _rrect(hx: float, hy: float, rc: float) -> list[tuple[float, float]]:
    """rounded rectangle (half sizes hx, hy; corner radius rc), 9 points per corner arc, counter-clockwise"""
    rc = min(rc, 0.99 * hx, 0.99 * hy)
    pts = []
    for sx, sy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for k in range(9 if rc > 1e-6 else 1):
            ang = np.radians(a0 + 90.0 * k / 8)
            pts.append((sx * (hx - rc) + rc * np.cos(ang), sy * (hy - rc) + rc * np.sin(ang)))
    clean = []
    for q in pts:
        q = (round(float(q[0]), 6), round(float(q[1]), 6))
        if not clean or q != clean[-1]:
            clean.append(q)
    return clean


def _brick(name, comp, x, y, z, material="PEC") -> list[str]:
    return ["With Brick", "     .Reset", f"     .Name \"{name}\"", f"     .Component \"{comp}\"",
            f"     .Material \"{material}\"", f"     .Xrange \"{_n(x[0])}\", \"{_n(x[1])}\"",
            f"     .Yrange \"{_n(y[0])}\", \"{_n(y[1])}\"", f"     .Zrange \"{_n(z[0])}\", \"{_n(z[1])}\"",
            "     .Create", "End With"]


def _cylinder(name, comp, r, z) -> list[str]:
    return ["With Cylinder", "     .Reset", f"     .Name \"{name}\"", f"     .Component \"{comp}\"",
            "     .Material \"PEC\"", f"     .OuterRadius \"{_n(r)}\"", "     .InnerRadius \"0.0\"", "     .Axis \"z\"",
            f"     .Zrange \"{_n(z[0])}\", \"{_n(z[1])}\"", "     .Xcenter \"0.0\"", "     .Ycenter \"0.0\"",
            "     .Segments \"0\"", "     .Create", "End With"]


def _extrude(name, comp, pts, z0, h) -> list[str]:
    ln = ["With Extrude", "     .Reset", f"     .Name \"{name}\"", f"     .Component \"{comp}\"",
          "     .Material \"PEC\"", "     .Mode \"Pointlist\"", f"     .Height \"{_n(h)}\"", "     .Twist \"0.0\"",
          "     .Taper \"0.0\"", f"     .Origin \"0.0\", \"0.0\", \"{_n(z0)}\"", "     .Uvector \"1.0\", \"0.0\", \"0.0\"",
          "     .Vvector \"0.0\", \"1.0\", \"0.0\"", f"     .Point \"{_n(pts[0][0])}\", \"{_n(pts[0][1])}\""]
    ln += [f"     .LineTo \"{_n(x)}\", \"{_n(y)}\"" for x, y in pts[1:]]
    ln += [f"     .LineTo \"{_n(pts[0][0])}\", \"{_n(pts[0][1])}\"", "     .Create", "End With"]
    return ln


def cst_macro(geo, band_pct: float = 10.0, cells_per_lambda: int = 100, n_ff: int = 3,
              end_db: float = 40.0, plate: dict | None = None, dish: dict | None = None) -> str:
    """CST Studio Suite VBA macro (.bas): Home > Macros > Run Macro (or the VBA editor), in a new
    empty MW&RF&Optical project. Every step goes to the History List, so the model can be rebuilt/edited.
    plate / dish: see stack_layout (the whole stack WR | λ/4 plate | feed, and the optional dish)."""
    lay = stack_layout(geo, plate, dish)
    f0 = float(geo.f_ghz)
    f_lo, f_hi, ffs = _freqs(f0, band_pct, n_ff)
    r_in, w_in, port = lay["r_in"], lay["wall"], lay["port"]
    pl = lay["plate"]
    polys = [_clean_poly(p) for p in geo.polygons]
    polys = [p for p in polys if len(p) >= 3]
    if pl:
        solids = [(f"body_{i + 1}", p) for i, p in enumerate(polys)]
    else:                                  # input guide behind z = 0: the port sits on its back face, at zmin
        stub = [(r_in, port["z"]), (r_in + w_in, port["z"]), (r_in + w_in, 0.0), (r_in, 0.0)]
        solids = [("input_guide", stub)] + [(f"body_{i + 1}", p) for i, p in enumerate(polys)]

    if pl:
        model = (f"Model: {pl['wg']} guide with flange + lambda/4 plate ({_nw(len(pl['windows']), 'window', 'windows')}) + feed; "
                 f"TE10 port at z = {_n(port['z'])} mm, {_n(port['dist_to_face'])} mm behind the plate's WR face "
                 f"(z = {_n(port['face_z'])}).")
    else:
        model = f"Model: feed alone with its circular input guide; TE11 port at z = {_n(port['z'])} mm."
    L = ["' " + _title(geo), "' CST Studio Suite - macro VBA generata da FeedLab / VBA macro generated by FeedLab",
         "' IT: nuovo progetto vuoto (MW & RF & Optical), poi Home > Macros > Run Macro e scegli questo file.",
         "'     Ogni passo va nella History List. Il solutore NON parte da solo: controlla e premi Start.",
         "' EN: new empty project (MW & RF & Optical), then Home > Macros > Run Macro and pick this file.",
         "'     Every step goes to the History List. The solver is NOT started: check, then press Start.",
         f"' Feed: {geo.kind}, f0 = {f0:g} GHz, aperture diameter {2 * geo.r_aperture:.3f} mm, "
         f"length {geo.z_aperture:.3f} mm, input diameter {2 * r_in:.3f} mm (z = 0)",
         "' Units: mm, GHz. Feed axis = z, aperture towards +z, port E field along x.",
         "' " + model]
    if lay["dish"]:
        d = lay["dish"]
        L.append(f"' Dish: prime focus, D = {_n(d['D'])} mm, f/D = {d['fD']:.3f}, focus at z = {_n(d['z_focus'])} mm "
                 f"(feed phase centre), vertex at z = {_n(d['z_vertex'])} mm. Use the Integral Equation solver.")
    L += ["", "Option Explicit", "", "Sub Main ()", "    Dim sCmd As String", ""]
    L += _history_block("define units", ["With Units", "     .Geometry \"mm\"", "     .Frequency \"GHz\"",
                                         "     .Time \"ns\"", "End With"])
    L += _history_block("define frequency range", [f"Solver.FrequencyRange \"{_n(f_lo)}\", \"{_n(f_hi)}\""])
    L += _history_block("define background", ["With Background", "     .ResetBackground", "     .Type \"Normal\"",
                                              "End With"])
    # Zmin plain "open": the guide runs into it and the waveguide port sits on it. "expanded open" there added
    # space behind the guide, so the port was no longer on the boundary and CST moved it
    L += _history_block("define boundaries", ["With Boundary"]
                        + [f"     .{a} \"expanded open\"" for a in ("Xmin", "Xmax", "Ymin", "Ymax", "Zmax")]
                        + ["     .Zmin \"open\"",
                           "     .Xsymmetry \"none\"", "     .Ysymmetry \"none\"", "     .Zsymmetry \"none\"",
                           "End With"])
    for name, pts in solids:
        L += _history_block(f"define rotate: feed:{name}", _rotate_block(name, "feed", pts))
    for name, _ in solids[1:]:
        L += _history_block(f"boolean add shapes: feed:{solids[0][0]}, feed:{name}",
                            [f"Solid.Add \"feed:{solids[0][0]}\", \"feed:{name}\""])
    if pl:
        T, fl_t, ho = pl["T"], pl["flange_t"], 0.5 * pl["outer"]
        wa, wb = pl["wr_a"], pl["wr_b"]
        z_fl = -T - fl_t
        # plate (z −T…0) and the WR flange behind it (same outline), as separate solids
        if pl["shape"] == "round":
            L += _history_block("define cylinder: plate:plate", _cylinder("plate", "plate", ho, (-T, 0.0)))
            L += _history_block("define cylinder: wr_guide:flange", _cylinder("flange", "wr_guide", ho, (z_fl, -T)))
        else:
            L += _history_block("define brick: plate:plate", _brick("plate", "plate", (-ho, ho), (-ho, ho), (-T, 0.0)))
            L += _history_block("define brick: wr_guide:flange",
                                _brick("flange", "wr_guide", (-ho, ho), (-ho, ho), (z_fl, -T)))
        # WR guide walls (broad wall a along y, so TE10 is polarised along x)
        L += _history_block("define brick: wr_guide:walls",
                            _brick("walls", "wr_guide", (-(0.5 * wb + w_in), 0.5 * wb + w_in),
                                   (-(0.5 * wa + w_in), 0.5 * wa + w_in), (port["z"], z_fl)))
        L += _history_block("boolean add shapes: wr_guide:flange, wr_guide:walls",
                            ["Solid.Add \"wr_guide:flange\", \"wr_guide:walls\""])
        L += _history_block("define brick: wr_guide:bore",
                            _brick("bore", "wr_guide", (-0.5 * wb, 0.5 * wb), (-0.5 * wa, 0.5 * wa), (port["z"], -T)))
        L += _history_block("boolean subtract shapes: wr_guide:flange, wr_guide:bore",
                            ["Solid.Subtract \"wr_guide:flange\", \"wr_guide:bore\""])
        # λ/4 windows (b along x, a along y, rounded corners), WR side first, and the feed-side pocket
        for k, w in enumerate(pl["windows"]):
            nm = f"window_{k + 1}"
            L += _history_block(f"define extrude: plate:{nm}",
                                _extrude(nm, "plate", _rrect(0.5 * w["b"], 0.5 * w["a"], w["r"]), w["z0"], w["z1"] - w["z0"]))
            L += _history_block(f"boolean subtract shapes: plate:plate, plate:{nm}",
                                [f"Solid.Subtract \"plate:plate\", \"plate:{nm}\""])
        if pl["pocket"]:
            L += _history_block("define cylinder: plate:pocket",
                                _cylinder("pocket", "plate", 0.5 * pl["circ_diam"], (-(T - pl["t_ap"]), 0.0)))
            L += _history_block("boolean subtract shapes: plate:plate, plate:pocket",
                                ["Solid.Subtract \"plate:plate\", \"plate:pocket\""])
        port_lines = ["     .Xrange \"{}\", \"{}\"".format(_n(-0.5 * wb), _n(0.5 * wb)),
                      "     .Yrange \"{}\", \"{}\"".format(_n(-0.5 * wa), _n(0.5 * wa))]
    else:
        port_lines = [f"     .Xrange \"{_n(-r_in)}\", \"{_n(r_in)}\"", f"     .Yrange \"{_n(-r_in)}\", \"{_n(r_in)}\""]
    if lay["dish"]:
        L += _history_block("define rotate: dish:reflector", _rotate_block("reflector", "dish", _dish_profile(lay["dish"])))
    L += _history_block("define port: 1", [
        "With Port", "     .Reset", "     .PortNumber \"1\"", "     .NumberOfModes \"1\"",
        "     .AdjustPolarization \"True\"", "     .PolarizationAngle \"0.0\"", "     .ReferencePlaneDistance \"0\"",
        "     .Coordinates \"Free\"", "     .Orientation \"zmin\"", "     .PortOnBound \"True\"",
        "     .ClipPickedPortToBound \"False\""] + port_lines + [
        f"     .Zrange \"{_n(port['z'])}\", \"{_n(port['z'])}\"", "     .Create", "End With"])
    L += _history_block("define mesh", [
        "With MeshSettings", "     .SetMeshType \"Hex\"", f"     .Set \"StepsPerWaveNear\", \"{int(cells_per_lambda)}\"",
        f"     .Set \"StepsPerWaveFar\", \"{min(int(cells_per_lambda), 20)}\"", "End With",
        "With Mesh", "     .MeshType \"PBA\"", "End With"])
    for f in ffs:
        L += _history_block(f"define farfield monitor: farfield (f={_n(f)})", [
            "With Monitor", "     .Reset", f"     .Name \"farfield (f={_n(f)})\"", "     .Domain \"Frequency\"",
            "     .FieldType \"Farfield\"", f"     .MonitorValue \"{_n(f)}\"", "     .ExportFarfieldSource \"False\"",
            "     .Create", "End With"])
    L += _history_block("define solver parameters", [
        "Mesh.SetCreator \"High Frequency\"", "With Solver", "     .Method \"Hexahedral\"",
        f"     .SteadyStateLimit \"{_n(-abs(end_db))}\"", "     .StimulationPort \"All\"",
        "     .StimulationMode \"All\"", "     .MeshAdaption \"False\"", "End With"])
    L += ["", "    ' Solver.Start   ' togli l'apostrofo per avviare subito / remove the quote to start at once",
          "End Sub", ""]
    return "\r\n".join(L)


# ------------------------------------------------------------------------------------------------ assembly STEP
PART_COLOURS = {"feed": (0.79, 0.64, 0.15), "matching_plate": (0.88, 0.77, 0.42), "wr_guide": (0.62, 0.72, 0.84),
                "input_guide": (0.62, 0.72, 0.84), "port": (0.9, 0.1, 0.1), "dish": (0.75, 0.75, 0.78)}


def assembly_parts(geo, plate: dict | None = None, dish: dict | None = None) -> dict:
    """CadQuery shapes of the whole stack, placed as in the CST macro (see stack_layout): feed (the real part, base
    and holes included), λ/4 plate and WR guide with flange (or the circular input guide), the port as a thin
    sheet on the port plane, and the dish when asked."""
    import cadquery as cq
    from . import cad
    lay = stack_layout(geo, plate, dish)
    port, pl, w_in = lay["port"], lay["plate"], lay["wall"]
    out = {"feed": cad.solid(geo)}
    if pl:
        T, ho = pl["T"], 0.5 * pl["outer"]
        wa, wb = pl["wr_a"], pl["wr_b"]
        z_fl = -T - pl["flange_t"]

        def outline(z0, h):
            wp = cq.Workplane("XY").workplane(offset=z0)
            return (wp.circle(ho) if pl["shape"] == "round" else wp.rect(2 * ho, 2 * ho)).extrude(h)
        body = outline(-T, T)
        for w in pl["windows"]:
            pts = _rrect(0.5 * w["b"], 0.5 * w["a"], w["r"])
            body = body.cut(cq.Workplane("XY").workplane(offset=w["z0"]).polyline(pts).close().extrude(w["z1"] - w["z0"]))
        if pl["pocket"]:
            body = body.cut(cq.Workplane("XY").workplane(offset=-(T - pl["t_ap"])).circle(0.5 * pl["circ_diam"])
                            .extrude(T - pl["t_ap"]))
        out["matching_plate"] = body
        guide = outline(z_fl, pl["flange_t"]).union(
            cq.Workplane("XY").workplane(offset=port["z"]).rect(wb + 2 * w_in, wa + 2 * w_in).extrude(z_fl - port["z"]))
        out["wr_guide"] = guide.cut(cq.Workplane("XY").workplane(offset=port["z"]).rect(wb, wa).extrude(-T - port["z"]))
        out["port"] = cq.Workplane("XY").add(cq.Face.makeFromWires(
            cq.Wire.makePolygon([cq.Vector(sx * wb / 2, sy * wa / 2, port["z"])
                                 for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))], close=True)))
    else:
        r = lay["r_in"]
        out["input_guide"] = (cq.Workplane("XY").workplane(offset=port["z"]).circle(r + w_in).circle(r)
                              .extrude(-port["z"]))
        out["port"] = cq.Workplane("XY").add(cq.Face.makeFromWires(
            cq.Wire.makeCircle(r, cq.Vector(0, 0, port["z"]), cq.Vector(0, 0, 1))))
    if lay["dish"]:
        prof = _dish_profile(lay["dish"])
        out["dish"] = cq.Workplane("XZ").polyline(prof).close().revolve(360, (0, 0, 0), (0, 1, 0))
    return out


def assembly_step(geo, plate: dict | None = None, dish: dict | None = None) -> bytes:
    """One STEP file of the whole stack, each part a named, coloured body of the assembly (mm). Kept for the last
    geometries seen: the page builds the download at every click."""
    from .cad import _memo
    return _memo("asm_step", _assembly_step, geo, plate or None, dish or None)


def _assembly_step(geo, plate, dish) -> bytes:
    import cadquery as cq
    asm = cq.Assembly(name="feedlab_stack")
    for name, shape in assembly_parts(geo, plate, dish).items():
        asm.add(shape, name=name, color=cq.Color(*PART_COLOURS.get(name, (0.7, 0.7, 0.7))))
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "stack.step"
        asm.export(str(p), exportType="STEP") if hasattr(asm, "export") else asm.save(str(p), exportType="STEP")
        return p.read_bytes()


def _nw(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _m(v: float) -> str:
    """mm with 3 decimals (µm), for the texts"""
    return f"{float(v):.3f}"


def assembly_stl(geo, plate: dict | None = None, dish: dict | None = None) -> dict[str, bytes]:
    """One STL per part (for FEKO and other surface solvers), same placement as the STEP; the port sheet is left out.
    Metal parts at λ/200, the dish at λ/40 (its curvature is gentle, and the file stays small)."""
    from .cad import _memo
    return _memo("asm_stl", _assembly_stl, geo, plate or None, dish or None)


def _assembly_stl(geo, plate, dish) -> dict[str, bytes]:
    import cadquery as cq
    lam0 = wavelength_mm(float(geo.f_ghz))
    out = {}
    with tempfile.TemporaryDirectory() as td:
        for name, shape in assembly_parts(geo, plate, dish).items():
            if name == "port":
                continue
            tol = lam0 / 40 if name == "dish" else max(0.005, lam0 / 200)
            p = Path(td) / f"{name}.stl"
            cq.exporters.export(shape, str(p), exportType="STL", tolerance=tol, angularTolerance=0.1)
            out[name] = p.read_bytes()
    return out


def port_txt(geo, plate: dict | None = None, dish: dict | None = None) -> str:
    """Plain text with where the port, the axis and every part are (IT + EN), to place the port by hand."""
    lay = stack_layout(geo, plate, dish)
    port, pl, d = lay["port"], lay["plate"], lay["dish"]
    za = lay["z_aperture"]
    if pl:
        it_port = (f"Porta: guida {pl['wg']}, modo TE10, rettangolo {_m(pl['wr_b'])} (x) x {_m(pl['wr_a'])} (y) mm "
                   f"centrato sull'asse, nel piano z = {_m(port['z'])} mm, normale +z (verso il feed).\n"
                   f"  Lato largo lungo y: campo E lungo x. Faccia WR della piastrina a z = {_m(-pl['T'])} mm, "
                   f"{_m(port['dist_to_face'])} mm davanti alla porta (sposta qui il piano di riferimento se vuoi "
                   f"S11 alla flangia; il modulo di S11 non cambia).")
        en_port = (f"Port: {pl['wg']} guide, TE10 mode, rectangle {_m(pl['wr_b'])} (x) x {_m(pl['wr_a'])} (y) mm "
                   f"centred on the axis, in the plane z = {_m(port['z'])} mm, normal +z (towards the feed).\n"
                   f"  Broad wall along y: E field along x. The plate's WR face is at z = {_m(-pl['T'])} mm, "
                   f"{_m(port['dist_to_face'])} mm in front of the port (move the reference plane there for S11 at "
                   f"the flange; |S11| does not change).")
        it_parts = (f"  wr_guide        guida {pl['wg']} + flangia, z {_m(port['z'])} ... {_m(-pl['T'])}\n"
                    f"  matching_plate  piastrina lambda/4, z {_m(-pl['T'])} ... 0 ({_nw(len(pl['windows']), 'finestra', 'finestre')})\n")
        en_parts = (f"  wr_guide        {pl['wg']} guide + flange, z {_m(port['z'])} ... {_m(-pl['T'])}\n"
                    f"  matching_plate  lambda/4 plate, z {_m(-pl['T'])} ... 0 ({_nw(len(pl['windows']), 'window', 'windows')})\n")
    else:
        it_port = (f"Porta: guida circolare Ø {_m(2 * port['r'])} mm, modo TE11, cerchio centrato sull'asse nel piano "
                   f"z = {_m(port['z'])} mm, normale +z. Campo E lungo x.")
        en_port = (f"Port: circular guide Ø {_m(2 * port['r'])} mm, TE11 mode, circle centred on the axis in the plane "
                   f"z = {_m(port['z'])} mm, normal +z. E field along x.")
        it_parts = f"  input_guide     guida circolare d'ingresso, z {_m(port['z'])} ... 0\n"
        en_parts = f"  input_guide     circular input guide, z {_m(port['z'])} ... 0\n"
    it_d = en_d = ""
    if d:
        it_d = (f"  dish            parabola prime focus D {_m(d['D'])} mm, f/D {d['fD']:.3f}, fuoco a z = "
                f"{_m(d['z_focus'])} mm (centro di fase del feed), vertice a z = {_m(d['z_vertex'])} mm\n")
        en_d = (f"  dish            prime-focus dish D {_m(d['D'])} mm, f/D {d['fD']:.3f}, focus at z = "
                f"{_m(d['z_focus'])} mm (feed phase centre), vertex at z = {_m(d['z_vertex'])} mm\n")
    return (f"{_title(geo)}\nAssieme per CST e altri simulatori / Assembly for CST and other simulators\n\n"
            "IT\n"
            "Unità mm. Asse del feed = z, apertura verso +z, faccia della base del feed a z = 0.\n"
            f"{it_port}\n"
            "Pezzi nel file STEP (corpi con nome):\n"
            f"  feed            il feed vero (base e fori compresi), z 0 ... {_m(za)}\n{it_parts}{it_d}"
            "  port            foglio sottile nel piano della porta: solo per vederla, non è metallo\n"
            "Polarizzazione reale: V o H ruota solo tutto l'assieme attorno a z.\n"
            + ("Con la parabola usa il solutore integrale (Integral Equation) di CST: evita milioni di celle d'aria.\n"
               if d else "") +
            "\nEN\n"
            "Units mm. Feed axis = z, aperture towards +z, feed base face at z = 0.\n"
            f"{en_port}\n"
            "Parts in the STEP file (named bodies):\n"
            f"  feed            the real feed (base and holes included), z 0 ... {_m(za)}\n{en_parts}{en_d}"
            "  port            thin sheet on the port plane: only to see it, not metal\n"
            "Real polarisation: V or H only rotates the whole assembly about z.\n"
            + ("With the dish use CST's Integral Equation solver: it avoids millions of air cells.\n" if d else ""))


_CST_README = """\
{title}
Macro CST Studio Suite / CST Studio Suite macro

IT
  1) CST Studio Suite: File > New > progetto vuoto MW & RF & Optical (o il modello Antenna > Horn).
  2) Home > Macros > Run Macro... e scegli {macro} (oppure aprila nel VBA Macro Editor e premi Run).
  3) La History List contiene unità (mm, GHz), banda {f_lo:.4g}-{f_hi:.4g} GHz, {model_it},
     contorni aperti (Zmin «open», così la porta resta sul bordo), mesh esaedrica {cells} celle per lambda,
     monitor di campo lontano a {ffs} GHz.
  4) Controlla il modello e avvia il Time Domain Solver. Il campo lontano è in 2D/3D Results > Farfields.
  I pezzi sono in metallo perfetto (PEC): per le perdite assegna il materiale (es. rame).
  {step}: lo stesso assieme in un solo file STEP, pezzi con nome; stl/: un file STL per pezzo (FEKO e altri
  solutori a superfici), stesse coordinate; {ports}: dove sono porta, asse e pezzi.{dish_it}

EN
  1) CST Studio Suite: File > New > empty MW & RF & Optical project (or the Antenna > Horn template).
  2) Home > Macros > Run Macro... and pick {macro} (or open it in the VBA Macro Editor and press Run).
  3) The History List holds units (mm, GHz), band {f_lo:.4g}-{f_hi:.4g} GHz, {model_en},
     open boundaries (Zmin "open", so the port stays on the boundary), hexahedral mesh {cells} cells per lambda,
     far-field monitors at {ffs} GHz.
  4) Check the model and start the Time Domain Solver. Far field: 2D/3D Results > Farfields.
  The parts are perfect metal (PEC): for losses assign a material (e.g. copper).
  {step}: the same assembly in one STEP file, named parts; stl/: one STL file per part (FEKO and other
  surface solvers), same coordinates; {ports}: where the port, the axis and the parts are.{dish_en}
"""


def cst_zip(geo, band_pct: float = 10.0, cells_per_lambda: int = 100, n_ff: int = 3, end_db: float = 40.0,
            name: str | None = None, plate: dict | None = None, dish: dict | None = None) -> bytes:
    """The CST macro, the same model as one assembly STEP, the port/axis text and a README.
    plate: openems_sim.plate_payload(...) for the whole stack WR | λ/4 plate | feed; dish: see stack_layout."""
    f_lo, f_hi, ffs = _freqs(geo.f_ghz, band_pct, n_ff)
    base = name or f"feedlab_{geo.kind}_{geo.f_ghz:g}GHz".replace(".", "p")
    macro, step, ports = base + ".bas", base + "_assieme_assembly.stp", "PORTA_PORT.txt"
    if plate:
        m_it = (f"guida {plate['wg']} con flangia e porta TE10 sul fondo, piastrina lambda/4 e feed in PEC "
                "(S11 visto dalla guida WR)")
        m_en = (f"{plate['wg']} guide with flange and TE10 port at its back, lambda/4 plate and feed in PEC "
                "(S11 seen from the WR)")
    else:
        m_it = "il feed in PEC (solido di rotazione + guida d'ingresso) con la porta TE11 sul fondo della guida"
        m_en = "the feed in PEC (body of revolution + input guide) with the TE11 port at the back of the guide"
    dish_it = dish_en = ""
    if dish:
        dish_it = ("\n  Parabola compresa, nel componente «dish»: per simulare solo il feed escludilo dal calcolo con "
                   "un clic.\n  Per l'insieme parabola + feed usa il solutore integrale (Integral Equation Solver), "
                   "che calcola\n  solo le superfici metalliche e non milioni di celle d'aria.")
        dish_en = ("\n  Dish included, in the \"dish\" component: to simulate the feed alone, exclude it from the run "
                   "with one click.\n  For dish + feed use the Integral Equation Solver, which meshes only the metal "
                   "surfaces\n  instead of millions of air cells.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(macro, cst_macro(geo, band_pct, cells_per_lambda, n_ff, end_db, plate=plate, dish=dish)
                   .encode("ascii", "replace"))
        z.writestr(step, assembly_step(geo, plate, dish))
        for nm, data in assembly_stl(geo, plate, dish).items():
            z.writestr(f"stl/{nm}.stl", data)
        z.writestr(ports, port_txt(geo, plate, dish).replace("\n", "\r\n").encode("utf-8"))
        z.writestr("LEGGIMI_README.txt", _CST_README.format(
            title=_title(geo), macro=macro, f_lo=f_lo, f_hi=f_hi, cells=int(cells_per_lambda),
            ffs=", ".join(f"{x:.4g}" for x in ffs), model_it=m_it, model_en=m_en, step=step, ports=ports,
            dish_it=dish_it, dish_en=dish_en))
        z.writestr("feed.json", json.dumps({"format": "feedlab-feed", "geometry": openems_sim.geometry_payload(geo),
                                            **({"plate": plate} if plate else {}), **({"dish": dish} if dish else {})},
                                           indent=1))
    return buf.getvalue()
