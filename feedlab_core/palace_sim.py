# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Full-wave analysis in the FREQUENCY domain with Palace (awslabs, open-source FEM, tetrahedra).

The same idea as the CST F-Solver: an unstructured tetrahedral mesh (Gmsh) of the feed, solved frequency by
frequency (adaptive fast sweep for a band). The results are written in the same `results.json` format as openEMS
(feedlab_core.openems_sim), so the openEMS result tabs read them unchanged.

Pieces:
  * mesh_from_geometry(geo, ...)   feed of revolution (FeedGeometry) fed by its circular input guide: TE11 wave port
                                   at the end of a short piece of guide, air sphere with an absorbing boundary
  * write_config(job_dir, ...)     palace.json (absorbing boundary of order 2, far field on the same boundary)
  * run_job(job_dir)               the job script: runs Palace (feedlab_core.palace_local), then post-processing
  * post(job_dir)                  S11, far field -> results.json + status.json

Palace (Linux; on Windows inside WSL) is installed by feedlab_core.palace_local. Gmsh comes from pip.
Units: mm in the meshes, GHz for frequencies.
"""
from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

import numpy as np

C0_MM_GHZ = 299.792458                    # c in mm*GHz
PHIS = [0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0]
# Physical groups shared by every mesh
AIR, PEC, ABC, PORT0 = 1, 10, 20, 30      # ports: 31, 32, ...


# ------------------------------------------------------------------ status (same file as the openEMS scripts)
def status(jd: Path, stage: str, **kw) -> None:
    p = Path(jd) / "status.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    d.update(kw, stage=stage, solver="palace", t=time.time())
    tmp = p.with_suffix(".json.tmp")
    for _ in range(40):                    # Windows: retry while the program is reading status.json
        try:
            tmp.write_text(json.dumps(d), encoding="utf-8")
            os.replace(tmp, p)
            break
        except OSError:
            time.sleep(0.05)


def _gmsh():
    try:
        import gmsh
    except OSError as e:  # Linux without libGLU/libXcursor: la libreria gmsh non si carica
        raise RuntimeError(
            f"Gmsh non si carica ({e}). Su Linux installa le librerie grafiche: "
            "sudo apt install libglu1-mesa libxcursor1 libxinerama1 libxft2") from e
    if not gmsh.isInitialized():
        # interruptible=False: no SIGINT handler, which Python allows only in the main thread (the program meshes
        # from Streamlit's script thread: «signal only works in main thread», 2026-12-08)
        gmsh.initialize(readConfigFiles=False, interruptible=False)
    gmsh.option.setNumber("General.Terminal", 0)
    return gmsh


def _size_fields(gmsh, lam, div_air, fine: list[tuple[list[int], float, float]], threads: int = 1):
    """Background mesh size: lam/div_air in the air, `size` within `dist` of each list of surfaces."""
    fd = gmsh.model.mesh.field
    ths = []
    for surfs, size, dist in fine:
        if not surfs:
            continue
        d = fd.add("Distance")
        fd.setNumbers(d, "SurfacesList", surfs)
        fd.setNumber(d, "Sampling", 40)
        t = fd.add("Threshold")
        fd.setNumber(t, "InField", d)
        fd.setNumber(t, "SizeMin", size)
        fd.setNumber(t, "SizeMax", lam / div_air)
        fd.setNumber(t, "DistMin", 0.0 if size > 1 else 1.0)
        fd.setNumber(t, "DistMax", dist)
        ths.append(t)
    mn = fd.add("Min")
    fd.setNumbers(mn, "FieldsList", ths)
    fd.setAsBackgroundMesh(mn)
    for k, v in {"Mesh.MeshSizeExtendFromBoundary": 0, "Mesh.MeshSizeFromPoints": 0,
                 "Mesh.MeshSizeFromCurvature": 12, "Mesh.MeshSizeMax": lam / div_air,
                 "Mesh.Algorithm3D": 10, "Mesh.MshFileVersion": 2.2,
                 # one thread: HXT with several threads crashed (segmentation fault) on some feeds, 2026-12-09
                 "General.NumThreads": int(threads or 1)}.items():
        gmsh.option.setNumber(k, v)


def _finish(gmsh, out: Path, info: dict) -> dict:
    gmsh.model.mesh.generate(3)
    info["n_tets"] = int(sum(len(t) for t in gmsh.model.mesh.getElements(3)[1]))
    # unknowns of the order-2 Nedelec space: about 7 per tetrahedron (measured, 2026-12)
    info["unknowns_est"] = int(7.0 * info["n_tets"])
    info["ram_gb_est"] = round(1.0 + 7.5 * info["unknowns_est"] / 1e6, 1)
    gmsh.write(str(out / "mesh.msh"))
    gmsh.finalize()
    (out / "mesh_info.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return info


# ------------------------------------------------------------------ mesh: feed of revolution, waveguide input
def mesh_from_geometry(geo, out: str | Path, f0_ghz: float | None = None, div_air: float = 6.0,
                       div_metal: float = 14.0, air_lambda: float = 0.75, guide_lambda: float = 0.6,
                       ellipticity: float = 0.01, overlap: float = 0.0, threads: int = 1) -> dict:
    """Feed of revolution (geo.polygons, r-z, input at z = 0, radius geo.r_input) with a piece of its circular
    input guide behind it (guide_lambda wavelengths, wall as thick as the feed's), the TE11 wave port on the guide's
    end, everything in a sphere of air with an absorbing boundary.

    The circular TE11 mode is degenerate (any polarisation): only along the port guide the cross-section is made
    `ellipticity` (1 %) narrower in x, so that the port's first mode is the x-polarised one (E along the short
    axis, as TE10 in a rectangular guide; E along x as in openEMS). Its reflection at the step to the round guide is below -50 dB."""
    from .geometry import RECT_KINDS
    if geo.kind in RECT_KINDS:
        raise ValueError("Palace: per ora solo feed a sezione circolare (non trombe rettangolari o diagonali)")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    f0 = float(f0_ghz or geo.f_ghz)
    lam = C0_MM_GHZ / f0
    R_IN = float(geo.r_input)
    gmsh = _gmsh()
    gmsh.clear()
    occ = gmsh.model.occ
    metal = []
    for poly in geo.polygons:
        p = [tuple(map(float, q)) for q in np.asarray(poly)]
        if p[0] == p[-1]:
            p = p[:-1]
        pts = [occ.addPoint(r, 0, z) for r, z in p]
        ln = [occ.addLine(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
        sf = occ.addPlaneSurface([occ.addCurveLoop(ln)])
        metal += [d for d in occ.revolve([(2, sf)], 0, 0, 0, 0, 0, 1, 2 * math.pi) if d[0] == 3]
    zmin = min(float(np.min(np.asarray(p)[:, 1])) for p in geo.polygons)
    zmax = max(float(np.max(np.asarray(p)[:, 1])) for p in geo.polygons)
    w = max(0.5, min(0.1 * R_IN, 0.05 * lam))
    L = max(guide_lambda * lam, 1.5 * R_IN) + max(0.0, zmin)
    z0 = min(0.0, zmin) - L                                # port plane
    rmax = float(geo.outer_radius)
    zc = 0.5 * (z0 + zmax)
    Rs = math.hypot(rmax + w, 0.5 * (zmax - z0) + w) + air_lambda * lam
    sph = occ.addSphere(0, 0, zc, Rs)
    # the guide ends exactly where the feed starts (overlap 0): the old 1 µm overlap left sliver faces that Gmsh
    # could not mesh on some feeds («Impossible to mesh periodic surface», Dual-Flare, 2026-12-09)
    ovl = float(overlap)
    block = occ.addCylinder(0, 0, z0 - w, 0, 0, L + w + ovl, R_IN + w)    # guide wall, back plate, inside
    guide = occ.addCylinder(0, 0, z0, 0, 0, L + ovl, R_IN)               # the air inside the port guide
    if ellipticity > 0:
        occ.dilate([(3, guide)], 0, 0, 0, 1.0 - ellipticity, 1.0 + ellipticity, 1.0)
    occ.synchronize()
    solid = occ.fuse([(3, block)], metal)[0]
    air, _ = occ.cut([(3, sph)], solid)
    air, _ = occ.fuse(air, [(3, guide)])
    occ.synchronize()
    vols = [t for d, t in gmsh.model.getEntities(3)]
    bnd = gmsh.model.getBoundary([(3, t) for t in vols], oriented=False)
    surfs = sorted({abs(s) for _, s in bnd})
    sph_s = [s for s in surfs if gmsh.model.getType(2, s) == "Sphere"]
    port_s = []
    for s in surfs:
        if s in sph_s:
            continue
        b = gmsh.model.getBoundingBox(2, s)
        if abs(b[2] - z0) < 1e-6 and abs(b[5] - z0) < 1e-6 and max(abs(b[0]), abs(b[3])) < R_IN + 1e-3:
            port_s.append(s)
    if not port_s:
        raise RuntimeError("Palace: wave port surface not found")
    pec_s = [s for s in surfs if s not in sph_s and s not in port_s]
    gmsh.model.addPhysicalGroup(3, vols, AIR, "air")
    gmsh.model.addPhysicalGroup(2, pec_s, PEC, "pec")
    gmsh.model.addPhysicalGroup(2, sph_s, ABC, "abc")
    gmsh.model.addPhysicalGroup(2, port_s, PORT0 + 1, "port1")
    ports = [{"index": 1, "attr": PORT0 + 1, "type": "wave"}]
    _size_fields(gmsh, lam, div_air, [(pec_s, lam / div_metal, 0.5 * lam), (port_s, lam / div_metal, 0.3 * lam)],
                 threads=threads)
    info = {"source": "geometry", "kind": geo.kind, "f0_ghz": f0, "lam_mm": lam, "Rs": Rs, "zc": zc, "z_port": z0,
            "z_ref": float(geo.z_aperture), "ports": ports, "div_air": div_air, "div_metal": div_metal}
    try:                     # the feed's profile, for FeedLab's mode-matching curve in the results (Ivan 10/12)
        from .openems_sim import geometry_payload
        info["geometry"] = geometry_payload(geo)
    except Exception:        # noqa: BLE001
        pass
    return _finish(gmsh, out, info)

# ------------------------------------------------------------------ mesh in a separate process
_MESH_CHILD = """import sys, json, pickle
sys.path.insert(0, sys.argv[4])
from feedlab_core import palace_sim
geo = pickle.load(open(sys.argv[1], "rb"))
info = palace_sim.mesh_from_geometry(geo, sys.argv[2], **json.loads(sys.argv[3]))
print("MESH_OK", info["n_tets"])
"""
# tried in order: a crash or a refusal of Gmsh on one is retried with the next
MESH_ATTEMPTS = ({"overlap": 0.0}, {"overlap": 1e-3}, {"overlap": 0.3})


def mesh_isolated(geo, out: str | Path, timeout: float = 1200, **kw) -> dict:
    """mesh_from_geometry in a separate Python process: if Gmsh crashes (it can, with a segmentation fault) the
    program stays up and the error is shown; on a failure the next of MESH_ATTEMPTS is tried."""
    import pickle
    import subprocess
    import sys
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    pk = out / "geometry.pkl"
    pk.write_bytes(pickle.dumps(geo))
    app = str(Path(__file__).resolve().parents[1])
    py = sys.executable
    if py.lower().endswith("pythonw.exe"):          # pythonw has no stdout
        alt = Path(py).with_name("python.exe")
        py = str(alt) if alt.exists() else py
    errs = []
    for a in MESH_ATTEMPTS:
        args = {**kw, **a}
        try:
            r = subprocess.run([py, "-c", _MESH_CHILD, str(pk), str(out), json.dumps(args), app], capture_output=True,
                               text=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            errs.append("tempo scaduto")
            continue
        if r.returncode == 0 and "MESH_OK" in r.stdout and (out / "mesh_info.json").exists():
            try:
                pk.unlink()
            except OSError:
                pass
            return json.loads((out / "mesh_info.json").read_text(encoding="utf-8"))
        last = [ln for ln in (r.stderr or "").strip().splitlines() if ln.strip()]
        errs.append(last[-1][:200] if last else ("Gmsh si è chiuso di colpo (codice %s)" % r.returncode))
    raise RuntimeError("la maglia di tetraedri non si riesce a fare per questo feed (%s). Prova un'altra maglia o "
                       "usa openEMS." % "; ".join(dict.fromkeys(errs)))


# ------------------------------------------------------------------ Palace configuration
def write_config(jd: str | Path, f0_ghz: float | None = None, band: tuple[float, float, int] | None = None,
                 order: int = 2, excite: int = 1, adaptive_tol: float = 1e-3) -> Path:
    """palace.json in the job folder. band = (f_min, f_max, n) adds an adaptive fast sweep (S-parameters);
    the far field is computed at f0."""
    jd = Path(jd)
    info = json.loads((jd / "mesh_info.json").read_text(encoding="utf-8"))
    f0 = float(f0_ghz or info["f0_ghz"])
    tp = [[t, p] for p in PHIS for t in range(0, 181)]
    tp += [[t, p] for t in range(0, 181, 3) for p in range(0, 360, 6)]
    lumped, wave = [], []
    for p in info["ports"]:
        e = {"Index": p["index"], "Attributes": [p["attr"]], "Excitation": p["index"] == excite}
        if p["type"] == "lumped":
            lumped.append(dict(e, R=p["R"], Direction=p["direction"]))
        else:
            wave.append(dict(e, Mode=1, Offset=0.0))
    samples = [{"Type": "Point", "Freq": [f0], "SaveStep": 1}]
    if band:
        samples.insert(0, {"Type": "Linear", "MinFreq": float(band[0]), "MaxFreq": float(band[1]),
                           "NSample": int(band[2]), "SaveStep": 0})
    bnd = {"PEC": {"Attributes": [PEC]}, "Absorbing": {"Attributes": [ABC], "Order": 2},
           "Postprocessing": {"FarField": {"Attributes": [ABC], "ThetaPhis": tp}}}
    if lumped:
        bnd["LumpedPort"] = lumped
    if wave:
        bnd["WavePort"] = wave
    cfg = {"Problem": {"Type": "Driven", "Verbose": 2, "Output": "postpro"},
           "Model": {"Mesh": "mesh.msh", "L0": 1.0e-3},
           "Domains": {"Materials": [{"Attributes": [AIR]}]},
           "Boundaries": bnd,
           "Solver": {"Order": int(order), "Device": "CPU",
                      "Driven": {"Samples": samples, **({"AdaptiveTol": adaptive_tol} if band else {})},
                      # the complex coarse solve is what makes GMRES converge on antennas (2026-12 tests)
                      "Linear": {"Type": "Default", "KSPType": "GMRES", "Tol": 1e-6, "MaxIts": 600,
                                 "MaxSize": 150, "ComplexCoarseSolve": True}}}
    p = jd / "palace.json"
    p.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    info.update(f0_ghz=f0, band=list(band) if band else None, order=order, excite=excite)
    (jd / "mesh_info.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return p


# ------------------------------------------------------------------ post-processing
def _read_csv(p: Path) -> np.ndarray:
    return np.loadtxt(p, delimiter=",", skiprows=1, ndmin=2)


def post(jd: str | Path) -> dict:
    """postpro/ -> results.json (feedlab-openems-results v2, solver = palace)."""
    jd = Path(jd)
    info = json.loads((jd / "mesh_info.json").read_text(encoding="utf-8"))
    f0 = float(info["f0_ghz"])
    S = _read_csv(jd / "postpro" / "port-S.csv")
    S = S[np.argsort(S[:, 0])]
    freq = S[:, 0]
    s11 = 10 ** (S[:, 1] / 20) * np.exp(1j * np.radians(S[:, 2]))
    s21 = 10 ** (S[:, 3] / 20) * np.exp(1j * np.radians(S[:, 4])) if S.shape[1] >= 5 else None
    ff = _read_csv(jd / "postpro" / "farfield-rE.csv")
    ff = ff[np.isclose(ff[:, 0], ff[np.argmin(np.abs(ff[:, 0] - f0)), 0])]
    th, ph = np.radians(ff[:, 2]), np.radians(ff[:, 3])
    E = ff[:, 4:10:2] + 1j * ff[:, 5:10:2]
    eth = np.stack([np.cos(th) * np.cos(ph), np.cos(th) * np.sin(ph), -np.sin(th)], 1)
    eph = np.stack([-np.sin(ph), np.cos(ph), np.zeros_like(ph)], 1)
    Et, Ep = (E * eth).sum(1), (E * eph).sum(1)
    k_mm = 2 * math.pi * f0 / C0_MM_GHZ
    ref = np.exp(-1j * k_mm * float(info.get("z_ref", 0.0)) * np.cos(th))   # phase reference as openEMS (Z_REF)
    Et, Ep = Et * ref, Ep * ref
    U = np.abs(Et) ** 2 + np.abs(Ep) ** 2
    # radiated power on the regular grid (theta 3 deg, phi 6 deg); the poles appear once (duplicates removed)
    T, P = np.arange(0, 181, 3.0), np.arange(0, 360, 6.0)
    key = {(a, b): u for a, b, u in zip(ff[:, 2], ff[:, 3], U)}
    pole = {t: float(U[np.isclose(ff[:, 2], t)].mean()) for t in (0.0, 180.0) if np.isclose(ff[:, 2], t).any()}
    UU = np.array([[key.get((t, p), pole.get(t, np.nan)) for p in P] for t in T])
    prad_n = float(np.trapezoid(np.nanmean(UU, 1) * 2 * np.pi * np.sin(np.radians(T)), np.radians(T)))
    Dmax = 10 * math.log10(4 * math.pi * U.max() / prad_n)
    theta = np.arange(0.0, 181.0)

    def cut(p, A):
        m = np.isclose(ff[:, 3], p) & (ff[:, 2] == np.round(ff[:, 2]))
        t, a = ff[m, 2], A[m]
        j0 = np.where(np.isclose(ff[:, 2], 0.0))[0]
        if j0.size and not np.isclose(t, 0).any():          # theta = 0 kept only once: project it on this plane
            pr = math.radians(p)
            v = E[j0[0]] * ref[j0[0]]
            a0 = v @ np.array([math.cos(pr), math.sin(pr), 0.0]) if A is Et else v @ np.array([-math.sin(pr), math.cos(pr), 0.0])
            t, a = np.r_[0.0, t], np.r_[a0, a]
        o = np.argsort(t)
        return np.interp(theta, t[o], a[o].real) + 1j * np.interp(theta, t[o], a[o].imag)

    Etc = np.stack([cut(p, Et) for p in PHIS], 1)
    Epc = np.stack([cut(p, Ep) for p in PHIS], 1)
    # normalise so that |E|^2 is directivity (linear): D = 4 pi U / Prad
    nrm = math.sqrt(4 * math.pi / prad_n)
    Etc, Epc = Etc * nrm, Epc * nrm

    def _l(a):
        return [float(x) for x in np.asarray(a).ravel()] if np.ndim(a) == 1 else np.asarray(a).tolist()

    cut0 = dict(f_ghz=f0, theta=_l(theta), phis=PHIS, Et_re=Etc.real.tolist(), Et_im=Etc.imag.tolist(),
                Ep_re=Epc.real.tolist(), Ep_im=Epc.imag.tolist(), Dmax_nf2ff_dbi=Dmax, Prad=1.0)
    stats = {}
    try:
        stats = json.loads((jd / "palace_stats.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    out = dict(format="feedlab-openems-results", version=2, solver="palace",
               meta=dict(kind=info.get("kind", ""), f0_ghz=f0, params={}, label=info.get("label", "")),
               mesh=dict(n_tets=info.get("n_tets"), unknowns_est=info.get("unknowns_est"), order=info.get("order")),
               timing=dict(stats, total_s=stats.get("palace_s")), config=dict(solver="palace", order=info.get("order")),
               freq_ghz=_l(freq), s11_re=_l(s11.real), s11_im=_l(s11.imag),
               **({"s21_re": _l(s21.real), "s21_im": _l(s21.imag)} if s21 is not None else {}),
               ff=[cut0], sphere=None, phase_ref="z = %.1f mm" % float(info.get("z_ref", 0.0)),
               theta=cut0["theta"], phis=PHIS, Et_re=cut0["Et_re"], Et_im=cut0["Et_im"],
               Ep_re=cut0["Ep_re"], Ep_im=cut0["Ep_im"], Dmax_dbi=Dmax, Prad=1.0, cells_per_lambda=None,
               geometry=info.get("geometry") or {})
    (jd / "results.json").write_text(json.dumps(out), encoding="utf-8")
    i0 = int(np.argmin(np.abs(freq - f0)))
    return {"s11_f0_db": float(20 * np.log10(abs(s11[i0]) + 1e-15)), "Dmax_dbi": float(Dmax),
            **({"s21_f0_db": float(20 * np.log10(abs(s21[i0]) + 1e-15))} if s21 is not None else {})}


# ------------------------------------------------------------------ the job (run by the background queue)
def run_job(jd: str | Path) -> int:
    from . import palace_local
    jd = Path(jd)
    t0 = time.time()
    try:
        status(jd, "setup")
        meta = json.loads((jd / "job.json").read_text(encoding="utf-8"))
        status(jd, "fdtd", note="Palace")          # same stage name as openEMS: the job list shows it as running
        rc = palace_local.run_palace(jd, np_=int(meta.get("np") or 0), threads=int(meta.get("threads") or 0))
        if rc != 0 or not (jd / "postpro" / "port-S.csv").exists():
            raise RuntimeError("Palace è terminato con codice %s (vedi run.log / palace.log)" % rc)
        status(jd, "nf2ff")
        res = post(jd)
        status(jd, "done", total_s=time.time() - t0, **res)
        print("Palace: S11 @ f0 = %.1f dB, Dmax = %.2f dBi, %.0f s" % (res["s11_f0_db"], res["Dmax_dbi"],
                                                                        time.time() - t0), flush=True)
        return 0
    except Exception as e:                          # noqa: BLE001 - reported in status.json and the log
        import traceback
        traceback.print_exc()
        status(jd, "error", error=str(e))
        return 1


JOB_SCRIPT = '''# Palace job (auto-generated by FeedLab-core). Runs Palace on mesh.msh + palace.json, then writes results.json.
import os, sys
sys.path.insert(0, r"@@APP@@")
from feedlab_core.palace_sim import run_job
sys.exit(run_job(os.path.dirname(os.path.abspath(__file__))))
'''
