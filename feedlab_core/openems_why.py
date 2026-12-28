# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Why a feed should be checked with openEMS: one shared explanation, in Italian and English.

Every FeedLab program (mm-FeedLab, FeedLab cm, ...) shows the same text, so it is written once here.
The texts name no program: they say "the fast model" and "openEMS".

    from feedlab_core import openems_why
    openems_why.render_header(st, "Deep analysis full-wave con openEMS (opzionale)")   # title with the openEMS symbol
    openems_why.render(st)                 # expander in the openEMS tab or in the guided procedure
    openems_why.render_short(st)           # one-line reminder under the fast-model results
    openems_why.text("body", "en")         # the plain Markdown, e.g. for a manual

Both languages are written out in full (not built by `i18n.tr`), so the English never depends on phrase
substitution; `render` picks the current language from `i18n.get_lang()`.
"""
from __future__ import annotations

TEXTS = {
    "title": {
        "it": "🔬 openEMS è facoltativo, ma consigliato: perché verificare il feed",
        "en": "🔬 openEMS is optional, but recommended: why check the feed",
    },
    "short": {
        "it": "Questi valori vengono dal modello rapido (mode matching): servono a esplorare e confrontare. "
              "openEMS è facoltativo, ma consigliato: prima di costruire il feed, verificalo con openEMS "
              "(scheda openEMS, 100 celle/λ), la simulazione completa del pezzo vero.",
        "en": "These values come from the fast model (mode matching): use them to explore and compare. "
              "openEMS is optional, but recommended: before you build the feed, check it with openEMS "
              "(openEMS tab, 100 cells/λ), the full simulation of the real part.",
    },
    "body": {
        "it": """\
**openEMS è facoltativo, ma consigliato.** Il programma funziona tutto anche senza: progetto, disegni, 3D e file \
di produzione vengono dal modello rapido. openEMS aggiunge la verifica del pezzo vero, ed è quella che conviene \
fare prima di costruire il feed.

**Il modello rapido** (mode matching) calcola un feed in pochi secondi: per questo serve a esplorare, \
confrontare i feed e scegliere le misure. Per essere così veloce semplifica il pezzo:

- pareti perfettamente conduttrici, coni rappresentati come una scala di piccoli gradini;
- bocca del feed trattata come l'ingresso in una guida molto più grande: bordi, spessore della parete e superficie \
esterna non ci sono;
- choke, anelli e coppe attorno alla bocca (VE4MA, Chaparral, coffee-can) sono solo approssimati;
- la transizione dalla guida rettangolare WR alla guida circolare (piastrina λ/4) non fa parte del modello.

**openEMS** è una simulazione elettromagnetica completa (FDTD) del pezzo così come verrà costruito, con la mesh \
a **100 celle per lunghezza d'onda**. Tiene conto di tutto quello che il modello rapido semplifica:

- le reattanze dei gradini e delle discontinuità, che spostano l'adattamento;
- i bordi della bocca, la parete esterna, i choke e la flangia;
- l'insieme **guida WR + piastrina λ/4 + feed** con la porta TE10 reale, cioè l'S11 che misurerai sul banco;
- il lobo e l'efficienza sulla parabola calcolati dal campo vero.

**Cosa cambia in pratica.** Una piastrina dimensionata con la formula adatta la WR a una guida circolare ideale, \
ma dietro c'è il feed, che riflette per conto suo. Ottimizzando la piastrina *insieme* al feed con openEMS \
l'S11 totale a f0 scende molto (esempi verificati a 100 celle/λ):

| Feed | Piastrina della formula | Piastrina ottimizzata col feed |
|---|---|---|
| Pickett-Potter 24 GHz, WR-42 | −23,7 dB | −46,4 dB |
| Skobelev 10 GHz, WR-90 | −22,5 dB | −42,2 dB |
| VE4MA 10 GHz, WR-90 | −15,4 dB | −56,1 dB |

Il lobo e l'efficienza non cambiano: cambia solo l'adattamento visto dalla guida. Al contrario, un modello \
semplificato della piastrina (linea di trasmissione) prometteva −80 dB e openEMS ha misurato −8,8 dB: per questo \
le misure finali si controllano sempre con openEMS.

**Quando usarlo.** Usa il modello rapido per scegliere il feed e le misure; poi verifica con openEMS il progetto \
finale, prima di farlo costruire. Una simulazione richiede da alcuni minuti ad alcune ore e gira in background; \
openEMS è gratuito e la scheda openEMS lo installa con la procedura guidata.
""",
        "en": """\
**openEMS is optional, but recommended.** The program works fully without it: design, drawings, 3D and production \
files come from the fast model. openEMS adds the check of the real part, and that is the check worth doing \
before you build the feed.

**The fast model** (mode matching) computes a feed in a few seconds: that is why it is the tool to explore, \
compare feeds and choose the dimensions. To be that fast it simplifies the part:

- perfectly conducting walls, cones represented as a staircase of small steps;
- the feed mouth treated as the entrance into a much larger waveguide: edges, wall thickness and outer surface \
are not there;
- chokes, rings and cups around the mouth (VE4MA, Chaparral, coffee-can) are only approximated;
- the transition from the rectangular WR waveguide to the circular waveguide (λ/4 plate) is not part of the model.

**openEMS** is a full electromagnetic simulation (FDTD) of the part as it will be built, with a mesh of \
**100 cells per wavelength**. It accounts for everything the fast model simplifies:

- the reactances of steps and discontinuities, which shift the match;
- the edges of the mouth, the outer wall, the chokes and the flange;
- the whole **WR waveguide + λ/4 plate + feed** with the real TE10 port, i.e. the S11 you will measure on the bench;
- the pattern and the efficiency on the dish computed from the real field.

**What it changes in practice.** A plate sized with the formula matches the WR to an ideal circular waveguide, \
but behind it there is the feed, which reflects on its own. Optimising the plate *together* with the feed in \
openEMS brings the total S11 at f0 much lower (examples verified at 100 cells/λ):

| Feed | Plate from the formula | Plate optimised with the feed |
|---|---|---|
| Pickett-Potter 24 GHz, WR-42 | −23.7 dB | −46.4 dB |
| Skobelev 10 GHz, WR-90 | −22.5 dB | −42.2 dB |
| VE4MA 10 GHz, WR-90 | −15.4 dB | −56.1 dB |

The pattern and the efficiency do not change: only the match seen from the waveguide does. Conversely, a \
simplified model of the plate (transmission line) promised −80 dB and openEMS found −8.8 dB: this is why the final \
dimensions are always checked with openEMS.

**When to use it.** Use the fast model to choose the feed and its dimensions; then check the final design with \
openEMS before having it made. A simulation takes from a few minutes to a few hours and runs in the background; \
openEMS is free and the openEMS tab installs it with the guided procedure.
""",
    },
}


# mm-FeedLab: one box for both full-wave solvers (Ivan 10/12/2026: «perché openEMS è opzionale e Palace no?»)
TEXTS_FW = {
    "title": {
        "it": "🔬 openEMS e Palace sono opzionali: perché controllare il feed",
        "en": "🔬 openEMS and Palace are optional: why check the feed",
    },
    "short": {
        "it": "Questi valori vengono dal modello rapido (mode matching): servono a esplorare e confrontare. "
              "openEMS e Palace sono opzionali: prima di costruire il feed, controllalo con una simulazione "
              "full-wave (scheda Simulazione full-wave), che simula il pezzo vero.",
        "en": "These values come from the fast model (mode matching): use them to explore and compare. "
              "openEMS and Palace are optional: before you build the feed, check it with a full-wave simulation "
              "(Full-wave simulation tab), which simulates the real part.",
    },
    "body": {
        "it": """\
**openEMS e Palace sono opzionali.** Il programma funziona tutto anche senza: progetto, disegni, 3D e file di \
produzione vengono dal modello rapido. Le simulazioni full-wave aggiungono il controllo del pezzo vero, ed è quello \
che conviene fare prima di costruire il feed.

**Il modello rapido** (mode matching) calcola un feed in pochi secondi: per questo serve a esplorare, \
confrontare i feed e scegliere le misure. Per essere così veloce semplifica il pezzo:

- pareti perfettamente conduttrici, coni rappresentati come una scala di piccoli gradini;
- bocca del feed trattata come l'ingresso in una guida molto più grande: bordi, spessore della parete e superficie \
esterna non ci sono;
- choke, anelli e coppe attorno alla bocca (VE4MA, Chaparral, coffee-can) sono solo approssimati;
- la transizione dalla guida rettangolare WR alla guida circolare (piastrina λ/4) non fa parte del modello.

**openEMS** (T-Solver, FDTD nel tempo, **100 celle per lunghezza d'onda**) e **Palace** (F-Solver, elementi \
finiti in frequenza, tetraedri che seguono la forma vera) simulano il pezzo così come verrà costruito. Tengono \
conto di tutto quello che il modello rapido semplifica:

- le reattanze dei gradini e delle discontinuità, che spostano l'adattamento;
- i bordi della bocca, la parete esterna, i choke e la flangia;
- il lobo e l'efficienza sulla parabola calcolati dal campo vero.

Con openEMS si simula anche l'insieme **guida WR + piastrina λ/4 + feed** con la porta TE10 reale, cioè l'S11 che \
misurerai sul banco. Palace è una seconda opinione con un metodo diverso: se i due risultati coincidono, il \
progetto è a posto.

**Cosa cambia in pratica.** Una piastrina dimensionata con la formula adatta la WR a una guida circolare ideale, \
ma dietro c'è il feed, che riflette per conto suo. Ottimizzando la piastrina *insieme* al feed con openEMS \
l'S11 totale a f0 scende molto (esempi verificati a 100 celle/λ):

| Feed | Piastrina della formula | Piastrina ottimizzata col feed |
|---|---|---|
| Pickett-Potter 24 GHz, WR-42 | −23,7 dB | −46,4 dB |
| Skobelev 10 GHz, WR-90 | −22,5 dB | −42,2 dB |
| VE4MA 10 GHz, WR-90 | −15,4 dB | −56,1 dB |

**Quando usarli.** Usa il modello rapido per scegliere il feed e le misure; poi controlla il progetto finale con \
openEMS (e, se vuoi, con Palace) prima di farlo costruire. Le simulazioni girano in background, sul PC o sui \
server, e i risultati si confrontano in ④ Risultati.
""",
        "en": """\
**openEMS and Palace are optional.** The program works fully without them: design, drawings, 3D and production \
files come from the fast model. The full-wave simulations add the check of the real part, and that is the check \
worth doing before you build the feed.

**The fast model** (mode matching) computes a feed in a few seconds: that is why it is the tool to explore, \
compare feeds and choose the dimensions. To be that fast it simplifies the part:

- perfectly conducting walls, cones represented as a staircase of small steps;
- the feed mouth treated as the entrance into a much larger waveguide: edges, wall thickness and outer surface \
are not there;
- chokes, rings and cups around the mouth (VE4MA, Chaparral, coffee-can) are only approximated;
- the transition from the rectangular WR waveguide to the circular waveguide (λ/4 plate) is not part of the model.

**openEMS** (T-Solver, FDTD in the time domain, **100 cells per wavelength**) and **Palace** (F-Solver, finite \
elements in the frequency domain, tetrahedra that follow the true shape) simulate the part as it will be built. \
They account for everything the fast model simplifies:

- the reactances of steps and discontinuities, which shift the match;
- the edges of the mouth, the outer wall, the chokes and the flange;
- the pattern and the efficiency on the dish computed from the real field.

With openEMS you can also simulate the whole **WR waveguide + λ/4 plate + feed** with the real TE10 port, i.e. the \
S11 you will measure on the bench. Palace is a second opinion with a different method: if the two results agree, \
the design is right.

**What it changes in practice.** A plate sized with the formula matches the WR to an ideal circular waveguide, \
but behind it there is the feed, which reflects on its own. Optimising the plate *together* with the feed in \
openEMS brings the total S11 at f0 much lower (examples verified at 100 cells/λ):

| Feed | Plate from the formula | Plate optimised with the feed |
|---|---|---|
| Pickett-Potter 24 GHz, WR-42 | −23.7 dB | −46.4 dB |
| Skobelev 10 GHz, WR-90 | −22.5 dB | −42.2 dB |
| VE4MA 10 GHz, WR-90 | −15.4 dB | −56.1 dB |

**When to use them.** Use the fast model to choose the feed and its dimensions; then check the final design with \
openEMS (and, if you like, with Palace) before having it made. The simulations run in the background, on the PC or \
on the servers, and the results are compared in ④ Results.
""",
    },
}


def _lang(lang: str | None) -> str:
    if lang is None:
        from . import i18n
        lang = i18n.get_lang()
    return lang if lang in ("it", "en") else "en"


def text(part: str = "body", lang: str | None = None) -> str:
    """'title', 'short' or 'body' in Italian or English (default: the current interface language)."""
    from . import product
    t = (TEXTS_FW if product.FULL_WAVE else TEXTS)[part][_lang(lang)]
    if not product.SERVERS:                        # a program that computes on this PC only
        t = t.replace("sul PC o sui server, e i", "sul PC, e i").replace("on the PC or on the servers, and", "on the PC, and")
    return t


def _raw(st):
    """The plain streamlit object: the texts are already in the right language, no phrase substitution."""
    return getattr(st, "_o", st)


def render(st, expanded: bool = False, lang: str | None = None) -> None:
    """The full explanation in an expander (st may be streamlit, a container or the i18n proxy)."""
    with _raw(st).expander(text("title", lang), expanded=expanded):
        _raw(st).markdown(text("body", lang))


def render_short(st, lang: str | None = None) -> None:
    """One-line reminder, e.g. under the fast-model results."""
    _raw(st).caption(text("short", lang))


def render_header(st, title: str, lang: str | None = None) -> None:
    """Tab title with the openEMS symbol on its left (`title` in Italian, translated like every other text)."""
    import html
    from . import i18n
    from .openems_logo import data_uri
    t = i18n.tr(title, _lang(lang)) if _lang(lang) != "it" else title
    _raw(st).markdown(
        f'<div style="display:flex;align-items:center;gap:0.8rem;margin:0.4rem 0 0.6rem 0">'
        f'<img src="{data_uri()}" alt="openEMS" style="height:3.2rem;width:auto">'
        f'<h2 style="margin:0;padding:0">{html.escape(t)}</h2></div>',
        unsafe_allow_html=True)
