# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""FeedLab PRO, tab ① of openEMS: where openEMS runs, this PC or the server already connected for Palace (optional).
Programs call render_where(S) at the top of their openEMS installation section and ready() before a launch."""
from __future__ import annotations

import time

import streamlit as _st

from . import i18n, openems_remote, palace_remote

st = i18n.wrap(_st)

WHERE = {"pc": "💻 Questo PC", "remote": "🗄️ Sui server"}


def servers_bg_forget() -> None:
    from . import servers
    servers.bg_forget("oems_state")


def _state(key: tuple) -> dict:
    # in the background: the page never waits for the server (Ivan 10/12/2026 «lentissima»)
    from . import servers

    def _go():
        try:
            return openems_remote.state()
        except Exception as e:                     # noqa: BLE001
            return {"version": "", "state": "", "progress": "", "tail": "", "error": str(e)}
    return servers.bg(("oems_state",) + tuple(key), _go, max_age=60, wait=4,
                      default={"version": "", "state": "", "progress": "", "tail": "", "error": ""})


def _key() -> tuple:
    cfg = palace_remote.config()
    return (cfg.get("host"), cfg.get("user"))


def ready() -> bool:
    """openEMS will run on the servers and at least one has it installed (FeedLab PRO 0.9: more servers)."""
    if openems_remote.where() != "remote":
        return False
    from . import servers
    return any(servers.latest(s, max_age=30, wait=4).get("openems")
               for s in servers.all_servers() if s["enabled"])


def render_where(S) -> str:
    """The choice and, for the server, its installation. Returns "pc" or "remote" (only "pc" without a server)."""
    cfg = palace_remote.config()
    if not cfg:
        st.caption(i18n.tr("💡 FeedLab PRO: collegando un server per Palace (scegli F-Solver · Palace, sezione ①) "
                           "anche openEMS può girare lì, con il PC spento."))
        return "pc"
    cur = openems_remote.where()
    w = st.radio(i18n.tr("Dove calcola openEMS"), list(WHERE), index=list(WHERE).index(cur), horizontal=True,
                 key="oems_where", format_func=lambda k: i18n.tr(WHERE[k]),
                 help=i18n.tr("Server online: le simulazioni vanno nella coda del server appena le avvii e girano "
                              "una dopo l'altra anche con il PC spento; i risultati arrivano quando riapri FeedLab "
                              "PRO. Opzionale: il PC resta libero."))
    if w != cur:
        openems_remote.set_where(w)
        cur = w
    if cur != "remote":
        return "pc"
    from . import app_servers
    app_servers.summary(S, "openems")
    return "remote"


def _render_one_server(S, cfg) -> str:
    """Before 0.9: openEMS on the one server (kept for reference; the «🗄️ Server» tab does it for every server)."""
    s = _state(_key())
    building = s.get("state") == "running"
    if s.get("error"):
        st.error(i18n.tr("Server non raggiungibile: {e}").format(e=s["error"]))
    elif s.get("version"):
        st.success(i18n.tr("openEMS {v} pronto sul server {h}: le nuove simulazioni partono lì.").format(
            v=s["version"], h=cfg["host"]))
    elif building:
        st.info("⏳ " + i18n.tr("openEMS è in compilazione sul server: {p}. Circa 10–20 minuti, una volta sola; va "
                               "avanti anche se chiudi FeedLab PRO.").format(p=s.get("progress") or ""))
    else:
        if s.get("state") == "error":
            st.error(i18n.tr("Compilazione di openEMS non riuscita sul server:") + "\n\n" + (s.get("tail") or "")[-400:])
        st.markdown(i18n.tr("openEMS non è ancora installato sul server. FeedLab PRO lo compila lì da solo "
                            "(openEMS {t} con i binding Python, circa 10–20 minuti, una volta sola).").format(
                                t=openems_remote.OPENEMS_TAG))
    c = st.columns(3)
    if c[0].button("🔄 Ricontrolla", key="oems_r_recheck"):
        servers_bg_forget()
        _st.rerun()
    if not s.get("version") and not building and not s.get("error"):
        if c[1].button(i18n.tr("⬇️ Installa openEMS sul server"), key="oems_r_install", type="primary"):
            try:
                r = openems_remote.start_build()
                servers_bg_forget()
                st.info("⏳ " + i18n.tr(r["message"]))
            except Exception as e:                 # noqa: BLE001
                st.error(i18n.tr("Installazione non riuscita: {e}").format(e=i18n.tr(str(e))))
    if s.get("version") or building or s.get("state") == "error":
        with st.expander(i18n.tr("🖥️ Terminale del server: compilazione di openEMS"), expanded=building):
            @_st.fragment(run_every=5 if building else None)
            def _show():
                try:
                    txt = openems_remote.build_log()
                except Exception as e:             # noqa: BLE001
                    txt = str(e)
                _st.code("\n".join(txt.splitlines()[-25:]) or i18n.tr("(vuoto)"), language=None)
                _st.caption(i18n.tr("Aggiornato alle {t}").format(t=time.strftime("%H:%M:%S")) +
                            (" · " + i18n.tr("si aggiorna da solo ogni 5 secondi") if building else ""))
            _show()
    return "remote"


def render_web(S) -> None:
    """The optional status page on the server (password + HTTPS), to follow the simulations from a phone."""
    from . import web_status
    w = web_status.config()
    with st.expander(i18n.tr("📱 Pagina web per seguire le simulazioni dal cellulare (opzionale)"),
                     expanded=False):
        st.caption(i18n.tr("Una pagina sul server, con password e HTTPS: mostra la coda del server (Palace e "
                           "openEMS) e cosa sta calcolando FeedLab PRO sul PC. Si aggiorna da sola ogni 30 secondi. "
                           "FeedLab PRO resta sul PC."))
        if w.get("url"):
            st.success(i18n.tr("Pagina attiva: {u}").format(u=w["url"]))
            st.markdown(f"[{w['url']}]({w['url']})")
            if w.get("self_signed"):
                st.caption(i18n.tr("Certificato fatto dal server: la prima volta il browser chiede di accettarlo "
                                   "(«Avanzate» → «Procedi»)."))
        with st.form("web_form"):
            pw = st.text_input(i18n.tr("Password della pagina (almeno 8 caratteri)"), type="password",
                               help=i18n.tr("Sul server resta solo un'impronta cifrata della password. Il nome utente "
                                            "chiesto dal browser può essere qualsiasi."))
            go = st.form_submit_button(i18n.tr("Cambia la password") if w.get("url") else
                                       i18n.tr("🌐 Attiva la pagina sul server"), type="primary")
        if go:
            try:
                with st.spinner(i18n.tr("Preparo la pagina e il certificato HTTPS sul server (fino a 2 minuti)...")):
                    r = web_status.install(pw)
                st.success(i18n.tr("Pagina attiva: {u}").format(u=r["url"]))
            except Exception as e:                 # noqa: BLE001
                st.error(i18n.tr("Pagina non attivata: {e}").format(e=i18n.tr(str(e))))
        if w.get("url") and st.button(i18n.tr("🗑️ Togli la pagina dal server"), key="web_off"):
            try:
                web_status.uninstall()
                st.rerun()
            except Exception as e:                 # noqa: BLE001
                st.error(str(e))
