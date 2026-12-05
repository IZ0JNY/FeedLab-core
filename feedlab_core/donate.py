# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""«Sostieni <programma>»: the ONE PayPal donation box of every FeedLab program (FeedLab, FeedLab mm, FeedLab cm).

Same box everywhere (Ivan, 2026-12-05): light-blue frame, big PayPal button on top, below it six little feeds
in the metal of each level (Alluminio 5 € … Oro 100 €, Platino = offerta libera, the default). Only the
request for a contribution: no donor names, no SPONSORS.md link. The program's name comes from
`feedlab_core.product.NAME` (or from `name=`), so the texts read «FeedLab mm è il frutto …» and so on.

The programs only call `render_box(st, key)` from their Credits; `tools/release_notes_donate.py` can use
`buttons_html()`. This module imports only the standard library (the release tool loads it directly).

PayPal account: FEEDLAB_PAYPAL environment variable, then `ACCOUNT` (set by the program with `set_account()`,
e.g. read from its paypal.txt written by the release build), then feedlab_core/paypal.txt. No account = no box.
"""
from __future__ import annotations

import html
import os
from pathlib import Path
from urllib.parse import urlencode

# (Italian label, English label, colour, amount in EUR — shown on the buttons; None = free amount)
TIERS = [("Alluminio", "Aluminium", "#8a949c", 5),
         ("Ottone", "Brass", "#b5952f", 10),
         ("Rame", "Copper", "#b87333", 20),
         ("Argento", "Silver", "#7d8a99", 50),
         ("Oro", "Gold", "#c9a227", 100),
         ("Platino", "Platinum", "#5f6b78", None)]      # free amount, the default of the box
# {name} = the program's name (product.NAME)
TEXT_IT = ("{name} è il frutto di centinaia di ore di progettazione e sviluppo. Se lo usi e lo apprezzi, "
           "considera una piccola donazione per il suo continuo sviluppo. {name} te ne sarà grato!")
TEXT_EN = ("{name} is the result of hundreds of hours of design and development. If you use it and find it "
           "useful, please consider a small donation towards its continued development. {name} will be grateful!")
TITLE_IT = "Sostieni {name}"
TITLE_EN = "Support {name}"
BUTTON_IT = "Dona con PayPal"
BUTTON_EN = "Donate with PayPal"
FREE_LEVEL_IT = "Offerta libera"
FREE_LEVEL_EN = "Any amount"
TIERS_IT = "Scegli il livello, poi premi il pulsante:"
TIERS_EN = "Choose a level, then press the button:"

ACCOUNT = ""          # set by the program with set_account()


def program_name(name: str | None = None) -> str:
    if name:
        return name
    try:
        from . import product
        return product.NAME
    except ImportError:          # FeedLab-core without product.py, or loaded as a plain file
        return "FeedLab"


def title(lang: str = "it", name: str | None = None) -> str:
    return (TITLE_EN if lang == "en" else TITLE_IT).format(name=program_name(name))


def text(lang: str = "it", name: str | None = None) -> str:
    return (TEXT_EN if lang == "en" else TEXT_IT).format(name=program_name(name))


def set_account(acc: str) -> None:
    global ACCOUNT
    ACCOUNT = (acc or "").strip()


def account() -> str:
    acc = os.environ.get("FEEDLAB_PAYPAL", "").strip() or ACCOUNT
    if not acc:
        try:
            acc = Path(__file__).with_name("paypal.txt").read_text(encoding="utf-8").strip()
        except OSError:
            acc = ""
    return acc


def url(amount: int | None, acc: str | None = None, name: str | None = None) -> str:
    acc = account() if acc is None else acc
    if not acc:
        return ""
    q = {"business": acc, "amount": amount, "currency_code": "EUR", "item_name": program_name(name)}
    return "https://www.paypal.com/donate/?" + urlencode({k: v for k, v in q.items() if v is not None})


def tier_label(it: str, en: str, amount: int | None, lang: str = "it") -> str:
    """«Alluminio 5 €» / «Aluminium €5»; Platinum: free amount."""
    if lang == "en":
        return f"{en} €{amount}" if amount else f"{en} (any amount)"
    return f"{it} {amount} €" if amount else f"{it} (importo libero)"


def buttons_html(lang: str = "it", acc: str | None = None, free: bool = True, name: str | None = None) -> str:
    """One row of small buttons with their amounts (release notes, README); '' without a PayPal account."""
    acc = account() if acc is None else acc
    if not acc:
        return ""
    style = ("display:inline-block;margin:0 4px 4px 0;padding:1px 9px;border-radius:4px;color:#fff;"
             "font-size:0.8rem;line-height:1.6;text-decoration:none;white-space:nowrap;background:")
    return "".join(f'<a href="{html.escape(url(a, acc, name))}" target="_blank" rel="noopener" style="{style}{c}">'
                   f'☕ {html.escape(tier_label(it, en, a, lang))}</a>' for it, en, c, a in TIERS if free or a)


# metal colours of the little feeds drawn on the levels (body, edge)
METAL = {"Alluminio": ("#c3cad1", "#6f7983"), "Ottone": ("#d9b44a", "#8a6a14"), "Rame": ("#cd7a42", "#7a3d14"),
         "Argento": ("#e6eaee", "#8a96a2"), "Oro": ("#f2c531", "#a07400"), "Platino": ("#a9b2bc", "#4f5a66")}


def levels(lang: str = "it") -> list[tuple[str, str, str, int | None]]:
    """Choices of the box, one coloured feed each: (Italian metal, metal name, amount text, amount)."""
    free = FREE_LEVEL_EN.lower() if lang == "en" else FREE_LEVEL_IT.lower()
    return [(it, en if lang == "en" else it, (f"€{a}" if lang == "en" else f"{a} €") if a else free, a)
            for it, en, _c, a in TIERS]


def button_label(name: str, amount: str, lang: str = "it") -> str:
    """«💳 Dona con PayPal (Oro, 100 €)» — the big button shows the chosen level."""
    return f"💳 {BUTTON_EN if lang == 'en' else BUTTON_IT} ({name}, {amount})"


def feed_svg(metal: str, selected: bool = False, size: int = 64) -> str:
    """Little horn feed (flare, waveguide neck, flange) in the metal of the level; plain fills only (the
    Streamlit markdown sanitizer drops SVG gradients)."""
    body, edge = METAL[metal]
    ring = (f'<rect x="1.5" y="1.5" width="61" height="61" rx="10" fill="none" stroke="#0070ba" stroke-width="3"/>'
            if selected else "")
    sh = 'fill="#000" opacity="0.18"'          # shaded left half, for a metallic look
    hl = 'fill="#fff" opacity="0.35"'          # highlight stripe
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 64 64">{ring}'
            f'<path d="M9 9 H55 L40 35 H24 Z" fill="{body}" stroke="{edge}" stroke-width="1.5"/>'
            f'<path d="M9 9 H22 L28 35 H24 Z" {sh}/><path d="M36 9 H42 L35 35 H33 Z" {hl}/>'
            f'<ellipse cx="32" cy="9" rx="23" ry="3.5" fill="#33383d" stroke="{edge}" stroke-width="1.2"/>'
            f'<rect x="25" y="35" width="14" height="13" fill="{body}" stroke="{edge}" stroke-width="1.5"/>'
            f'<rect x="25" y="35" width="4" height="13" {sh}/>'
            f'<rect x="16" y="48" width="32" height="7" rx="1.5" fill="{body}" stroke="{edge}" stroke-width="1.5"/>'
            f'<rect x="16" y="48" width="8" height="7" {sh}/></svg>')


BOX_CSS = """<style>
.st-key-{key} {{max-width:820px;border:2px solid #0070ba;border-radius:10px;background:#eef6fc;padding:10px 16px 6px 16px;}}
.st-key-{key} p {{color:#1c2b36;}}
.st-key-{key} a[data-testid="stBaseLinkButton-primary"] {{background:#0070ba;border-color:#0070ba;color:#fff;
  border-radius:22px;padding:6px 22px;font-weight:700;box-shadow:0 2px 5px rgba(0,0,0,.25);}}
.st-key-{key} a[data-testid="stBaseLinkButton-primary"] p {{color:#fff;font-size:1.05rem;font-weight:700;}}
.st-key-{key} button {{padding:2px 4px;min-height:0;}}
.st-key-{key} button p {{font-size:0.8rem;white-space:nowrap;}}
.st-key-{key} button[data-testid="stBaseButton-primary"] {{background:#0070ba;border-color:#0070ba;}}
.st-key-{key} button[data-testid="stBaseButton-primary"] p {{color:#fff;}}
.st-key-{key} .feedlab-feed {{text-align:center;}}
.st-key-{key} .feedlab-feed div {{font-size:0.8rem;color:#1c2b36;line-height:1.2;margin-top:2px;white-space:nowrap;}}
</style>"""


def render_box(st, key: str = "donate_box", lang: str | None = None, name: str | None = None) -> bool:
    """Draw the donation box in a Streamlit page (Credits tab or dialog: give each its own key).
    Returns False, drawing nothing, without a PayPal account."""
    if not account():
        return False
    if lang is None:
        try:
            from . import i18n
            lang = i18n.get_lang()
        except ImportError:
            lang = "it"
    en = lang == "en"
    st.markdown(BOX_CSS.format(key=key), unsafe_allow_html=True)
    with st.container(key=key):
        st.markdown(f"**💙 {title(lang, name)}**  \n{text(lang, name)}")
        btn = st.empty()                     # the big PayPal button goes above the levels
        lv = levels(lang)
        sk = key + "_level"
        if st.session_state.get(sk) not in range(len(lv)):
            st.session_state[sk] = len(lv) - 1          # Platinum = free amount
        st.caption(TIERS_EN if en else TIERS_IT)
        for j, col in enumerate(st.columns(len(lv), gap="small")):
            with col:      # coloured feed of the metal + its button: click = choose the level
                sel = j == st.session_state[sk]
                st.markdown(f'<div class="feedlab-feed">{feed_svg(lv[j][0], sel)}'
                            f'<div><b>{lv[j][2]}</b></div></div>', unsafe_allow_html=True)
                st.button(lv[j][1], key=f"{sk}_{j}", type="primary" if sel else "secondary",
                          use_container_width=True, on_click=st.session_state.__setitem__, args=(sk, j))
        i = st.session_state[sk]
        btn.link_button(button_label(lv[i][1], lv[i][2], lang), url(lv[i][3], name=name), type="primary")
    return True
