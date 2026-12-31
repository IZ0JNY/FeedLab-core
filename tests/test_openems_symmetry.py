# SPDX-License-Identifier: GPL-3.0-or-later
"""Quarter model of the openEMS script: the PMC wall must be exactly on y = 0. openEMS applies it half a cell inside
the first mesh line, so the first cell has to straddle the plane (-h/2, +h/2); the far-field image is about y = 0."""
import importlib.util
import sys
import types

import numpy as np
import pytest

from feedlab_core import geometry, openems_sim, plate


class _Any:
    """Accepts every call of the CSXCAD objects the script does not depend on."""
    def __getattr__(self, name):
        return lambda *a, **k: _Any()


class _Grid:
    def __init__(self):
        self.lines = {}

    def SetDeltaUnit(self, u):
        pass

    def SetLines(self, ax, v):
        self.lines[ax] = np.array(sorted(float(x) for x in v))

    def GetLines(self, ax):
        return self.lines[ax]


class _CSX(_Any):
    def __init__(self):
        self.grid = _Grid()

    def GetGrid(self):
        return self.grid


class _FDTD(_Any):
    def __init__(self, **kw):
        pass

    def SetBoundaryCond(self, bc):
        self.bc = bc

    def SetCSX(self, csx):
        self.grid = csx.grid

    def AddCircWaveGuidePort(self, nr, start, stop, *a, **kw):
        self.port = (start, stop, kw)

    AddRectWaveGuidePort = AddCircWaveGuidePort

    def CreateNF2FFBox(self, name, start, stop, **kw):
        self.box = list(start)
        return types.SimpleNamespace(start=start, **kw)


def _build(tmp_path, monkeypatch, symmetry, with_plate=False):
    csx, ems, const = (types.ModuleType(n) for n in ("CSXCAD", "openEMS", "openEMS.physical_constants"))
    csx.ContinuousStructure, ems.openEMS, const.C0 = _CSX, _FDTD, 299792458.0
    for m in (csx, ems, const):
        monkeypatch.setitem(sys.modules, m.__name__, m)
    monkeypatch.setitem(sys.modules, "CSXCAD.SmoothMeshLines", None)     # the script's own subdivision
    geo = geometry.build("w2imu_oe2igl", 10.368, fD=0.6)
    pl = openems_sim.plate_payload(plate.design_plate(10.368, "WR-90", 2 * geo.r_input, "V")) if with_plate else {}
    p = openems_sim.make_deep_script(geo, tmp_path, openems_sim.DeepConfig(symmetry=symmetry, cells_per_lambda=40, plate=pl))
    spec = importlib.util.spec_from_file_location("sim_under_test", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build(str(tmp_path)), geo, pl


@pytest.mark.parametrize("with_plate", [False, True])
def test_quarter_model_pmc_wall_is_on_the_axis(tmp_path, monkeypatch, with_plate):
    m, geo, pl = _build(tmp_path, monkeypatch, 4, with_plate)
    f = m["FDTD"]
    x, y = f.grid.lines["x"], f.grid.lines["y"]
    assert f.bc[0] == "PEC" and f.bc[2] == "PMC"
    assert x[0] == 0.0                                            # the PEC wall is on its line
    assert y[0] < 0 and y[0] == pytest.approx(-y[1])              # the PMC wall is in the middle of the first cell
    assert np.diff(y).min() > 0 and y[1] - y[0] <= m["info"]["res_mm"] * 1.001
    wall = 0.5 * pl["wr_a"] if with_plate else geo.r_input
    assert np.abs(y - wall).min() < 1e-6                          # the guide wall is still a mesh line
    start, _, kw = f.port
    assert start[1] == y[1]                                       # not half way between two lines
    if not with_plate:
        assert kw["local_origin"][:2] == [0.0, 0.0]               # the mode is still referred to the axis
    assert f.box[1] == y[0] and m["nf2ff"].start[1] == 0.0 and m["nf2ff"].mirror[2] == 2


@pytest.mark.parametrize("symmetry", [1, 2])
def test_full_and_half_models_keep_the_line_on_the_axis(tmp_path, monkeypatch, symmetry):
    m, _, _ = _build(tmp_path, monkeypatch, symmetry)
    y = m["FDTD"].grid.lines["y"]
    assert 0.0 in y and np.allclose(y, -y[::-1])
    assert m["FDTD"].bc[2] != "PMC"
