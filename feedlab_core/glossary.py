# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Glossary of the terms used on the simulation page, in Italian and English, written once for every program.

Plain language first (what it means, in practice), then the exact definition or formula, so the text works for
a newcomer and stays rigorous. It names no program and no feed is judged better or worse.

    from feedlab_core import glossary
    glossary.render(st)                       # expander «📖 Glossario» at the top of the simulation tab
    glossary.markdown("en", img_dir="img")    # the same text as a manual chapter (figures as files)
    glossary.write_figures("docs/manual/img/en", "en")   # the SVG figures for that chapter

A program can add its own groups after the common ones (same shape as GROUPS), e.g. cm-FeedLab with the septum
feed and the home-built mesh dish: `glossary.render(st, extra=MY_GROUPS)`, `glossary.markdown("it", extra=...)`.
Their figure keys, if any, must be in glossary_figures.FIGURES; use None for no figure.

The two languages are written out in full (not built by `i18n.tr`): the English never depends on phrase
substitution. `render` picks the interface language from `i18n.get_lang()`.
"""
from __future__ import annotations

import base64
from pathlib import Path

from . import glossary_figures

# Each group: (key, title {it, en}, intro {it, en}, [(term {it, en}, text {it, en}, figure key or None), ...])
GROUPS = [
    ("basics",
     {"it": "Le basi", "en": "The basics"},
     {"it": "Tre idee che tornano in tutta la pagina.", "en": "Three ideas that come back all over the page."},
     [
         ({"it": "dB, dBi e dB/K", "en": "dB, dBi and dB/K"},
          {"it": "Il **decibel** dice quante volte una grandezza è più grande o più piccola di un'altra, su scala "
                 "logaritmica: per le potenze **dB = 10·log₁₀(P₁/P₂)**. Si ricordano pochi valori: **+3 dB = il doppio**, "
                 "**−3 dB = la metà**, **−10 dB = un decimo**, **−20 dB = un centesimo**, −30 dB = un millesimo. "
                 "I dB si sommano dove i rapporti si moltiplicano, per questo si usano.\n\n"
                 "**dBi** = guadagno rispetto all'antenna isotropa, un'antenna ideale che irradia uguale in tutte le "
                 "direzioni. **dB/K** è l'unità del G/T (vedi *Rumore e G/T*).",
           "en": "The **decibel** says how many times a quantity is larger or smaller than another, on a logarithmic "
                 "scale: for powers **dB = 10·log₁₀(P₁/P₂)**. A few values are worth remembering: **+3 dB = double**, "
                 "**−3 dB = half**, **−10 dB = one tenth**, **−20 dB = one hundredth**, −30 dB = one thousandth. "
                 "dB add up where ratios multiply, which is why they are used.\n\n"
                 "**dBi** = gain relative to the isotropic antenna, an ideal antenna that radiates equally in every "
                 "direction. **dB/K** is the unit of G/T (see *Noise and G/T*)."}, None),
         ({"it": "Lunghezza d'onda λ", "en": "Wavelength λ"},
          {"it": "La distanza tra due creste dell'onda: **λ = c / f**, cioè in pratica **λ (mm) = 299,79 / f (GHz)**. "
                 "A 1296 MHz λ = 23,1 cm; a 10,368 GHz λ = 2,89 cm; a 24,048 GHz λ = 12,47 mm; a 122,25 GHz λ = 2,45 mm. Molte misure di un feed (bocca, gradini, "
                 "lunghezze) e le tolleranze si ragionano in frazioni di λ: per questo lo stesso feed, scalato, "
                 "funziona su bande diverse.",
           "en": "The distance between two crests of the wave: **λ = c / f**, in practice **λ (mm) = 299.79 / f (GHz)**. "
                 "At 1296 MHz λ = 23.1 cm; at 10.368 GHz λ = 2.89 cm; at 24.048 GHz λ = 12.47 mm; at 122.25 GHz λ = 2.45 mm. Many feed dimensions (mouth, steps, "
                 "lengths) and the tolerances are reasoned in fractions of λ: that is why the same feed, scaled, "
                 "works on different bands."}, None),
         ({"it": "Guida d'onda e modi (TE10, TE11, TM11)", "en": "Waveguide and modes (TE10, TE11, TM11)"},
          {"it": "Una **guida d'onda** è un tubo metallico che porta l'onda. Dentro un tubo il campo può disporsi solo "
                 "in certi modi, chiamati **modi**: TE (campo elettrico trasversale) o TM (campo magnetico trasversale), "
                 "con due indici che contano le variazioni del campo sulla sezione. Ogni modo ha una **frequenza di "
                 "taglio**: sotto non si propaga.\n\n"
                 "- **TE10**: il modo fondamentale della guida **rettangolare WR** (quella che va al preamplificatore).\n"
                 "- **TE11**: il modo fondamentale della guida **circolare** e del feed; per una guida di diametro d "
                 "il taglio è f = 1,841·c / (π·d).\n"
                 "- **TM11**: un modo superiore. Alcuni feed (Pickett-Potter, dual-mode) lo generano apposta, con un "
                 "gradino, per rendere il lobo uguale nei piani E e H.",
           "en": "A **waveguide** is a metal tube that carries the wave. Inside a tube the field can only arrange itself "
                 "in certain patterns, called **modes**: TE (transverse electric field) or TM (transverse magnetic "
                 "field), with two indices that count the field variations across the section. Each mode has a "
                 "**cutoff frequency**: below it, the mode does not propagate.\n\n"
                 "- **TE10**: the fundamental mode of the **rectangular WR** waveguide (the one that goes to the preamplifier).\n"
                 "- **TE11**: the fundamental mode of the **circular** waveguide and of the feed; for a guide of "
                 "diameter d the cutoff is f = 1.841·c / (π·d).\n"
                 "- **TM11**: a higher mode. Some feeds (Pickett-Potter, dual-mode) generate it on purpose, with a "
                 "step, to make the pattern equal in the E- and H-planes."}, None),
     ]),
    ("match",
     {"it": "Adattamento (S11)", "en": "Match (S11)"},
     {"it": "Quanta potenza entra davvero nel feed e quanta torna indietro.",
      "en": "How much power really goes into the feed and how much comes back."},
     [
         ({"it": "S11", "en": "S11"},
          {"it": "Dice **quanta potenza torna indietro** dal feed verso la guida invece di essere irradiata. È il "
                 "rapporto tra onda riflessa e onda incidente all'ingresso, espresso in dB: **S11 = 20·log₁₀|Γ|**, "
                 "dove Γ è il coefficiente di riflessione. Più è negativo, meglio è: a −20 dB torna l'1 % della "
                 "potenza. Il grafico mostra S11 in funzione della frequenza: la banda utile è dove la curva resta "
                 "sotto il livello che ti serve.",
           "en": "It says **how much power comes back** from the feed into the waveguide instead of being radiated. "
                 "It is the ratio between reflected and incident wave at the input, in dB: **S11 = 20·log₁₀|Γ|**, "
                 "where Γ is the reflection coefficient. The more negative, the better: at −20 dB 1 % of the power "
                 "comes back. The chart shows S11 versus frequency: the useful band is where the curve stays "
                 "below the level you need."}, "s11"),
         ({"it": "Return loss (RL)", "en": "Return loss (RL)"},
          {"it": "Lo stesso numero di S11 col segno cambiato: **RL = −S11**. S11 = −25 dB vuol dire RL = 25 dB.",
           "en": "The same number as S11 with the sign changed: **RL = −S11**. S11 = −25 dB means RL = 25 dB."}, None),
         ({"it": "ROS (VSWR)", "en": "VSWR"},
          {"it": "Rapporto di onde stazionarie, il modo più vecchio di dire la stessa cosa: **ROS = (1 + |Γ|) / (1 − |Γ|)**. "
                 "1 = adattamento perfetto; 1,22 corrisponde a S11 = −20 dB.",
           "en": "Voltage standing wave ratio, the older way of saying the same thing: **VSWR = (1 + |Γ|) / (1 − |Γ|)**. "
                 "1 = perfect match; 1.22 corresponds to S11 = −20 dB."}, None),
         ({"it": "Disadattamento (perdita)", "en": "Mismatch (loss)"},
          {"it": "La potenza riflessa non va sulla parabola: la perdita è **−10·log₁₀(1 − |Γ|²)** dB. È piccola "
                 "(0,04 dB a S11 = −20 dB, 0,46 dB a −10 dB) ed entra nell'efficienza del sistema come fattore "
                 "«Disadattamento (S11)».",
           "en": "The reflected power does not reach the dish: the loss is **−10·log₁₀(1 − |Γ|²)** dB. It is small "
                 "(0.04 dB at S11 = −20 dB, 0.46 dB at −10 dB) and enters the system efficiency as the "
                 "“Mismatch (S11)” factor."}, None),
         ({"it": "Banda di analisi, punti in frequenza, modi (precisione)", "en": "Analysis band, frequency points, modes (accuracy)"},
          {"it": "Le impostazioni del calcolo rapido: la **banda** è l'intervallo attorno alla frequenza di progetto "
                 "(± %), i **punti** quante frequenze calcolare in quell'intervallo, i **modi** quanti modi usa il "
                 "mode matching in ogni tratto di guida. Più modi = risultato più preciso ma più lento; quando "
                 "aumentandoli il risultato non cambia più, il numero è sufficiente.",
           "en": "The settings of the fast calculation: the **band** is the interval around the design frequency "
                 "(± %), the **points** how many frequencies to compute in it, the **modes** how many modes the "
                 "mode matching uses in each waveguide section. More modes = more accurate but slower; when adding "
                 "modes no longer changes the result, the number is enough."}, None),
         ({"it": "Bilancio di potenza", "en": "Power balance"},
          {"it": "Un controllo del calcolo: la potenza riflessa più quella trasmessa deve fare 1 (**|S11|² + Σ|S21|² = 1**, "
                 "pareti senza perdite). Un valore come 1,0000 conferma che il calcolo è consistente; se si "
                 "allontana da 1, aumenta i modi.",
           "en": "A check of the calculation: reflected plus transmitted power must add up to 1 (**|S11|² + Σ|S21|² = 1**, "
                 "lossless walls). A value such as 1.0000 confirms that the calculation is consistent; if it moves "
                 "away from 1, increase the modes."}, None),
         ({"it": "Contenuto modale all'apertura", "en": "Mode content at the aperture"},
          {"it": "Quanto di ogni modo arriva alla bocca del feed, in ampiezza e fase rispetto al TE11. Da questi modi "
                 "nasce il lobo. **TM11/TE11 in potenza** è il rapporto tra le due potenze: nei feed dual-mode tipo "
                 "Pickett-Potter il riferimento è circa il 15 %, con la fase giusta all'apertura.",
           "en": "How much of each mode reaches the feed mouth, in amplitude and phase relative to TE11. The pattern "
                 "comes from these modes. **TM11/TE11 power** is the ratio of the two powers: in dual-mode feeds "
                 "such as the Pickett-Potter the reference is about 15 %, with the right phase at the aperture."}, None),
     ]),
    ("pattern",
     {"it": "Lobo del feed", "en": "Feed pattern"},
     {"it": "Come il feed distribuisce la potenza nello spazio, cioè come illumina la parabola.",
      "en": "How the feed spreads its power in space, i.e. how it illuminates the dish."},
     [
         ({"it": "Lobo (diagramma di radiazione)", "en": "Pattern (radiation pattern)"},
          {"it": "La potenza irradiata in ogni direzione, normalizzata al massimo (0 dB sull'asse). **θ** è l'angolo "
                 "dall'asse del feed. Il grafico **polare** lo mostra come una sagoma attorno al feed; quello "
                 "**cartesiano** riporta gli stessi dati in dB contro θ, più facile da leggere sui livelli bassi. "
                 "Il **lobo 3D** è lo stesso diagramma in tutte le direzioni; la *dinamica* è il livello più basso "
                 "disegnato.",
           "en": "The power radiated in each direction, normalised to the maximum (0 dB on the axis). **θ** is the "
                 "angle from the feed axis. The **polar** chart shows it as a shape around the feed; the "
                 "**Cartesian** one plots the same data in dB against θ, easier to read at low levels. The **3D "
                 "pattern** is the same diagram in every direction; the *dynamic range* is the lowest level drawn."}, "pattern3d"),
         ({"it": "Lobo principale, lobi secondari, lobo posteriore e spillover",
           "en": "Main lobe, sidelobes, back lobe and spillover"},
          {"it": "Il **lobo principale** è il fascio centrale, quello che deve illuminare la parabola; la sua larghezza "
                 "si misura tra i due punti a −3 dB (metà potenza) o a −10 dB. Ai lati, separati da **zeri** "
                 "(direzioni in cui il campo si annulla), ci sono i **lobi secondari** (o laterali): potenza "
                 "irradiata in direzioni non volute, indicata in dB sotto il massimo. Dietro il feed c'è il **lobo "
                 "posteriore**, dovuto alla diffrazione sul bordo della bocca; il **rapporto avanti/indietro** è la "
                 "differenza in dB tra lobo principale e lobo posteriore.\n\n"
                 "Tutta la potenza che esce dal cono che va dal feed al bordo della parabola (oltre l'angolo ψ₀) è "
                 "**spillover**: la coda del lobo principale fuori dal bordo, i lobi secondari che cadono fuori e il "
                 "lobo posteriore. Non arriva alla parabola e in ricezione fa entrare il rumore del terreno caldo.\n\n"
                 "Le figure usano il raggio in dB (centro = −35 dB, bordo = 0 dB), come i grafici del programma: in "
                 "scala lineare un lobo a −20 dB, cioè l'1 % della potenza, sarebbe quasi invisibile.",
           "en": "The **main lobe** is the central beam, the one that must illuminate the dish; its width is measured "
                 "between the two −3 dB (half power) or −10 dB points. On the sides, separated by **nulls** "
                 "(directions where the field cancels out), are the **sidelobes**: power radiated in unwanted "
                 "directions, given in dB below the maximum. Behind the feed is the **back lobe**, caused by "
                 "diffraction at the edge of the mouth; the **front-to-back ratio** is the difference in dB between "
                 "the main lobe and the back lobe.\n\n"
                 "All the power leaving the cone that goes from the feed to the dish rim (beyond the angle ψ₀) is "
                 "**spillover**: the tail of the main lobe outside the rim, the sidelobes that fall outside and the "
                 "back lobe. It does not reach the dish and on receive lets in the noise of the warm ground.\n\n"
                 "The figures use the radius in dB (centre = −35 dB, edge = 0 dB), like the charts in the program: on "
                 "a linear scale a lobe at −20 dB, i.e. 1 % of the power, would be almost invisible."}, "pattern2d"),
         ({"it": "Piani E e H", "en": "E- and H-planes"},
          {"it": "Due tagli del lobo: il **piano E** contiene il campo elettrico, il **piano H** è perpendicolare. "
                 "Se le due curve coincidono il lobo è simmetrico (a parità di tutto il resto, meno perdite di "
                 "polarizzazione e meno spillover).",
           "en": "Two cuts of the pattern: the **E-plane** contains the electric field, the **H-plane** is "
                 "perpendicular to it. If the two curves coincide the pattern is symmetrical (everything else "
                 "being equal, lower polarisation losses and less spillover)."}, "planes"),
         ({"it": "Fase e centro di fase", "en": "Phase and phase centre"},
          {"it": "Lontano dal feed i fronti d'onda sono sfere: il loro centro è il **centro di fase**, il punto da "
                 "cui l'onda «sembra» partire. È quel punto, non la bocca, che va messo nel **fuoco** della parabola. "
                 "Il valore indica di quanti mm sta davanti all'apertura (+) o dentro la tromba (−). Il programma lo "
                 "sceglie come il punto che dà l'efficienza più alta sulla tua parabola. La curva **fase E** mostra "
                 "come varia la fase con θ: piatta = fronte sferico centrato lì.",
           "en": "Far from the feed the wavefronts are spheres: their centre is the **phase centre**, the point the "
                 "wave “seems” to start from. That point, not the mouth, goes in the **focus** of the dish. The value "
                 "tells how many mm it is in front of the aperture (+) or inside the horn (−). The program chooses it as "
                 "the point that gives the highest efficiency on your dish. The **E phase** curve shows how the phase "
                 "changes with θ: flat = a spherical front centred there."}, "phase_center"),
         ({"it": "Cross-polarizzazione (cross-pol)", "en": "Cross-polarisation (cross-pol)"},
          {"it": "La parte di potenza irradiata con la polarizzazione «sbagliata», perpendicolare a quella voluta. "
                 "Va persa per il ricevitore e nell'EME peggiora anche la separazione tra le polarizzazioni. È "
                 "legata alla differenza tra i piani E e H.",
           "en": "The part of the radiated power with the “wrong” polarisation, perpendicular to the wanted one. It "
                 "is lost for the receiver and in EME it also degrades the separation between polarisations. It is "
                 "tied to the difference between the E- and H-planes."}, None),
     ]),
    ("dish",
     {"it": "Parabola ed efficienza", "en": "Dish and efficiency"},
     {"it": "Quanto bene il feed sfrutta la parabola.", "en": "How well the feed uses the dish."},
     [
         ({"it": "f/D e angolo al bordo", "en": "f/D and rim angle"},
          {"it": "**f** è la distanza focale (dal vertice al fuoco), **D** il diametro: **f/D** dice quanto la "
                 "parabola è profonda. Più f/D è piccolo, più la parabola è profonda e più largo deve essere il "
                 "lobo del feed, perché il bordo si vede con un angolo maggiore: **ψ₀ = 2·arctan(1 / (4·f/D))**. "
                 "Ogni feed ha un f/D per cui rende di più (**f/D ottimo del feed**): l'importante è che sia vicino "
                 "a quello della tua parabola.",
           "en": "**f** is the focal length (from the vertex to the focus), **D** the diameter: **f/D** says how deep "
                 "the dish is. The smaller f/D, the deeper the dish and the wider the feed pattern must be, because "
                 "the rim is seen at a larger angle: **ψ₀ = 2·arctan(1 / (4·f/D))**. Each feed has an f/D at which it "
                 "performs best (**optimum f/D of the feed**): what matters is that it is close to the one of your "
                 "dish."}, "fd"),
         ({"it": "Prime focus, offset, Cassegrain, f/D equivalente", "en": "Prime focus, offset, Cassegrain, equivalent f/D"},
          {"it": "**Prime focus**: il feed sta nel fuoco, davanti alla parabola, e ne copre un po' (blocco). "
                 "**Offset**: si usa solo una parte della parabola, il feed sta fuori dal fascio e non blocca nulla. "
                 "**Cassegrain**: il feed guarda un piccolo specchio (subriflettore) che rimanda l'onda sulla "
                 "parabola. Negli ultimi due casi il feed «vede» un angolo diverso da quello del disco intero: si "
                 "usa l'**f/D equivalente**, cioè l'f/D di una parabola prime focus che il feed vedrebbe uguale.",
           "en": "**Prime focus**: the feed sits in the focus, in front of the dish, and covers a bit of it (blockage). "
                 "**Offset**: only a part of a parabola is used, the feed is outside the beam and blocks nothing. "
                 "**Cassegrain**: the feed looks at a small mirror (subreflector) that sends the wave back to the "
                 "dish. In the last two cases the feed “sees” a different angle from the whole dish: the "
                 "**equivalent f/D** is used, i.e. the f/D of a prime-focus dish that the feed would see the same way."}, None),
         ({"it": "Taper al bordo", "en": "Edge taper"},
          {"it": "Di quanto è più debole l'illuminazione al bordo della parabola rispetto al centro, in dB. "
                 "Comprende il lobo del feed a ψ₀ **e** l'attenuazione dovuta al fatto che il bordo è più lontano "
                 "dal fuoco del vertice (20·log₁₀((1 + cos ψ₀)/2)). Un taper attorno ai 10–12 dB è il classico "
                 "compromesso tra spillover e illuminazione.",
           "en": "How much weaker the illumination is at the dish rim than at the centre, in dB. It includes the feed "
                 "pattern at ψ₀ **and** the attenuation due to the rim being farther from the focus than the vertex "
                 "(20·log₁₀((1 + cos ψ₀)/2)). A taper around 10–12 dB is the classic compromise between spillover "
                 "and illumination."}, "taper"),
         ({"it": "Efficienza η e i suoi fattori", "en": "Efficiency η and its factors"},
          {"it": "L'**efficienza** η dice quale frazione del guadagno massimo teorico della parabola ottieni davvero. "
                 "È il **prodotto** di fattori, ognuno tra 0 e 1:\n\n"
                 "- **Spillover**: la frazione della potenza del feed che colpisce la parabola; il resto la manca (e "
                 "in ricezione raccoglie il rumore del terreno caldo).\n"
                 "- **Illuminazione**: quanto è uniforme la parabola illuminata; il massimo (1) sarebbe uguale "
                 "dappertutto, ma un feed reale illumina meno il bordo.\n"
                 "- **Fase**: quanto i contributi dei vari punti della parabola arrivano in fase; scende se il feed "
                 "non ha un unico centro di fase o non è nel fuoco.\n"
                 "- **Cross-pol**: la potenza persa nella polarizzazione sbagliata.\n"
                 "- **Blocco del feed / del subriflettore**: la parte di parabola coperta dall'ombra di feed o "
                 "subriflettore.\n"
                 "- **Superficie (Ruze)**, **perdite ohmiche**, **disadattamento**: vedi le voci dedicate.\n\n"
                 "Più taper = meno spillover ma illuminazione meno uniforme: per questo il totale ha un massimo. "
                 "La curva «Efficienza vs f/D» mostra tutti i fattori per ogni f/D; **η sulla tua parabola** è il "
                 "valore sull'f/D che hai scelto.",
           "en": "The **efficiency** η says which fraction of the dish's theoretical maximum gain you really get. It is "
                 "the **product** of factors, each between 0 and 1:\n\n"
                 "- **Spillover**: the fraction of the feed power that hits the dish; the rest misses it (and on "
                 "receive picks up the noise of the warm ground).\n"
                 "- **Illumination**: how uniformly the dish is lit; the maximum (1) would be equal everywhere, but "
                 "a real feed lights the rim less.\n"
                 "- **Phase**: how well the contributions from the various points of the dish arrive in phase; it "
                 "drops if the feed has no single phase centre or is not in the focus.\n"
                 "- **Cross-pol**: the power lost in the wrong polarisation.\n"
                 "- **Feed / subreflector blockage**: the part of the dish in the shadow of the feed or subreflector.\n"
                 "- **Surface (Ruze)**, **ohmic losses**, **mismatch**: see their own entries.\n\n"
                 "More taper = less spillover but less uniform illumination: that is why the total has a maximum. "
                 "The “Efficiency vs f/D” chart shows every factor for each f/D; **η on your dish** is the value at "
                 "the f/D you chose."}, "efficiency"),
         ({"it": "Errore di superficie RMS (Ruze)", "en": "RMS surface error (Ruze)"},
          {"it": "Una parabola vera non è perfetta: l'**errore RMS** (ε, in mm) è lo scarto quadratico medio della "
                 "superficie rispetto alla parabola ideale. La formula di **Ruze** dà la perdita: "
                 "**η_superficie = exp(−(4π·ε/λ)²)**. Con ε = λ/30 si perde il 16 % (0,76 dB), con λ/16 quasi la "
                 "metà: per questo alle onde millimetriche la precisione della parabola conta quanto il feed.",
           "en": "A real dish is not perfect: the **RMS error** (ε, in mm) is the root-mean-square deviation of the "
                 "surface from the ideal parabola. The **Ruze** formula gives the loss: "
                 "**η_surface = exp(−(4π·ε/λ)²)**. With ε = λ/30 the loss is 16 % (0.76 dB), with λ/16 almost half: that "
                 "is why at millimetre waves the accuracy of the dish matters as much as the feed."}, None),
         ({"it": "Guadagno (dBi)", "en": "Gain (dBi)"},
          {"it": "Quanto la parabola concentra la potenza nella direzione del lobo rispetto all'antenna isotropa: "
                 "**G = η·(π·D/λ)²**, in dBi = 10·log₁₀(G). Il «guadagno reale» mostrato toglie 13 punti "
                 "all'efficienza per i difetti che il calcolo non conosce (diffrazione al bordo, supporti, "
                 "montaggio): è una stima prudente.",
           "en": "How much the dish concentrates the power in the beam direction compared with the isotropic antenna: "
                 "**G = η·(π·D/λ)²**, in dBi = 10·log₁₀(G). The “real gain” shown takes 13 points off the efficiency "
                 "for defects the calculation does not know (edge diffraction, struts, mounting): it is a cautious "
                 "estimate."}, None),
         ({"it": "HPBW e primo lobo laterale", "en": "HPBW and first sidelobe"},
          {"it": "**HPBW** (half power beam width) è la larghezza del fascio della parabola tra i due punti a −3 dB, "
                 "cioè dove la potenza è la metà: circa **70·λ/D gradi** con un'illuminazione tipica (più taper = "
                 "fascio un po' più largo). Si calcola nei piani E e H. Il **primo lobo laterale** è il picco "
                 "accanto al fascio principale, in dB sotto il massimo: più è basso, meno rumore e disturbi "
                 "entrano di lato.",
           "en": "**HPBW** (half power beam width) is the width of the dish beam between the two −3 dB points, i.e. "
                 "where the power is half: about **70·λ/D degrees** with a typical illumination (more taper = a "
                 "slightly wider beam). It is computed in the E- and H-planes. The **first sidelobe** is the peak "
                 "next to the main beam, in dB below the maximum: the lower it is, the less noise and interference "
                 "come in from the side."}, "beam"),
     ]),
    ("noise",
     {"it": "Rumore e G/T", "en": "Noise and G/T"},
     {"it": "In ricezione non conta solo il guadagno, ma quanto rumore entra insieme al segnale.",
      "en": "On receive what counts is not only the gain, but how much noise comes in with the signal."},
     [
         ({"it": "Temperatura di rumore (K)", "en": "Noise temperature (K)"},
          {"it": "Il rumore si misura come la temperatura, in **kelvin**, di una resistenza che produrrebbe lo "
                 "stesso rumore: potenza = k·T·B (k = costante di Boltzmann, B = banda). 0 K = nessun rumore, "
                 "290 K = temperatura ambiente. Le temperature di rumore si sommano.",
           "en": "Noise is measured as the temperature, in **kelvin**, of a resistor that would produce the same "
                 "noise: power = k·T·B (k = Boltzmann constant, B = bandwidth). 0 K = no noise, 290 K = room "
                 "temperature. Noise temperatures add up."}, None),
         ({"it": "T cielo, attenuazione zenitale, elevazione", "en": "Sky T, zenith attenuation, elevation"},
          {"it": "Il cielo «freddo» vale pochi K (2,7 K di fondo cosmico), ma l'atmosfera assorbe e quindi "
                 "irradia rumore. L'**attenuazione zenitale** A_z è quella guardando in verticale; a un'"
                 "**elevazione** el il percorso è più lungo: **A = A_z / sin(el)**. La temperatura del cielo vale "
                 "circa **T_atm·(1 − 10^(−A/10)) + 2,7 K·10^(−A/10)**: più bassa è l'antenna e più umida l'aria, più "
                 "il cielo è «caldo». Sopra 100 GHz il vapore acqueo pesa molto.",
           "en": "The “cold” sky is only a few K (2.7 K of cosmic background), but the atmosphere absorbs and therefore "
                 "radiates noise. The **zenith attenuation** A_z is the one looking straight up; at an **elevation** "
                 "el the path is longer: **A = A_z / sin(el)**. The sky temperature is about "
                 "**T_atm·(1 − 10^(−A/10)) + 2.7 K·10^(−A/10)**: the lower the antenna and the more humid the air, the "
                 "“warmer” the sky. Above 100 GHz water vapour weighs a lot."}, None),
         ({"it": "T antenna", "en": "Antenna T"},
          {"it": "Il rumore raccolto dall'antenna: il lobo «pesa» le temperature di tutto ciò che vede. Il fascio "
                 "principale guarda il cielo; lo spillover e i lobi laterali vedono anche il **terreno** a circa "
                 "290 K. Per questo un feed con meno spillover può dare un G/T migliore anche con un guadagno "
                 "uguale.",
           "en": "The noise collected by the antenna: the pattern “weighs” the temperatures of everything it sees. The "
                 "main beam looks at the sky; spillover and sidelobes also see the **ground** at about 290 K. That is "
                 "why a feed with less spillover can give a better G/T even with the same gain."}, None),
         ({"it": "Perdite ohmiche, finitura, rugosità, placcatura", "en": "Ohmic losses, finish, roughness, plating"},
          {"it": "Le pareti di feed e guida non sono conduttori perfetti: una parte del segnale si perde in calore, "
                 "e una perdita a temperatura fisica T aggiunge rumore: **T_perdite = (1 − 1/L)·T**, con L la "
                 "perdita in rapporto (L = 10^(dB/10)). La corrente scorre solo in uno strato sottilissimo, la "
                 "**profondità di penetrazione δ = 1/√(π·f·μ·σ)** (pochi decimi di µm alle onde millimetriche): per "
                 "questo conta la **rugosità** della superficie interna (Rq ≈ 1,25·Ra), che allunga il percorso della "
                 "corrente e moltiplica le perdite fino a 2 volte (modello di Hammerstad). Una **placcatura** "
                 "(argento, oro) più sottile di circa 3·δ lascia passare la corrente anche nel metallo sotto.",
           "en": "The walls of feed and waveguide are not perfect conductors: part of the signal is lost as heat, and "
                 "a loss at physical temperature T adds noise: **T_losses = (1 − 1/L)·T**, with L the loss as a ratio "
                 "(L = 10^(dB/10)). The current flows only in a very thin layer, the **skin depth "
                 "δ = 1/√(π·f·μ·σ)** (a few tenths of a µm at millimetre waves): that is why the **roughness** of the "
                 "inner surface matters (Rq ≈ 1.25·Ra): it lengthens the current path and multiplies the losses up to "
                 "2 times (Hammerstad model). A **plating** (silver, gold) thinner than about 3·δ lets the current "
                 "flow in the metal underneath too."}, None),
         ({"it": "NF e T ricevitore", "en": "NF and receiver T"},
          {"it": "La **cifra di rumore** NF del preamplificatore, in dB, si converte in temperatura con "
                 "**T_ricevitore = 290 K·(10^(NF/10) − 1)**: NF 0,5 dB = 35 K, NF 1 dB = 75 K.",
           "en": "The **noise figure** NF of the preamplifier, in dB, converts to a temperature with "
                 "**T_receiver = 290 K·(10^(NF/10) − 1)**: NF 0.5 dB = 35 K, NF 1 dB = 75 K."}, None),
         ({"it": "Tsys e G/T", "en": "Tsys and G/T"},
          {"it": "**Tsys** è il rumore totale riferito all'ingresso del preamplificatore: **T antenna** attenuata "
                 "dalle perdite di feed e guida (÷ L) + **rumore delle perdite** (1 − 1/L)·T + **T ricevitore**. Il **G/T** mette insieme guadagno e "
                 "rumore: **G/T = G (dBi) − 10·log₁₀(Tsys)**, in dB/K. È il numero che decide quanto bene "
                 "ricevi: +1 dB di G/T vale come +1 dB di segnale. **η del sistema** è l'efficienza con tutte "
                 "le perdite reali, non solo quelle del lobo.",
           "en": "**Tsys** is the total noise referred to the preamplifier input: **antenna T** attenuated by the "
                 "feed and waveguide losses (÷ L) + **noise of the losses** (1 − 1/L)·T + **receiver T**. **G/T** puts gain and noise together: "
                 "**G/T = G (dBi) − 10·log₁₀(Tsys)**, in dB/K. It is the number that decides how well you receive: "
                 "+1 dB of G/T is worth +1 dB of signal. **System η** is the efficiency with all the real losses, "
                 "not only the pattern ones."}, "gt"),
     ]),
    ("sim",
     {"it": "I simulatori", "en": "The simulators"},
     {"it": "Da dove vengono i numeri.", "en": "Where the numbers come from."},
     [
         ({"it": "Modello rapido (mode matching)", "en": "Fast model (mode matching)"},
          {"it": "Descrive il feed come una serie di tratti di guida circolare (una «scala» di gradini) e calcola "
                 "come i modi passano da un tratto all'altro: pochi secondi per feed. È esatto per la parte interna, "
                 "ma tratta la bocca come l'ingresso in una guida più grande (stima ottimistica sotto 1λ) e non "
                 "comprende la transizione dalla guida WR né choke e anelli.",
           "en": "It describes the feed as a series of circular waveguide sections (a “staircase” of steps) and "
                 "computes how the modes pass from one section to the next: a few seconds per feed. It is exact for "
                 "the inner part, but treats the mouth as the entrance into a larger waveguide (optimistic estimate "
                 "below 1λ) and does not include the transition from the WR waveguide, nor chokes and rings."}, None),
         ({"it": "openEMS (FDTD, full-wave) e celle/λ", "en": "openEMS (FDTD, full-wave) and cells/λ"},
          {"it": "**Full-wave** vuol dire che risolve le equazioni di Maxwell complete sul pezzo vero, senza "
                 "semplificazioni. **FDTD** è il metodo: lo spazio è diviso in celle e il campo avanza nel tempo "
                 "passo dopo passo. **Celle/λ** = quante celle per lunghezza d'onda: più sono, più il risultato è "
                 "preciso (si usano 100 celle/λ). È facoltativo ma consigliato prima di costruire: vedi la scheda "
                 "openEMS.",
           "en": "**Full-wave** means it solves the complete Maxwell equations on the real part, without "
                 "simplifications. **FDTD** is the method: space is divided into cells and the field advances in time "
                 "step by step. **Cells/λ** = how many cells per wavelength: the more, the more accurate the result "
                 "(100 cells/λ are used). It is optional but recommended before building: see the openEMS tab."}, None),
     ]),
]

# programs with Palace (product.FULL_WAVE): the second full-wave solver, Palace
PALACE_GROUP = (
    "palace",
    {"it": "openEMS e Palace", "en": "openEMS and Palace"},
    {"it": "Due solutori full-wave: stesse equazioni di Maxwell, due metodi diversi.",
     "en": "Two full-wave solvers: the same Maxwell equations, two different methods."},
    [
        ({"it": "Palace (FEM in frequenza) e tetraedri", "en": "Palace (frequency-domain FEM) and tetrahedra"},
         {"it": "**FEM** (metodo agli elementi finiti) è il metodo dei solutori «in frequenza» come il F-Solver di "
                "CST. Lo spazio è diviso in **tetraedri** (piramidi a base triangolare) che seguono la forma vera del "
                "pezzo, anche curve, gole sottili e spigoli, senza la «scalinata» delle celle cubiche. Il campo si "
                "calcola **una frequenza per volta**; per una banda c'è lo *sweep veloce adattivo*, che risolve "
                "davvero pochi punti e ricostruisce gli altri. **Palace** (di AWS, open source) gira su Linux; su "
                "Windows dentro WSL, il Linux di Windows. Usa più memoria: circa 7,5 GB per milione di incognite.",
          "en": "**FEM** (finite element method) is the method of the \u201cfrequency-domain\u201d solvers such as "
                "the CST F-Solver. Space is divided into **tetrahedra** (triangular pyramids) that follow the true "
                "shape of the part, curves, thin grooves and edges included, without the \u201cstaircase\u201d of "
                "cubic cells. The field is computed **one frequency at a time**; for a band there is the *adaptive "
                "fast sweep*, which truly solves a few points and rebuilds the others. **Palace** (by AWS, open "
                "source) runs on Linux; on Windows inside WSL, the Linux of Windows. It uses more memory: about "
                "7.5 GB per million unknowns."}, None),
        ({"it": "openEMS o Palace: quale usare", "en": "openEMS or Palace: which one to use"},
         {"it": "Danno gli stessi risultati quando la maglia è abbastanza fine (prova W2IMU: efficienza 76,6 % con "
                "openEMS, 76,8 % con Palace). **openEMS** (FDTD, nel tempo) dà tutta la banda in una sola corsa, usa "
                "poca memoria e si installa ovunque: è la scelta normale per S11, diagramma e guadagno. **Palace** "
                "segue esattamente gole, choke, setti e sonde sottili, dove openEMS ha bisogno di celle molto "
                "piccole; è utile come seconda opinione su S11, isolamento e rapporto assiale, e per confrontarsi con "
                "chi usa il F-Solver di CST. Chiede più memoria e, su Windows, WSL.",
          "en": "They give the same results when the mesh is fine enough (W2IMU test: efficiency 76.6 % with openEMS, "
                "76.8 % with Palace). **openEMS** (FDTD, time domain) gives the whole band in one run, uses little "
                "memory and installs everywhere: it is the normal choice for S11, pattern and gain. **Palace** "
                "follows grooves, chokes, septa and thin probes exactly, where openEMS needs very small cells; it is "
                "useful as a second opinion on S11, isolation and axial ratio, and to compare with those who use the "
                "CST F-Solver. It needs more memory and, on Windows, WSL."}, None),
    ])

TITLE = {"it": "📖 Glossario: cosa vogliono dire i termini di questa pagina",
         "en": "📖 Glossary: what the terms on this page mean"}
INTRO = {"it": "Ogni voce dice prima cosa significa in pratica, poi la definizione esatta o la formula.",
         "en": "Each entry first says what it means in practice, then gives the exact definition or formula."}
CHAPTER = {"it": "Richiamo di teoria: i termini usati", "en": "Theory refresher: the terms used"}


def _lang(lang: str | None) -> str:
    if lang is None:
        from . import i18n
        lang = i18n.get_lang()
    return lang if lang in ("it", "en") else "en"


def figure_svg(key: str, lang: str | None = None) -> str:
    """One explanatory figure as an SVG string (a key of glossary_figures.FIGURES, e.g. 's11', 'fd', 'pattern2d')."""
    return glossary_figures.FIGURES[key](_lang(lang))


def figure_html(key: str, lang: str | None = None, max_width: int = 520) -> str:
    b64 = base64.b64encode(figure_svg(key, lang).encode("utf-8")).decode("ascii")
    return (f"<img src='data:image/svg+xml;base64,{b64}' style='width:100%;max-width:{max_width}px;"
            f"margin:4px 0 12px 0' alt='{key}'/>")


def groups(extra=None) -> list:
    """The common groups followed by the program's own ones (`extra`, same shape as GROUPS); the programs with
    Palace (product.FULL_WAVE) also get openEMS and Palace."""
    from . import product
    return list(GROUPS) + ([PALACE_GROUP] if product.FULL_WAVE else []) + list(extra or [])


def terms(lang: str | None = None, extra=None) -> list[str]:
    """Every term of the glossary, in order (handy for tests and indexes)."""
    lg = _lang(lang)
    return [t[lg] for _, _, _, items in groups(extra) for t, _, _ in items]


def markdown(lang: str | None = None, img_dir: str | None = None, level: int = 2, extra=None) -> str:
    """The whole glossary as Markdown: a manual chapter. With img_dir the figures are linked as
    <img_dir>/glossario_<key>.svg (written by write_figures); without it they are inlined as data URIs."""
    lg = _lang(lang)
    h = "#" * level
    out = [f"{h} {CHAPTER[lg]}", "", INTRO[lg], ""]
    for _, title, intro, items in groups(extra):
        out += [f"{h}# {title[lg]}", "", f"*{intro[lg]}*", ""]
        for term, body, fig in items:
            out += [f"**{term[lg]}**", "", body[lg], ""]
            if fig:
                src = (f"{img_dir}/glossario_{fig}.svg" if img_dir else
                       "data:image/svg+xml;base64," + base64.b64encode(figure_svg(fig, lg).encode()).decode())
                out += [f"![{term[lg]}]({src})", ""]
    return "\n".join(out)


def write_figures(directory, lang: str | None = None) -> list[Path]:
    """Write the figures as glossario_<key>.svg in `directory` (for the manuals); returns the paths."""
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    paths = []
    for key in glossary_figures.FIGURES:
        p = d / f"glossario_{key}.svg"
        p.write_text(figure_svg(key, lang), encoding="utf-8")
        paths.append(p)
    return paths


def _raw(st):
    """The plain streamlit object: the texts are already in the right language, no phrase substitution."""
    return getattr(st, "_o", st)


def render(st, expanded: bool = False, lang: str | None = None, extra=None) -> None:
    """The glossary in an expander, one tab per group, figures next to the entries they explain."""
    lg = _lang(lang)
    s = _raw(st)
    with s.expander(TITLE[lg], expanded=expanded):
        s.caption(INTRO[lg])
        gs = groups(extra)
        tabs = s.tabs([g[1][lg] for g in gs])
        for tab, (_, _, intro, items) in zip(tabs, gs):
            with tab:
                s.caption(intro[lg])
                for term, body, fig in items:
                    if fig:
                        c1, c2 = s.columns([1.15, 1])
                        c1.markdown(f"**{term[lg]}**\n\n{body[lg]}")
                        c2.markdown(figure_html(fig, lg), unsafe_allow_html=True)
                    else:
                        s.markdown(f"**{term[lg]}**\n\n{body[lg]}")
