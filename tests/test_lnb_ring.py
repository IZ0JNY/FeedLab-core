# SPDX-License-Identifier: GPL-3.0-or-later
"""Adapter ring for the LNB holder (feedlab_core.lnb_ring)."""
import re

import pytest

from feedlab_core import geometry, lnb_ring as L


@pytest.fixture(scope="module")
def geo():
    return geometry.build("w2imu", 10.368, fD=0.6)


def test_neck_is_the_input_guide(geo):
    nk = L.neck(geo)
    assert nk.d == pytest.approx(2 * (geo.r_input + geo.params["wall"]), abs=0.05)
    assert 0 < nk.z0 < nk.z1 < geo.z_aperture


def test_ring_inner_is_the_neck_and_screws_fit(geo):
    r = L.design(geo, 40, 20)
    assert r.d_in == L.neck(geo).d and r.d_out == 40 and r.height == 20
    assert r.screw in L.SCREWS and r.screw_len in L.SCREW_LENGTHS


def test_thick_wall_gets_screw_and_nut(geo):
    nk = L.neck(geo)
    r = L.design(geo, nk.d + 24, 20)
    assert r.screw == "M3" and r.nut


def test_outer_not_larger_than_neck_is_refused(geo):
    r = L.design(geo, L.neck(geo).d + 0.5, 20)
    assert r.warnings[0][0] == "too_thin"


def test_step_two_halves_and_stl_print_layout(geo, tmp_path):
    cq = pytest.importorskip("cadquery")
    r = L.design(geo, 40, 20)
    st = cq.importers.importStep(str(L.export_step(r, tmp_path / "r.stp")))
    sol = st.solids().vals()
    assert len(sol) == 2
    bb = st.val().BoundingBox()
    assert bb.xlen == pytest.approx(40, abs=0.01) and bb.zlen == pytest.approx(20, abs=0.01)
    a, b = L.print_layout(r)
    ba, bb_ = a.val().BoundingBox(), b.val().BoundingBox()
    assert ba.zmin == pytest.approx(0, abs=1e-6) and bb_.zmin == pytest.approx(0, abs=1e-6)   # flat on the bed
    assert ba.ymin - bb_.ymax == pytest.approx(L.PRINT_GAP + L.KERF, abs=0.01)                   # apart
    assert (tmp_path / "r.stl").exists() is False
    assert L.export_stl(r, tmp_path / "r.stl").stat().st_size > 1000


def test_rect_horn_has_no_round_neck():
    g = geometry.build_rect(10.368, 0.6)
    assert not L.is_round(g)


def test_texts_both_languages():
    for k, t in L.TEXTS.items():
        assert set(t) == {"it", "en"}, k
    en = " ".join(t["en"] for t in L.TEXTS.values())
    for w in (" della ", " con ", " il ", " è ", "anello", "viti"):
        assert w not in en, w
    assert "PETG" in L.text("mat_body", "it") and "consigliato" in L.text("mat_body", "it")
    assert not re.search(r"\d,\d", en)


def test_no_duplicate_text_keys():
    import ast, inspect
    src = inspect.getsource(L)
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "TEXTS":
            keys = [k.value for k in node.value.keys]
            assert len(keys) == len(set(keys)), [k for k in keys if keys.count(k) > 1]


def test_closing_text_names_screw_and_length(geo):
    r = L.design(geo, L.neck(geo).d + 24, 20)
    t = L.text("screws", "it", s=r.screw, L=r.screw_len, k=L.KERF)
    assert t.startswith("Chiusura") and f"{r.screw} × {r.screw_len} mm" in t


def test_short_neck_suggests_a_longer_neck(geo):
    nk = L.neck(geo)
    free = max(hi - lo for lo, hi in nk.free)
    r = L.design(geo, 40, free + 10)
    k, kw = next(w for w in r.warnings if w[0] == "too_tall")
    assert kw["x"] >= 10
    assert "Allunga il collo del feed di almeno" in L.text(k, "it", **kw)
    assert "longer" in L.text(k, "en", **kw)
