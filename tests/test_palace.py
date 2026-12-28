"""Palace (FEM in frequenza): maglia Gmsh dalla geometria, palace.json e lettura dei risultati (senza Palace). Verifica con Palace vero, W2IMU 24,048 GHz (8/12/2026): S11 -18,8 dB, D 11,35 dBi,
polarizzazione x (cross a 0° -57 dB)."""
import json
import math

import numpy as np
import pytest

from feedlab_core import geometry, openems_sim, palace_sim


def _w2imu():
    return geometry.build("w2imu", 24.048, fD=0.4)


def test_mesh_and_config(tmp_path):
    try:
        import gmsh  # noqa: F401
    except (ImportError, OSError) as e:  # es. libGLU.so.1 mancante sul runner
        pytest.skip(f"gmsh non disponibile: {e}")
    info = palace_sim.mesh_from_geometry(_w2imu(), tmp_path, div_air=4, div_metal=8)
    assert info["n_tets"] > 1000 and len(info["ports"]) == 1 and (tmp_path / "mesh.msh").exists()
    assert info["z_port"] < 0
    cfg = json.loads(palace_sim.write_config(tmp_path, band=(23.0, 25.0, 11)).read_text())
    assert cfg["Boundaries"]["WavePort"][0]["Mode"] == 1
    assert cfg["Solver"]["Linear"]["ComplexCoarseSolve"] is True
    assert cfg["Solver"]["Driven"]["Samples"][0]["Type"] == "Linear"


def test_post_short_dipole(tmp_path):
    """Far field of a short dipole along z (U ~ sin^2 theta): directivity 1.76 dBi."""
    (tmp_path / "postpro").mkdir()
    (tmp_path / "mesh_info.json").write_text(json.dumps({"f0_ghz": 1.0, "z_ref": 0.0, "kind": "dipolo"}))
    (tmp_path / "postpro" / "port-S.csv").write_text("f, s11db, s11arg\n1.0, -20.0, 10.0\n")
    rows = []
    tp = {(t, p) for p in palace_sim.PHIS for t in range(0, 181)} | {(t, p) for t in range(0, 181, 3)
                                                                      for p in range(0, 360, 6)}
    for t, p in sorted(tp):
        th, ph = math.radians(t), math.radians(p)
        a = math.sin(th)                               # E = sin(theta) * theta_hat
        ex, ey, ez = a * math.cos(th) * math.cos(ph), a * math.cos(th) * math.sin(ph), -a * math.sin(th)
        rows.append(f"1.0, 1, {t}, {p}, {ex}, 0, {ey}, 0, {ez}, 0")
    (tmp_path / "postpro" / "farfield-rE.csv").write_text("header\n" + "\n".join(rows) + "\n")
    res = palace_sim.post(tmp_path)
    assert abs(res["Dmax_dbi"] - 1.76) < 0.05 and abs(res["s11_f0_db"] + 20) < 1e-6
    r = openems_sim.load_results(tmp_path / "results.json")
    assert np.allclose(np.abs(r["pattern"].E[[0, 90]]) ** 2, [0.0, 1.5], atol=0.02)   # D(90°) = 1.5


def test_mesh_from_a_thread(tmp_path):
    """The programs mesh from Streamlit's script thread: Gmsh must not install a signal handler there."""
    import threading
    try:
        import gmsh  # noqa: F401
    except (ImportError, OSError) as e:
        pytest.skip(f"gmsh non disponibile: {e}")
    out = {}

    def run():
        try:
            out["n"] = palace_sim.mesh_from_geometry(_w2imu(), tmp_path, div_air=4, div_metal=8)["n_tets"]
        except Exception as e:  # noqa: BLE001
            out["e"] = repr(e)
    t = threading.Thread(target=run)
    t.start()
    t.join()
    assert out.get("n", 0) > 1000, out


def test_a_program_without_servers_computes_on_this_pc(monkeypatch, tmp_path):
    """cm-FeedLab (Ivan 28/12/2026: only Palace, no servers): settings left by another build change nothing."""
    from feedlab_core import openems_local, openems_remote, openems_why, palace_local, product, servers
    monkeypatch.setenv("FEEDLAB_CONFIG", str(tmp_path))
    monkeypatch.setattr(product, "FULL_WAVE", True)
    servers.add("192.0.2.10", "ivan")
    openems_local.save_settings(palace_where="remote", openems_where="remote")
    assert palace_local.where() == "remote" and servers.all_servers()
    monkeypatch.setattr(product, "SERVERS", False)
    assert palace_local.where() == "pc" and openems_remote.where() == "pc" and servers.all_servers() == []
    assert "server" not in openems_why.text("body", "it") and "server" not in openems_why.text("body", "en")
