# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""«Ready for production» check of the stack  external waveguide flange | λ/4 plate | feed base.

One call, `check(plv, gfeed)`, goes through every point that decides whether the three parts can be made and
screwed together as drawn, and returns one `Item` per point: what was checked (with the numbers), its outcome
and, for every problem, the fix to apply. The thresholds are module constants, the same ones the manual lists.

Outcomes: "ok" (green), "warn" (it can be made, but look at it), "fail" (as drawn it cannot be made or mounted).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .flanges import CBORE, HEADS, PAN, PITCH, SCREWS, hole_role, pan_cbore

ALIGN_TOL = 0.01        # mm: the same hole in flange, plate and base may be off by at most this much
CLEAR_MIN = 0.05        # mm: a through hole at least this much larger than the screw thread (as flanges.METRIC_MIN_CLEAR)
ENGAGE_OK = 0.9         # × d: thread engagement ≈ 1 × d (commercial lengths round it a little down)
ENGAGE_MIN = 0.6        # × d: below this the thread strips (no commercial length is proposed below it)
MIN_EDGE = 0.8          # mm of metal from a hole (or its counterbore) to the outline (round MIL flanges: 0.83 mm)
MIN_WEB = 0.6           # mm of metal between two holes (or counterbores) of the same part
MIN_RF = 0.8            # mm of metal from a hole to the circular guide of the feed
MIN_RF_PLATE = 0.6      # mm of metal from a hole to the plate aperture / WR opening (as flanges._plate_screws)
MIN_BOTTOM = 0.8        # mm of metal under the bottom of a blind hole
TIP_ROOM = 0.3          # mm the screw tip must stay away from the end of the hole / of the part
from .flanges import CBORE_MAX_FRACTION as CBORE_WARN, CBORE_MIN_LEFT_24, cbore_too_deep, is_24ghz   # 70 % / 1 mm at 24 GHz
HEAD_GAP = 0.2          # mm: counterbore Ø at least head Ø + this


@dataclass
class Item:
    key: str
    title: str                                     # Italian (translated by the caller with i18n.tr)
    status: str = "ok"                             # "ok" | "warn" | "fail"
    checked: list[str] = field(default_factory=list)          # what was verified, with the numbers
    problems: list[tuple[str, str, str]] = field(default_factory=list)   # (level, problem, fix)

    def add(self, level: str, problem: str, fix: str) -> None:
        self.problems.append((level, problem, fix))
        if level == "fail" or self.status == "ok":
            self.status = level


TITLES = {
    "align": "Fori allineati in flangia, piastrina e base del feed",
    "clear": "Fori passanti più larghi delle viti",
    "thread": "Filetti coerenti con le viti",
    "length": "Lunghezza delle viti, impegno del filetto e fori ciechi",
    "heads": "Teste delle viti libere",
    "walls": "Pareti minime intorno ai fori",
    "cbore": "Lamature e svasature rispetto agli spessori",
    "rf": "Interno RF intatto",
}


def length(mm: float, inch_first: bool = False, nd: int = 2) -> str:
    """«3.20 mm (0.126")», or «0.126" (3.20 mm)» with inch units."""
    a, b = f"{mm:.{nd}f} mm", f'{mm / 25.4:.{4 if abs(mm) < 0.5 else 3}f}"'
    return f"{b} ({a})" if inch_first else f"{a} ({b})"


def _edge(h) -> float:
    return max(h.dia, h.cb_dia or 0.0) / 2


def check(plv, gfeed, tr=lambda s: s, inch: bool | None = None) -> list[Item]:
    """All the checks, in the order they are shown. Empty list when there are no holes to check."""
    from .assembly3d import hole_check, stack
    st = stack(plv, gfeed)
    pm, fm = st["pm"], st["fm"]
    if pm is None or fm is None or st["guide"] is None:
        return []
    if inch is None:
        inch = "UNC" in (fm.screw or "")
    # all in mm; hole and screw diameters also in inch with UNC screws (Ivan, 2026-12-03 «tutto in mm, però almeno i fori»)
    L = lambda v, nd=2: f"{v:.{nd}f} mm"                                     # noqa: E731
    LD = lambda v, nd=2: length(v, False, nd) if inch else f"{v:.{nd}f} mm"  # noqa: E731
    T = lambda s: tr(s)                                                      # noqa: E731
    T_pl, tb, G = st["T"], st["tb"], st["guide"]["G"]
    items = {k: Item(k, TITLES[k]) for k in TITLES}

    # ---- 1. alignment (position by position, with the 3D detail's hole check)
    rows, worst, probs = hole_check(plv, gfeed)
    it = items["align"]
    n_pos = len(rows)
    it.checked.append(T("{n} posizioni confrontate, scarto massimo {d} (tolleranza {t})")
                      .format(n=n_pos, d=L(worst, 3), t=L(ALIGN_TOL, 3)))
    for r in rows:
        e = r["Esito"]
        if "manca il foro" in e:
            it.add("fail", T("{f} in x {x:.2f}, y {y:.2f} mm: manca il foro corrispondente in uno dei pezzi")
                   .format(f=T(r["Foro"]), x=r["x (mm)"], y=r["y (mm)"]),
                   T("riapplica lo schema di montaggio (stesso pattern in flangia, piastrina e base)"))
        elif "spostati" in e:
            it.add("fail", T("{f} in x {x:.2f}, y {y:.2f} mm: fori non coassiali").format(
                f=T(r["Foro"]), x=r["x (mm)"], y=r["y (mm)"]),
                T("riapplica lo schema di montaggio: le posizioni vengono dalla tabella della flangia standard"))

    # ---- 2. through holes vs screw thread
    it = items["clear"]
    gscrew = fm.thread if fm.base_holes == "tap" else fm.screw
    screws_here = []
    for h in pm.plate_holes:
        role = hole_role(h)
        if h.kind in ("clear", "cbore", "csk") and role in ("flange", "plate"):
            s = fm.screw if role == "flange" else (fm.plate_screw or pm.plate_screw)
            if role == "flange" and fm.base_holes == "tap":
                s = fm.thread
            screws_here.append((T("piastrina"), h, s))
    for h in fm.feed_holes:
        if h.kind in ("clear", "cbore_back") and hole_role(h) == "flange":
            screws_here.append((T("base del feed"), h, fm.screw))
    for gx, gy, gd, gk in st["guide"]["holes"]:
        if gk == "clear":
            from .flanges import Hole
            screws_here.append((T("flangia della guida"), Hole(gx, gy, gd, "clear", ""), gscrew))
    seen = set()
    for part, h, s in screws_here:
        if not s:
            continue
        dmaj = SCREWS[s][0]
        c = h.dia - dmaj
        key = (part, round(h.dia, 3), s)
        if key in seen:
            continue
        seen.add(key)
        it.checked.append(T("{p}: Ø{h} per {s} (Ø filetto {d}), gioco {c}").format(
            p=part, h=LD(h.dia), s=s, d=LD(dmaj), c=L(c)))
        if c <= 0:
            it.add("fail", T("{p}: foro Ø{h} non più largo della vite {s}").format(p=part, h=LD(h.dia), s=s),
                   T("allarga il foro ad almeno Ø{m} o usa una vite più piccola").format(m=LD(dmaj + CLEAR_MIN + 0.1)))
        elif c < CLEAR_MIN - 1e-9:
            it.add("warn", T("{p}: foro Ø{h} con solo {c} di gioco sulla vite {s}").format(p=part, h=LD(h.dia), c=L(c), s=s),
                   T("allarga il foro ad almeno Ø{m}").format(m=LD(dmaj + CLEAR_MIN)))
    if not screws_here:
        it.checked.append(T("nessun foro passante: tutte le viti finiscono in fori filettati"))

    # ---- 3. threads: tap drill of every tapped hole = the screw that goes into it; the thread of the base
    #         must pass the waveguide flange holes
    it = items["thread"]
    taps = []
    for h in pm.plate_holes:
        if h.kind == "tap" and hole_role(h) == "flange":
            taps.append((T("piastrina"), h, fm.screw))
    for h in fm.feed_holes:
        if h.kind == "tap":
            taps.append((T("base del feed"), h, fm.thread if hole_role(h) == "flange" else (fm.plate_screw or pm.plate_screw)))
    for gx, gy, gd, gk in st["guide"]["holes"]:
        if gk == "tap":
            from .flanges import Hole
            taps.append((T("flangia della guida"), Hole(gx, gy, gd, "tap", ""), fm.screw))
    seen = set()
    for part, h, s in taps:
        if not s or (part, s) in seen:
            continue
        seen.add((part, s))
        drill = SCREWS[s][1]
        it.checked.append(T("{p}: {s}, preforo Ø{d}").format(p=part, s=s, d=LD(h.dia)))
        if abs(h.dia - drill) > 0.02:
            it.add("fail", T("{p}: preforo Ø{h} non adatto al filetto {s} (serve Ø{d})").format(p=part, h=LD(h.dia), s=s, d=LD(drill)),
                   T("rigenera i fori con lo schema di montaggio"))
    for s in {sc.name for sc in st["screws"]}:
        if s not in SCREWS:
            it.add("fail", T("vite {s} sconosciuta").format(s=s), T("scegli una vite dall'elenco"))
    if fm.base_holes == "tap":
        g_hole = max((g[2] for g in st["guide"]["holes"] if g[3] == "clear"), default=0.0)
        if g_hole and SCREWS[fm.thread][0] >= g_hole:
            it.add("fail", T("il filetto {s} della base non passa nei fori Ø{h} della flangia della guida").format(s=fm.thread, h=LD(g_hole)),
                   T("scegli un filetto più piccolo"))
    if not taps:
        it.checked.append(T("nessun foro filettato"))

    # ---- 4. screw length, thread engagement, blind holes
    it = items["length"]
    gl = st.get("guide_screw")
    fl_scr = [sc for sc in st["screws"] if sc.role == "flange"]
    if fl_scr:
        sc = fl_scr[0]
        d = SCREWS[sc.name][0]
        if gl is None:
            it.add("fail", T("viti {s}: nessuna lunghezza commerciale va bene con questi spessori (flangia della guida {g}, "
                             "piastrina {t}, base {b})").format(s=sc.name, g=L(G), t=L(T_pl), b=L(tb)),
                   _length_fix(T, L, sc, fm, G, T_pl, tb))
        else:
            where = {"feed": T("nella flangia della guida"), "guide": T("nella base del feed") if fm.base_holes == "tap"
                     else T("nella piastrina")}[sc.shift]
            eng = gl[2]
            it.checked.append(T("viti della guida {s}: filetto {w} {e} (= {k:.1f} × d)").format(
                s=sc.designation, w=where, e=L(eng, 1), k=eng / d))
            _engage(it, T, L, sc.name, eng, d, where)
            if len(gl) > 3 and gl[3]:
                from .flanges import WASHER_T
                n_w = max(1, round(gl[3] / WASHER_T.get(sc.name, 0.5)))
                if n_w == 1:
                    # one flat washer under the head is normal assembly practice, not a problem (Ivan 2026-12-05:
                    # the tutorial and the video must show no warnings): written among the checks, not as a warning
                    it.checked.append(T("viti {s}: {l} con una rondella piana di {w} sotto la testa (nessuna lunghezza "
                                        "commerciale esatta)").format(s=sc.name, l=gl[1], w=L(gl[3])))
                if n_w > 1:
                  it.add("warn", (T("nessuna lunghezza esatta per le viti {s}: {l} con una rondella piana di {w} sotto la testa")
                                if n_w == 1 else
                                T("nessuna lunghezza esatta per le viti {s}: {l} con due rondelle piane sotto la testa (totale {w})"))
                       .format(s=sc.name, l=gl[1], w=L(gl[3])),
                    ((T("metti la rondella (o accorcia la vite di {w}); per non usarla misura la flangia della guida o scegli "
                        "i fori passanti di sfogo nella base") if n_w == 1 else
                      T("metti le due rondelle (o accorcia la vite di {w}); per non usarle misura la flangia della guida o "
                        "scegli i fori passanti di sfogo nella base"))
                     if sc.shift == "guide" and fm.base_holes != "tap" else
                     (T("metti la rondella (o accorcia la vite di {w}); per non usarla misura la flangia della guida o "
                        "cambia lo spessore della base") if n_w == 1 else
                      T("metti le due rondelle (o accorcia la vite di {w}); per non usarle misura la flangia della guida o "
                        "cambia lo spessore della base"))).format(w=L(gl[3])) +
                    # two washers with the waveguide screws threaded in the base: also the clean alternatives (feed-side
                    # scheme, smaller thread in the base) that _length_fix offers when nothing fits
                    ("; " + T("oppure") + " " + _length_fix(T, L, sc, fm, G, T_pl, tb, alt_only=True)
                     if n_w > 1 and sc.shift == "guide" and fm.base_holes == "tap" else ""))
            # the tip must stay inside the part it is threaded in (blind) or in the relief hole
            if sc.shift == "guide" and fm.base_holes != "tap":
                room = tb if any(hole_role(h) == "flange" for h in fm.feed_holes) else 0.0
                lim = room - TIP_ROOM if room else -TIP_ROOM
                if sc.z_tip > lim + 1e-6:
                    it.add("fail", T("la punta delle viti {s} esce dalla piastrina e tocca la base del feed").format(s=sc.designation),
                           T("usa viti più corte o i fori passanti di sfogo nella base"))
            elif sc.shift == "guide":
                if sc.z_tip > tb - TIP_ROOM + 1e-6:
                    it.add("fail", T("la punta delle viti {s} esce dalla base del feed").format(s=sc.designation),
                           T("usa viti più corte o aumenta lo spessore della base"))
            else:
                if sc.z_tip < -T_pl - G + TIP_ROOM - 1e-6:
                    it.add("fail", T("le viti {s} attraversano tutta la flangia della guida").format(s=sc.designation),
                           T("usa viti più corte (misura lo spessore della flangia)"))
    ps = [sc for sc in st["screws"] if sc.role == "plate"]
    if ps:
        sc = ps[0]
        d = SCREWS[sc.name][0]
        fh = [h for h in fm.feed_holes if hole_role(h) == "plate" and h.kind == "tap"]
        drill = max((h.depth or 0.0 for h in fh), default=0.0)
        lead = max(1.0, 3 * PITCH.get(sc.name, 0.5))
        eng = fm.screw_in or (sc.z_tip - 0.0)
        if drill:
            it.checked.append(T("viti piastrina → feed {s}: nella base {e} (= {k:.1f} × d), filetto prof. {t}, foro cieco prof. {p}")
                              .format(s=sc.designation, e=L(eng, 1), k=eng / d, t=L(fm.tap_depth, 1), p=L(drill, 1)))
        else:                                      # base thinner than the blind hole: threaded through
            it.checked.append(T("viti piastrina → feed {s}: nella base {e} (= {k:.1f} × d), fori filettati passanti "
                                "(filetto {t}, tutta la base)")
                              .format(s=sc.designation, e=L(eng, 1), k=eng / d, t=L(min(fm.tap_depth or tb, tb), 1)))
        _engage(it, T, L, sc.name, eng, d, T("nella base del feed"))
        if fm.tap_depth and eng > fm.tap_depth + 1e-6:
            it.add("fail", T("le viti {s} vanno più a fondo del filetto ({e} su {t})").format(
                s=sc.designation, e=L(eng, 1), t=L(fm.tap_depth, 1)),
                T("usa viti più corte o filetta più a fondo"))
        solid = float(getattr(gfeed, "params", {}).get("solid_hole_depth") or 0.0)   # in the solid cylinder
        if drill and drill + MIN_BOTTOM > tb + 1e-6 and not solid:
            it.add("fail", T("foro cieco prof. {p} in una base di {b}: sotto restano meno di {m}").format(
                p=L(drill, 1), b=L(tb), m=L(MIN_BOTTOM, 1)),
                T("aumenta lo spessore della base ad almeno {b}").format(b=L(drill + MIN_BOTTOM)))
        if drill:
            it.checked.append(T("imbocco del maschio {l} prima del fondo del foro cieco").format(l=L(lead, 1)))
    for h in fm.feed_holes:
        if h.kind in ("dowel", "pin") and h.depth and h.depth + MIN_BOTTOM > tb + 1e-6:
            it.add("warn", T("foro del pin prof. {p} in una base di {b}: in pratica attraversa la base").format(p=L(h.depth, 1), b=L(tb)),
                   T("fallo passante (il pin si ferma sulla flangia della guida) o porta la base ad almeno {b}").format(
                       b=L(h.depth + MIN_BOTTOM)))
            break

    # ---- 5. heads
    it = items["heads"]
    notes = getattr(gfeed, "notes", []) or []
    for sc in st["screws"]:
        if sc.head not in ("allen", "pan") or sc.name not in HEADS:
            continue
        hd, hk = (PAN if sc.head == "pan" else HEADS)[sc.name]
        hole = next((h for h in (pm.plate_holes if sc.role == "plate" else fm.feed_holes)
                     if abs(h.x - sc.x) < 1e-6 and abs(h.y - sc.y) < 1e-6), None)
        if sc.role == "plate" and hole is not None:
            it.checked.append((T("teste cilindriche Phillips {s} Ø{d} × {k} nella lamatura Ø{cd} prof. {ck} della piastrina")
                               if sc.head == "pan" else
                               T("teste {s} Ø{d} × {k} nella lamatura Ø{cd} prof. {ck} della piastrina")).format(
                s=sc.name, d=LD(hd), k=L(hk), cd=LD(hole.cb_dia), ck=L(hole.cb_depth)))
            if hole.cb_dia < hd + HEAD_GAP - 1e-6:
                it.add("fail", T("lamatura Ø{cd} troppo stretta per la testa {s} Ø{d}").format(cd=LD(hole.cb_dia), s=sc.name, d=LD(hd)),
                       T("lamatura Ø{m} (standard {std})").format(m=LD(hd + HEAD_GAP), std=LD(
                           (pan_cbore(sc.name) if sc.head == "pan" else CBORE[sc.name])[0])))
            if hole.cb_depth < hk - 1e-6:
                it.add("fail", T("la testa {s} (alta {k}) sporge dalla lamatura prof. {ck}: la flangia della guida non appoggia piana").format(
                    s=sc.name, k=L(hk), ck=L(hole.cb_depth)),
                    T("lamatura profonda almeno {k}, o testa piana svasata").format(k=L(hk)))
            break
    for sc in st["screws"]:
        if sc.role == "flange" and sc.shift == "feed" and sc.name in HEADS:
            it.checked.append(T("teste {s} Ø{d} sulla base del feed, lato tromba").format(s=sc.name, d=LD(HEADS[sc.name][0])))
            break
    for n in notes:
        if "teste delle viti toccano" in n:
            it.add("fail", T("le teste delle viti toccano il corpo del feed"),
                   T("usa lo schema con le viti della guida filettate nella base (o la piastrina avvitata)"))
        elif "sovrasta" in n:
            it.checked.append(T("la svasatura del feed sovrasta le viti: per serrarle serve una chiave a brugola a L"))
        elif "esterno del feed ristretto" in n:
            it.checked.append(T("esterno del feed ristretto sopra la base per le teste (interno invariato)"))
    for sc in st["screws"]:
        if sc.head == "flat":
            it.checked.append(T("viti piastrina → feed {s} a testa piana svasata, a filo della piastrina").format(s=sc.name))
            break
    if not any(sc.head in ("allen", "pan", "flat") for sc in st["screws"]):
        it.checked.append(T("nessuna testa a brugola tra i pezzi"))
    elif all(sc.shift == "guide" for sc in st["screws"]):
        it.checked.append(T("teste delle viti della guida sotto la flangia della guida: nessun contatto col feed"))

    # ---- 6. walls: hole ↔ outline, hole ↔ hole (same part)
    it = items["walls"]
    outer_pl = plv.outer
    shape = plv.shape
    base_d = gfeed.params.get("flange_diam") or 0.0
    base_sq = gfeed.params.get("base_square") or 0.0

    def to_outline(h, size, square):
        r = math.hypot(h.x, h.y)
        if square:
            return min(size / 2 - abs(h.x), size / 2 - abs(h.y)) - _edge(h)
        return size / 2 - r - _edge(h)

    for part, holes, size, square in ((T("piastrina"), pm.plate_holes, outer_pl, shape == "square"),
                                      (T("base del feed"), fm.feed_holes, base_sq or base_d, bool(base_sq))):
        if not holes or not size:
            continue
        m_out = min(to_outline(h, size, square) for h in holes)
        webs = [math.hypot(a.x - b.x, a.y - b.y) - _edge(a) - _edge(b)
                for i, a in enumerate(holes) for b in holes[i + 1:]]
        m_web = min(webs, default=math.inf)
        it.checked.append(T("{p}: dal bordo esterno almeno {o}, tra due fori almeno {w}").format(
            p=part, o=L(m_out), w=L(m_web) if math.isfinite(m_web) else "—"))
        if m_out < MIN_EDGE - 1e-6:
            it.add("fail" if m_out < 0.3 else "warn",
                   T("{p}: solo {o} di metallo tra un foro e il bordo esterno (minimo {m})").format(p=part, o=L(m_out), m=L(MIN_EDGE, 1)),
                   T("ingrandisci la piastrina / la base o usa fori più piccoli"))
        if m_web < MIN_WEB - 1e-6:
            it.add("fail" if m_web < 0.2 else "warn",
                   T("{p}: solo {w} di metallo tra due fori (minimo {m})").format(p=part, w=L(m_web), m=L(MIN_WEB, 1)),
                   T("usa viti piastrina → feed più piccole o la testa piana"))
    tb_need = 0.0
    if fm.feed_cbore:
        cbk = max((h.cb_depth for h in fm.feed_holes if h.kind == "cbore_back"), default=0.0)
        if cbk:
            tb_need = cbk + MIN_BOTTOM
            it.checked.append(T("base del feed {b} sotto la lamatura delle teste: {r}").format(b=L(tb), r=L(tb - cbk)))
            if tb < tb_need - 1e-6:
                it.add("fail", T("base del feed troppo sottile per la lamatura ({b}, lamatura {k})").format(b=L(tb), k=L(cbk)),
                       T("aumenta lo spessore della base ad almeno {b}").format(b=L(tb_need)))
    neck = gfeed.params.get("head_neck")
    if neck:
        it.checked.append(T("esterno ristretto a Ø{d} per {z} sopra la base").format(d=L(neck[0]), z=L(neck[1], 1)))

    # ---- 7. counterbores / countersinks vs thickness
    it = items["cbore"]
    any_cb = False
    for h in pm.plate_holes:
        if h.kind in ("cbore", "csk"):
            any_cb = True
            frac = h.cb_depth / T_pl if T_pl else 1.0
            what = T("svasatura") if h.kind == "csk" else T("lamatura")
            it.checked.append(T("piastrina {t}: {w} Ø{d} prof. {k} ({p:.0f}% dello spessore), sotto restano {r}").format(
                t=L(T_pl), w=what, d=LD(h.cb_dia), k=L(h.cb_depth), p=100 * frac, r=L(T_pl - h.cb_depth)))
            if T_pl - h.cb_depth < MIN_BOTTOM - 1e-6:
                it.add("fail", T("{w} prof. {k} in una piastrina di {t}: sotto restano meno di {m}").format(
                    w=what, k=L(h.cb_depth), t=L(T_pl), m=L(MIN_BOTTOM, 1)),
                    T("viti più piccole, testa piana svasata o piastrina più spessa"))
            elif h.kind == "cbore" and cbore_too_deep(h.cb_depth, T_pl, getattr(gfeed, "f_ghz", None)):
                it.add("warn", T("lamatura: sotto la testa restano solo {r} (meno di {m}, i feed a 24 GHz sono leggeri)").format(
                    r=L(T_pl - h.cb_depth), m=L(CBORE_MIN_LEFT_24, 1)) if is_24ghz(getattr(gfeed, "f_ghz", None)) else
                    T("lamatura {p:.0f}% dello spessore della piastrina (dal {lim:.0f}% in su)").format(
                    p=100 * frac, lim=100 * CBORE_WARN),
                    T("va bene così: la testa cilindrica Phillips M2 è già la più bassa; per una piastrina più robusta "
                      "usa la testa piana svasata") if getattr(pm, "plate_head", "") == "pan"
                    else T("meglio viti più piccole o la testa piana svasata"))
            break
    for h in fm.feed_holes:
        if h.kind == "cbore_back" and h.cb_depth:
            any_cb = True
            it.checked.append(T("base del feed {t}: lamatura Ø{d} prof. {k}").format(t=L(tb), d=LD(h.cb_dia), k=L(h.cb_depth)))
            if tb - h.cb_depth < MIN_BOTTOM - 1e-6 and not it.problems:
                it.add("fail", T("lamatura prof. {k} in una base di {t}").format(k=L(h.cb_depth), t=L(tb)),
                       T("aumenta lo spessore della base"))
            break
    if not any_cb:
        it.checked.append(T("nessuna lamatura o svasatura"))

    # ---- 8. RF inside untouched: no hole reaches the circular guide, the plate aperture or the WR opening
    it = items["rf"]
    from .waveguide import RECT_WG
    w = RECT_WG.get(plv.wg)
    a_wr, b_wr = (w.a_mm, w.b_mm) if w else (0.0, 0.0)
    a_pl, b_pl = plv.a, plv.b
    if plv.polarization == "H":
        a_wr, b_wr, a_pl, b_pl = b_wr, a_wr, b_pl, a_pl
    r_circ = plv.circ_diam / 2
    r_feed = gfeed.r_input

    def to_rect(h, a, b):
        dx, dy = max(abs(h.x) - a / 2, 0.0), max(abs(h.y) - b / 2, 0.0)
        return math.hypot(dx, dy) - _edge(h)

    m_pl = min((min(to_rect(h, max(a_pl, a_wr), max(b_pl, b_wr)),
                    math.hypot(h.x, h.y) - _edge(h) - (r_circ if plv.pocket_depth else 0.0)) for h in pm.plate_holes),
               default=math.inf)
    m_fd = min((math.hypot(h.x, h.y) - _edge(h) - r_feed for h in fm.feed_holes), default=math.inf)
    it.checked.append(T("piastrina: fori ad almeno {d} dall'apertura λ/4 {a} × {b} e dalla guida {wg}").format(
        d=L(m_pl), a=L(a_pl), b=L(b_pl), wg=plv.wg))
    if math.isfinite(m_fd):
        it.checked.append(T("base del feed: fori ad almeno {d} dalla guida circolare Ø{c}").format(d=L(m_fd), c=L(2 * r_feed)))
    if m_pl < MIN_RF_PLATE - 1e-6:
        it.add("fail", T("un foro della piastrina arriva a {d} dall'apertura RF (minimo {m})").format(d=L(m_pl), m=L(MIN_RF_PLATE, 1)),
               T("viti piastrina → feed più piccole o testa piana"))
    if m_fd < MIN_RF - 1e-6:
        it.add("fail", T("un foro della base arriva a {d} dalla guida circolare (minimo {m})").format(d=L(m_fd), m=L(MIN_RF, 1)),
               T("usa una flangia più grande o fori più piccoli"))
    if abs(gfeed.r_input * 2 - plv.circ_diam) > 0.02:
        it.add("fail", T("guida circolare del feed Ø{f} diversa da quella della piastrina Ø{p}").format(
            f=L(2 * gfeed.r_input), p=L(plv.circ_diam)),
            T("ricalcola la piastrina nella scheda Piastrina WR per questo feed"))
    else:
        it.checked.append(T("guida circolare del feed e della piastrina uguali: Ø{d}").format(d=L(plv.circ_diam)))
    return list(items.values())


def _length_fix(T, L, sc, fm, G, T_pl, tb, alt_only: bool = False) -> str:
    """What to change when no commercial length fits the waveguide screws: the relief holes in the base, or the
    flange thickness that the nearest commercial length needs (measure the real flange first)."""
    from . import flanges as F
    sysu = "imperial" if "UNC" in sc.name else "metric"
    if sc.shift == "guide" and fm.base_holes == "none":
        r = F.guide_screw_length(sc.name, G, T_pl, tb, sysu)
        if r:
            return T("scegli «Fori passanti (solo sfogo…)» per la base del feed: vanno bene le viti {s} × {l}").format(s=sc.name, l=r[1])
    if sc.shift == "guide" and fm.base_holes == "tap":
        # first the scheme with through holes in the base (Ivan, 47 GHz: «c'è l'opzione fori passanti»), then a
        # smaller thread in the base (Ivan, 47 GHz: «offri M2»); the user chooses
        from .mounting import SCHEMES
        round_ = getattr(fm.flange, "shape", "") == "round"
        alt = T("scegli lo schema «{n}»: fori passanti nella base del feed, viti nella flangia della guida").format(
            n=T(SCHEMES["round_feed_side" if round_ else "feed_side"][0]))
        wg = getattr(fm.flange, "wg", "")
        for th in F.base_thread_options(wg, None, sysu) if wg else []:
            if F.SCREWS[th][0] < F.SCREWS[sc.name][0]:
                r = F.base_tap_screw_length(th, G, T_pl, tb, sysu)
                if r and not r[3]:
                    return alt + T("; oppure il filetto {th} per i fori della base (opzioni avanzate): vanno bene le viti "
                                   "{th} × {l} senza cambiare spessori").format(th=th, l=r[1])
        if alt_only:
            return alt
        pre = alt + "; " + T("oppure") + " "
    else:
        pre = ""
    fn = {"guide": (lambda g: F.guide_screw_length(sc.name, g, T_pl, 0.0, sysu)) if fm.base_holes != "tap"
          else (lambda g: F.base_tap_screw_length(sc.name, g, T_pl, tb, sysu)),
          "feed": lambda g: F.feed_side_screw_length(sc.name, max(tb - max((h.cb_depth for h in fm.feed_holes), default=0.0), 0.0),
                                                     T_pl, g, sysu)}[sc.shift]
    for k in range(1, 61):                         # nearest flange thickness (0.1 mm steps) with a commercial length
        for g in (G - 0.1 * k, G + 0.1 * k):
            r = fn(g) if g > 1.0 else None
            if r:
                return pre + T("misura la flangia della tua guida e scrivila nelle opzioni avanzate: con {g} va bene la vite "
                         "{s} × {l}; altrimenti cambia lo spessore della base").format(g=L(g, 1), s=sc.name, l=r[1])
    return pre + T("cambia lo spessore della base o della piastrina, o misura la flangia della guida")


def _engage(it: Item, T, L, s: str, eng: float, d: float, where: str) -> None:
    if eng < ENGAGE_MIN * d - 1e-6:
        it.add("fail", T("viti {s}: solo {e} di filetto {w} (meno di 0.6 × d = {m}): il filetto si spana").format(
            s=s, e=L(eng, 1), w=where, m=L(ENGAGE_MIN * d, 1)),
               T("aumenta lo spessore del pezzo filettato o usa una vite più lunga"))
    elif eng < ENGAGE_OK * d - 1e-6:
        it.add("warn", T("viti {s}: filetto corto {w}, {e} (meno di 1 × d = {m})").format(
            s=s, e=L(eng, 1), w=where, m=L(d, 1)),
            T("serra con moderazione; se puoi, aumenta lo spessore del pezzo filettato o usa una vite più lunga"))


def verdict(items: list[Item]) -> str:
    """"ok" (ready for production), "warn" (can be made, look at the notes), "fail" (not ready)."""
    st = {i.status for i in items}
    return "fail" if "fail" in st else "warn" if "warn" in st else "ok"
