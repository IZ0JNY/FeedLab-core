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


def _title(r: dict) -> str:
    """The name of a simulation on a server: as in ③ when its folder is on this PC (feed, label, dish and f/D,
    cells/λ or mesh; Ivan 11/12/2026), otherwise the one it was sent with."""
    try:
        from . import openems_local as oel
        meta = oel.read_json(oel.work_dir() / str(r.get("job") or "") / "job.json", tries=1)
        if meta.get("kind"):
            return oel.run_name(meta, solver=False)
    except Exception:                              # noqa: BLE001 - only a name
        pass
    return r.get("title") or r.get("job") or ""


def _fmt_dur(s: float) -> str:
    m = int(max(0, s) // 60)
    return "%d min" % m if m < 60 else "%d h %02d min" % (m // 60, m % 60)


def _state_line(p: dict) -> str:
    if not p.get("ok"):
        return "🔴 " + i18n.tr("non risponde")
    if p["running"]:
        r = p["running"][0]
        what = _title(r)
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
                           "".join(_pill(only, "· " + (_title(w))) for w in p["waiting"]))
            return "<div style='margin:4px 0 6px 0'>" + out + "</div>"
    if p["running"]:
        r = p["running"][0]
        sol = r["solver"] if r["solver"] in SOLVER_COLOR else "openems"
        took = _fmt_dur(time.time() - r["started"]) if r["started"] else "?"
        use = (" · " + i18n.tr("{c:.0f} core · {r:.1f} GB RAM").format(c=max(1, round(r["cores_used"])), r=r["rss_gb"])
               if r.get("rss_gb") else "")
        out = row("🔵 " + i18n.tr("In calcolo"),
                  _pill(sol, "· %s · %s%s" % (_title(r), i18n.tr("da {t}").format(t=took), use)))
    else:
        out = row("🟢 " + i18n.tr("Libero"), "")
    if p["waiting"]:
        out += row("⏳ " + i18n.tr("In coda ({n})").format(n=len(p["waiting"])),
                   "".join(_pill(w["solver"] if w["solver"] in SOLVER_COLOR else "openems", "· " + (_title(w)))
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
             i18n.tr("{f:.0f} GB liberi su {t:.0f}").format(f=p["free_gb"], t=p["disk_gb"])
             + (" · " + i18n.tr("partizione {m} (simulazioni)").format(m=p["disk_mount"]) if p.get("disk_mount") else ""))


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
            # in the background, never while the page is drawn (Ivan 10/12/2026: slow after changing «Dove»)
            txt = servers.bg(("srv_log", sid, which), lambda: palace_remote.remote_log(which, cfg=s),
                             max_age=4 if live else 30, wait=2, default="…")
        except Exception as e:                     # noqa: BLE001
            txt = str(e)
        txt = txt if isinstance(txt, str) else str(txt.get("message", "")) if isinstance(txt, dict) else ""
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


SOLVER_NAME = {"palace": "Palace", "openems": "openEMS"}
REMOVE_LABEL = {"palace": "🗑️ Rimuovi Palace", "openems": "🗑️ Rimuovi openEMS"}
INSTALL_LABEL = {"palace": "⬇️ Installa Palace + OpenMPI (30–60 min)", "openems": "⬇️ Installa openEMS (10–20 min)"}


def _install(S, s: dict, sid: str, w: str) -> None:
    try:
        r = palace_remote.start_build(cfg=s) if w == "palace" else openems_remote.start_build(cfg=s)
        st.info("⏳ " + i18n.tr(r["message"]))
        S["srv_term"] = sid
        servers.refresh(s)
    except Exception as e:     # noqa: BLE001
        st.error(i18n.tr("Installazione non riuscita: {e}").format(e=i18n.tr(str(e))))


# Ubuntu and Debian marks next to each server (Ivan 10/12/2026): Simple Icons paths (CC0), brand colours
DISTRO_ICON = {
    "ubuntu": ("#E95420", "M17.61.455a3.41 3.41 0 0 0-3.41 3.41 3.41 3.41 0 0 0 3.41 3.41 3.41 3.41 0 0 0 3.41-3.41 3.41 3.41 0 0 0-3.41-3.41zM12.92.8C8.923.777 5.137 2.941 3.148 6.451a4.5 4.5 0 0 1 .26-.007 4.92 4.92 0 0 1 2.585.737A8.316 8.316 0 0 1 12.688 3.6 4.944 4.944 0 0 1 13.723.834 11.008 11.008 0 0 0 12.92.8zm9.226 4.994a4.915 4.915 0 0 1-1.918 2.246 8.36 8.36 0 0 1-.273 8.303 4.89 4.89 0 0 1 1.632 2.54 11.156 11.156 0 0 0 .559-13.089zM3.41 7.932A3.41 3.41 0 0 0 0 11.342a3.41 3.41 0 0 0 3.41 3.409 3.41 3.41 0 0 0 3.41-3.41 3.41 3.41 0 0 0-3.41-3.41zm2.027 7.866a4.908 4.908 0 0 1-2.915.358 11.1 11.1 0 0 0 7.991 6.698 11.234 11.234 0 0 0 2.422.249 4.879 4.879 0 0 1-.999-2.85 8.484 8.484 0 0 1-.836-.136 8.304 8.304 0 0 1-5.663-4.32zm11.405.928a3.41 3.41 0 0 0-3.41 3.41 3.41 3.41 0 0 0 3.41 3.41 3.41 3.41 0 0 0 3.41-3.41 3.41 3.41 0 0 0-3.41-3.41z"),
    "debian": ("#A81D33", "M13.88 12.685c-.4 0 .08.2.601.28.14-.1.27-.22.39-.33a3.001 3.001 0 01-.99.05m2.14-.53c.23-.33.4-.69.47-1.06-.06.27-.2.5-.33.73-.75.47-.07-.27 0-.56-.8 1.01-.11.6-.14.89m.781-2.05c.05-.721-.14-.501-.2-.221.07.04.13.5.2.22M12.38.31c.2.04.45.07.42.12.23-.05.28-.1-.43-.12m.43.12l-.15.03.14-.01V.43m6.633 9.944c.02.64-.2.95-.38 1.5l-.35.181c-.28.54.03.35-.17.78-.44.39-1.34 1.22-1.62 1.301-.201 0 .14-.25.19-.34-.591.4-.481.6-1.371.85l-.03-.06c-2.221 1.04-5.303-1.02-5.253-3.842-.03.17-.07.13-.12.2a3.551 3.552 0 012.001-3.501 3.361 3.362 0 013.732.48 3.341 3.342 0 00-2.721-1.3c-1.18.01-2.281.76-2.651 1.57-.6.38-.67 1.47-.93 1.661-.361 2.601.66 3.722 2.38 5.042.27.19.08.21.12.35a4.702 4.702 0 01-1.53-1.16c.23.33.47.66.8.91-.55-.18-1.27-1.3-1.48-1.35.93 1.66 3.78 2.921 5.261 2.3a6.203 6.203 0 01-2.33-.28c-.33-.16-.77-.51-.7-.57a5.802 5.803 0 005.902-.84c.44-.35.93-.94 1.07-.95-.2.32.04.16-.12.44.44-.72-.2-.3.46-1.24l.24.33c-.09-.6.74-1.321.66-2.262.19-.3.2.3 0 .97.29-.74.08-.85.15-1.46.08.2.18.42.23.63-.18-.7.2-1.2.28-1.6-.09-.05-.28.3-.32-.53 0-.37.1-.2.14-.28-.08-.05-.26-.32-.38-.861.08-.13.22.33.34.34-.08-.42-.2-.75-.2-1.08-.34-.68-.12.1-.4-.3-.34-1.091.3-.25.34-.74.54.77.84 1.96.981 2.46-.1-.6-.28-1.2-.49-1.76.16.07-.26-1.241.21-.37A7.823 7.824 0 0017.702 1.6c.18.17.42.39.33.42-.75-.45-.62-.48-.73-.67-.61-.25-.65.02-1.06 0C15.082.73 14.862.8 13.8.4l.05.23c-.77-.25-.9.1-1.73 0-.05-.04.27-.14.53-.18-.741.1-.701-.14-1.431.03.17-.13.36-.21.55-.32-.6.04-1.44.35-1.18.07C9.6.68 7.847 1.3 6.867 2.22L6.838 2c-.45.54-1.96 1.611-2.08 2.311l-.131.03c-.23.4-.38.85-.57 1.261-.3.52-.45.2-.4.28-.6 1.22-.9 2.251-1.16 3.102.18.27 0 1.65.07 2.76-.3 5.463 3.84 10.776 8.363 12.006.67.23 1.65.23 2.49.25-.99-.28-1.12-.15-2.08-.49-.7-.32-.85-.7-1.34-1.13l.2.35c-.971-.34-.57-.42-1.361-.67l.21-.27c-.31-.03-.83-.53-.97-.81l-.34.01c-.41-.501-.63-.871-.61-1.161l-.111.2c-.13-.21-1.52-1.901-.8-1.511-.13-.12-.31-.2-.5-.55l.14-.17c-.35-.44-.64-1.02-.62-1.2.2.24.32.3.45.33-.88-2.172-.93-.12-1.601-2.202l.15-.02c-.1-.16-.18-.34-.26-.51l.06-.6c-.63-.74-.18-3.102-.09-4.402.07-.54.53-1.1.88-1.981l-.21-.04c.4-.71 2.341-2.872 3.241-2.761.43-.55-.09 0-.18-.14.96-.991 1.26-.7 1.901-.88.7-.401-.6.16-.27-.151 1.2-.3.85-.7 2.421-.85.16.1-.39.14-.52.26 1-.49 3.151-.37 4.562.27 1.63.77 3.461 3.011 3.531 5.132l.08.02c-.04.85.13 1.821-.17 2.711l.2-.42M9.54 13.236l-.05.28c.26.35.47.73.8 1.01-.24-.47-.42-.66-.75-1.3m.62-.02c-.14-.15-.22-.34-.31-.52.08.32.26.6.43.88l-.12-.36m10.945-2.382l-.07.15c-.1.76-.34 1.511-.69 2.212.4-.73.65-1.541.75-2.362M12.45.12c.27-.1.66-.05.95-.12-.37.03-.74.05-1.1.1l.15.02M3.006 5.142c.07.57-.43.8.11.42.3-.66-.11-.18-.1-.42m-.64 2.661c.12-.39.15-.62.2-.84-.35.44-.17.53-.2.83"),
}


# Ubuntu / Debian logo on each server card (Ivan 10/12/2026: big, no server icon)
def _distro_icon(p: dict) -> str:
    """Official-looking Ubuntu (white Circle of Friends on orange) or Debian (red swirl on white) badge, 52 px."""
    d = (p or {}).get("distro") or ""
    if d not in DISTRO_ICON:
        return ""
    col, path = DISTRO_ICON[d]
    if d == "ubuntu":
        return ("<svg viewBox='0 0 64 64' width='52' height='52'><circle cx='32' cy='32' r='31' fill='%s'/>"
                "<g transform='translate(14 14) scale(1.5)'><path fill='#fff' d='%s'/></g></svg>" % (col, path))
    return ("<svg viewBox='0 0 64 64' width='52' height='52'><circle cx='32' cy='32' r='30' fill='#fff' "
            "stroke='#e3e3e3' stroke-width='2'/><g transform='translate(12 10) scale(1.75)'><path fill='%s' d='%s'/>"
            "</g></svg>" % (col, path))


CPU_ICON = ("<svg viewBox='0 0 32 32' width='30' height='30' style='vertical-align:-7px'>"
            "<g stroke='#5b6b7f' stroke-width='2' stroke-linecap='round'>"
            "<path d='M11 2v4M16 2v4M21 2v4M11 26v4M16 26v4M21 26v4M2 11h4M2 16h4M2 21h4M26 11h4M26 16h4M26 21h4'/></g>"
            "<rect x='6' y='6' width='20' height='20' rx='3' fill='#2563eb'/>"
            "<rect x='11' y='11' width='10' height='10' rx='1.5' fill='#93c5fd'/></svg>")
RAM_ICON = ("<svg viewBox='0 0 32 32' width='34' height='30' style='vertical-align:-7px'>"
            "<path d='M2 9h28v13h-12l-1 2h-2l-1-2H2z' fill='#16a34a'/>"
            "<g fill='#bbf7d0'><rect x='5' y='12' width='4' height='6' rx='.8'/><rect x='11' y='12' width='4' height='6' rx='.8'/>"
            "<rect x='17' y='12' width='4' height='6' rx='.8'/><rect x='23' y='12' width='4' height='6' rx='.8'/></g>"
            "<g stroke='#a16207' stroke-width='1.6'><path d='M5 22v3M8 22v3M11 22v3M14 22v3M20 22v3M23 22v3M26 22v3'/></g></svg>")


def _avail_html(p: dict) -> str:
    """Top right of the card, opposite the logo (Ivan 10/12/2026): the server's cores and RAM, and how much is free now."""
    if not p.get("ok"):
        return ""
    free_c = max(0.0, p["cores"] * (1 - p["cpu_pct"] / 100.0))
    free = i18n.tr("liberi ora: {c:.1f} core · {r:.0f} GB").format(c=free_c, r=p["ram_free_gb"])
    return (f"<div style='margin-left:auto;text-align:right;line-height:1.25'>"
            f"<div style='font-size:1.35rem;font-weight:700;white-space:nowrap'>{CPU_ICON} {p['cores']} core &nbsp;&nbsp;"
            f"{RAM_ICON} {p['ram_gb']:.0f} GB RAM</div>"
            f"<div style='font-size:.9rem;color:#2e7d32;font-weight:600'>{free}</div></div>")


def _card(S, s: dict, i: int, n: int) -> None:
    sid = s["id"]
    title = servers.name(s)

    @_st.fragment(run_every=5)        # reads the last probe only: the network is in the background (servers.latest)
    def _live():
        p = servers.latest(s, wait=4)  # waits only the very first time, when nothing is known yet
        drawn = S.get("srv_drawn_" + sid)
        S["srv_probe_" + sid] = p
        if drawn is not None and drawn != bool(p.get("ok")):
            # the buttons under the card (Installa/Rimuovi, «Controlla server») were drawn with the old state: draw the
            # tab again (Ivan 10/12/2026: «perché è sparito il check dal server 1?»)
            S["srv_drawn_" + sid] = None
            _st.rerun()
        ip, where = servers.address(s)
        lab, col = WHERE_BADGE[where]
        host = s["host"] + ("" if ip in ("", s["host"]) else " · " + ip)
        _st.markdown(f"<div style='display:flex;align-items:center;gap:14px;margin-bottom:4px'>"
                     f"{_distro_icon(p)}<div><div style='font-size:1.35rem;font-weight:700'>{title}</div>"
                     f"<code>{s['user']}@{host}" + (f":{s['port']}" if s["port"] != 22 else "") + "</code> &nbsp;"
                     f"<span style='border:1.5px solid {col};color:{col};border-radius:6px;padding:1px 8px;"
                     f"font-size:.85rem;font-weight:700'>{i18n.tr(lab)}</span>" +
                     (" &nbsp;⏸️ " + i18n.tr("disattivato") if not s["enabled"] else "") + "</div>" +
                     _avail_html(p) + "</div>", unsafe_allow_html=True)
        if p.get("ok") is None:
            _st.markdown("⏳ " + i18n.tr("collegamento al server…"))
        elif p.get("ok"):
            _st.markdown(_state_html(p), unsafe_allow_html=True)
        else:
            _st.markdown("🔴 " + i18n.tr("non risponde") + ": " + i18n.tr(p.get("error", "")))
        _versions(p)
        _resources(p)
    with _st.container(border=True):
        _live()
        p = S.get("srv_probe_" + sid) or {}
        S["srv_drawn_" + sid] = bool(p.get("ok"))
        # «Rimuovi Palace/openEMS» small, on this same row (Ivan 11/12/2026); «Installa» stays big, below
        b = [None] + st.columns([1.1, 1.1, 1.3, 0.85, 0.95, 1.0, 1.4, 1.5])
        show = False                   # «Controlla server» is the closed box under the card (Ivan 10/12/2026)
        if b[1].button("🖥️ Terminale", key="srv_term_" + sid):
            S["srv_term"] = None if S.get("srv_term") == sid else sid
            _st.rerun(scope="fragment")
        if b[2].button("⏸️ Disattiva" if s["enabled"] else "▶️ Attiva", key="srv_en_" + sid,
                       help="Un server disattivato resta nell'elenco ma non riceve nuove simulazioni"):
            servers.update(sid, enabled=not s["enabled"])
            _st.rerun(scope="fragment")
        if b[3].button("⚙️ Configura server", key="srv_ren_" + sid):
            S["srv_ren"] = None if S.get("srv_ren") == sid else sid
            _st.rerun(scope="fragment")
        if b[4].button("⬆️ " + i18n.tr("Su"), key="srv_up_" + sid, disabled=i == 0, help="Più in alto: riceve le simulazioni prima"):
            servers.move(sid, up=True)
            _st.rerun(scope="fragment")
        if b[5].button("⬇️ " + i18n.tr("Giù"), key="srv_dn_" + sid, disabled=i == n - 1,
                       help="Più in basso: riceve le simulazioni dopo"):
            servers.move(sid, up=False)
            _st.rerun(scope="fragment")
        if b[6].button("🗑️ Rimuovi", key="srv_rm_" + sid):
            S["srv_rm"] = sid
        if p.get("ok"):                # Ivan 10/12: Installa if missing, Rimuovi if there, right on the card
            can = p.get("sudo") in ("root", "yes")
            for k, w in enumerate(("palace", "openems")):
                if p.get(w) and p.get(w + "_build") != "running" and \
                        b[7 + k].button(REMOVE_LABEL[w], key="srv_unin_%s_%s" % (w, sid)):
                    S["srv_unin"] = (sid, w)
                    _st.rerun(scope="fragment")
            todo = [w for w in ("palace", "openems") if p.get(w + "_build") == "running" or not p.get(w)]
            c = st.columns(4) if todo else []
            for k, w in enumerate(todo):
                if p.get(w + "_build") == "running":
                    c[k].caption("⏳ " + i18n.tr("{w}: installazione in corso").format(w=SOLVER_NAME[w]))
                elif c[k].button(INSTALL_LABEL[w], key="srv_inst_%s_%s" % (w, sid), disabled=not can,
                                 type="primary", use_container_width=True,
                                 help=None if can else "Questo utente non può installare pacchetti: usa lo script "
                                                       "di installazione in «Controlla server»"):
                    _install(S, s, sid, w)
        if S.get("srv_unin") and S["srv_unin"][0] == sid:
            w = S["srv_unin"][1]
            st.warning(i18n.tr("Cancello {w} da {n}? Per riaverlo va reinstallato.").format(w=SOLVER_NAME[w], n=title))
            c = st.columns(4)
            if c[0].button("Sì, cancella", key="srv_uniny_" + sid, type="primary"):
                try:
                    with st.spinner(i18n.tr("Cancello…")):
                        msg = servers.uninstall(s, w)
                    S["srv_unin"] = None
                    st.success(msg)
                except Exception as e:     # noqa: BLE001
                    st.error(i18n.tr(str(e)))
            if c[1].button("Annulla", key="srv_uninn_" + sid):
                S["srv_unin"] = None
                _st.rerun(scope="fragment")
        if S.get("srv_ren") == sid:    # Ivan 10/12: name, address (also a new IP) and user of the server
            with st.expander(i18n.tr("⚙️ Configura server") + " · " + title, expanded=True):
                c = st.columns([2, 2, 1.4], vertical_alignment="bottom")
                lab = c[0].text_input("Nome del server", value=s.get("label", ""), key="srv_renv_" + sid,
                                      placeholder=i18n.tr("es. casa, ufficio"),
                                      help="Compare accanto al numero: «Server 1 · Contabo»")
                addr = c[1].text_input("Indirizzo", value=s["host"] + (":%d" % s["port"] if s["port"] != 22 else ""),
                                       key="srv_rena_" + sid, help="Indirizzo IP o nome; porta diversa da 22 con «:porta»")
                usr = c[2].text_input("Utente", value=s["user"], key="srv_renu_" + sid)
                c = st.columns([1, 1, 4])
                if c[0].button("Salva", key="srv_rens_" + sid, type="primary"):
                    _u, host, port = palace_remote.parse_address(addr)
                    if not host or not (usr or _u).strip():
                        st.error(i18n.tr("Scrivi indirizzo e utente."))
                    else:
                        servers.update(sid, label=lab.strip(), host=host, port=port, user=(usr or _u).strip())
                        S["srv_ren"] = None
                        _st.rerun(scope="fragment")
                if c[1].button("Annulla", key="srv_renn_" + sid):
                    S["srv_ren"] = None
                    _st.rerun(scope="fragment")
        if S.get("srv_rm") == sid:
            st.warning(i18n.tr("Rimuovo {n} dall'elenco? Sul server non si cancella niente.").format(n=title))
            c = st.columns(4)
            if c[0].button("Sì, rimuovi", key="srv_rmy_" + sid, type="primary"):
                servers.remove(sid)
                S["srv_rm"] = None
                _st.rerun(scope="fragment")
            if c[1].button("Annulla", key="srv_rmn_" + sid):
                S["srv_rm"] = None
                _st.rerun(scope="fragment")
        if p.get("ok") is not None:    # Ivan 10/12: with the arrow, closed at first
            with st.expander(i18n.tr("🔍 Controlla server") + " · " + title, expanded=show):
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
                        if c[k].button(lab, key="srv_inst2_%s_%s" % (w, sid), disabled=not can, type="primary"):
                            _install(S, s, sid, w)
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
        if S.get("srv_term") == sid:     # Ivan 10/12: an arrow to hide the terminal
            with st.expander(i18n.tr("🖥️ Terminale") + " · " + title, expanded=True):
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
                _st.rerun(scope="fragment")
            except Exception as e:                 # noqa: BLE001
                st.error(i18n.tr("Collegamento non riuscito: {e}").format(e=i18n.tr(str(e))))
        with st.expander(i18n.tr("La chiave di FeedLab (per chi gestisce il server)")):
            st.caption(i18n.tr("Se il server non accetta password, chi lo gestisce aggiunge questa riga a "
                               "~/.ssh/authorized_keys dell'utente. Poi scrivi indirizzo e utente e premi «Collega» "
                               "senza password."))
            st.code(palace_remote.ensure_key()[1], language=None)


def render(S) -> None:
    # Ivan 10/12/2026 «è ancora lentissima»: a click here reran the whole program (every tab). The tab is a
    # fragment: its buttons rerun only this tab.
    _st.fragment(_render)(S)


def _render(S) -> None:
    st.subheader("🗄️ Server per Palace e openEMS")
    st.caption("I PC Linux e i server dove girano le simulazioni full-wave, nella rete di casa o fuori. Ogni nuova "
               "simulazione va al primo server libero dell'elenco; se sono tutti occupati, a quello con la coda più "
               "corta. Ogni server ha la sua coda: lanci la sera, trovi i risultati la mattina, anche con FeedLab "
               "chiuso e il PC spento: alla riapertura FeedLab si ricollega e scarica i risultati.")
    lst = servers.all_servers()
    if not lst:
        st.info(i18n.tr("Nessun server ancora: aggiungine uno qui sotto."))
    for s in lst:                      # all servers at once, in the background
        servers.latest(s)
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
    with st.expander(i18n.tr("📱 Avviso sul telefono quando una simulazione finisce"), expanded=False):
        st.caption(i18n.tr("Il server stesso ti manda una notifica quando una simulazione parte (▶), finisce (✅ con "
                           "l'S11) o va in errore (❌), anche col PC spento; per le simulazioni sul PC la manda il PC. "
                           "Serve solo l'app gratuita ntfy sul telefono: niente account. Il messaggio dice solo feed, "
                           "solutore e numero del server (o PC)."))
        if not t:
            if st.button(i18n.tr("🔔 Attiva le notifiche"), key="ntfy_on", type="primary"):
                notify.set_topic(notify.new_topic())
                notify.push_all_bg()
                _st.rerun(scope="fragment")
            return
        c = st.columns([1, 2], vertical_alignment="top")
        svg = notify.qr_svg(notify.app_url(t))
        if svg:
            c[0].markdown("<div style='max-width:220px'>%s</div>" % svg, unsafe_allow_html=True)
        links = notify.app_links()
        c[1].markdown(i18n.tr("1. Installa l'app **ntfy** ([Android]({a}) · [iPhone]({i})).\n"
                              "2. Inquadra il codice QR con la fotocamera: si apre l'app ntfy già iscritta (Android). "
                              "Su iPhone, nell'app premi **+** e scrivi il nome qui sotto.\n"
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
                    notify.push_all_bg()
                    _st.rerun(scope="fragment")
                except ValueError as e:
                    st.error(i18n.tr(str(e)))
        if b[2].button(i18n.tr("🔕 Disattiva"), key="ntfy_off"):
            notify.set_topic("")
            notify.push_all_bg("")
            _st.rerun(scope="fragment")


def summary(S, solver: str) -> bool:
    """In the full-wave page (① Installazione): one line, no server details (Ivan 9/12/2026: «in full wave non
    voglio vedere info server», «più semplice»); servers, queues, terminals and the web page are in the «🗄️ Server»
    tab. True when at least one enabled server can run this solver."""
    nm = SOLVER_NAME.get(solver, solver)
    # last known state, never waiting for the network except the very first time (at most 4 s)
    probes = [servers.latest(s, max_age=30, wait=4) for s in servers.all_servers() if s["enabled"]]
    ok = any(servers.ready_for(p, solver) for p in probes)
    if ok:
        st.success(i18n.tr("✅ {s} pronto sui server: ogni simulazione va al primo server libero.").format(s=nm))
    elif probes and all(p.get("ok") is False for p in probes):
        st.warning(i18n.tr("Nessun server risponde in questo momento: controlla nella scheda «🗄️ Server» che siano "
                           "accesi e raggiungibili."))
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


def _load(s: dict) -> tuple:
    """(running, waiting) on the server now, from the last probe."""
    p = servers.latest(s, wait=0)
    return len(p.get("running") or []), len(p.get("waiting") or [])


def _load_names(lst: list) -> dict:
    """«Server 1 · Contabo · libero», «Server 2 · 1 in corso, 2 in coda», and «(il più libero)» on the best one
    (Ivan 10/12/2026: «dire quale server è libero o ha la coda più libera»)."""
    loads = {s["id"]: _load(s) for s in lst}
    best = min(lst, key=lambda s: (sum(loads[s["id"]]), lst.index(s)))["id"] if len(lst) > 1 else None
    out = {}
    for s in lst:
        r, w = loads[s["id"]]
        txt = i18n.tr("libero") if not r and not w else ", ".join(
            x for x in ((i18n.tr("{n} in corso").format(n=r) if r else ""),
                        (i18n.tr("{n} in coda").format(n=w) if w else "")) if x)
        out[s["id"]] = "🗄️\u00a0" + servers.name(s) + " · " + txt + \
            (" · ⭐ " + i18n.tr("il più libero") if s["id"] == best else "")
    return out


def target_line(solver: str) -> None:
    """«Server»: the first free one (default) or a server of the list, by name (Ivan 10/12/2026). The choice is kept
    in the settings, so the background jobs read it too (servers.pick)."""
    lst = [s for s in servers.all_servers() if s["enabled"]]
    if len(lst) < 2:
        return None
    ids = [""] + [s["id"] for s in lst]
    names = {"": i18n.tr("Primo server libero")}
    names.update(_load_names(lst))
    cur = servers.chosen(solver)
    v = st.radio("Server", ids, index=ids.index(cur) if cur in ids else 0, format_func=lambda k: names[k],
                 horizontal=True, key="srv_pick_" + solver,
                     help="«Primo server libero»: la simulazione va al primo server dell'elenco senza lavori, "
                          "altrimenti a quello con la coda più corta. Scegliendo un server va nella sua coda.")
    if v != cur:
        servers.choose(solver, v)


def where_line(solver: str = "openems", key: str = "oems_where_pick") -> tuple:
    """«Dove»: this PC or a server (the first free one, or one by name), on one row of dots, in Nuova analisi
    (Ivan 10/12/2026: «dove lo metto qui il server?»). Returns ("pc", None) or ("remote", server or None for the
    first free one). Saves the choice: openems_remote.where() and servers.choose()."""
    from . import openems_remote
    lst = [s for s in servers.all_servers() if s["enabled"]]
    if not lst:
        return "pc", None
    ok = [s for s in lst if servers.latest(s, wait=0).get(solver) or servers.latest(s, wait=0).get("ok") is None]
    ids = ["pc"] + ([""] if len(ok) > 1 else []) + [s["id"] for s in ok]
    names = {"pc": "💻 " + i18n.tr("Questo PC"), "": "🗄️ " + i18n.tr("Primo server libero")}
    names.update(_load_names(ok))
    cur = "pc" if openems_remote.where() != "remote" else servers.chosen(solver)
    if cur not in ids:
        cur = ids[1] if len(ids) > 1 and openems_remote.where() == "remote" else "pc"

    def _changed():
        new = _st.session_state[key]
        openems_remote.set_where("pc" if new == "pc" else "remote")
        if new != "pc":
            servers.choose(solver, new)

    # the choice is saved when the user changes it; before every drawing the dots follow the saved one, so that two of
    # these lines on the same page (new analysis, septum, queue) never overwrite each other with an old value
    _st.session_state[key] = cur
    v = st.radio("Dove", ids, format_func=lambda k: names[k], horizontal=True, key=key, on_change=_changed,
                 help="Su un server la simulazione va nella sua coda e gira anche con il PC spento; i risultati "
                      "arrivano quando riapri FeedLab PRO.")
    if v == "pc":
        return "pc", None
    return "remote", (servers.get(v) if v else (ok[0] if ok else None))
