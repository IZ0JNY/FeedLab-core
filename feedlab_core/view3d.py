# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Camera fit for the plotly 3D views: the part fills 90 % of the frame and stays whole (Ivan, 2026-12-02).

Orthographic camera (Ivan, 2026-12-02: with the perspective camera close up, round plates looked bent). In
orthographic projection plotly's size on screen does not depend on the camera distance nor on the frame width:
an axis with aspectratio 1 spans K_ORTHO of the frame height (measured). The part keeps its true proportions and
is scaled through aspectratio until the larger of its two projected extents is `fill` of the frame (width counted
with the frame aspect `ratio` = width / height); the camera looks at the middle of the part.
"""
from __future__ import annotations

import numpy as np

K_ORTHO = 0.463


def _pts(fig):
    xs, ys, zs = [], [], []
    for tr in fig.data:
        x, y, z = getattr(tr, "x", None), getattr(tr, "y", None), getattr(tr, "z", None)
        if x is None or y is None or z is None:
            continue
        a = np.array([x, y, z], dtype=float).T
        a = a[np.isfinite(a).all(axis=1)]
        if len(a):
            xs.append(a)
    return np.vstack(xs) if xs else np.zeros((1, 3))


def _norm(fig):
    v = _pts(fig)
    lo, hi = v.min(0), v.max(0)
    rng = hi - lo
    asp = np.maximum(rng / max(rng.max(), 1e-9), 0.02)
    return (v - lo) / np.where(rng > 0, rng, 1.0) * asp - asp / 2


def _basis(direction):
    d0 = np.asarray(direction, float)
    d0 = d0 / np.linalg.norm(d0)
    r = np.cross(-d0, np.array([0.0, 0.0, 1.0]))
    if np.linalg.norm(r) < 1e-6:
        r = np.array([1.0, 0.0, 0.0])
    r /= np.linalg.norm(r)
    return d0, r, np.cross(r, -d0)


def shape_ratio(fig, direction) -> float:
    """Vertical / horizontal extent of the part as seen from `direction` (orthographic): sizes the frame."""
    c = _norm(fig)
    _, r, u = _basis(direction)
    return float(np.ptp(c @ u) / max(np.ptp(c @ r), 1e-9))


def fit(fig, direction, ratio: float, fill: float = 0.90):
    """Set aspectratio (true proportions) and the camera eye of `fig` (plotly figure with one 3D scene)."""
    c = _norm(fig)
    asp = np.maximum(np.ptp(c, axis=0), 0.02)
    d0, r, u = _basis(direction)
    pu, pr = c @ u, c @ r
    k = fill / (K_ORTHO * max(np.ptp(pu), np.ptp(pr) / ratio, 1e-9))
    sh = k * ((pu.max() + pu.min()) / 2 * u + (pr.max() + pr.min()) / 2 * r)
    e = sh + d0 * 4.0 * k                   # far enough not to clip the part (the distance does not change the size)
    a = asp * k
    fig.update_layout(scene_aspectmode="manual", scene_aspectratio=dict(x=a[0], y=a[1], z=a[2]),
                      scene_camera=dict(eye=dict(x=e[0], y=e[1], z=e[2]), center=dict(x=sh[0], y=sh[1], z=sh[2]),
                                        projection=dict(type="orthographic")))
    return fig


# ------------------------------------------------------------------ metal surface style (Ivan, 2026-12-04)
# Flat shading on the coarse mesh drew every facet of the horn as a vertical stripe, and plotly's own light came
# out differently on different faces with the orthographic camera (some tops black, some white, measured). The
# shading is computed here instead and passed as vertex colours: smooth normals (OpenCascade gives every face of
# the solid its own vertices, so round faces look round and the edges between faces stay sharp), a light from the
# upper left of the first view and a soft highlight, like a CAD program. It is the same on every PC and graphics
# card (no WebGL lighting), and it turns with the part when the view is rotated.
FINE_ANGLE = 0.05          # rad: curved faces in ≈ 3° segments
EDGE_DEG = 28.0            # an edge between two faces bent more than this is drawn as a thin dark line
AMBIENT, DIFFUSE, SPECULAR, SHINE = 0.5, 0.6, 0.2, 24.0
_FLAT_LIGHT = dict(ambient=1.0, diffuse=0.0, specular=0.0, roughness=1.0, fresnel=0.0)


def _rgb(color: str) -> np.ndarray:
    c = color.strip()
    if c.startswith("#"):
        h = c.lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return np.array([int(h[k:k + 2], 16) for k in (0, 2, 4)], float)
    if c.startswith("rgb"):
        return np.array([float(x) for x in c[c.index("(") + 1:c.index(")")].split(",")[:3]], float)
    return np.array([160.0, 165.0, 170.0])


def vertex_normals(v, f) -> np.ndarray:
    v, f = np.asarray(v, float), np.asarray(f, int)
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])      # area weighted
    vn = np.zeros_like(v)
    for k in range(3):
        np.add.at(vn, f[:, k], n)
    return vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-30)


def shade(v, f, color: str, eye) -> list:
    """Vertex colours of the metal look seen from `eye` (direction towards the camera, plot frame)."""
    e = np.asarray(eye, float)
    e = e / max(np.linalg.norm(e), 1e-12)
    up = np.array([0.0, 0.0, 1.0]) if abs(e[2]) < 0.98 else np.array([0.0, 1.0, 0.0])
    right = np.cross(up, e)                     # screen right (camera looks along −e)
    right /= max(np.linalg.norm(right), 1e-12)
    up_s = np.cross(e, right)
    L = e * 0.75 + up_s * 0.55 - right * 0.35   # from the upper left, a little in front
    L /= np.linalg.norm(L)
    H = (L + e) / np.linalg.norm(L + e)
    n = vertex_normals(v, f)
    dl = np.abs(n @ L)                          # two-sided: hole walls and open thread surfaces too
    sp = np.abs(n @ H) ** SHINE
    base = _rgb(color)
    c = base[None, :] * (AMBIENT + DIFFUSE * dl)[:, None] + 255.0 * SPECULAR * sp[:, None]
    c = np.clip(c, 0, 255).astype(int)
    return [f"rgb({r},{g},{b})" for r, g, b in c]


def surface(v=None, f=None, color: str = "#a0a5aa", eye=(1.3, -1.45, 1.2), **kw) -> dict:
    """Mesh3d keyword arguments of the smooth metal look (extra keywords win). With v, f the colour is shaded
    per vertex (see shade); without them a plain colour with plotly's flat ambient light."""
    out = {"flatshading": False, "lighting": _FLAT_LIGHT, "color": color}     # color: the part's colour (legend)
    if v is not None and f is not None and len(f):
        out["vertexcolor"] = shade(v, f, color, eye)                       # plotly draws these instead
    out.update(kw)
    return out


def feature_edges(v, f, deg: float = EDGE_DEG) -> np.ndarray:
    """Sharp edges of a triangle mesh as polyline rows (x, y, z) with NaN rows between segments: the outline of
    the faces (base, holes, steps) that makes a grey part readable. Vertices are welded by position first, so
    the edges between two faces of the solid are found even if each face has its own vertices; the seam of a
    cylinder (two faces meeting flat) is not an edge."""
    v = np.asarray(v, float)
    f = np.asarray(f, int)
    if not len(f):
        return np.zeros((0, 3))
    scale = max(float(np.ptp(v, axis=0).max()), 1e-9)
    key = np.round(v / (scale * 1e-6)).astype(np.int64)
    _, weld = np.unique(key, axis=0, return_inverse=True)
    weld = weld.ravel()
    fw = weld[f]
    tri = v[f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ok = np.linalg.norm(n, axis=1) > 1e-12 * scale * scale
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
    e = np.concatenate([fw[:, [0, 1]], fw[:, [1, 2]], fw[:, [2, 0]]])
    fid = np.tile(np.arange(len(f)), 3)
    keep = ok[fid] & (e[:, 0] != e[:, 1])
    e, fid = np.sort(e[keep], axis=1), fid[keep]
    order = np.lexsort((e[:, 1], e[:, 0]))
    e, fid = e[order], fid[order]
    same = np.all(e[1:] == e[:-1], axis=1)
    cos_t = np.cos(np.radians(deg))
    sharp = []
    i = 0
    while i < len(e):
        j = i + 1
        while j < len(e) and same[j - 1]:
            j += 1
        fs = fid[i:j]
        if j - i == 1 or np.min(n[fs] @ n[fs[0]]) < cos_t:     # open border, or a bend between two faces
            sharp.append(e[i])
        i = j
    if not sharp:
        return np.zeros((0, 3))
    pos = np.zeros((weld.max() + 1, 3))
    pos[weld] = v
    s = np.asarray(sharp)
    out = np.full((len(s) * 3, 3), np.nan)
    out[0::3], out[1::3] = pos[s[:, 0]], pos[s[:, 1]]
    return out


def edge_trace(v, f, color: str = "#3d4247", width: float = 1.5, deg: float = EDGE_DEG):
    """Scatter3d of the sharp edges (no hover, no legend), or None for a mesh without any."""
    import plotly.graph_objects as go
    e = feature_edges(v, f, deg)
    if not len(e):
        return None
    return go.Scatter3d(x=e[:, 0], y=e[:, 1], z=e[:, 2], mode="lines", hoverinfo="skip", showlegend=False, name="",
                        line=dict(color=color, width=width))


# ------------------------------------------------------------------------------------- 3D controls in the apps
_3D_TYPES = ("mesh3d", "surface", "scatter3d", "cone", "isosurface", "volume", "streamtube")


def _title_below_bar(fig) -> None:
    """The title of a 3D view goes under the chart's bar: a long title ran under the buttons (🔍+ / 🔍− and the
    others) and was hidden by them (Ivan 9/12/2026)."""
    t = fig.layout.title.text if fig.layout.title else None
    if not t:
        return
    lines = t.count("<br>") + 1
    top = fig.layout.margin.t if fig.layout.margin and fig.layout.margin.t is not None else 100
    fig.update_layout(title=dict(yref="container", y=1, yanchor="top", pad=dict(t=34)),
                      margin=dict(t=max(top, 34 + 20 * lines + 8)))


def controls(fig, config: dict | None = None) -> dict:
    """The same mouse behaviour on every 3D view of mm-FeedLab and cm-FeedLab (Ivan, 9/12/2026):
    - free rotation in every direction (plotly «orbit»): with «turntable» the view stopped at the poles;
    - the mouse wheel never zooms: it scrolls the page. Zoom, pan and rotation from the buttons of the 3D bar.
    Sets the figure's scenes and returns the plotly config to pass to st.plotly_chart (figures without 3D: config
    unchanged)."""
    cfg = dict(config or {})
    try:
        if not any(getattr(t, "type", "") in _3D_TYPES for t in fig.data):
            return cfg
        fig.update_layout(scene_dragmode="orbit")      # update_scenes skips a scene the figure never set
        _title_below_bar(fig)
    except Exception:
        return cfg
    cfg["scrollZoom"] = False
    cfg.setdefault("displayModeBar", True)
    # plotly's «Zoom» (drag) does nothing with the orthographic camera: the bar has 🔍+ / 🔍− instead (ZOOM_JS)
    cfg["modeBarButtonsToRemove"] = list(dict.fromkeys(list(cfg.get("modeBarButtonsToRemove") or []) + ["zoom3d"]))
    return cfg


def patch_streamlit() -> None:
    """Applies controls() to every st.plotly_chart of the app (columns, tabs and containers too): call once at the
    start of the app."""
    from streamlit.elements.plotly_chart import PlotlyMixin
    if getattr(PlotlyMixin.plotly_chart, "_fl_3d", False):
        return
    orig = PlotlyMixin.plotly_chart

    def plotly_chart(self, figure_or_data=None, *a, **k):
        if hasattr(figure_or_data, "data") and hasattr(figure_or_data, "update_layout"):
            k["config"] = controls(figure_or_data, k.get("config"))
        return orig(self, figure_or_data, *a, **k)
    plotly_chart._fl_3d = True
    PlotlyMixin.plotly_chart = plotly_chart
    # st.plotly_chart is the main area's method bound when streamlit was imported: patching the class alone left
    # every top-level chart with plotly's defaults (turntable, wheel zoom), only charts in columns/tabs changed
    import streamlit
    from streamlit.delta_generator_singletons import get_dg_singleton_instance
    streamlit.plotly_chart = get_dg_singleton_instance().main_dg.plotly_chart


# the wheel over a 3D view: plotly's 3D scenes take the wheel event even with scrollZoom off, so the page did not
# scroll. One listener on the page, before plotly sees the event: the page scrolls, the view never zooms.
WHEEL_FLAG = "__flWheel3"
WHEEL_JS = r"""  D.addEventListener('wheel', e => {
    const gd = e.target && e.target.closest && e.target.closest('.js-plotly-plot');
    const fl = gd && gd._fullLayout, ids = fl && fl._subplots && fl._subplots.gl3d;
    if (!ids || !ids.length) return;
    if (gd._context && gd._context._scrollZoom) gd._context._scrollZoom.gl3d = false;
    for (const id of ids) { const sc = fl[id] && fl[id]._scene; if (sc && sc.camera) sc.camera.enableWheel = false; }
    e.stopImmediatePropagation();            // plotly never sees it: the page scrolls
  }, {capture: true, passive: true});
"""


def wheel_html() -> str:
    """HTML for a 0-height st.components.v1.html: copies WHEEL_JS into the page itself once (a listener left in the
    component's iframe died whenever Streamlit replaced the iframe)."""
    import json
    code = "(function () { const P = window, D = document; " + WHEEL_JS + "\n})();"
    return ("<script>(function () { const P = window.parent; if (P[" + json.dumps(WHEEL_FLAG) + "]) return; "
            "P[" + json.dumps(WHEEL_FLAG) + "] = true; const s = P.document.createElement('script'); "
            "s.textContent = " + json.dumps(code).replace("</", "<\\/") + "; "
            "P.document.head.appendChild(s); })();</script>")


# 🔍+ / 🔍− in the bar of every 3D view, and the 3D views of hidden tabs give their WebGL back (Ivan 9/12/2026)
ZOOM_FLAG = "__flZoom1"
ZOOM_JS = r"""  // 🔍+ / 🔍− in the bar of every 3D view (Ivan 9/12/2026: «deve funzionare l'avanti e indietro»). The
  // views use an orthographic camera, where plotly's own «Zoom» tool (drag) changes nothing: the buttons scale
  // the scene like plotly's own wheel zoom does in orthographic mode (glplot aspect ratio), and keep it.
  const ICON = (plus) => '<svg viewBox="0 0 24 24" width="17" height="17"><circle cx="10" cy="10" r="6.5" '
    + 'fill="none" stroke="currentColor" stroke-width="2"/><path d="M15 15l6 6" stroke="currentColor" '
    + 'stroke-width="2.4" stroke-linecap="round"/><path d="M6.5 10h7' + (plus ? 'M10 6.5v7' : '') + '" '
    + 'stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
  // 2D and polar figures too (Ivan 10/12/2026: «zoom + e zoom − in TUTTE le figure»): the axes shrink around
  // their center (cartesian), the radial range shrinks from the outside in (polar: the top of the lobe grows)
  const zoom2 = (gd, k) => {
    if (!P.__flZoomFlat) return;
    const fl = gd._fullLayout, Pl = P.Plotly, up = {};
    if (!fl || !Pl) return;
    for (const ax of ['xaxis', 'yaxis']) for (const id of (fl._subplots && fl._subplots[ax]) || []) {
      const name = ax.slice(0, 5) + id.slice(1), a = fl[name];
      if (!a || !a.range || a.fixedrange || a.type === 'category') continue;
      const r0 = Number(a.range[0]), r1 = Number(a.range[1]);
      if (!isFinite(r0) || !isFinite(r1)) continue;
      const c = (r0 + r1) / 2, h = (r1 - r0) / 2 / k;
      up[name + '.range'] = [c - h, c + h]; up[name + '.autorange'] = false;
    }
    for (const id of (fl._subplots && fl._subplots.polar) || []) {
      const a = fl[id] && fl[id].radialaxis;
      if (!a || !a.range) continue;
      const r0 = Number(a.range[0]), r1 = Number(a.range[1]);
      up[id + '.radialaxis.range'] = [r1 - (r1 - r0) / k, r1]; up[id + '.radialaxis.autorange'] = false;
    }
    if (Object.keys(up).length) { try { Pl.relayout(gd, up); } catch (err) {} }
  };
  const zoom = (gd, k) => {
    zoom2(gd, k);
    const fl = gd._fullLayout, ids = (fl && fl._subplots && fl._subplots.gl3d) || [];
    for (const id of ids) {
      const sc = fl[id] && fl[id]._scene;
      if (!sc || !sc.glplot) continue;
      const a = sc.glplot.getAspectratio();
      gd.__flAsp0 = gd.__flAsp0 || {};
      if (!gd.__flAsp0[id]) gd.__flAsp0[id] = {x: a.x, y: a.y, z: a.z};
      sc.glplot.setAspectratio({x: a.x * k, y: a.y * k, z: a.z * k});
      try { sc.saveLayout(fl); } catch (err) {}
      try { sc.glplot.redraw(); } catch (err) {}
    }
  };
  const add = () => {
    for (const gd of D.querySelectorAll('.js-plotly-plot')) {
      const fl = gd._fullLayout, sp = (fl && fl._subplots) || {};
      if (!(P.__flZoomFlat ? ['gl3d', 'xaxis', 'polar'] : ['gl3d']).some(t => sp[t] && sp[t].length)) continue;
      const bar = gd.querySelector('.modebar');
      if (!bar) continue;
      const old = bar.querySelector('.fl-zoom');
      if (old) {                               // the language may have changed: tooltips follow it
        const bs = old.querySelectorAll('a'), en = P.__flZoomLang === 'en';
        if (bs.length === 2) { bs[0].setAttribute('data-title', en ? 'Zoom in' : 'Ingrandisci');
                               bs[1].setAttribute('data-title', en ? 'Zoom out' : 'Rimpicciolisci'); }
        continue;
      }
      const g = D.createElement('div');
      g.className = 'modebar-group fl-zoom';
      g.style.display = 'inline-flex';
      for (const [plus, k, it, en] of [[true, 1.25, 'Ingrandisci', 'Zoom in'], [false, 0.8, 'Rimpicciolisci', 'Zoom out']]) {
        const b = D.createElement('a');
        b.className = 'modebar-btn';
        b.setAttribute('rel', 'tooltip');
        b.setAttribute('data-title', P.__flZoomLang === 'en' ? en : it);   // language from Python
        b.innerHTML = ICON(plus);
        b.style.color = 'rgba(68,68,68,.75)';
        b.addEventListener('click', ev => { ev.preventDefault(); ev.stopPropagation(); zoom(gd, k); });
        g.appendChild(b);
      }
      bar.insertBefore(g, bar.firstChild);
      // 🏠 also undoes 🔍+ / 🔍− (they change the aspect ratio, which plotly's reset leaves as it is)
      const home = bar.querySelector('[data-attr="resetDefault"], [data-attr="resetLastSave"]');
      if (home) home.addEventListener('click', () => setTimeout(() => {
        const f2 = gd._fullLayout;
        for (const id of (f2 && f2._subplots && f2._subplots.gl3d) || []) {
          const sc = f2[id] && f2[id]._scene, a0 = gd.__flAsp0 && gd.__flAsp0[id];
          if (sc && sc.glplot && a0) { sc.glplot.setAspectratio(a0); try { sc.saveLayout(f2); } catch (err) {} }
        }
      }, 50));
    }
  };
  // A browser keeps only ~16 WebGL views alive: Streamlit draws the 3D views of every tab at once, so the oldest
  // ones went blank (Ivan 9/12/2026: the plate in Assembly). The views of the hidden tabs give their WebGL back
  // and are drawn again when their tab is shown; a view that lost it anyway is drawn again.
  const live = () => {
    const Pl = P.Plotly;
    if (!Pl) return;
    for (const gd of D.querySelectorAll('.js-plotly-plot')) {
      const fl = gd._fullLayout, is3d = fl && fl._subplots && fl._subplots.gl3d && fl._subplots.gl3d.length;
      const shown = gd.offsetParent !== null && gd.getBoundingClientRect().width > 0;
      if (is3d && !shown && !gd.__flSaved) {
        gd.__flSaved = {data: gd.data, layout: gd.layout, config: gd._context};
        try { Pl.purge(gd); } catch (err) {}
      } else if (gd.__flSaved && shown && !(gd._fullLayout && gd._fullLayout._subplots)) {
        const sv = gd.__flSaved; gd.__flSaved = null;
        try { Pl.newPlot(gd, sv.data, sv.layout, sv.config); } catch (err) {}
      } else if (is3d && shown) {
        const lost = fl._subplots.gl3d.some(id => { const sc = fl[id] && fl[id]._scene;
          return sc && sc.glplot && sc.glplot.gl && sc.glplot.gl.isContextLost(); });
        if (lost) { try { Pl.newPlot(gd, gd.data, gd.layout, gd._context); } catch (err) {} }
      }
    }
  };
  setInterval(() => { live(); add(); }, 700);
"""


def zoom_html(lang: str = "it", flat: bool = False) -> str:
    """HTML for a 0-height st.components.v1.html: copies ZOOM_JS into the page itself once. `lang` (it / en) is the
    language of the buttons' tooltips: Streamlit leaves the page's own lang attribute at «en» (Ivan 9/12/2026).
    flat=True puts the buttons on the 2D and polar charts too (mm-FeedLab, Ivan 10/12/2026)."""
    import json
    code = "(function () { const P = window, D = document; " + ZOOM_JS + "\n})();"
    return ("<script>(function () { const P = window.parent; P.__flZoomLang = " + json.dumps(lang) + "; "
            "P.__flZoomFlat = " + json.dumps(flat) + "; "
            "if (P[" + json.dumps(ZOOM_FLAG) + "]) return; "
            "P[" + json.dumps(ZOOM_FLAG) + "] = true; const s = P.document.createElement('script'); "
            "s.textContent = " + json.dumps(code).replace("</", "<\\/") + "; "
            "P.document.head.appendChild(s); })();</script>")


HINT = {"it": "Rotella: scorre la pagina · trascina: ruota in ogni direzione · 🔍+ / 🔍− nella barra del grafico: "
              "ingrandisci e rimpicciolisci · 🏠: torna alla vista intera",
        "en": "Wheel: scrolls the page · drag: rotates in every direction · 🔍+ / 🔍− in the chart's bar: zoom in "
              "and out · 🏠: back to the whole view"}
