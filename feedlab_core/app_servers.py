# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""FeedLab PRO, tab «🗄️ Server» (0.9): the Linux servers where Palace and openEMS run.

Ivan 9/12/2026: «Server 1, Server 2… nella rete di casa o fuori», «coi terminali dei server così uno vede cosa fanno»,
«possibilità configurare Ubuntu e Debian con relative versioni visualizzate». For each server: what it is doing now
(simulation running, queue), its resources (CPU, RAM, disk), the system and the installed versions (Palace, openEMS,
OpenMPI), «Controlla server», the installation of what is missing (or a script to run by hand) and its terminal live.
New simulations go to the first free server of the list (servers.pick). Programs call render(S).
"""
from __future__ import annotations

import time

import streamlit as _st

from . import i18n, openems_remote, palace_remote, servers

st = i18n.wrap(_st)

KINDS = {"home": "🏠 Nella rete di casa", "cloud": "🌍 Fuori casa (internet)"}
WHERE_BADGE = {"lan": ("🏠 LAN di casa", "#2e9d4f"), "internet": ("🌍 Internet", "#6f42c1")}
DISTRO = {"ubuntu": "Ubuntu", "debian": "Debian"}


def _fmt_dur(s: float) -> str:
    m = int(max(0, s) // 60)
    return "%d min" % m if m < 60 else "%d h %02d min" % (m // 60, m % 60)


def _state_line(p: dict) -> str:
    if not p.get("ok"):
        return "🔴 " + i18n.tr("non risponde")
    if p["running"]:
        r = p["running"][0]
        what = r["title"] or r["job"]
        sol = "Palace" if r["solver"] == "palace" else "openEMS"
        line = "🔵 " + i18n.tr("in calcolo: {w} ({s}, da {t})").format(
            w=what, s=sol, t=_fmt_dur(time.time() - r["started"]) if r["started"] else "?")
    else:
        line = "🟢 " + i18n.tr("libero")
    if p["waiting"]:
        line += " · " + i18n.tr("{n} in coda").format(n=len(p["waiting"]))
    return line


SOLVER_COLOR = {"openems": "#1f77b4", "palace": "#ff7f0e"}     # the same colours as in ④ Risultati
SOLVER_NAME = {"openems": "openEMS", "palace": "Palace"}


@_st.cache_resource(show_spinner=False)
def _logo(solver: str) -> str:
    if solver == "palace":
        from .palace_logo import data_uri
    else:
        from .openems_logo import data_uri
    return data_uri()


def _pill(solver: str, text: str, big: bool = False) -> str:
    """The solver at a glance, discreet: its small logo and its name in its colour (Ivan 9/12/2026: «capire a colpo
    d'occhio se gira Palace o openEMS», then «etichette troppo grandi»)."""
    col = SOLVER_COLOR.get(solver, "#888")
    return (f"<span style='white-space:nowrap;margin-right:14px'>"
            f"<img src='{_logo(solver)}' style='height:15px;vertical-align:-2px;margin-right:5px'>"
            f"<b style='color:{col}'>{SOLVER_NAME.get(solver, solver)}</b> {text}</span>")


def _state_html(p: dict, only: str = "") -> str:
    """What the server does now: «In calcolo» and «In coda» on two rows of the same size, labels in one column and
    the simulations aligned after them (Ivan 9/12/2026). With only="palace" (the Palace page) the other solver's
    jobs are not listed: one grey line says the server is busy with them (Ivan: «perché vedi openEMS se il tab è
    dove gira Palace?»)."""
    other = SOLVER_NAME.get("openems" if only == "palace" else "palace", "")
    def row(label, body):
        return (f"<div style='display:grid;grid-template-columns:8.5rem 1fr;align-items:center;margin:1px 0'>"
                f"<span>{label}</span><span>{body}</span></div>")
    if only:
        mine = [w for w in p["waiting"] if (w["solver"] if w["solver"] in SOLVER_COLOR else "openems") == only]
        busy = len(p["waiting"]) - len(mine) + sum(1 for r in p["running"]
                                                   if (r["solver"] if r["solver"] in SOLVER_COLOR else "openems") != only)
        p = dict(p, waiting=mine, running=[r for r in p["running"]
                                           if (r["solver"] if r["solver"] in SOLVER_COLOR else "openems") == only])
        if busy and not p["running"]:
            out = row("🔵 " + i18n.tr("Occupato"), "<span style='color:#888;font-size:.9em'>" + (i18n.tr(
                "da una simulazione {o}: {s} parte dopo") if busy == 1 else i18n.tr(
                "da {n} simulazioni {o}: {s} parte dopo")).format(n=busy, o=other, s=SOLVER_NAME.get(only, only))
                      + "</span>")
            if p["waiting"]:
                out += row("⏳ " + i18n.tr("In coda ({n})").format(n=len(p["waiting"])),
                           "".join(_pill(only, "· " + (w["title"] or w["job"])) for w in p["waiting"]))
            return "<div style='margin:4px 0 6px 0'>" + out + "</div>"
    if p["running"]:
        r = p["running"][0]
        sol = r["solver"] if r["solver"] in SOLVER_COLOR else "openems"
        took = _fmt_dur(time.time() - r["started"]) if r["started"] else "?"
        use = (" · " + i18n.tr("{c:.0f} core · {r:.1f} GB RAM").format(c=max(1, round(r["cores_used"])), r=r["rss_gb"])
               if r.get("rss_gb") else "")
        out = row("🔵 " + i18n.tr("In calcolo"),
                  _pill(sol, "· %s · %s%s" % (r["title"] or r["job"], i18n.tr("da {t}").format(t=took), use)))
    else:
        out = row("🟢 " + i18n.tr("Libero"), "")
    if p["waiting"]:
        out += row("⏳ " + i18n.tr("In coda ({n})").format(n=len(p["waiting"])),
                   "".join(_pill(w["solver"] if w["solver"] in SOLVER_COLOR else "openems", "· " + (w["title"] or w["job"]))
                           for w in p["waiting"]))
    return "<div style='margin:4px 0 6px 0'>" + out + "</div>"


def _bar(label: str, frac: float, text: str) -> None:
    frac = max(0.0, min(1.0, frac))
    col = "#2e9d4f" if frac < 0.7 else ("#e0a800" if frac < 0.9 else "#d64545")
    _st.markdown(f"""<div style="font-size:.85rem;margin:2px 0 1px 0">{i18n.tr(label)} <b>{text}</b></div>
<div style="background:rgba(128,128,128,.22);border-radius:4px;height:9px;margin-bottom:6px">
<div style="width:{frac * 100:.0f}%;background:{col};height:9px;border-radius:4px"></div></div>""",
                 unsafe_allow_html=True)


def _versions(p: dict) -> None:
    if not p.get("ok"):
        return
    distro = DISTRO.get(p["distro"], p["distro"] or "?")
    sysv = "%s %s" % (distro, p["version"]) if p["distro"] else p["os"]
    ok_sys = "✅" if p["supported"] else "⚠️"
    rows = [("Sistema", "%s %s" % (ok_sys, sysv)),
            ("Palace", ("✅ " + p["palace"] + ("" if p["palace_mpi"] == "openmpi" else " (MPICH)")) if p["palace"]
             else ("⏳ " + i18n.tr("in compilazione") if p["palace_build"] == "running" else "— " + i18n.tr("non installato"))),
            ("openEMS", ("✅ " + p["openems"]) if p["openems"]
             else ("⏳ " + i18n.tr("in compilazione") if p["openems_build"] == "running" else "— " + i18n.tr("non installato"))),
            ("OpenMPI", ("✅ " + p["openmpi"]) if p["openmpi"] else "— " + i18n.tr("non installato"))]
    c = _st.columns(4)
    for col, (k, v) in zip(c, rows):
        col.markdown(f"<div style='font-size:.78rem;opacity:.7'>{i18n.tr(k)}</div>"
                     f"<div style='font-size:.95rem;font-weight:600'>{v}</div>", unsafe_allow_html=True)


def _resources(p: dict) -> None:
    if not p.get("ok"):
        return
    c = _st.columns(3)
    with c[0]:
        busy = p["cpu_pct"] * p["cores"] / 100.0
        _bar("Core", p["cpu_pct"] / 100, i18n.tr("{b:.1f} / {n} in uso ({p}%)").format(b=busy, n=p["cores"], p=p["cpu_pct"]))
    with c[1]:
        used = p["ram_gb"] - p["ram_free_gb"]
        _bar("RAM", used / p["ram_gb"] if p["ram_gb"] else 0, i18n.tr("{u:.1f} / {t:.0f} GB in uso").format(u=used, t=p["ram_gb"]))
    with c[2]:
        used = p["disk_gb"] - p["free_gb"]
        _bar("Disco", used / p["disk_gb"] if p["disk_gb"] else 0,
             i18n.tr("{f:.0f} GB liberi su {t:.0f}").format(f=p["free_gb"], t=p["disk_gb"]))


def _check_rows(rows: list) -> None:
    for c in rows:
        icon = "✅" if c["ok"] else ("⚪" if c["ok"] is None else "❌")
        st.markdown(f"{icon} **{i18n.tr(c['name'])}** — {i18n.tr(c['detail'])}")
        if c["ok"] is False and c.get("fix"):
            st.caption("➜ " + i18n.tr(c["fix"]))


def _terminal(s: dict, p: dict, sid: str) -> None:
    building = p.get("palace_build") == "running" or p.get("openems_build") == "running"
    opts = ["job", "build", "openems"]
    which = st.radio("Cosa mostrare", opts, horizontal=True, key="srv_logw_" + sid,
                     index=(1 if p.get("palace_build") == "running" else 2 if p.get("openems_build") == "running" else 0),
                     format_func=lambda k: i18n.tr({"job": "Simulazione in corso o ultima",
                                                    "build": "Installazione di Palace",
                                                    "openems": "Installazione di openEMS"}[k]))
    live = building or bool(p.get("running"))

    @_st.fragment(run_every=5 if live else None)
    def _show():
        try:
            txt = palace_remote.remote_log(which, cfg=s)
        except Exception as e:                     # noqa: BLE001
            txt = str(e)
        _st.code("\n".join(txt.splitlines()[-15:]) or i18n.tr("(vuoto)"), language=None)
        _st.caption(i18n.tr("Aggiornato alle {t}").format(t=time.strftime("%H:%M:%S")) +
                    (" · " + i18n.tr("si aggiorna da solo ogni 5 secondi") if live else ""))
    _show()
    if st.button("💾 Prepara il log completo da salvare", key="srv_logfull_" + sid):
        try:
            full = palace_remote.remote_log(which, tail_bytes=0, cfg=s)
            _st.download_button(i18n.tr("Salva il log"), full.encode("utf-8"),
                                file_name="server%s_%s_log.txt" % (sid.lstrip("s"), which), mime="text/plain",
                                key="srv_logdl_" + sid)
        except Exception as e:                     # noqa: BLE001
            st.error(str(e))


def _card(S, s: dict, i: int, n: int) -> None:
    sid = s["id"]
    title = servers.name(s)

    @_st.fragment(run_every=15)
    def _live():
        p = servers.probe(s)
        S["srv_probe_" + sid] = p
        ip, where = servers.address(s)
        lab, col = WHERE_BADGE[where]
        host = s["host"] + ("" if ip in ("", s["host"]) else " · " + ip)
        _st.markdown(f"<div style='font-size:1.05rem'><b>{title}</b> &nbsp;"
                     f"<code>{s['user']}@{host}" + (f":{s['port']}" if s["port"] != 22 else "") + "</code> &nbsp;"
                     f"<span style='border:1.5px solid {col};color:{col};border-radius:6px;padding:1px 8px;"
                     f"font-size:.85rem;font-weight:700'>{i18n.tr(lab)}</span>" +
                     (" &nbsp;⏸️ " + i18n.tr("disattivato") if not s["enabled"] else "") + "</div>",
                     unsafe_allow_html=True)
        if p.get("ok"):
            _st.markdown(_state_html(p), unsafe_allow_html=True)
        else:
            _st.markdown("🔴 " + i18n.tr("non risponde") + ": " + i18n.tr(p.get("error", "")))
        _versions(p)
        _resources(p)
    with _st.container(border=True):
        _live()
        p = S.get("srv_probe_" + sid) or {}
        b = st.columns([1.3, 1.1, 1.1, 1, 0.5, 0.5, 0.9])
        show = S.get("srv_open") == sid
        if b[0].button("🔍 Controlla server", key="srv_chk_" + sid):
            S["srv_open"] = None if show else sid
            st.rerun()
        if b[1].button("🖥️ Terminale", key="srv_term_" + sid):
            S["srv_term"] = None if S.get("srv_term") == sid else sid
            st.rerun()
        if b[2].button("⏸️ Disattiva" if s["enabled"] else "▶️ Attiva", key="srv_en_" + sid,
                       help="Un server disattivato resta nell'elenco ma non riceve nuove simulazioni"):
            servers.update(sid, enabled=not s["enabled"])
            st.rerun()
        if b[3].button("✏️ Rinomina", key="srv_ren_" + sid):
            S["srv_ren"] = None if S.get("srv_ren") == sid else sid
            st.rerun()
        if b[4].button("⬆️", key="srv_up_" + sid, disabled=i == 0, help="Più in alto: riceve le simulazioni prima"):
            servers.move(sid, up=True)
            st.rerun()
        if b[5].button("⬇️", key="srv_dn_" + sid, disabled=i == n - 1):
            servers.move(sid, up=False)
            st.rerun()
        if b[6].button("🗑️ Rimuovi", key="srv_rm_" + sid):
            S["srv_rm"] = sid
        if S.get("srv_ren") == sid:
            c = st.columns([3, 1, 1], vertical_alignment="bottom")
            lab = c[0].text_input("Nome del server", value=s.get("label", ""), key="srv_renv_" + sid,
                                  placeholder=i18n.tr("es. casa, ufficio"),
                                  help="Compare accanto al numero: «Server 1 · Contabo»")
            if c[1].button("Salva", key="srv_rens_" + sid, type="primary"):
                servers.update(sid, label=lab.strip())
                S["srv_ren"] = None
                st.rerun()
            if c[2].button("Annulla", key="srv_renn_" + sid):
                S["srv_ren"] = None
                st.rerun()
        if S.get("srv_rm") == sid:
            st.warning(i18n.tr("Rimuovo {n} dall'elenco? Sul server non si cancella niente.").format(n=title))
            c = st.columns(4)
            if c[0].button("Sì, rimuovi", key="srv_rmy_" + sid, type="primary"):
                servers.remove(sid)
                S["srv_rm"] = None
                st.rerun()
            if c[1].button("Annulla", key="srv_rmn_" + sid):
                S["srv_rm"] = None
                st.rerun()
        if show:
            rows = servers.checks(p)
            _check_rows(rows)
            hint = servers.disk_hint(p)
            if hint:
                st.info("💾 " + hint)
            miss = [r["install"] for r in rows if r.get("install")]
            if p.get("ok") and miss:
                can = p.get("sudo") in ("root", "yes")
                c = st.columns(3)
                for k, w in enumerate(miss):
                    lab = {"palace": "⬇️ Installa Palace (30–60 min)", "openems": "⬇️ Installa openEMS (10–20 min)"}[w]
                    if c[k].button(lab, key="srv_inst_%s_%s" % (w, sid), disabled=not can, type="primary"):
                        try:
                            r = (palace_remote.start_build(cfg=s) if w == "palace" else
                                 openems_remote.start_build(cfg=s))
                            st.info("⏳ " + i18n.tr(r["message"]))
                            S["srv_term"] = sid
                        except Exception as e:     # noqa: BLE001
                            st.error(i18n.tr("Installazione non riuscita: {e}").format(e=i18n.tr(str(e))))
                script = servers.install_script(p, miss)
                c[2].download_button("📜 Script di installazione", script.encode(),
                                     file_name="feedlab-install-%s%s.sh" % (p.get("distro") or "linux",
                                                                            p.get("version") or ""),
                                     mime="text/x-sh", key="srv_script_" + sid,
                                     help="Per installare a mano (sudo sh feedlab-install.sh) quando FeedLab non "
                                          "può usare sudo")
                if not can:
                    st.caption(i18n.tr("Questo utente non può installare pacchetti: fai eseguire lo script una volta "
                                       "a chi gestisce il server, poi premi «Controlla server»."))
            if any(r.get("rebuild") for r in rows) and st.button("🔧 Ricompila Palace con OpenMPI",
                                                                 key="srv_rebuild_" + sid):
                try:
                    st.info("⏳ " + i18n.tr(palace_remote.start_build(cfg=s)["message"]))
                except Exception as e:             # noqa: BLE001
                    st.error(str(e))
        if S.get("srv_term") == sid:
            _terminal(s, p, sid)


def _add_form(S) -> None:
    # Ivan 10/12: once connected, the form closes by itself (a new expander, closed when there are servers)
    with st.expander("➕ Aggiungi un server", expanded=not servers.all_servers(),
                     key="srv_add_exp%d" % S.get("srv_add_n", 0)):
        st.caption(i18n.tr("Serve un PC o un server con Ubuntu o Debian e SSH attivo. La password serve una volta "
                           "sola: FeedLab copia la sua chiave sul server e poi entra solo con quella. La password "
                           "non viene salvata."))
        st.caption(i18n.tr("Rete di casa o internet: FeedLab lo capisce da solo dall'indirizzo."))
        how = st.radio(i18n.tr("Accesso"), ["pw", "key"], horizontal=True, key="srv_new_how",
                       format_func=lambda k: i18n.tr({"pw": "🔑 Utente e password",
                                                      "key": "🗝️ Usa una chiave esistente"}[k]),
                       help=i18n.tr("Chiave esistente: per i server che accettano solo chiavi e rifiutano la "
                                    "password. Anche la chiave serve una volta sola e non viene salvata."))
        with st.form("srv_new"):
            c = st.columns([3, 2, 2])
            addr = c[0].text_input("Indirizzo", placeholder="192.168.1.50",
                                   help="Indirizzo IP o nome; porta diversa da 22 con «:porta»")
            user = c[1].text_input("Utente", placeholder="ivan")
            kfile, kpass, pw = None, "", ""
            if how == "pw":
                pw = c[2].text_input("Password", type="password", help="Serve solo la prima volta: non viene "
                                     "salvata. Lasciala vuota se la chiave di FeedLab è già sul server.")
            else:
                kpass = c[2].text_input("Frase della chiave", type="password",
                                        help="Solo se la chiave è protetta da una frase (passphrase)")
                kfile = st.file_uploader(i18n.tr("File della chiave privata (OpenSSH, es. id_ed25519 o id_rsa)"),
                                         key="srv_new_key")
            label = st.text_input("Nota (facoltativa)", placeholder=i18n.tr("es. casa, ufficio"), max_chars=30)
            go = st.form_submit_button(i18n.tr("🔗 Collega"), type="primary")
        if go:
            try:
                with st.spinner(i18n.tr("Collego...")):
                    _u, _h, _p = palace_remote.parse_address(addr)
                    kind = "home" if servers.address({"host": _h})[1] == "lan" else "cloud"
                    if how == "key" and kfile is None:
                        raise palace_remote.RemoteError("scegli il file della chiave privata")
                    r = palace_remote.first_connect(addr, user, pw, kind=kind, label=label,
                                                    key_data=kfile.getvalue() if kfile is not None else None,
                                                    key_pass=kpass or None)
                st.success(i18n.tr(r["message"]))
                st.caption(i18n.tr("Impronta del server: {f}").format(f=r["fingerprint"]))
                S["srv_add_n"] = S.get("srv_add_n", 0) + 1
                st.rerun()
            except Exception as e:                 # noqa: BLE001
                st.error(i18n.tr("Collegamento non riuscito: {e}").format(e=i18n.tr(str(e))))
        with st.expander(i18n.tr("La chiave di FeedLab (per chi gestisce il server)")):
            st.caption(i18n.tr("Se il server non accetta password, chi lo gestisce aggiunge questa riga a "
                               "~/.ssh/authorized_keys dell'utente. Poi scrivi indirizzo e utente e premi «Collega» "
                               "senza password."))
            st.code(palace_remote.ensure_key()[1], language=None)


def render(S) -> None:
    st.subheader("🗄️ Server per Palace e openEMS")
    st.caption("I PC Linux e i server dove girano le simulazioni full-wave, nella rete di casa o fuori. Ogni nuova "
               "simulazione va al primo server libero dell'elenco; se sono tutti occupati, a quello con la coda più "
               "corta. Ogni server ha la sua coda: lanci la sera, trovi i risultati la mattina, anche con FeedLab "
               "chiuso e il PC spento.")
    lst = servers.all_servers()
    if not lst:
        st.info(i18n.tr("Nessun server ancora: aggiungine uno qui sotto."))
    for i, s in enumerate(lst):
        _card(S, s, i, len(lst))
    _add_form(S)
    if lst:                                        # the phone notification (in place of the web page, Ivan 9/12)
        _notify_section(S)


def _notify_section(S) -> None:
    """📱 Avviso sul telefono: the servers themselves send it through ntfy.sh when a simulation ends or fails, also
    with the PC switched off. No account: a topic nobody can guess, scanned with the ntfy app."""
    from . import notify
    t = notify.topic()
    with st.expander(i18n.tr("📱 Avviso sul telefono quando una simulazione finisce"), expanded=bool(t)):
        st.caption(i18n.tr("Il server stesso ti manda una notifica quando una simulazione parte (▶), finisce (✅ con "
                           "l'S11) o va in errore (❌), anche col PC spento. Serve solo l'app gratuita ntfy sul telefono: niente "
                           "account. Il messaggio dice solo feed, solutore e numero del server."))
        if not t:
            if st.button(i18n.tr("🔔 Attiva le notifiche"), key="ntfy_on", type="primary"):
                notify.set_topic(notify.new_topic())
                notify.push_all()
                _st.rerun()
            return
        c = st.columns([1, 2], vertical_alignment="top")
        svg = notify.qr_svg(notify.subscribe_url(t))
        if svg:
            c[0].markdown("<div style='max-width:220px'>%s</div>" % svg, unsafe_allow_html=True)
        links = notify.app_links()
        c[1].markdown(i18n.tr("1. Installa l'app **ntfy** ([Android]({a}) · [iPhone]({i})).\n"
                              "2. Inquadra il codice QR, oppure nell'app premi **+** e scrivi il nome qui sotto.\n"
                              "3. Premi **Manda una prova**: la notifica arriva da ogni server.").format(
                                  a=links["android"], i=links["ios"]))
        c[1].code(t, language=None)
        b = c[1].columns(3)
        if b[0].button(i18n.tr("🔔 Manda una prova"), key="ntfy_test"):
            with st.spinner(i18n.tr("Mando la prova dai server...")):
                for nm, ok, det in notify.test_from_servers(t):
                    (c[1].success if ok else c[1].error)(("✅ " if ok else "❌ ") + nm + ("" if ok else " — " + det))
        with b[1].popover(i18n.tr("✏️ Cambia nome")):
            nt = st.text_input(i18n.tr("Nome del canale (topic)"), value=t, key="ntfy_topic_in",
                               help=i18n.tr("Se sul telefono sei già iscritto a un canale, scrivi qui il suo nome."))
            if st.button(i18n.tr("Salva"), key="ntfy_save"):
                try:
                    notify.set_topic(nt)
                    notify.push_all()
                    _st.rerun()
                except ValueError as e:
                    st.error(i18n.tr(str(e)))
        if b[2].button(i18n.tr("🔕 Disattiva"), key="ntfy_off"):
            notify.set_topic("")
            notify.push_all("")
            _st.rerun()


@_st.cache_data(show_spinner=False, ttl=30)
def _probe_cached(key: tuple) -> dict:
    # «key», not «_key»: Streamlit does not hash parameters starting with _ (every server got the first one's probe)
    return servers.probe(servers.get(key[0]) or {"host": key[1], "user": key[2], "port": key[3]})


def summary(S, solver: str) -> bool:
    """In the full-wave page (① Installazione): one line, no server details (Ivan 9/12/2026: «in full wave non
    voglio vedere info server», «più semplice»); servers, queues, terminals and the web page are in the «🗄️ Server»
    tab. True when at least one enabled server can run this solver."""
    nm = SOLVER_NAME.get(solver, solver)
    ok = any(servers.ready_for(_probe_cached((s["id"], s["host"], s["user"], s["port"])), solver)
             for s in servers.all_servers() if s["enabled"])
    if ok:
        st.success(i18n.tr("✅ {s} pronto sui server: ogni simulazione va al primo server libero.").format(s=nm))
    else:
        st.warning(i18n.tr("Nessun server pronto per {s}: aggiungilo o installalo nella scheda «🗄️ Server».").format(s=nm))
    running_line()
    return ok


def running_line() -> None:
    """Under the «pronto sui server» line: «⏳ 1 simulazione in corso: Palace · Server 1 · fine 23:40 — dettagli in
    ③ Simulazioni» (Ivan 9/12/2026: «ma anche simulazione in corso dice?», «aggiungila ma sotto»)."""
    from . import openems_local as oel
    try:
        jobs = [j for j in oel.list_jobs() if j.get("state") == "running" and j.get("stage") != "server_queue"]
    except Exception:                              # noqa: BLE001
        return
    if not jobs:
        return
    now = time.time()
    parts = []
    for j in jobs:
        sol = "Palace" if (j.get("solver") or "openems") == "palace" else "openEMS"
        where = (j.get("server") or i18n.tr("Server")).split(" · ")[0] if j.get("where") == "remote" else i18n.tr("PC")
        left = j.get("eta_s") or (max(60.0, float(j["est_s"]) - float(j.get("elapsed_s") or 0)) if j.get("est_s")
                                  else None)
        r = "~" if (j.get("eta_rough") or not j.get("eta_s")) else ""
        end = (" · " + i18n.tr("fine") + " " + r + time.strftime("%H:%M", time.localtime(now + left))) if left else ""
        parts.append(f"{sol} · {where}{end}")
    n = len(jobs)
    head = (i18n.tr("⏳ 1 simulazione in corso") if n == 1 else i18n.tr("⏳ {n} simulazioni in corso").format(n=n))
    st.info(head + ": " + "; ".join(parts) + " — " + i18n.tr("dettagli in ③ Simulazioni"))


def target_line(solver: str) -> None:
    """«Server»: the first free one (default) or a server of the list, by name (Ivan 10/12/2026). The choice is kept
    in the settings, so the background jobs read it too (servers.pick)."""
    lst = [s for s in servers.all_servers() if s["enabled"]]
    if len(lst) < 2:
        return None
    ids = [""] + [s["id"] for s in lst]
    names = {"": i18n.tr("Primo server libero")}
    names.update({s["id"]: servers.name(s) for s in lst})
    cur = servers.chosen(solver)
    v = st.radio("Server", ids, index=ids.index(cur) if cur in ids else 0, format_func=lambda k: names[k],
                 horizontal=True, key="srv_pick_" + solver,
                     help="«Primo server libero»: la simulazione va al primo server dell'elenco senza lavori, "
                          "altrimenti a quello con la coda più corta. Scegliendo un server va nella sua coda.")
    if v != cur:
        servers.choose(solver, v)
