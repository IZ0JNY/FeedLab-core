"""A feed from a STEP file -> openEMS (openems_step): axis, input guide, exact primitives, script."""
import zipfile
import io

import pytest

cq = pytest.importorskip("cadquery")
pytest.importorskip("shapely")

from feedlab_core import cad, geometry, openems_step  # noqa: E402

F0 = 24.048


def test_round_horn_exact_profile(tmp_path):
    g = geometry.build("pickett_potter", F0, fD=0.6)
    p = cad.export_step(g, tmp_path / "pp.stp")
    G = openems_step.import_step(p, F0)
    assert G["port"]["kind"] == "circ"
    assert G["port"]["r"] == pytest.approx(g.r_input, abs=1e-3)
    assert G["z_aperture"] == pytest.approx(g.z_aperture, abs=1e-3)
    rot = [q for q in G["prims"] if q["kind"] == "rot"]
    assert len(rot) == 1
    prof = {(round(r, 3), round(z, 3)) for r, z in zip(*rot[0]["pts"])}
    assert prof == {(round(float(r), 3), round(float(z), 3)) for r, z in g.polygons[0]}


@pytest.mark.parametrize("ang", [90, -90])
def test_pyramidal_horn_along_x_turned(tmp_path, ang):
    g = geometry.build_rect(F0, 0.6, wg="WR-42")
    body = cad.solid(g).rotate((0, 0, 0), (0, 1, 0), ang).translate((5, -3, 2))      # axis along x, off centre
    p = tmp_path / "pyr.stp"
    cq.exporters.export(body, str(p), exportType="STEP")
    G = openems_step.import_step(p, F0)
    assert G["params"]["axis"] == "x"
    P = G["port"]
    assert P["kind"] == "rect"
    assert P["a"] == pytest.approx(10.668, abs=2e-3) and P["b"] == pytest.approx(4.318, abs=2e-3)
    assert G["fine_lo"][2] == pytest.approx(0.0, abs=1e-6)
    assert G["z_aperture"] == pytest.approx(g.params["input_length"] + g.params["axial_length"], abs=1e-2)
    # the WR opening is centred on the axis, broad wall along y: the slab nearest the input face has it as a hole
    assert any(q["kind"] == "poly" for q in G["prims"])
    cfg = openems_step.default_config(G)
    src = openems_step.make_script(G, tmp_path / "run", cfg).read_text()
    compile(src, "sim_step.py", "exec")
    assert "AddRectWaveGuidePort" in src
    z = zipfile.ZipFile(io.BytesIO(openems_step.scripts_zip(G, cfg)))
    assert {"sim_step.py", "feed.json", "LEGGIMI_README.txt"} <= set(z.namelist())
    rows = openems_step.report_rows(G, "it")
    assert rows and all(set(r) == {"Solido", "Nel modello openEMS"} for r in rows)
    e = openems_step.mesh_estimate(G, cfg)
    assert e["cells"] > 1e5


def test_no_opening_is_refused(tmp_path):
    p = tmp_path / "block.stp"
    cq.exporters.export(cq.Workplane("XY").box(10, 10, 10), str(p), exportType="STEP")
    with pytest.raises(ValueError):
        openems_step.import_step(p, F0)
