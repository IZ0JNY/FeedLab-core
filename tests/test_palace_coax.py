"""Palace with the feeds of cm-FeedLab: coaxial probes (lumped ports) and STEP models."""
from types import SimpleNamespace

import numpy as np
import pytest

from feedlab_core import geometry, i18n_catalog, palace_sim, product

COAX = {"backshort_t": 1.5, "probe_z": [11.7], "angles": [0.0], "probe_len": 12.2, "rod_diam": 1.27, "gap": 0.8,
        "z0_ohm": 50.0, "connector": "SMA"}


def _pipe():
    """A plain pipe feed at 5.76 GHz: inner radius 18 mm, wall 2.5, 60 mm long."""
    wall = [(18.0, 0.0), (20.5, 0.0), (20.5, 60.0), (18.0, 60.0)]
    return SimpleNamespace(kind="tubo", f_ghz=5.76, params={}, polygons=[np.array(wall)], r_input=18.0, r_aperture=18.0,
                           z_aperture=60.0, outer_radius=20.5)


def test_plain_feed_needs_no_program_class():
    import pickle
    f = palace_sim.plain_feed(_pipe(), {"kind": "tubo"})
    g = pickle.loads(pickle.dumps(f))
    assert g.r_input == 18.0 and g.payload == {"kind": "tubo"} and type(g).__module__ == "types"


def test_program_feed_names_come_first(monkeypatch):
    assert geometry.feed_name("kb2sa_x") == "kb2sa_x"
    monkeypatch.setattr(product, "FEED_NAMES", {"kb2sa_x": "KB2SA, un choke profondo"})
    assert geometry.feed_name("kb2sa_x") == "KB2SA, un choke profondo"


@pytest.mark.parametrize("angles", [[0.0], [0.0, 90.0]])
def test_mesh_coax_ports(tmp_path, angles):
    pytest.importorskip("gmsh", exc_type=ImportError)
    cx = dict(COAX, angles=angles, probe_z=[11.7, 25.0][:len(angles)])
    info = palace_sim.mesh_isolated(palace_sim.plain_feed(_pipe(), {"kind": "tubo"}), tmp_path, fn="mesh_coax", coax=cx,
                                    div_air=4.0, div_metal=8.0)
    assert [p["type"] for p in info["ports"]] == ["lumped"] * len(angles)
    assert [p["direction"] for p in info["ports"]] == ["+X", "+Y"][:len(angles)]
    assert info["n_tets"] > 1000 and info["geometry"] == {"kind": "tubo"}


def test_step_without_names_is_explained(tmp_path):
    pytest.importorskip("gmsh", exc_type=ImportError)
    import subprocess
    import sys
    step = tmp_path / "box.step"
    subprocess.run([sys.executable, "-c", "import gmsh,sys\ngmsh.initialize()\ngmsh.model.occ.addBox(0,0,0,5,5,5)\n"
                    "gmsh.model.occ.synchronize()\ngmsh.write(sys.argv[1])", str(step)], check=True, capture_output=True)
    with pytest.raises(Exception, match="PEC"):
        palace_sim.mesh_isolated(str(step), tmp_path / "o", fn="mesh_from_step", f0_ghz=5.76)


def test_new_texts_are_translated():
    it = {a for v in vars(i18n_catalog).values() if isinstance(v, list) for a, *_ in v if isinstance(a, str)}
    for t in ("Cosa simulare", "Un modello STEP (feed, o feed + parabola)", "Porta alimentata"):
        assert t in it
