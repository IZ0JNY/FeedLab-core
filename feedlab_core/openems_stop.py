# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""openEMS at work: the band is locked and the simulation can be stopped, the same in every FeedLab program.

While a simulation runs (or waits in a queue) the band cannot be changed, and a well visible «⏹️ Ferma» button,
with a confirmation, stops it (Ivan, 2026-12-09). The program only places the pieces:

    from feedlab_core import openems_stop
    locked = openems_stop.band_locked()                 # before the band menu: disabled=locked
    openems_stop.render_band_lock(st)                   # under the band menu: notice + ⏹️ Ferma
    openems_stop.render_bar(st, key="oems_new")         # top of «Nuova analisi» / «Simulazioni»
    openems_stop.stop_button(st, "stop" + j["name"], lambda: openems_local.stop_job(j["dir"]), what="one")

Both languages are written out in full here, like openems_why: the English never depends on phrase substitution.
`st` is the plain streamlit module (or a container of it: the button state lives in st.session_state).
"""
from __future__ import annotations

import time

from feedlab_core import geometry, i18n, openems_local

TEXTS = {
    "band_lock": {
        "it": "⏳ **Simulazione in corso: attendi la fine o fermala.** Finché openEMS lavora la banda non si cambia.",
        "en": "⏳ **Simulation running: wait for it to finish or stop it.** While openEMS is working the band "
              "cannot be changed.",
    },
    "running": {"it": "⏳ **openEMS sta lavorando:** {what}", "en": "⏳ **openEMS is working:** {what}"},
    "progress": {"it": "{pct:.0f} % · resta {eta}", "en": "{pct:.0f} % · {eta} left"},
    "waiting": {"it": "in attesa", "en": "waiting"},
    "starts_at": {"it": "parte alle {t}", "en": "starts at {t}"},
    "more": {"it": "altre {n} in coda", "en": "{n} more in the queue"},
    "more1": {"it": "un'altra in coda", "en": "one more in the queue"},
    "stop_all": {"it": "⏹️ Ferma la simulazione", "en": "⏹️ Stop the simulation"},
    "stop_all_n": {"it": "⏹️ Ferma le simulazioni ({n})", "en": "⏹️ Stop the simulations ({n})"},
    "stop_one": {"it": "⏹️ Ferma", "en": "⏹️ Stop"},
    "stop_queue": {"it": "⏹️ Ferma la coda", "en": "⏹️ Stop the queue"},
    "ask_all": {
        "it": "**Fermare openEMS?** La simulazione in corso si interrompe e quelle in coda non partono: "
              "i risultati di quella in corso vanno persi.",
        "en": "**Stop openEMS?** The running simulation is interrupted and the ones in the queue do not start: "
              "the results of the running one are lost.",
    },
    "ask_one": {
        "it": "**Fermare questa simulazione?** I suoi risultati vanno persi e le varianti dopo di lei nella coda "
              "non partono.",
        "en": "**Stop this simulation?** Its results are lost and the variants after it in the queue do not start.",
    },
    "ask_queue": {
        "it": "**Fermare la coda?** La variante in corso si interrompe e le successive non partono.",
        "en": "**Stop the queue?** The running variant is interrupted and the next ones do not start.",
    },
    "yes": {"it": "⏹️ Sì, ferma", "en": "⏹️ Yes, stop"},
    "no": {"it": "↩️ No, continua", "en": "↩️ No, keep it running"},
    "stopped": {"it": "openEMS fermato.", "en": "openEMS stopped."},
}

_ASK = {"all": "ask_all", "one": "ask_one", "queue": "ask_queue"}
_LABEL = {"all": "stop_all", "one": "stop_one", "queue": "stop_queue"}


def text(key: str, lang: str | None = None, **kw) -> str:
    t = TEXTS[key].get(lang or i18n.get_lang()) or TEXTS[key]["it"]
    return t.format(**kw) if kw else t


def active() -> list[dict]:
    """The simulations at work on this PC (running or waiting in a queue); [] when openEMS is idle."""
    try:
        return openems_local.active_jobs()
    except Exception:                              # never let a bad job folder break the page
        return []


def band_locked(jobs: list[dict] | None = None) -> bool:
    return bool(active() if jobs is None else jobs)


def _fmt_time(s) -> str:
    if s is None:
        return "…"
    s = float(s)
    return f"{s / 3600:.1f} h" if s > 5400 else f"{s / 60:.0f} min" if s > 90 else f"{s:.0f} s"


def describe(jobs: list[dict], lang: str | None = None) -> str:
    """One line on what openEMS is doing: the running job (feed, band, progress, time left) and how many wait."""
    if not jobs:
        return ""
    run = [j for j in jobs if j["state"] == "running"]
    j = run[0] if run else jobs[-1]                # jobs are newest first: the oldest waiting one starts first
    name = i18n.tr(geometry.feed_name(j.get("kind", "")), lang or i18n.get_lang()) if j.get("kind") else ""
    what = " ".join(x for x in (name, f"{j['f_ghz']:g} GHz" if j.get("f_ghz") else "") if x)
    if j["state"] == "running":
        what += " · " + text("progress", lang, pct=100 * min(1.0, j.get("progress") or 0.0), eta=_fmt_time(j.get("eta_s")))
    elif (j.get("start_at") or 0) > time.time():
        what += " · " + text("starts_at", lang, t=time.strftime("%H:%M", time.localtime(j["start_at"])))
    else:
        what += " · " + text("waiting", lang)
    n = len(jobs) - 1
    if n == 1:
        what += " · " + text("more1", lang)
    elif n > 1:
        what += " · " + text("more", lang, n=n)
    return text("running", lang, what=what)


def stop_button(st, key: str, on_stop, what: str = "all", label: str | None = None, lang: str | None = None,
                state=None) -> None:
    """A «⏹️ Ferma» button that asks first: «Sì, ferma» runs on_stop(), «No, continua» puts the button back.
    what: "all" (every simulation), "one" (one job) or "queue" (one queue) picks the question.
    `state` is st.session_state (given apart when `st` is a column or a container)."""
    ss = state if state is not None else st.session_state
    ask = f"_oems_stop_ask_{key}"

    def _yes():
        ss[ask] = False
        on_stop()
        ss["_oems_stop_done"] = True

    if not ss.get(ask):
        st.button(label or text(_LABEL[what], lang), key=f"{key}_stop", type="primary",
                  on_click=lambda: ss.__setitem__(ask, True))
        return
    st.warning(text(_ASK[what], lang))
    st.button(text("yes", lang), key=f"{key}_yes", type="primary", on_click=_yes)
    st.button(text("no", lang), key=f"{key}_no", on_click=lambda: ss.__setitem__(ask, False))


def render_bar(st, key: str, lang: str | None = None, jobs: list[dict] | None = None, state=None) -> bool:
    """While openEMS works: what it is doing and a well visible «⏹️ Ferma la simulazione» (with confirmation).
    Nothing when it is idle. Returns True when something is at work."""
    jobs = active() if jobs is None else jobs
    ss = state if state is not None else st.session_state
    if ss.pop("_oems_stop_done", False):
        st.success(text("stopped", lang))
    if not jobs:
        return False
    st.info(describe(jobs, lang))
    label = text("stop_all_n", lang, n=len(jobs)) if len(jobs) > 1 else text("stop_all", lang)
    stop_button(st, key, openems_local.stop_all, what="all", label=label, lang=lang, state=ss)
    return True


def render_band_lock(st, key: str = "band_lock", lang: str | None = None, jobs: list[dict] | None = None,
                     state=None) -> bool:
    """Under the band menu: while openEMS works, the notice «Simulazione in corso: attendi la fine o fermala»
    and the button to stop it. Returns True when the band is locked."""
    jobs = active() if jobs is None else jobs
    if not jobs:
        return False
    st.warning(text("band_lock", lang))
    st.caption(describe(jobs, lang))
    label = text("stop_all_n", lang, n=len(jobs)) if len(jobs) > 1 else text("stop_all", lang)
    stop_button(st, key, openems_local.stop_all, what="all", label=label, lang=lang, state=state)
    return True
