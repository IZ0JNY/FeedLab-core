# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""③ Simulazioni of the programs with Palace: one row per simulation (openEMS and Palace, this PC and the servers), filters,
comparison, simulations found on the servers. Written for mm-FeedLab, here for every program of the family.

The choice of the user goes to the session, for the program's own ④ Risultati: "oems_view" (one folder),
"oems_view_many" (folders to compare) and "_open_results" = True.
"""
from __future__ import annotations

import re
import time

import streamlit as _st

from . import i18n, openems_local

st = i18n.wrap(_st)

STATE_IT = {"nuovo": "📝 solo script", "pending": "📋 coda da avviare"}


def _auto(run_every):
    return _st.fragment(run_every=run_every)


def _fmt_time(s):
    if s is None:
        return "—"
    s = float(s)
    return f"{s / 3600:.1f} h" if s > 5400 else f"{s / 60:.0f} min" if s > 90 else f"{s:.0f} s"


def render(S) -> None:
    """The whole section: refresh, simulations found on the servers, the list (live while something runs)."""
    if st.button("🔄 Aggiorna lo stato", key="oems_jobs_refresh"):
        st.rerun()
    _resume()
    _orphans_box()
    jobs = [j for j in openems_local.list_jobs() if j["state"] != "pending"]
    if any(j["state"] in ("running", "queued", "reconnect") for j in jobs):
        _jobs_live(S)
    else:
        _jobs_list(jobs)


def _clock(t: float, now: float | None = None) -> str:
    """«15:15» today, «12/12 15:15» on another day (Ivan 11/12/2026: the end of a queue fell on the next day and
    nothing said so)."""
    now = time.time() if now is None else now
    if time.strftime("%Y%m%d", time.localtime(t)) == time.strftime("%Y%m%d", time.localtime(now)):
        return time.strftime("%H:%M", time.localtime(t))
    return time.strftime("%d/%m %H:%M", time.localtime(t))


def _resume():
    """Jobs on a server whose follower here died (FeedLab closed, updated, PC restarted): followed again. Here too,
    not only at the top of the tab: the live list runs alone every 3 s (Ivan 10/12/2026: «ho cliccato refresh ma
    non è cambiato niente»). At most one try every 2 minutes per job (palace_local)."""
    from . import palace_local
    try:
        for name in palace_local.resume_interrupted():
            _st.toast(i18n.tr("Ricollegato alla simulazione sul server ({n})").format(n=name))
    except Exception:                              # noqa: BLE001 - never blocks the list
        pass


@_auto("10s")
def _orphans_box():
    """Simulations on the servers that this PC no longer lists (a line deleted while the server was still working
    on it): shown here and taken back with one button, results included (Ivan 10/12/2026)."""
    from . import palace_remote, servers
    found = []
    for cfg in servers.all_servers():
        res = servers.bg(("orphans", cfg.get("id") or cfg["host"]), lambda c=cfg: palace_remote.orphans(c),
                         max_age=60, wait=0, default=[])
        if isinstance(res, list):
            found += [(cfg, o) for o in res]
    if not found:
        return
    with st.container(border=True):
        # not «lines deleted» (Ivan 11/12/2026: he had deleted none, they came from the update)
        st.markdown(i18n.tr("🔎 Sui server ci sono **{n}** simulazioni che questo PC non segue (lanciate da un altro "
                            "PC o da uno script, oppure rimaste fuori dall'elenco). Si possono riprendere, con i loro "
                            "risultati.").format(n=len(found)))
        for cfg, o in found:
            w = o.get("web") or {}
            # when it was launched, from the folder name (20261210-101900_…): two runs of the same feed on the same
            # server told apart from the line already in the list (Ivan 10/12/2026: «is it a duplicate?»)
            _m = re.match(r"(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})", o["name"])
            _when = i18n.tr("lanciata il {d}").format(d=f"{_m[3]}/{_m[2]} {_m[4]}:{_m[5]}") if _m else ""
            st.caption("• " + " · ".join(x for x in (w.get("title") or o["name"], "Palace" if w.get("solver") == "palace"
                                                     else "openEMS", servers.name(cfg).split(" · ")[0], _when,
                                                     i18n.tr("finita") if o["done"] else i18n.tr("in corso o in coda")) if x))
        if st.button(i18n.tr("↩️ Riprendile nell'elenco"), key="oems_adopt", type="primary"):
            back = []
            for cfg, o in found:
                try:
                    back.append(palace_remote.adopt(cfg, o))
                except Exception as e:             # noqa: BLE001
                    st.error(i18n.tr("Non riesco a riprendere {n}: {e}").format(n=o["name"], e=e))
            servers.bg_forget("orphans")
            if back:
                _st.toast(i18n.tr("Riprese {n} simulazioni: i risultati arrivano qui quando il server ha finito.")
                          .format(n=len(back)))
                _st.rerun(scope="app")


@_auto("3s")
def _jobs_live(S):
    _resume()
    jobs = [j for j in openems_local.list_jobs() if j["state"] != "pending"]
    busy = sorted(j["name"] for j in jobs if j["state"] in ("running", "queued", "reconnect"))
    was = _st.session_state.get("_oems_busy")
    _st.session_state["_oems_busy"] = busy
    if was is not None and was != busy:          # one ended: the whole page (sidebar, results) follows it
        _st.rerun(scope="app")
    _jobs_list(jobs)


_ROW_CSS = "font-size:1rem;line-height:1.45"


def _job_state(j) -> str:
    """One of: running, queued, done, error, stopped (a job waiting in a server's queue is «queued», not running)."""
    if j["state"] == "running" and j.get("stage") == "server_queue":
        return "queued"
    return j["state"]


def _job_when(j, stt: str) -> str:
    """Start and end on every row (Ivan 10/12/2026: «oltre alla data metti l'ora di partenza e quando è finita»),
    then the rest: «resta 21 min» (running), «S11 … · D …» (done)."""
    def hm(t):
        return time.strftime("%H:%M", time.localtime(t))
    t0 = j.get("started") or j.get("created")
    rest = _job_when_rest(j, stt)
    if stt in ("done", "error", "stopped", "interrotto") and t0:
        t1 = j.get("ended")
        if t1 and t1 < t0:                         # followed again after its end (taken back from a server): the
            tot = (j.get("summary") or {}).get("total_s")     # start is end - its own duration (Ivan 11/12/2026:
            t0 = t1 - float(tot) if tot else None             # «started 23:35» on a run ended at 22:44)
        def hm1(t):                                # the end on another day: with its date (23:35 → 12/12 09:04)
            same = t0 and time.localtime(t)[:3] == time.localtime(t0)[:3]
            return hm(t) if same else time.strftime("%d/%m %H:%M", time.localtime(t))
        head = (f"{hm(t0)} → {hm1(t1)} ({_fmt_time(t1 - t0)})" if t1 and t0 else
                i18n.tr("finita alle {h}").format(h=hm(t1)) if t1 else i18n.tr("partita {h}").format(h=hm(t0)))
    elif stt in ("running", "reconnect") and t0:
        head = i18n.tr("partita {h}").format(h=hm(t0))
    elif stt == "queued" and j.get("created"):
        head = i18n.tr("in coda dalle {h}").format(h=hm(j["created"]))
    else:
        head = ""
    return " · ".join(x for x in (head, rest) if x)


def _job_when_rest(j, stt: str) -> str:
    """The one line of times: «resta 21 min · fine 20:06» (running), «parte 21:06 · fine 21:36» (queued)."""
    now = time.time()
    if stt == "running":
        eta = j.get("eta_s")
        if not eta:
            return i18n.tr("in calcolo")
        r = "~" if j.get("eta_rough") else ""
        return i18n.tr("resta {t} · fine {h}").format(t=r + _fmt_time(eta),
                                                      h=r + _clock(now + eta, now))
    if stt == "queued":
        if j.get("start_in_s") is not None:
            r = "~" if j.get("times_rough") else ""
            return i18n.tr("parte {a} · fine {b}").format(
                a=r + _clock(now + j["start_in_s"], now),
                b=r + _clock(now + j["end_in_s"], now))
        return i18n.tr("in attesa")
    if stt == "done" and not j.get("has_results"):
        return i18n.tr("risultati non ancora sul PC")
    if stt == "done":
        sm = j["summary"]
        return "S11 %.1f dB · D %.1f dBi" % (sm.get("s11_f0_db", float("nan")), sm.get("Dmax_dbi", float("nan")))
    if stt == "error":
        return _why_failed(j)
    if stt == "stopped":
        return i18n.tr("fermata: nessun risultato")
    if stt == "interrotto":
        return i18n.tr("interrotta: nessun risultato")
    if stt == "reconnect":
        return i18n.tr("ancora sul server: i risultati arrivano alla fine")
    return ""


_OOM = re.compile(r"out of memory|bad_alloc|oom|killed|memoria|cannot allocate|mpi_abort.*memory", re.I)


# the errors the job scripts write in Italian, shown in the language of the app (Ivan 11/12/2026: «Palace è terminato
# con codice 137» in the English app): (pattern, Italian template of the catalogue)
_ERR_TR = [
    (re.compile(r"Palace è terminato con codice (-?\d+) \(vedi run\.log / palace\.log\)"),
     "Palace è terminato con codice {0} (vedi run.log / palace.log)"),
    (re.compile(r"la maglia di tetraedri non si riesce a fare per questo feed \((.*)\)\. Prova un'altra maglia o usa openEMS\.", re.S),
     "la maglia di tetraedri non si riesce a fare per questo feed ({0}). Prova un'altra maglia o usa openEMS."),
    (re.compile(r"openEMS non è installato su (.*)"), "openEMS non è installato su {0}"),
    (re.compile(r"Palace non è installato su (.*)"), "Palace non è installato su {0}"),
    (re.compile(r"Palace: per ora solo feed a sezione circolare.*"),
     "Palace: per ora solo feed a sezione circolare (non trombe rettangolari o diagonali)"),
    (re.compile(r"Gmsh si è chiuso di colpo \(codice (-?\d+)\)"), "Gmsh si è chiuso di colpo (codice {0})"),
]


def _err_text(err: str) -> str:
    """An error of a job in the language of the app."""
    err = " ".join(str(err or "").split())
    for rx, tpl in _ERR_TR:
        m = rx.fullmatch(err) or rx.search(err)
        if m:
            return i18n.tr(tpl).format(*m.groups())
    return i18n.tr(err)


def _why_failed(j) -> str:
    """Why an error row has no results, in a few words (Ivan 11/12/2026): memory, or the first line of the error."""
    err = " ".join(str(j.get("error") or "").split())
    tail = str(j.get("log_tail") or "")[-3000:]
    if _OOM.search(err) or _OOM.search(tail) or re.search(r"codice 137\b|code 137\b", err):
        return i18n.tr("errore: memoria finita")   # 137 = killed by the system, out of memory on a server
    err = _err_text(err)
    if err:
        return i18n.tr("errore: {e}").format(e=err[:70] + ("…" if len(err) > 70 else ""))
    return i18n.tr("errore: vedi ⋯ per il motivo")


JOB_FILTERS = {"all": "Tutte", "done": "Finite", "running": "In corso", "failed": "Fallite o fermate"}   # Ivan 10/12/2026; stopped ones too (0.9.7)
FAILED = ("error", "interrotto", "stopped")


def _jobs_list(jobs):
    """③ Simulazioni, one row per job, same size everywhere (Ivan 9/12/2026: «meno info ma più chiare»): feed and
    frequency, solver in its colour, PC or Server N, state, one line of times; a thin bar only while it runs.
    Ivan 10/12/2026: grouped by day (a title with the date, then that day's list; yesterday first, then today),
    a filter on top (finished / running / failed) and a button that takes the failed ones away."""
    if not jobs:
        st.info("Nessuna simulazione. Avviane una da **Nuova analisi**.")
        return
    openems_local.queue_times(jobs)
    states = {"running": ("🔵", i18n.tr("In corso")), "queued": ("⏳", i18n.tr("In coda")),
              "done": ("✅", i18n.tr("Finita")), "error": ("❌", i18n.tr("Errore")),
              "stopped": ("⏹️", i18n.tr("Fermata")), "interrotto": ("⚠️", i18n.tr("Interrotta")),
              "reconnect": ("🔄", i18n.tr("Sul server, ricollego…"))}
    def _srv(j):
        return (j.get("server") or "Server").split(" · ")[0] if j.get("where") == "remote" else "PC"

    def _day(j):
        return time.strftime("%d/%m/%Y", time.localtime(j["created"]))
    # the filters, on top (Ivan 10/12/2026); one set per language: the browser sends back the label of the old
    # language after a switch, which matched no row (check 0.9.6)
    with st.container(border=True):
        c = st.columns([4.2, 2.2, 3.1, 1.6], vertical_alignment="top")   # «Fallite o fermate» whole (0.9.8)
        flt = c[0].segmented_control("Stato", list(JOB_FILTERS), default="all", key="oems_jf_state_" + i18n.get_lang(),
                                     format_func=lambda k: i18n.tr(JOB_FILTERS[k])) or "all"
        sols = ["all", "palace", "openems"]
        fsol = c[1].segmented_control("Solutore", sols, default="all", key="oems_jf_solver_" + i18n.get_lang(),
                                      format_func=lambda k: {"all": i18n.tr("Tutti"), "palace": "Palace",
                                                             "openems": "openEMS"}[k]) or "all"
        srvs = ["all"] + sorted({_srv(j) for j in jobs}, key=lambda s: (s != "PC", s))
        fsrv = c[2].segmented_control("Dove", srvs, default="all", key="oems_jf_where_" + i18n.get_lang(),
                                      format_func=lambda k: i18n.tr("Tutti") if k == "all" else k) or "all"
        dlist = sorted({time.strftime("%Y-%m-%d", time.localtime(j["created"])) for j in jobs}, reverse=True)
        dnames = {d: time.strftime("%d/%m/%Y", time.strptime(d, "%Y-%m-%d")) for d in dlist}
        fday = c[3].selectbox("Giorno", ["all"] + [dnames[d] for d in dlist], key="oems_jf_day_" + i18n.get_lang(),
                              format_func=lambda k: i18n.tr("Tutti i giorni") if k == "all" else k)
    failed = [j for j in jobs if _job_state(j) in FAILED]
    # tick the rows, then «Confronta» (Ivan 11/12/2026: in place of the chips of ④ by hand)
    ticked = [j["dir"] for j in jobs if _st.session_state.get("oems_cmp_" + j["name"])]
    bc = st.columns([1.7, 1.1, 2.4, 2.8], vertical_alignment="center")
    if bc[0].button(i18n.tr("📊 Confronta le spuntate ({n})").format(n=len(ticked)), key="oems_cmp_go",
                    disabled=len(ticked) < 2, type="primary" if len(ticked) >= 2 else "secondary",
                    help=i18n.tr("Spunta almeno due simulazioni finite nell'elenco")):
        _st.session_state["oems_view_many"] = ticked
        _st.session_state["_open_results"] = True
        _st.rerun(scope="app")
    if ticked and bc[1].button(i18n.tr("Togli le spunte"), key="oems_cmp_none"):
        for j in jobs:
            _st.session_state.pop("oems_cmp_" + j["name"], None)
        _st.rerun()
    if failed and bc[2].button(i18n.tr("🧹 Togli le fallite e le fermate ({n})").format(n=len(failed)), key="oems_jobs_clear"):
        _st.session_state["oems_jobs_clear_ask"] = True
    if _st.session_state.get("oems_jobs_clear_ask") and failed:
        st.warning(i18n.tr("Cancello {n} simulazioni fallite, con le loro cartelle?").format(n=len(failed)))
        cc = st.columns([1, 1, 4])
        if cc[0].button("Sì, cancella", key="oems_jobs_clear_y", type="primary"):
            for j in failed:
                openems_local.delete_job(j["dir"])
            _st.session_state["oems_jobs_clear_ask"] = False
            st.rerun()
        if cc[1].button("Annulla", key="oems_jobs_clear_n"):
            _st.session_state["oems_jobs_clear_ask"] = False
            st.rerun()
    pick = {"all": lambda s: True, "done": lambda s: s == "done", "running": lambda s: s in ("running", "queued", "reconnect"),
            "failed": lambda s: s in FAILED}[flt]
    shown = [j for j in jobs[:200] if pick(_job_state(j)) and fsol in ("all", j.get("solver") or "openems")
             and fsrv in ("all", _srv(j)) and fday in ("all", _day(j))]
    if not shown:
        st.caption(i18n.tr("Nessuna simulazione con questo filtro."))
    days: dict = {}
    for j in shown:
        days.setdefault(time.strftime("%Y-%m-%d", time.localtime(j["created"])), []).append(j)
    today = time.strftime("%Y-%m-%d")
    for day in sorted(days, reverse=True):         # newest on top: today, then yesterday (Ivan 10/12/2026)
        # each day in its box with the arrow: today open, the other days closed (Ivan 11/12/2026: «metti le
        # freccette per minimizzare le simulazioni degli altri giorni»); a day chosen in the filter opens
        with st.expander("📅 " + time.strftime("%d/%m/%Y", time.strptime(day, "%Y-%m-%d")),
                         expanded=day == today or fday != "all", key="oems_day_" + day):
            for j in sorted(days[day], key=lambda x: x["created"], reverse=True):
                _job_row(j, states)
    st.caption(i18n.tr("Cartella: {p}").format(p=openems_local.work_dir()))


def _job_row(j, states):
    stt = _job_state(j)
    ok = stt == "done" and j.get("has_results")
    # a tick to compare, the name with dish and f/D, «📊 Risultati» on the row; the runs with no results in grey
    # with the reason (Ivan 11/12/2026: «come visualizzare bene le simulazioni lanciate»)
    c = st.columns([0.25, 4.1, 1.8, 1.4, 3.3, 1.4, 0.45], vertical_alignment="center")
    if ok:
        c[0].checkbox("✓", key="oems_cmp_" + j["name"], label_visibility="collapsed")
    grey = "" if ok or stt in ("running", "queued", "reconnect") else "color:#9a9a9a;"
    full = openems_local.run_name(j, solver=False)
    head_, _, tail_ = full.partition(" · ")
    c[1].markdown(f"<div style='{_ROW_CSS};{grey}'><b>{head_}</b>" + (f" · {tail_}" if tail_ else "")
                  + "</div>", unsafe_allow_html=True)
    sol = j.get("solver") or "openems"
    col = {"palace": "#ff7f0e"}.get(sol, "#1f77b4")
    where = ("🗄️\u00a0" + (j.get("server") or "Server").split(" · ")[0]) if j.get("where") == "remote" \
        else "💻 " + i18n.tr("PC")
    c[2].markdown(f"<div style='{_ROW_CSS}'><b style='color:{col}'>{'Palace' if sol == 'palace' else 'openEMS'}"
                  f"</b> · {where}</div>", unsafe_allow_html=True)
    ic, lab = states.get(stt, ("", STATE_IT.get(stt, stt)))
    c[3].markdown(f"<div style='{_ROW_CSS};{grey}'>{ic} {lab}</div>", unsafe_allow_html=True)
    bar = ""
    if stt == "running":
        pr = min(1.0, max(0.0, float(j.get("progress") or 0)))
        bar = (f"<div style='background:rgba(128,128,128,.22);border-radius:3px;height:6px;margin-top:3px'>"
               f"<div style='width:{pr * 100:.0f}%;background:{col};height:6px;border-radius:3px'></div></div>")
    c[4].markdown(f"<div style='{_ROW_CSS};{grey}'>{_job_when(j, stt)}{bar}</div>", unsafe_allow_html=True)
    if ok and c[5].button("📊 " + i18n.tr("Risultati"), key="res_" + j["name"]):
        _st.session_state["oems_view"] = j["dir"]
        _st.session_state["_open_results"] = True
        _st.rerun(scope="app")
    with c[6].popover("⋯"):
        st.caption(time.strftime("%d/%m %H:%M", time.localtime(j["created"])) + " · " + (
            i18n.tr("maglia {q}").format(q=i18n.tr(j.get("quality") or "Buona")) if sol == "palace"
            else f"{j['cells_per_lambda']} " + i18n.tr("celle/λ")) + (f" · {j['study']}" if j["study"] else ""))
        if stt == "error" and j.get("error"):
            st.error(_err_text(j["error"])[:400])
        if stt in ("running", "queued", "reconnect") and st.button("⏹️ Ferma", key="stop" + j["name"]):
            openems_local.stop_job(j["dir"])
        if st.button("📂 Apri cartella", key="open" + j["name"]):
            openems_local.open_folder(j["dir"])
        if stt not in ("running", "queued", "reconnect") and st.button("🗑️ Elimina", key="del" + j["name"]):
            _st.session_state["oems_del_ask"] = j["name"]
        if _st.session_state.get("oems_del_ask") == j["name"]:     # always asked first (Ivan 10/12/2026)
            st.warning(i18n.tr("Cancello questa simulazione dal PC e da {s}? Non si può recuperare.").format(
                s=(j.get("server") or "Server").split(" · ")[0]) if j.get("where") == "remote" else
                i18n.tr("Cancello questa simulazione e la sua cartella? Non si può recuperare."))
            cc = st.columns(2)
            if cc[0].button(i18n.tr("Sì, cancella"), key="dely" + j["name"], type="primary"):
                _st.session_state["oems_del_ask"] = None
                openems_local.delete_job(j["dir"])
                st.rerun()
            if cc[1].button(i18n.tr("Annulla"), key="deln" + j["name"]):
                _st.session_state["oems_del_ask"] = None
                st.rerun()
        st.code(j["log_tail"][-1500:] or i18n.tr("(nessun log)"))
