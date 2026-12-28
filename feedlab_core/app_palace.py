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

import numpy as np
import streamlit as _st

from . import i18n, palace_local, palace_remote, palace_sim, product, project
from . import openems_local as oel

st = i18n.wrap(_st)

# the names, in one place (Ivan 8/12/2026 is still choosing them)
TAB_LABEL = "🖥️ Simulazione full-wave"            # the program's tab where Palace is on
SOLVERS = {"openems": "T-Solver · openEMS (nel tempo)", "palace": "F-Solver · Palace (in frequenza)"}

QUALITY = {  # mesh: wavelength divided by ... (air, metal of the feed)
    "Prova veloce": (5.0, 10.0),
    "Buona": (6.0, 16.0),
    "Fine (verifica di convergenza)": (6.0, 24.0),
}
# what each mesh means in numbers (Ivan 9/12/2026): tetrahedron size in air and on the metal, element order, and
# the size of the problem compared with «Buona» (unknowns ~ (div_metal)^2 near the metal, which dominates)
# STEP model (feed + dish): wavelength divided by ... (air, feed, dish)
STEP_QUALITY = {"Prova veloce": (5.0, 12.0, 6.0), "Buona": (6.0, 20.0, 8.0),
                "Fine (verifica di convergenza)": (6.0, 30.0, 10.0)}
QUALITY_HELP = {
    "Prova veloce": "tetraedri di λ/5 in aria e λ/10 sul metallo, elementi di ordine 2: circa 1/3 delle incognite "
                    "di «Buona». Solo per vedere che tutto funziona; S11 indicativo",
    "Buona": "tetraedri di λ/6 in aria e λ/16 sul metallo, elementi di ordine 2: S11 entro circa 1 dB, diagramma e "
             "guadagno affidabili. La scelta normale",
    "Fine (verifica di convergenza)": "tetraedri di λ/6 in aria e λ/24 sul metallo, elementi di ordine 2: circa 2–3 "
                                      "volte le incognite di «Buona». Se i risultati non cambiano rispetto a «Buona», "
                                      "la maglia è sufficiente",
}


def _find() -> dict:
    # in the background: the page never waits for the servers (Ivan 10/12/2026 «lentissima»)
    from . import servers
    if palace_local.where() != "remote":
        return _find_pc()
    return servers.bg(("palace_find",), palace_local.find, max_age=30, wait=4,
                      default={"ok": False, "where": "", "version": "", "root": "",
                               "message": "Controllo i server…"})


@_st.cache_data(show_spinner=False, ttl=30)
def _find_pc() -> dict:
    return palace_local.find()


@_st.cache_data(show_spinner=False, ttl=60)
def _checks() -> list:
    return palace_local.checks()


def _remote_checks(cfg_key: tuple) -> list:
    from . import servers
    return servers.bg(("palace_checks",) + tuple(cfg_key), palace_remote.checks, max_age=60, wait=6, default=[])


def _clear():
    from . import servers
    _find_pc.clear()
    _checks.clear()
    servers.bg_forget("palace_find")
    servers.bg_forget("palace_checks")


def _install_file(path=None):
    with st.spinner(i18n.tr("Scarico e preparo Palace (qualche minuto)...")):
        try:
            r = palace_local.install(path, log=lambda m: None)
            _clear()
            if r.get("ok"):
                st.success(i18n.tr(r["message"]))
            elif r.get("building"):
                st.info("⏳ " + i18n.tr(r["message"]))
            else:
                st.error(i18n.tr(r["message"]))
        except Exception as e:                     # noqa: BLE001
            st.error(i18n.tr("Installazione non riuscita: {e}").format(e=e))


_WHERE_LABEL = {"remote": "🗄️ Sui server: PC Linux in rete o server online (consigliato)",
               "pc": "🖥️ Su questo PC (WSL, avanzato)" if palace_local.IS_WIN else "🖥️ Su questo PC"}

_REMOTE_HOW = {
    "home": {"it": """**PC Linux in rete: il tuo PC di casa o quello di un amico, sempre acceso.**
Il tuo PC resta pulito: Palace gira sull'altro PC. mm-FeedLab prepara la maglia, manda il lavoro, segue
l'avanzamento e riprende i risultati; se chiudi il programma o cade la rete, il calcolo va avanti di là.

Cosa serve sull'altro PC (una volta sola):
1. **Linux a 64 bit** per processori Intel/AMD: consigliato **Ubuntu 24.04 LTS** (va bene anche in dual boot accanto
   a Windows: quando lavora per Palace dev'essere avviato su Ubuntu).
2. Il **server SSH**: apri il Terminale e scrivi `sudo apt install openssh-server`.
3. L'**indirizzo**: nel Terminale `hostname -I` (per esempio 192.168.1.50). Conviene fissarlo nel router
   («prenotazione DHCP»), così non cambia.
4. **PC di un amico, fuori casa**: deve crearti un utente (`sudo adduser nome`) e renderlo raggiungibile da internet
   (porta SSH aperta sul suo router, oppure una rete privata come Tailscale). Poi ti dà indirizzo, utente e password.

Qui sotto scrivi indirizzo, utente e password e premi «Collega». La password serve **solo la prima volta**:
mm-FeedLab crea una sua chiave, la copia sull'altro PC e non salva la password. Palace si installa nella cartella
dell'utente (circa 1 GB), senza permessi di amministratore e senza toccare il resto del sistema.""",
             "en": """**Linux PC on the network: your home PC or a friend's, always on.**
Your PC stays clean: Palace runs on the other PC. mm-FeedLab makes the mesh, sends the job, follows the progress
and brings the results back; if you close the program or the network drops, the run goes on over there.

What the other PC needs (once):
1. **64-bit Linux** for Intel/AMD processors: **Ubuntu 24.04 LTS** recommended (also in dual boot next to
   Windows: while it works for Palace it must be running Ubuntu).
2. The **SSH server**: open the Terminal and type `sudo apt install openssh-server`.
3. The **address**: in the Terminal `hostname -I` (for example 192.168.1.50). Better fix it in the router
   («DHCP reservation»), so it does not change.
4. **A friend's PC, outside your home**: they create a user for you (`sudo adduser name`) and make it reachable from
   the internet (SSH port open on their router, or a private network such as Tailscale). Then they give you address,
   user and password.

Below, type address, user and password and press «Connect». The password is needed **only the first time**:
mm-FeedLab makes its own key, copies it to the other PC and does not save the password. Palace is installed in the
user's folder (about 1 GB), with no administrator rights and without touching the rest of the system."""},
    "cloud": {"it": """**Server online: un computer Linux in affitto, usato come il PC di casa.**
Consigliato **Contabo Cloud VPS 30** (8 core, 24 GB, circa 14 € al mese): al momento dell'ordine scegli
**Ubuntu 24.04**. L'e-mail di benvenuto contiene **indirizzo IP**, utente (**root**) e **password**: scrivili qui
sotto e premi «Collega». Il server SSH è già attivo, non serve altro.

La password serve solo la prima volta (mm-FeedLab copia una sua chiave e non la salva). Il server costa anche
quando non lavora: disdicilo quando non ti serve più.""",
              "en": """**Online server: a rented Linux computer, used like the home PC.**
Recommended **Contabo Cloud VPS 30** (8 cores, 24 GB, about €14 a month): when ordering choose **Ubuntu 24.04**.
The welcome e-mail has the **IP address**, the user (**root**) and the **password**: type them below and press
«Connect». The SSH server is already on, nothing else is needed.

The password is needed only the first time (mm-FeedLab copies its own key and does not save it). The server costs
money even when idle: cancel it when you no longer need it."""},
}
# what the installation does, in plain words, shown BEFORE the user chooses to install (Ivan 9/12/2026)
_EXPLAIN = {"it": """Palace è **facoltativo**: il programma funziona benissimo senza. Progetto, disegni e simulazione \
full-wave con openEMS (T-Solver) non ne hanno bisogno. Palace aggiunge solo un secondo solutore, in frequenza \
(F-Solver), per confrontare i risultati.

**Cosa fa l'installazione, in parole semplici**

Palace esiste solo per Linux. Per usarlo su Windows il programma si appoggia a **WSL2**, il «Linux dentro Windows» \
di Microsoft: una piccola **macchina Linux virtuale**, leggera, che parte da sola solo quando serve.

1. **Attiva WSL2** in Windows: Windows chiede il permesso di **amministratore** e poi va **riavviato**. Dopo il \
riavvio il programma si riapre da solo e continua da dove era.
2. **Scarica e importa una piccola distribuzione Linux, «FeedLabPalace»**, con Palace già dentro: niente account \
Linux da creare, niente comandi da scrivere.
3. Da lì in poi il programma parla con Linux **da solo**, passando i file attraverso la cartella delle simulazioni: \
**non vedrai mai Linux**.

La macchina Linux resta **separata** da Windows: non tocca i tuoi documenti, i tuoi programmi né altre \
distribuzioni Linux che hai già.

**Cosa serve**

- **Windows 10** (versione 2004 o più recente) o **Windows 11**, aggiornato con Windows Update.
- **Virtualizzazione attiva nel BIOS/UEFI** (Intel **VT-x** oppure AMD-V/**SVM**). Di solito lo è già; se non lo è, \
all'accensione del PC entra nel BIOS/UEFI (tasto Canc, F2 o F10, dipende dal PC), attiva la voce e salva. Il \
controllo qui sotto ti dice se è attiva.
- **RAM**: 16 GB consigliati; con meno si usano maglie più leggere («Prova veloce»).
- **Disco C**: circa 1 GB per Linux e Palace, più 1–3 GB per ogni simulazione.
- **Connessione a Internet** per lo scaricamento.

**Da sapere**

- Con WSL2 attivo, le versioni **vecchie** di VirtualBox (prima della 6) o di VMware Workstation (prima della 15.5) \
possono non avviarsi più. Le versioni recenti funzionano insieme a WSL2.
- Ci vogliono pochi minuti, più il riavvio.

**Come togliere tutto**

- Solo Palace e la sua macchina Linux: in PowerShell scrivi `wsl --unregister FeedLabPalace`.
- Anche WSL2: «Attiva o disattiva funzionalità di Windows», togli «Sottosistema Windows per Linux» e \
«Piattaforma macchina virtuale», poi riavvia.""",
            "en": """Palace is **optional**: the program works perfectly well without it. Design, drawings and the \
full-wave simulation with openEMS (T-Solver) do not need it. Palace only adds a second solver, in the frequency \
domain (F-Solver), to compare the results.

**What the installation does, in plain words**

Palace exists for Linux only. To use it on Windows the program relies on **WSL2**, Microsoft's "Linux inside \
Windows": a small, light **Linux virtual machine** that starts by itself only when it is needed.

1. **It enables WSL2** in Windows: Windows asks for **administrator** permission and then has to be **restarted**. \
After the restart the program opens again by itself and carries on where it stopped.
2. **It downloads and imports a small Linux distribution, "FeedLabPalace"**, with Palace already inside: no Linux \
account to create, no commands to type.
3. From then on the program talks to Linux **by itself**, passing the files through the simulations folder: \
**you never see Linux**.

The Linux machine stays **separate** from Windows: it does not touch your documents, your programs or any other \
Linux distribution you already have.

**What you need**

- **Windows 10** (version 2004 or later) or **Windows 11**, up to date with Windows Update.
- **Virtualization enabled in the BIOS/UEFI** (Intel **VT-x** or AMD-V/**SVM**). It usually is already; if not, \
enter the BIOS/UEFI when the PC starts (Del, F2 or F10 key, depending on the PC), enable the option and save. The \
check below tells you whether it is enabled.
- **RAM**: 16 GB recommended; with less, lighter meshes are used ("Quick test").
- **Drive C**: about 1 GB for Linux and Palace, plus 1–3 GB for each simulation.
- **Internet connection** for the download.

**Good to know**

- With WSL2 enabled, **old** versions of VirtualBox (before 6) or VMware Workstation (before 15.5) may no longer \
start. Recent versions work alongside WSL2.
- It takes a few minutes, plus the restart.

**How to remove everything**

- Only Palace and its Linux machine: in PowerShell type `wsl --unregister FeedLabPalace`.
- WSL2 as well: "Turn Windows features on or off", untick "Windows Subsystem for Linux" and "Virtual Machine \
Platform", then restart."""}


def _explain(installed: bool) -> bool:
    """The plain-words explanation, open until the user ticks «Ho letto»; True when they agreed to install."""
    lg = i18n.get_lang()
    agreed = bool(_st.session_state.get("pal_agree"))
    with _st.expander(i18n.tr("📖 Prima di installare: cosa fa, cosa serve, come togliere tutto"),
                      expanded=not (installed or agreed)):
        _st.markdown(_EXPLAIN["en" if lg == "en" else "it"])
    if installed:
        return True
    return _st.checkbox(i18n.tr("Ho letto: voglio installare Palace (facoltativo)"), key="pal_agree")


def _install(S) -> bool:
    """Where Palace runs (another Linux machine over SSH, recommended; or this PC), then its guided installation."""
    if not product.SERVERS:
        return _install_pc(S)
    cur = palace_local.where()
    keys = list(_WHERE_LABEL)
    w = st.radio("Dove gira Palace", keys, index=keys.index(cur), format_func=lambda k: i18n.tr(_WHERE_LABEL[k]),
                 key="pal_where", horizontal=True)
    if w != cur:
        palace_local.set_where(w)
        _clear()
    if w == "remote":
        return _install_remote(S)
    return _install_pc(S)


def _check_rows(rows: list) -> None:
    for c in rows:
        icon = "✅" if c["ok"] else ("⚪" if c["ok"] is None else "❌")
        st.markdown(f"{icon} **{i18n.tr(c['name'])}** — {i18n.tr(c['detail'])}")
        if c["ok"] is False and c.get("fix"):
            st.caption("➜ " + i18n.tr(c["fix"]))


def _install_remote(S) -> bool:
    """Another Linux machine over SSH. mm-FeedLab, build 0.9: the servers (one or more) are set up in the «🗄️ Server» tab;
    here one line for each."""
    if product.FULL_WAVE:
        from . import app_servers
        return app_servers.summary(S, "palace")
    cfg = palace_remote.config()
    lg = i18n.get_lang()
    if cfg:
        kind = cfg.get("kind", "home")
        rows = _remote_checks((cfg["host"], cfg["user"], cfg.get("port", 22)))
        conn_ok = bool(rows) and rows[0]["ok"]
        pal_ok = conn_ok and any(r["name"] == "Palace" and r["ok"] for r in rows)
        building = conn_ok and any(r.get("building") for r in rows)
        title = i18n.tr("Macchina collegata: **{u}@{h}**").format(u=cfg["user"], h=cfg["host"])
        if pal_ok:
            st.success(i18n.tr(_find()["message"]))
        else:
            st.markdown(title)
        with st.expander(i18n.tr("Controlli della macchina"), expanded=not pal_ok):
            _check_rows(rows)
        b = st.columns(3)
        if b[0].button("🔄 Ricontrolla", key="pal_r_recheck"):
            _clear()
            st.rerun()
        if b[1].button("🗑️ Dimentica la macchina", key="pal_r_forget"):
            palace_remote.forget()
            _clear()
            st.rerun()
        if conn_ok:
            _terminal(building, any(r["name"] == "Palace" and r["ok"] is False and "compilazione" in r["detail"]
                                    for r in rows))
        if conn_ok and not building and any(r.get("rebuild") for r in rows):
            st.warning(i18n.tr("Palace su questa macchina calcola con un processo solo: l'MPICH di Ubuntu 24.04 non va "
                               "in parallelo. Ricompilato con OpenMPI usa tutti i core."))
            if st.button(i18n.tr("🔧 Ricompila Palace con OpenMPI (30–60 minuti, una volta sola)"), key="pal_r_rebuild"):
                try:
                    r = palace_remote.start_build()
                    _clear()
                    st.info("⏳ " + i18n.tr(r["message"]))
                except Exception as e:             # noqa: BLE001
                    st.error(i18n.tr("Installazione non riuscita: {e}").format(e=i18n.tr(str(e))))
        if building:
            st.info("⏳ " + i18n.tr("Palace è in compilazione sulla macchina (circa 30–60 minuti, una volta sola). Va "
                                   "avanti anche se chiudi mm-FeedLab: premi «Ricontrolla» per vedere a che punto è."))
        elif conn_ok and not pal_ok:
            if st.button("⬇️ Installa Palace su quella macchina", key="pal_r_install", type="primary"):
                _install_file()
            with st.expander(i18n.tr("Quella macchina non ha internet? Installa da un archivio")):
                st.caption(i18n.tr("Scarica qui l'archivio palace-…-linux-x86_64.tar.gz e scrivi dove si trova: "
                                   "mm-FeedLab lo manda alla macchina."))
                path = st.text_input(i18n.tr("Percorso dell'archivio"), key="pal_r_tar",
                                     placeholder="palace-…-linux-x86_64.tar.gz")
                if path and st.button("Installa da questo percorso", key="pal_r_tar_go"):
                    q = Path(path.strip().strip('"'))
                    if q.is_file():
                        _install_file(q)
                    else:
                        st.error(i18n.tr("File non trovato: {p}").format(p=q))
        if conn_ok:
            from . import product
            return pal_ok
        st.caption(i18n.tr("Se la chiave non viene più accettata, scrivi di nuovo la password qui sotto."))
    else:
        kind = st.radio("Che macchina è", list(palace_remote.KINDS), key="pal_r_kind", horizontal=True,
                        format_func=lambda k: i18n.tr(palace_remote.KINDS[k]))
        with st.expander(i18n.tr("Come si prepara (una volta sola)"), expanded=True):
            st.markdown(_REMOTE_HOW[kind][lg])
    with st.form("pal_r_form"):
        c = st.columns([3, 2, 2])
        addr = c[0].text_input("Indirizzo", value=(cfg.get("host", "") + (
            ":%s" % cfg["port"] if cfg and int(cfg.get("port") or 22) != 22 else "")) if cfg else "",
                               placeholder="192.168.1.50", help="Indirizzo IP o nome; porta diversa da 22 con «:porta»")
        user = c[1].text_input("Utente", value=cfg.get("user", "") if cfg else "",
                               placeholder="root" if kind == "cloud" else "ivan")
        pw = c[2].text_input("Password", type="password", help="Serve solo la prima volta: non viene salvata")
        go = st.form_submit_button(i18n.tr("🔗 Collega"), type="primary")
    if go:
        try:
            with st.spinner(i18n.tr("Collego...")):
                r = palace_remote.first_connect(addr, user, pw, kind=kind)
            _clear()
            st.success(i18n.tr(r["message"]))
            st.caption(i18n.tr("Impronta della macchina: {f}").format(f=r["fingerprint"]))
            st.rerun()
        except Exception as e:                     # noqa: BLE001
            st.error(i18n.tr("Collegamento non riuscito: {e}").format(e=i18n.tr(str(e))))
    return False


def _terminal(building: bool, failed: bool) -> None:
    """The other machine's terminal: the build log of Palace live (every 5 s while it runs), or the log of the last
    analysis run there; saved whole with one button (to send for debugging)."""
    with st.expander(i18n.tr("🖥️ Terminale della macchina (in tempo reale)"), expanded=building or failed):
        which = st.radio("Cosa mostrare", ["build", "job"], horizontal=True, key="pal_r_logwhich",
                         format_func=lambda k: i18n.tr({"build": "Installazione / compilazione di Palace",
                                                        "job": "Ultima analisi"}[k]))

        @_st.fragment(run_every=5 if building else None)
        def _show():
            try:
                from . import servers
                txt = servers.bg(("pal_log", which), lambda: palace_remote.remote_log(which),
                                 max_age=4 if building else 30, wait=2, default="…")
            except Exception as e:                 # noqa: BLE001
                txt = str(e)
            txt = txt if isinstance(txt, str) else str(txt.get("message", "")) if isinstance(txt, dict) else ""
            # the last lines, newest at the bottom (like the terminal); the whole log with the button below
            _st.code("\n".join(txt.splitlines()[-25:]) or i18n.tr("(vuoto)"), language=None)
            _st.caption(i18n.tr("Aggiornato alle {t}").format(t=__import__("time").strftime("%H:%M:%S")) +
                        (" · " + i18n.tr("si aggiorna da solo ogni 5 secondi") if building else ""))
        _show()
        if st.button("💾 Prepara il log completo da salvare", key="pal_r_logfull"):
            try:
                S_full = palace_remote.remote_log(which, tail_bytes=0)
                _st.download_button(i18n.tr("Salva il log"), S_full.encode("utf-8"),
                                    file_name="palace_%s_log.txt" % which, mime="text/plain", key="pal_r_logdl")
            except Exception as e:                 # noqa: BLE001
                st.error(str(e))


def _install_pc(S) -> bool:
    """Guided installation on this PC. Windows: checks of the PC, WSL enabled by the program (administrator + restart, the
    program reopens by itself), then FeedLab's own small Linux with Palace imported in WSL. Linux: one archive."""
    f = _find()
    agreed = _explain(bool(f["ok"]))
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
        _check_rows(rows)
        if st.button("🔄 Ricontrolla", key="pal_recheck"):
            _clear()
            st.rerun()
        wsl_ok = any(c["name"].startswith("WSL") and c["ok"] for c in rows)
        vt_bad = any(c["name"].startswith("Virtualizzazione") and c["ok"] is False for c in rows)
        if vt_bad:
            st.warning(i18n.tr("Prima attiva la virtualizzazione nel BIOS/UEFI (istruzioni sopra), poi ricontrolla."))
        if not wsl_ok:
            if st.button("🐧 Attiva WSL (chiede conferma a Windows, poi riavvia il PC)", key="pal_wsl",
                         disabled=vt_bad or not agreed):
                ok = palace_local.start_wsl_install()
                st.toast(i18n.tr("Conferma la finestra di Windows, aspetta la fine e riavvia: il programma si riapre "
                                 "da solo e continua.") if ok else
                         i18n.tr("Non sono riuscito ad avviare l'installazione di WSL."))
            return False
    if st.button("⬇️ Installa Palace", key="pal_install", disabled=not agreed):
        _install_file()
    pat = "feedlab-wsl-…tar.gz" if palace_local.IS_WIN else "palace-…-linux-x86_64.tar.gz"
    found = palace_local.find_downloaded()
    if found:
        st.markdown(i18n.tr("Archivio trovato nei Download: **{n}**").format(n=found[0].name))
        if st.button("📦 Installa da questo archivio", key="pal_install_dl", disabled=not agreed):
            _install_file(found[0])
    else:
        st.caption(i18n.tr("Se hai già scaricato l'archivio ({p}), mettilo nella cartella Download (anche dentro lo "
                           "zip estratto) e premi «Ricontrolla», oppure scrivi qui sotto dove si trova.").format(p=pat))
    path = st.text_input(i18n.tr("Percorso dell'archivio"), key="pal_tar_path", placeholder=pat)
    if path and st.button("Installa da questo percorso", key="pal_install_path", disabled=not agreed):
        q = Path(path.strip().strip('"'))
        if q.is_file():
            _install_file(q)
        else:
            st.error(i18n.tr("File non trovato: {p}").format(p=q))
    return False


def render(S, geo) -> None:
    """Installation and new analysis on one page (programs without the solver choice)."""
    st.subheader("Palace: analisi in frequenza a tetraedri (come il F-Solver di CST)")
    st.caption("Metodo agli elementi finiti in frequenza, maglia di tetraedri che segue la forma vera del feed. "
               "Palace (awslabs, open source) gira su Linux: su un PC Linux in rete, su un server online o, su Windows, "
               "dentro WSL. Una frequenza per volta, oppure "
               "una banda con lo sweep veloce adattivo. I risultati si aprono in ④ Risultati come quelli di openEMS.")
    render_install(S)
    st.divider()
    render_new(S, geo)


def render_install(S) -> bool:
    """① Installazione Palace: guided installation; True when Palace is ready."""
    return _install(S)


def _job_box(S) -> None:
    """The analysis just started, live (every 5 s): state, phase, time, what Palace is printing (on the other
    machine too), the stop button; where to find it when it ends (Ivan 9/12/2026: «come capiamo se è finita?»)."""
    jd = S.get("pal_last_job")
    if not jd or not Path(jd).exists():
        return
    from . import openems_local as oel

    @_st.fragment(run_every=5)
    def _box():
        j = oel.job_state(jd)
        stt = j["state"]
        lab = {"running": "⏳ In corso", "queued": "⏳ In coda", "done": "✅ Finita", "error": "❌ Errore",
               "stopped": "⏹️ Fermata", "interrotto": "⚠️ Interrotta",
               "reconnect": "🔄 Sul server, ricollego…"}.get(stt, stt)
        el = int(j.get("elapsed_s") or 0)
        msg = "**%s** — %s · %s" % (i18n.tr(lab), j.get("label", ""), i18n.tr("tempo") + " %d:%02d" % (el // 60, el % 60))
        try:
            m = json.loads((Path(jd) / "job.json").read_text(encoding="utf-8")).get("mesh") or {}
            msg += "  \n" + i18n.tr("Maglia: {n} tetraedri, circa {u:.1f} milioni di incognite, memoria stimata {r} GB").format(
                n=m["n_tets"], u=m["unknowns_est"] / 1e6, r=m["ram_gb_est"])
        except Exception:                          # noqa: BLE001
            pass
        if stt in ("running", "queued"):
            _st.info(msg)
        elif stt == "done":
            _st.success(msg + " — " + i18n.tr("i risultati sono in ④ Risultati"))
        else:
            err = j.get("error", "")
            _st.error(msg + (" — " + i18n.tr(str(err)) if err else ""))
        # the run just ended: the whole page again, so the sidebar stops saying «simulazione in corso»
        was = _st.session_state.get("_pal_box_state")
        _st.session_state["_pal_box_state"] = stt
        if was in ("running", "queued") and stt not in ("running", "queued"):
            _st.rerun(scope="app")
        log = ""
        for f in ("palace.log", "run.log"):
            try:
                log = (Path(jd) / f).read_text(errors="ignore", encoding="utf-8")
            except OSError:
                continue
            if log.strip():
                break
        with _st.expander(i18n.tr("🖥️ Cosa sta facendo Palace (in tempo reale)"), expanded=stt in ("running", "error")):
            _st.code("\n".join(log.splitlines()[-25:]) or i18n.tr("(vuoto)"), language=None)
        if stt in ("running", "queued"):
            if _st.button(i18n.tr("⏹️ Ferma la simulazione"), key="pal_stop_last"):
                oel.stop_job(jd)
                _st.toast(i18n.tr("Simulazione fermata"))
    _box()


def _mesh_args(coax: dict | None, da: float, dm: float) -> dict:
    """The mesh of the feed: circular input guide (TE11 port) or, with coax (cm-FeedLab), its coaxial probe(s)."""
    return dict(div_air=da, div_metal=dm, **({"fn": "mesh_coax", "coax": coax} if coax else {}))


def _portable(geo, coax: dict | None = None, payload: dict | None = None):
    """The feed as the mesh process can read it: a program with its own geometry module gives plain numbers."""
    own = not type(geo).__module__.startswith("feedlab_core")
    return palace_sim.plain_feed(geo, payload) if coax or payload or own else geo


def _step_source(S) -> dict | None:
    """«Un modello STEP»: file, frequency and what to keep of it; None until a file is given."""
    st.caption(i18n.tr("Modello esportato da CST o da un CAD, in millimetri: i nomi dei solidi finiscono con PEC (metallo) "
                       "o Air (l'interno dei coassiali). Ogni coassiale diventa una porta d'onda TEM. Con la parabola "
                       "serve molta memoria: circa 13 GB in maglia leggera a 23 cm con 1,9 m."))
    c = st.columns([2, 1, 1.2], vertical_alignment="bottom")
    up = c[0].file_uploader("File STEP", type=["stp", "step"], key="pal_step")
    f_mhz = c[1].number_input("Frequenza (MHz)", 100.0, 400000.0, round(1000 * float(S.get("f_ghz") or 1.296), 1), 0.1,
                              key="pal_step_f")
    feed_only = c[2].checkbox("Solo il feed (senza parabola)", key="pal_step_feed")
    return {"up": up, "f0": f_mhz / 1000.0, "feed_only": bool(feed_only)} if up is not None else None


def _step_mesh(src: dict, d, q: str) -> dict:
    da, df, dd = STEP_QUALITY[q]
    p = Path(d) / ("model" + Path(src["up"].name).suffix.lower())
    p.write_bytes(src["up"].getvalue())
    return palace_sim.mesh_isolated(str(p), d, fn="mesh_from_step", f0_ghz=src["f0"], div_air=da, div_feed=df,
                                    div_dish=dd, feed_only=src["feed_only"])


def render_new(S, geo, coax: dict | None = None, payload: dict | None = None, step: bool = False) -> None:
    """② Nuova analisi with Palace: the project's feed, mesh quality, optional band; runs in the background.
    coax: coaxial input of the feed (palace_sim.mesh_coax), None = circular guide; payload: the geometry kept in
    results.json; step: offer also a STEP model (feed, or feed + dish)."""
    _job_box(S)
    ready = _find()["ok"]
    src = None
    if step and st.radio("Cosa simulare", ["feed", "step"], horizontal=True, key="pal_src", format_func=lambda k: i18n.tr(
            {"feed": "Il feed del progetto", "step": "Un modello STEP (feed, o feed + parabola)"}[k])) == "step":
        src = _step_source(S)
        if src is None:
            return
    elif geo is None:
        st.info("Progetta prima un feed: Palace simula il feed del progetto.")
        return
    f0 = src["f0"] if src else float(geo.f_ghz)
    from .geometry import RECT_KINDS, feed_name as _fn
    ports = 2 if src else len((coax or {}).get("probe_z") or [0])
    if src:
        st.caption(src["up"].name)
    elif geo.kind in RECT_KINDS:
        st.info(_ADVICE["rect"][i18n.get_lang()])
        return
    elif coax:
        st.caption(i18n.tr("Feed {k} a {f:.3f} GHz, alimentato dalla sua sonda {c} (porta da 50 Ω alla parete), come in "
                           "openEMS.").format(k=i18n.tr(_fn(geo.kind)), f=f0, c=coax.get("connector") or ""))
    else:
        st.caption(i18n.tr("Feed {k} a {f:.3f} GHz, alimentato dalla sua guida circolare (modo TE11).").format(
            k=i18n.tr(_fn(geo.kind)), f=f0))
    c = st.columns(2)
    q = c[0].selectbox("Maglia", list(QUALITY), index=1, key="pal_q",
                       help="«Buona» per i risultati; «Fine» per controllare che non cambino più")
    if not src:
        c[0].caption(i18n.tr(QUALITY_HELP[q]))
    band_on = c[1].checkbox("Banda (sweep veloce)", value=False, key="pal_band",
                            help="S11 su tutta la banda con poche soluzioni vere; il diagramma resta a f0")
    exc = 1
    if ports > 1:
        exc = int(c[1].radio("Porta alimentata", [1, 2], horizontal=True, key="pal_exc",
                             help="L'altra porta è chiusa su 50 Ω: dà S21 (isolamento). Una simulazione per porta."))
    da, dm = QUALITY[q]
    band = None
    if band_on:
        c3 = st.columns(3)
        lo = c3[0].number_input("Da (GHz)", 0.1, 400.0, round(0.95 * f0, 3), format="%.3f", key="pal_lo")
        hi = c3[1].number_input("A (GHz)", 0.1, 400.0, round(1.05 * f0, 3), format="%.3f", key="pal_hi")
        n = c3[2].number_input("Punti", 5, 401, 41, key="pal_n")
        band = (float(lo), float(hi), int(n))
    if product.FULL_WAVE and palace_local.where() == "remote":   # mm-FeedLab, build 0.9: which server it goes to
        from . import app_servers
        app_servers.target_line("palace")
    if not st.button("▶️ Prepara la maglia e avvia in background", disabled=not ready, key="pal_run"):
        if not ready:
            st.caption("Installa prima Palace (riquadro «Installazione Palace» qui sotto).")
        return
    try:
        with st.spinner(i18n.tr("Maglia di tetraedri (Gmsh)...")):
            if src:
                name = Path(src["up"].name).stem
                jd = palace_local.create_job(name + (f" · {i18n.tr('porta')} {exc}" if exc > 1 else ""),
                                             lambda d: _step_mesh(src, d, q), f0, band=band, kind="step", quality=q,
                                             excite=exc)
            else:
                feed = _portable(geo, coax, payload)
                jd = palace_local.create_job(i18n.tr(_fn(geo.kind)) + (f" · {i18n.tr('porta')} {exc}" if exc > 1 else ""),
                                             lambda d: palace_sim.mesh_isolated(feed, d, **_mesh_args(coax, da, dm)), f0,
                                             band=band, kind=geo.kind, quality=q, project=_project(S), excite=exc)
        m = json.loads((jd / "job.json").read_text(encoding="utf-8"))["mesh"]
        if palace_local.where() == "remote":
            palace_remote.reap()
        palace_local.start([jd])
        S["pal_last_job"] = str(jd)
        _st.rerun()                                # the status box (top of this tab) takes over
        st.success(i18n.tr("Avviata: {n} tetraedri, circa {u:.1f} milioni di incognite, memoria stimata {r} GB. "
                           "L'avanzamento è in ③ Simulazioni.").format(n=m["n_tets"], u=m["unknowns_est"] / 1e6,
                                                                       r=m["ram_gb_est"]))
    except Exception as e:                         # noqa: BLE001
        st.error(i18n.tr("Non si può avviare: {e}").format(e=e))


# ------------------------------------------------------------------ the choice between the two solvers
_WHY = {
    "it": """**Due solutori full-wave, stesse equazioni di Maxwell, due metodi.** Con una maglia abbastanza fine danno gli
stessi risultati (prova W2IMU: efficienza 76,6 % con openEMS, 76,8 % con Palace).

| | **T-Solver · openEMS** (FDTD, nel tempo) | **F-Solver · Palace** (FEM, in frequenza) |
|---|---|---|
| Come lavora | celle cubiche, il campo avanza nel tempo | tetraedri che seguono la forma vera, una frequenza per volta |
| Banda | tutta la banda in una sola corsa | pochi punti veri + sweep veloce adattivo |
| Forme difficili (gole, choke, setti, sonde sottili) | servono celle molto piccole | seguite esattamente dalla maglia |
| Memoria | poca | molta (circa 7,5 GB per milione di incognite) |
| Installazione | Windows e Linux | Linux: un PC Linux in rete, un server online o WSL su Windows |
| Quando sceglierlo | la scelta normale: S11, diagramma, guadagno | seconda opinione su S11, isolamento, rapporto assiale; confronto con chi usa il F-Solver di CST |
""",
    "en": """**Two full-wave solvers, the same Maxwell equations, two methods.** With a fine enough mesh they give the
same results (W2IMU test: efficiency 76.6 % with openEMS, 76.8 % with Palace).

| | **T-Solver · openEMS** (FDTD, time domain) | **F-Solver · Palace** (FEM, frequency domain) |
|---|---|---|
| How it works | cubic cells, the field advances in time | tetrahedra that follow the true shape, one frequency at a time |
| Band | the whole band in one run | a few true points + adaptive fast sweep |
| Difficult shapes (grooves, chokes, septa, thin probes) | need very small cells | followed exactly by the mesh |
| Memory | little | a lot (about 7.5 GB per million unknowns) |
| Installation | Windows and Linux | Linux: a Linux PC on the network, an online server or WSL on Windows |
| When to choose it | the normal choice: S11, pattern, gain | second opinion on S11, isolation, axial ratio; comparison with those who use the CST F-Solver |
""",
}

_ADVICE = {
    "rect": {"it": "Per questo feed (tromba rettangolare o diagonale) usa openEMS: Palace per ora simula solo feed a "
                   "sezione circolare.",
             "en": "For this feed (rectangular or diagonal horn) use openEMS: for now Palace simulates only feeds of "
                   "circular cross-section."},
    "grooves": {"it": "Questo feed ha gole o choke: openEMS va bene per diagramma e guadagno; Palace segue le gole "
                      "esattamente ed è una buona seconda opinione su S11.",
                "en": "This feed has grooves or chokes: openEMS is fine for pattern and gain; Palace follows the grooves "
                      "exactly and is a good second opinion on S11."},
    "plain": {"it": "Per questo feed openEMS basta e avanza; Palace serve come seconda opinione o per confrontarsi con "
                    "CST.",
              "en": "For this feed openEMS is more than enough; Palace is a second opinion or a comparison with CST."},
}


def advice(geo) -> tuple[str, str]:
    """(recommended solver, reason key) for the feed: openEMS by default, Palace as a second opinion where the
    shape has grooves/chokes; rectangular horns only with openEMS."""
    from .geometry import CHOKE_KINDS, CORRUGATED_KINDS, RECT_KINDS
    kind = getattr(geo, "kind", "")
    if kind in RECT_KINDS:
        return "openems", "rect"
    if kind in CHOKE_KINDS or kind in CORRUGATED_KINDS or kind == "kb2sa":
        return "openems", "grooves"
    return "openems", "plain"


@_st.cache_data(show_spinner=False, max_entries=8)
def _palace_estimate(key: tuple, _geo, div_air: float, div_metal: float, _coax: dict | None = None) -> dict:
    """Mesh the feed once (Gmsh, seconds) to know tetrahedra, unknowns and memory."""
    d = Path(tempfile.mkdtemp(prefix="pal_est_"))
    info = palace_sim.mesh_isolated(_portable(_geo, _coax), d,
                                   **_mesh_args(_coax, div_air, div_metal))
    import shutil
    shutil.rmtree(d, ignore_errors=True)
    # time: measured 2026-12 on 4 cores, ~0.45 M unknowns in 140-180 s (one frequency, order 2)
    info["time_min"] = oel.palace_time_s(info["unknowns_est"]) / 60.0
    return info


def _fmt_min(m: float) -> str:
    return f"{m:.0f} min" if m < 90 else f"{m / 60:.1f} h"


def choose_solver(S, geo, coax: dict | None = None, estimate=None) -> str:
    """Solver choice at the top of the full-wave tab (programs with Palace): T-Solver openEMS or F-Solver Palace, with the
    explanation, the advice for the open feed and the size of the run. Returns 'openems' or 'palace'.
    coax: see render_new; estimate(geo): the program's own openEMS estimate (default: the core's)."""
    from . import openems_sim
    try:                                           # Palace runs left alone over there: follow them again
        for name in palace_local.resume_interrupted():
            _st.toast(i18n.tr("Palace: ricollegato all'analisi in corso sul server ({n})").format(n=name))
    except Exception:                              # noqa: BLE001 - never blocks the tab
        pass
    lg = i18n.get_lang()
    rec, why = advice(geo) if geo is not None else ("openems", "plain")
    keys = list(SOLVERS)
    _st.markdown(_solver_logos_css(), unsafe_allow_html=True)
    pick = _st.radio(i18n.tr("Solutore"), keys, format_func=lambda k: i18n.tr(SOLVERS[k]), horizontal=True,
                     index=keys.index(rec), key="fw_solver")
    if geo is not None:
        _st.caption("💡 " + _ADVICE[why][lg])
    with _st.expander(i18n.tr("❓ T-Solver o F-Solver: a cosa servono e quale scegliere")):
        text = _WHY[lg]
        if not product.SERVERS:                    # only on this PC
            text = text.replace("Linux: un PC Linux in rete, un server online o WSL su Windows", "Linux, e Windows con WSL2") \
                     .replace("Linux: a Linux PC on the network, an online server or WSL on Windows", "Linux, and Windows with WSL2")
        _st.markdown(text)
        if geo is not None:
            c = _st.columns(2)
            try:
                e = estimate(geo) if estimate else openems_sim.mesh_estimate(geo, openems_sim.DeepConfig())
                c[0].metric(i18n.tr("openEMS: memoria / tempo"),
                            f"{e['ram_mb'] / 1024:.1f} GB · ~{_fmt_min(e['time_min'])}")
            except Exception:                      # noqa: BLE001
                pass
            if getattr(geo, "kind", "") not in __import__("feedlab_core.geometry", fromlist=["RECT_KINDS"]).RECT_KINDS:
                if c[1].button(i18n.tr("📏 Stima per Palace (maglia «Buona»)"), key="pal_est"):
                    S["pal_est_for"] = (geo.kind, round(float(geo.f_ghz), 4))
                if S.get("pal_est_for") == (geo.kind, round(float(geo.f_ghz), 4)):
                    try:
                        da, dm = QUALITY["Buona"]
                        k = (geo.kind, float(geo.f_ghz), json.dumps(getattr(geo, "params", {}), sort_keys=True,
                                                                   default=str), json.dumps(coax or {}, sort_keys=True))
                        with _st.spinner(i18n.tr("Maglia di tetraedri (Gmsh)...")):
                            pe = _palace_estimate(k, geo, da, dm, coax)
                        c[1].metric(i18n.tr("Palace: memoria / tempo"),
                                    f"{pe['ram_gb_est']:.1f} GB · ~{_fmt_min(pe['time_min'])}")
                    except Exception as ex:            # noqa: BLE001
                        c[1].caption(str(ex))
            _st.caption(i18n.tr("Stime indicative per un PC da tavolo; openEMS per tutta la banda, Palace per una "
                                "frequenza."))
    return pick


# ------------------------------------------------------------------ header with the two logos
def render_header(title: str) -> None:
    """Tab title of the full-wave tab (programs with Palace); the openEMS and Palace logos go on the solver rows
    (choose_solver), not next to the title (Ivan 9/12/2026)."""
    _st.header(i18n.tr(title))


def _solver_logos_css() -> str:
    """CSS for the solver choice side by side (Ivan 9/12/2026: «logo sopra, pulsante sotto»): two columns, the
    openEMS logo above the T-Solver button and the Palace logo above the F-Solver button, each centred."""
    from .openems_logo import data_uri as oems_uri
    from .palace_logo import data_uri as pal_uri
    opt = ".st-key-fw_solver [data-testid=stRadioGroup] > div:nth-child({n}) [data-testid=stRadioOption]"
    css = (".st-key-fw_solver [data-testid=stRadioGroup]{gap:3rem !important;flex-wrap:wrap}"
           ".st-key-fw_solver [data-testid=stRadioOption]{display:flex !important;flex-direction:column;"
           "align-items:center;min-width:17rem;padding:0.4rem 0.8rem;border-radius:0.6rem}"
           ".st-key-fw_solver [data-testid=stRadioOption][data-selected=true]{background:rgba(255,75,75,0.06)}")
    for n, uri in ((1, oems_uri()), (2, pal_uri())):
        css += (opt.format(n=n) + "::before{content:'';display:block;width:11rem;height:4.4rem;margin-bottom:0.5rem;"
                "background:url(" + uri + ") center/contain no-repeat}")
    return "<style>" + css + "</style>"


# ------------------------------------------------------------------ openEMS vs Palace on the same feed
def _project(S) -> dict:
    """The dish and material of the open project, kept with a Palace run as with an openEMS one: its name in ③ and
    ④ says the dish and f/D (Ivan 11/12/2026)."""
    try:
        d = S.get("dish")
        return {"dish": {"kind": d.kind, "D_mm": float(d.D_mm), "fD": float(d.fD)} if d is not None else None,
                "material": S.get("material"),
                "scenario": {**project.default_scenario(float(S.get("f_ghz") or 10.0)), **(S.get("lab_scenario") or {})}}
    except Exception:                              # noqa: BLE001 - only a name
        return {}


def render_solver_diff(results: list, rows: list) -> None:
    """When the compared runs include both solvers: Palace minus openEMS on the main figures, and the E/H-plane
    patterns are in the comparison view. `results` = [(label, DeepResult)], `rows` = deep_analysis.compare(...)."""
    oe = [(r, res) for r, (_, res) in zip(rows, results) if r.get("solver", "openems") == "openems"]
    pa = [(r, res) for r, (_, res) in zip(rows, results) if r.get("solver") == "palace"]
    if not oe or not pa:
        return
    ro, rp = oe[0][0], pa[0][0]
    st.markdown("#### " + i18n.tr("T-Solver (openEMS) e F-Solver (Palace) a confronto"))
    fig_rows = [("S11 a f0 (dB)", "s11_f0_db", 1, 1.0), ("Direttività (dBi)", "D_dbi", 2, 1.0),
                ("Efficienza η (%)", "eta", 1, 100.0), ("Cross-pol (dB)", "xpol_db", 1, 1.0),
                ("Guadagno (dBi)", "gain_dbi", 2, 1.0), ("G/T (dB/K)", "g_over_t_db", 2, 1.0)]
    tab = []
    for name, k, nd, sc in fig_rows:
        a, b = ro.get(k), rp.get(k)
        if a is None or b is None:
            continue
        tab.append({i18n.tr("Grandezza"): i18n.tr(name), "openEMS": round(sc * float(a), nd),
                    "Palace": round(sc * float(b), nd), i18n.tr("Differenza"): round(sc * (float(b) - float(a)), nd)})
    st.dataframe(tab, hide_index=True, width="stretch")
    dD, deta = abs(rp["D_dbi"] - ro["D_dbi"]), 100 * abs(rp["eta"] - ro["eta"])
    if dD < 0.2 and deta < 1.5:
        st.success(i18n.tr("I due solutori concordano: direttività entro {d:.2f} dB, efficienza entro {e:.1f} %.")
                   .format(d=dD, e=deta))
    else:
        st.warning(i18n.tr("Differenza sensibile (direttività {d:.2f} dB, efficienza {e:.1f} %): prova una maglia più "
                           "fine in tutti e due, poi confronta di nuovo.").format(d=dD, e=deta))
    # the E/H patterns of every compared run are drawn by the comparison view, in boxes (mm-FeedLab, build 0.9.9)


# ------------------------------------------------------------------ a whole antenna (STEP with its dish)
def is_whole_antenna(r) -> bool:
    """A Palace run of a STEP with the dish: its far field is the antenna's, not the feed's (no η over a dish)."""
    return bool((r.config or {}).get("whole_antenna"))


def _beam_cut(r, ph: float) -> tuple:
    """(angle from the beam in degrees, dBi) of the plane phi = ph, for a beam along +z or -z."""
    ff = r.ff_at(r.f0)
    i = int(np.argmin(np.abs(np.asarray(ff.phis) - ph)))
    d = 10 * np.log10(np.abs(ff.Et[:, i]) ** 2 + np.abs(ff.Ep[:, i]) ** 2 + 1e-12)   # |E|^2 = directivity (post)
    t = np.asarray(ff.theta, float)
    if d[t > 90].max() > d[t <= 90].max():
        t, d = 180.0 - t[::-1], d[::-1]
    return t, d


def render_whole_antenna(results: list) -> None:
    """S11, directivity and pattern of the antennas simulated from a STEP; results = [(label, DeepResult)]."""
    import plotly.graph_objects as go
    st.caption(i18n.tr("Modello STEP con la parabola: direttività e lobo sono dell'antenna intera."))
    rows, s11, pat = [], go.Figure(), go.Figure()
    for lab, r in results:
        i0 = int(np.argmin(np.abs(np.asarray(r.freq_ghz) - r.f0)))
        row = {i18n.tr("Simulazione"): lab, "S11 f0 (dB)": round(float(r.s11_db[i0]), 1)}
        hp = []
        for ph, nm, dash in ((0.0, "E", "solid"), (90.0, "H", "dash")):
            t, d = _beam_cut(r, ph)
            low = np.where(d < d[0] - 3.0103)[0]
            k = int(low[0]) if low.size and low[0] > 0 else 0
            hp.append(2 * float(np.interp(-3.0103, [d[k] - d[0], d[k - 1] - d[0]], [t[k], t[k - 1]])) if k else float("nan"))
            pat.add_trace(go.Scatter(x=t, y=d, name=f"{lab} · {nm}", line=dict(dash=dash)))
        row.update({"D (dBi)": round(float(r.ff_at(r.f0).Dmax_nf2ff_dbi), 2), "HPBW E/H (°)": f"{hp[0]:.1f} / {hp[1]:.1f}"})
        rows.append(row)
        s11.add_trace(go.Scatter(x=r.freq_ghz, y=r.s11_db, name=lab, mode="lines" if len(r.freq_ghz) > 1 else "markers"))
    st.dataframe(rows, hide_index=True, width="stretch")
    s11.update_layout(title="S11", xaxis_title="GHz", yaxis_title="dB", height=320)
    pat.update_layout(title=i18n.tr("Lobo dell'antenna intera (direttività)"), xaxis_title=i18n.tr("angolo dal fascio (°)"),
                      yaxis_title="dBi", height=420)
    st.plotly_chart(pat, width="stretch", key="pal_whole_pat")
    st.plotly_chart(s11, width="stretch", key="pal_whole_s11")
