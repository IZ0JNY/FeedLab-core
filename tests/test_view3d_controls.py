# SPDX-License-Identifier: GPL-3.0-or-later
"""Same 3D mouse controls in every app: orbit rotation, no wheel zoom."""
import plotly.graph_objects as go

from feedlab_core import view3d


def test_3d_figure_gets_orbit_and_no_wheel_zoom():
    fig = go.Figure(go.Mesh3d(x=[0, 1, 0], y=[0, 0, 1], z=[0, 0, 0], i=[0], j=[1], k=[2]))
    cfg = view3d.controls(fig, {"displaylogo": False})
    assert fig.layout.scene.dragmode == "orbit"
    assert cfg["scrollZoom"] is False and cfg["displaylogo"] is False


def test_2d_figure_untouched():
    fig = go.Figure(go.Scatter(x=[0, 1], y=[0, 1]))
    assert view3d.controls(fig, None) == {}
    assert fig.layout.scene.dragmode is None


def test_patch_reaches_top_level_st_plotly_chart():
    import streamlit
    view3d.patch_streamlit()
    assert getattr(streamlit.plotly_chart.__func__, "_fl_3d", False)
    assert "__flWheel3" in view3d.wheel_html() and "stopImmediatePropagation" in view3d.wheel_html()
