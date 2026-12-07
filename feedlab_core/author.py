# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Name and callsign of the radio amateur who uses the program («Progettato da»), shared by the FeedLab programs.

At the first start the program opens a window that asks for them and says what they are for (Ivan, 2026-12-06):
they are written in the title block of every drawing (PDF and DXF), under «Progettato da» / «Designed by», and saved
in the project files, so whoever receives a drawing or a shared project knows who made it. They can be changed later
with the sidebar button «👤 Nome e nominativo». They stay on this PC, in <config>/<program>/author.json, and are
never sent anywhere.

Set FEEDLAB_NO_AUTHOR_PROMPT=1 to skip the first-start window (automatic tests).
"""
from __future__ import annotations

import json
import os
import re

from feedlab_core import product

FILE = "author.json"
CALL_RE = re.compile(r"^([A-Z0-9]{1,4}/)?[A-Z0-9]{0,3}[0-9][A-Z0-9]{0,4}[A-Z](/[A-Z0-9]{1,4})?$")

TEXTS = {
    "title": {"it": "👤 Nome e nominativo", "en": "👤 Name and callsign"},
    "intro": {"it": "Benvenuto in **{app}**! Scrivi il tuo nome e il tuo nominativo di radioamatore.",
              "en": "Welcome to **{app}**! Please enter your name and your amateur radio callsign."},
    "why": {"it": "Compaiono nel cartiglio di ogni disegno (PDF e DXF), alla voce «Progettato da», e vengono salvati "
                  "nei file di progetto: così chi riceve un tuo disegno o un progetto condiviso sa chi l'ha fatto.",
            "en": "They appear in the title block of every drawing (PDF and DXF), under «Designed by», and they are "
                  "saved in the project files: whoever receives one of your drawings or a shared project knows who "
                  "made it."},
    "privacy": {"it": "Restano su questo computer e non vengono inviati da nessuna parte. Puoi cambiarli quando vuoi "
                      "con il pulsante «👤 Nome e nominativo» nella barra laterale.",
                "en": "They stay on this computer and are never sent anywhere. You can change them at any time with "
                      "the «👤 Name and callsign» button in the sidebar."},
    "name": {"it": "Nome", "en": "Name"},
    "name_ph": {"it": "es. Mario Rossi", "en": "e.g. John Smith"},
    "call": {"it": "Nominativo", "en": "Callsign"},
    "call_ph": {"it": "es. IZ0ABC", "en": "e.g. W1ABC"},
    "call_bad": {"it": "«{c}» non sembra un nominativo: controllalo (viene salvato com'è).",
                 "en": "«{c}» does not look like a callsign: please check it (it is saved as it is)."},
    "save": {"it": "💾 Salva", "en": "💾 Save"},
    "later": {"it": "Più tardi", "en": "Later"},
    "later_help": {"it": "i disegni escono senza nome; la finestra si riapre al prossimo avvio",
                   "en": "drawings come out without a name; the window opens again at the next start"},
    "empty": {"it": "Scrivi almeno il nome o il nominativo.", "en": "Enter at least the name or the callsign."},
    "saved": {"it": "Salvato: i nuovi disegni e progetti portano «{who}».",
              "en": "Saved: new drawings and projects carry «{who}»."},
    "button": {"it": "👤 Nome e nominativo", "en": "👤 Name and callsign"},
    "button_help": {"it": "il tuo nome e nominativo, scritti nel cartiglio dei disegni (PDF e DXF) e nei file di progetto",
                    "en": "your name and callsign, written in the title block of the drawings (PDF and DXF) and in the "
                          "project files"},
    "caption_set": {"it": "Progettato da: {who}", "en": "Designed by: {who}"},
    "caption_unset": {"it": "Nome e nominativo non impostati", "en": "Name and callsign not set"},
    "label": {"it": "Progettato da", "en": "Designed by"},
    "project_by": {"it": "Progetto di {who}", "en": "Project by {who}"},
}


def text(key: str, lang: str = "it", **kw) -> str:
    t = TEXTS[key].get(lang) or TEXTS[key]["en"]
    return t.format(**kw) if kw else t


def _path():
    from feedlab_core.openems_local import config_dir
    return config_dir() / FILE


def load() -> dict:
    """{"name": str, "callsign": str}: empty strings when not set."""
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
    except Exception:
        d = {}
    return {"name": str(d.get("name") or "").strip(), "callsign": clean_callsign(d.get("callsign") or "")}


def save(name: str, callsign: str) -> dict:
    d = {"name": " ".join(str(name or "").split()), "callsign": clean_callsign(callsign)}
    _path().write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def clean_callsign(c: str) -> str:
    return re.sub(r"\s+", "", str(c or "")).upper()


def looks_like_callsign(c: str) -> bool:
    return bool(CALL_RE.match(clean_callsign(c)))


def is_set(a: dict | None = None) -> bool:
    a = load() if a is None else a
    return bool(a.get("name") or a.get("callsign"))


def designed_by(a: dict | None = None) -> str:
    """«Mario Rossi IZ0ABC» (or only one of the two), "" when not set: the value of «Progettato da»."""
    a = load() if a is None else a
    return " ".join(x for x in (str(a.get("name") or "").strip(), clean_callsign(a.get("callsign") or "")) if x)


def label(lang: str = "it") -> str:
    """«Progettato da» / «Designed by» (title blocks)."""
    return text("label", lang)


def ascii_text(s: str) -> str:
    """Text for an R12 DXF (plain ASCII): accents dropped (è → e), anything else → «?»."""
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(ch if ord(ch) < 128 else ("" if unicodedata.combining(ch) else "?") for ch in s)


def dxf_line(lang: str = "it") -> str:
    """«Progettato da: Mario Rossi IZ0ABC», ASCII, for the title text of a DXF; "" when not set."""
    who = designed_by()
    return ascii_text(f"{label(lang)}: {who}") if who else ""


# ------------------------------------------------------------------ project files
def project_meta() -> dict | None:
    """"designer" entry of a project file: {"name", "callsign"}, None when not set."""
    a = load()
    return a if is_set(a) else None


def project_designer(proj: dict | None) -> str:
    """«Mario Rossi IZ0ABC» from a project file ("" when it has none)."""
    d = (proj or {}).get("designer") or {}
    return designed_by(d) if isinstance(d, dict) else ""


# ------------------------------------------------------------------ Streamlit
def _prompt_off() -> bool:
    return os.environ.get("FEEDLAB_NO_AUTHOR_PROMPT", "").strip() not in ("", "0")


def dialog(st, lang: str = "it", first: bool = False) -> None:
    """The window: explanation, the two fields, Save (and Later at the first start)."""
    @st.dialog(text("title", lang))
    def _win():
        a = load()
        if first:
            st.markdown(text("intro", lang, app=product.NAME))
        st.markdown(text("why", lang))
        name = st.text_input(text("name", lang), value=a["name"], placeholder=text("name_ph", lang),
                             max_chars=60, key="_author_name")
        call = st.text_input(text("call", lang), value=a["callsign"], placeholder=text("call_ph", lang),
                             max_chars=16, key="_author_call")
        if call.strip() and not looks_like_callsign(call):
            st.warning(text("call_bad", lang, c=clean_callsign(call)))
        st.caption(text("privacy", lang))
        c = st.columns(2)
        if c[0].button(text("save", lang), type="primary", key="_author_save", width="stretch"):
            if not (name.strip() or call.strip()):
                st.error(text("empty", lang))
            else:
                d = save(name, call)
                st.session_state["_author_saved"] = designed_by(d)
                st.rerun()
        if first and c[1].button(text("later", lang), key="_author_later", help=text("later_help", lang),
                                 width="stretch"):
            st.rerun()

    _win()


def startup(st, lang: str = "it") -> bool:
    """First start (nothing saved yet): opens the window once per launch. True if it was opened."""
    key = "_author_asked"
    if key in st.session_state or _prompt_off() or is_set():
        st.session_state[key] = True
        return False
    st.session_state[key] = True
    dialog(st, lang, first=True)
    return True


def sidebar(st, lang: str = "it") -> None:
    """Sidebar: who is written in the drawings, and the button that opens the window to change it."""
    who = designed_by()
    if st.button(text("button", lang), key="_author_btn", help=text("button_help", lang)):
        dialog(st, lang)
    st.caption(text("caption_set", lang, who=who) if who else text("caption_unset", lang))
    saved = st.session_state.pop("_author_saved", None)
    if saved:
        st.toast(text("saved", lang, who=saved), icon="👤")


def stamp(fig, lang: str = "it", x: float = 0.985, y: float = 0.012) -> None:
    """«Progettato da: Mario Rossi IZ0ABC» in the bottom right corner of a PDF page without a title block
    (matplotlib figure). Nothing when not set."""
    who = designed_by()
    if who:
        fig.text(x, y, f"{label(lang)}: {who}", ha="right", va="bottom", fontsize=8, color="0.15")
