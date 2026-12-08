# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Tab «Palace (FEM in frequenza)» of the openEMS page, shared by the FeedLab programs (test of the Pro editions).

Frequency-domain full-wave analysis with Palace (tetrahedral FEM, like the CST F-Solver): guided installation (WSL on
Windows, native on Linux), a new analysis of the project's feed (circular input guide, TE11 wave port), and the
background run in the same queue as openEMS (the jobs show up in ③ Simulazioni, the results in ④ Risultati).
Programs call render(S, geo).
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import streamlit as _st

from . import i18n, palace_local, palace_sim

st = i18n.wrap(_st)

QUALITY = {  # mesh: wavelength divided by ... (air, metal of the feed)
    "Prova veloce": (5.0, 10.0),
    "Buona": (6.0, 16.0),
    "Fine (verifica di convergenza)": (6.0, 24.0),
}


@_st.cache_data(show_spinner=False, ttl=30)
def _find() -> dict:
    return palace_local.find()


@_st.cache_data(show_spinner=False, ttl=60)
def _checks() -> list:
    return palace_local.checks()


def _install_file(path=None):
    with st.spinner(i18n.tr("Scarico e preparo Palace (qualche minuto)...")):
        try:
            r = palace_local.install(path, log=lambda m: None)
            _find.clear()
            _checks.clear()
            if r.get("ok"):
                st.success(r["message"])
            else:
                st.error(r["message"])
        except Exception as e:                     # noqa: BLE001
            st.error(i18n.tr("Installazione non riuscita: {e}").format(e=e))


def _install(S) -> bool:
    """Guided installation. Windows: checks of the PC, WSL enabled by the program (administrator + restart, the
    program reopens by itself), then FeedLab's own small Linux with Palace imported in WSL. Linux: one archive."""
    f = _find()
    if f["ok"]:
        st.success(f["message"])
        return True
    if palace_local.IS_WIN:
        if palace_local.pending() == "after_wsl":
            st.info(i18n.tr("Bentornato: dopo il riavvio si continua da qui. Se WSL risulta attivo, premi «Installa "
                            "Palace»."))
        st.markdown(i18n.tr("**Installazione guidata.** Palace gira su Linux: FeedLab usa il Linux di Windows "
                            "(WSL) con una sua piccola distribuzione già pronta, senza utenti da creare. I passi:"))
        rows = _checks()
        for c in rows:
            icon = "✅" if c["ok"] else ("⚪" if c["ok"] is None else "❌")
            st.markdown(f"{icon} **{i18n.tr(c['name'])}** — {c['detail']}")
            if c["ok"] is False:
                st.caption("➜ " + i18n.tr(c["fix"]))
        if st.button("🔄 Ricontrolla", key="pal_recheck"):
            _checks.clear()
            _find.clear()
            st.rerun()
        wsl_ok = any(c["name"].startswith("WSL") and c["ok"] for c in rows)
        vt_bad = any(c["name"].startswith("Virtualizzazione") and c["ok"] is False for c in rows)
        if vt_bad:
            st.warning(i18n.tr("Prima attiva la virtualizzazione nel BIOS/UEFI (istruzioni sopra), poi ricontrolla."))
        if not wsl_ok:
            if st.button("🐧 Attiva WSL (chiede conferma a Windows, poi riavvia il PC)", key="pal_wsl",
                         disabled=vt_bad):
                ok = palace_local.start_wsl_install()
                st.toast(i18n.tr("Conferma la finestra di Windows, aspetta la fine e riavvia: il programma si riapre "
                                 "da solo e continua.") if ok else
                         i18n.tr("Non sono riuscito ad avviare l'installazione di WSL."))
            return False
    if st.button("⬇️ Installa Palace", key="pal_install"):
        _install_file()
    pat = "feedlab-wsl-…tar.gz" if palace_local.IS_WIN else "palace-…-linux-x86_64.tar.gz"
    up = st.file_uploader(i18n.tr("oppure l'archivio già scaricato ({p})").format(p=pat), type=["gz"], key="pal_tar")
    if up is not None and st.button("Installa da questo archivio", key="pal_install_tar"):
        p = Path(tempfile.gettempdir()) / up.name
        p.write_bytes(up.getvalue())
        _install_file(p)
    return False


def render(S, geo) -> None:
    st.subheader("Palace: analisi in frequenza a tetraedri (come il F-Solver di CST)")
    st.caption("Metodo agli elementi finiti in frequenza, maglia di tetraedri che segue la forma vera del feed. "
               "Palace (awslabs, open source) gira su Linux; su Windows dentro WSL. Una frequenza per volta, oppure "
               "una banda con lo sweep veloce adattivo. I risultati si aprono in ④ Risultati come quelli di openEMS.")
    ready = _install(S)
    st.divider()
    if geo is None:
        st.info("Progetta prima un feed: Palace simula il feed del progetto.")
        return
    f0 = float(geo.f_ghz)
    st.caption(i18n.tr("Feed {k} a {f:.3f} GHz, alimentato dalla sua guida circolare (modo TE11).").format(
        k=geo.kind, f=f0))
    c = st.columns(2)
    q = c[0].selectbox("Maglia", list(QUALITY), index=1, key="pal_q",
                       help="«Buona» per i risultati; «Fine» per controllare che non cambino più")
    band_on = c[1].checkbox("Banda (sweep veloce)", value=False, key="pal_band",
                            help="S11 su tutta la banda con poche soluzioni vere; il diagramma resta a f0")
    da, dm = QUALITY[q]
    band = None
    if band_on:
        c3 = st.columns(3)
        lo = c3[0].number_input("Da (GHz)", 0.1, 400.0, round(0.95 * f0, 3), format="%.3f", key="pal_lo")
        hi = c3[1].number_input("A (GHz)", 0.1, 400.0, round(1.05 * f0, 3), format="%.3f", key="pal_hi")
        n = c3[2].number_input("Punti", 5, 401, 41, key="pal_n")
        band = (float(lo), float(hi), int(n))
    if not st.button("▶️ Prepara la maglia e avvia in background", disabled=not ready, key="pal_run"):
        if not ready:
            st.caption("Installa prima Palace (sopra).")
        return
    try:
        with st.spinner(i18n.tr("Maglia di tetraedri (Gmsh)...")):
            jd = palace_local.create_job(geo.kind, lambda d: palace_sim.mesh_from_geometry(
                geo, d, div_air=da, div_metal=dm), f0, band=band, kind=geo.kind)
        m = json.loads((jd / "job.json").read_text())["mesh"]
        palace_local.start([jd])
        st.success(i18n.tr("Avviata: {n} tetraedri, circa {u:.1f} milioni di incognite, memoria stimata {r} GB. "
                           "L'avanzamento è in ③ Simulazioni.").format(n=m["n_tets"], u=m["unknowns_est"] / 1e6,
                                                                       r=m["ram_gb_est"]))
    except Exception as e:                         # noqa: BLE001
        st.error(i18n.tr("Non si può avviare: {e}").format(e=e))
