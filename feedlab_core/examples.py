# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Example projects in the program's public GitHub repository (folder esempi/), opened with «📘 Apri esempio».

The examples are NOT in the installer (Ivan, 2026-12-06): the program downloads them from raw.githubusercontent.com
when asked, so new or better examples reach every installed version without a new release. esempi/index.json lists
them (one feed per band); every example is an ordinary project file and carries its author's name and callsign
("designer", see feedlab_core.author). Without a connection the program says so and gives the folder's address.

    {"examples": [{"file": "23cm_1296MHz_....feedlab.json", "f_mhz": 1296, "band": "23 cm",
                   "title": {"it": "...", "en": "..."}, "callsign": "IZ0JNY", "name": "Ivan"}, ...]}
"""
from __future__ import annotations

import json
import time
import os
import urllib.parse
import urllib.request

from feedlab_core import product

FOLDER = "esempi"
INDEX = "index.json"
BRANCH = os.environ.get("FEEDLAB_EXAMPLES_BRANCH") or "main"   # another branch only to try new examples

TEXTS = {
    "button": {"it": "📘 Apri esempio", "en": "📘 Open example"},
    "button_help": {"it": "un feed di esempio per ogni banda, scaricato dal repository pubblico GitHub",
                    "en": "an example feed for every band, downloaded from the public GitHub repository"},
    "title": {"it": "📘 Apri esempio", "en": "📘 Open example"},
    "intro": {"it": "Progetti di esempio, uno per banda, nella cartella [esempi]({url}) del repository GitHub di "
                    "{app}: si scaricano adesso, così sono sempre aggiornati anche senza installare una nuova versione.",
              "en": "Example projects, one per band, in the [esempi]({url}) folder of the {app} GitHub repository: "
                    "they are downloaded now, so they are always up to date without installing a new version."},
    "loading": {"it": "Scarico l'elenco degli esempi…", "en": "Downloading the list of examples…"},
    "offline": {"it": "Impossibile scaricare gli esempi ({e}). Controlla la connessione a Internet, oppure apri la "
                      "cartella dal browser: {url}",
                "en": "Cannot download the examples ({e}). Check the Internet connection, or open the folder in "
                      "the browser: {url}"},
    "none": {"it": "Nessun esempio nel repository.", "en": "No examples in the repository."},
    "pick": {"it": "Esempio", "en": "Example"},
    "by": {"it": "di {who}", "en": "by {who}"},
    "open": {"it": "📂 Apri", "en": "📂 Open"},
    "retry": {"it": "🔄 Riprova", "en": "🔄 Try again"},
    "replace": {"it": "Il progetto aperto adesso viene sostituito dall'esempio.",
                "en": "The project open now is replaced by the example."},
    "bad": {"it": "Esempio non valido: {e}", "en": "Invalid example: {e}"},
    "opened": {"it": "Esempio aperto: {name}.", "en": "Example opened: {name}."},
}


def text(key: str, lang: str = "it", **kw) -> str:
    t = TEXTS[key].get(lang) or TEXTS[key]["en"]
    return t.format(**kw) if kw else t


def raw_url(path: str, repo: str | None = None) -> str:
    return f"https://raw.githubusercontent.com/{repo or product.REPO}/{BRANCH}/" + urllib.parse.quote(path)


def page_url(repo: str | None = None) -> str:
    return f"https://github.com/{repo or product.REPO}/tree/{BRANCH}/{FOLDER}"


def _get(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": product.NAME, "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def list_examples(timeout: float = 10, fetch=None) -> list[dict]:
    """The examples of esempi/index.json, sorted by frequency (bands below product.LOW_BANDS_LAST_GHZ at the end).
    Network errors are raised to the caller."""
    idx = json.loads((fetch or _get)(raw_url(f"{FOLDER}/{INDEX}"), timeout))
    out = []
    for e in idx.get("examples", []):
        if not isinstance(e, dict) or not str(e.get("file", "")).endswith(".json"):
            continue
        out.append({**e, "path": f"{FOLDER}/{e['file']}"})
    low = float(product.LOW_BANDS_LAST_GHZ) * 1000

    def _key(e):
        f = float(e.get("f_mhz") or 0)
        return (0 < f < low, f)
    return sorted(out, key=_key)


_DATA: dict = {}                                    # url -> (time, bytes): examples fetched ahead (mm-FeedLab, build 0.9.6)


def prefetch(examples: list[dict]) -> None:
    """Downloads every example in the background while the window is open, so «Apri» does not wait for the
    network (Ivan 10/12/2026: opening an example was slow)."""
    import threading

    def work():
        for e in examples:
            url = raw_url(e["path"])
            if time.time() - _DATA.get(url, (0, b""))[0] < 600:
                continue
            try:
                _DATA[url] = (time.time(), _get(url, 20))
            except Exception:                      # noqa: BLE001 - «Apri» downloads it again and says why
                pass
    threading.Thread(target=work, daemon=True).start()


def download(example: dict, timeout: float = 20, fetch=None) -> bytes:
    url = raw_url(example["path"])
    if fetch is None and time.time() - _DATA.get(url, (0, b""))[0] < 600:
        return _DATA[url][1]
    return (fetch or _get)(url, timeout)


def label(e: dict, lang: str = "it") -> str:
    """«23 cm · 1296 MHz — W2IMU, parabola 3 m (IZ0JNY)»."""
    t = e.get("title") or {}
    t = t.get(lang) or t.get("en") or e.get("file") if isinstance(t, dict) else str(t)
    f = e.get("f_mhz")
    ghz = product.F_MIN_GHZ >= 8              # mm-FeedLab speaks GHz (241.92 GHz), cm-FeedLab MHz (1296 MHz)
    fs = (f"{float(f) / 1000:g} GHz" if ghz else f"{float(f):g} MHz") if f else ""
    head = " · ".join(x for x in (str(e.get("band") or ""), fs) if x)
    who = e.get("callsign") or e.get("name")
    return f"{head} — {t}" + (f" ({who})" if who else "")


# ------------------------------------------------------------------ Streamlit
def dialog(st, lang: str, on_open) -> None:
    """The window: downloads the list, one example per band, «Apri». on_open(example, data: bytes) opens the
    project (it runs as a button callback, before the widgets of the next run are drawn)."""
    S = st.session_state

    @st.dialog(text("title", lang), width="large")
    def _win():
        st.markdown(text("intro", lang, url=page_url(), app=product.NAME))
        if S.get("_ex_list") is None:
            with st.spinner(text("loading", lang)):
                try:
                    S["_ex_list"] = list_examples()
                    prefetch(S["_ex_list"])
                    S.pop("_ex_err", None)
                except Exception as e:
                    S["_ex_err"] = str(e)
        if S.get("_ex_err"):
            S.pop("_ex_list", None)
            st.warning(text("offline", lang, e=S["_ex_err"], url=page_url()))
            st.button(text("retry", lang), key="_ex_retry", on_click=lambda: S.pop("_ex_err", None))
            return
        exs = S.get("_ex_list") or []
        if not exs:
            st.info(text("none", lang))
            return
        i = st.radio(text("pick", lang), range(len(exs)), format_func=lambda k: label(exs[k], lang), key="_ex_pick")
        d = exs[i].get("description") or {}
        d = d.get(lang) or d.get("en") if isinstance(d, dict) else d
        if d:
            st.caption(d)
        st.caption(text("replace", lang))

        def _open():
            e = exs[S.get("_ex_pick") or 0]
            try:
                data = download(e)
            except Exception as ex:
                S["_ex_err"] = str(ex)
                return
            S["_ex_opened"] = label(e, lang)
            try:
                on_open(e, data)
            except Exception as ex:  # noqa: BLE001  a broken file: said in the window, the open design stays
                S.pop("_ex_opened", None)
                S["_ex_bad"] = str(ex)

        if st.button(text("open", lang), type="primary", key="_ex_open", on_click=_open):
            if S.get("_ex_bad"):
                st.error(text("bad", lang, e=S.pop("_ex_bad")))
            else:
                st.rerun()                               # whole page: the project is open, the window closes

    _win()


def sidebar(st, lang: str, on_open) -> None:
    """Sidebar button «📘 Apri esempio» and the notice after an example was opened."""
    if st.button(text("button", lang), key="_ex_btn", help=text("button_help", lang), width="stretch"):
        st.session_state.pop("_ex_list", None)          # always the repository's current list
        st.session_state.pop("_ex_err", None)
        dialog(st, lang, on_open)
    done = st.session_state.pop("_ex_opened", None)
    if done:
        st.toast(text("opened", lang, name=done), icon="📘")
