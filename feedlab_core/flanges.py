"""Standard waveguide flange hole patterns and the bolted stack WR component | λ/4 plate | feed.

Hole patterns are Flann's "standard" flanges (Flann Microwave, *Waveguide and Flange Data*, pages
"Standard flange data"; MIL-DTL-3922/67C for the round doweled flanges). All dimensions in mm, waveguide
broad wall along x, narrow wall along y (vertical polarisation: E field along y).

Assembly (as in IZ0JNY's 24 GHz W2IMU feed, iz0jny.it):
  * the WR component is screwed into the PLATE: the standard flange pattern is tapped in the plate;
  * the plate is screwed to the FEED with 4 screws on the axes, heads sunk in counterbores on the WR side,
    so the face that mates with the waveguide stays flat; the feed flange has the 4 tapped holes;
  * round MIL flanges (UG-383/385/387, from 47 GHz, IZ0JNY): NO plate→feed screws. The plate is a thin
    disc as large as the flange that simply sits on the feed base; the waveguide's 4-40 screws pass through
    clearance holes in the plate and are screwed into the feed base, where the standard pattern is tapped.
    The flange's dowel holes go through the plate and into the base and align the whole stack.
    Square flanges have no dowels.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

SOURCE = "Flann Microwave, Waveguide and Flange Data (standard flanges); MIL-DTL-3922/67C"


@dataclass(frozen=True)
class Flange:
    wg: str
    name: str
    shape: str                    # "square" | "round"
    A: float                      # square side or round diameter
    E: float = 0.0                # square: half spacing along y (narrow wall)
    F: float = 0.0                # square: half spacing along x (broad wall)
    pcd: float = 0.0              # round: pitch circle diameter
    hole: float = 0.0             # published clearance diameter of the screw holes
    imperial: str = ""            # screw of the standard
    note: str = ""
    boss: float = 0.0             # round MIL flanges: Ø of the raised contact boss of the face (the plate's centring
                                  # step, Ivan 2026-12-06): Mi-Wave catalogue, Appendix B, column P (±0.13 mm):
                                  # UG-383/U 0.500" (12.70), UG-385/387/U 0.375" (9.53); IEEE 1785.2 (WR-4, WR-3) is
                                  # made to mate with UG-387, so the same 9.53


FLANGES = {f.wg: f for f in [
    Flange("WR-90", "UBR 100", "square", 41.40, E=16.26, F=15.49, hole=4.255, imperial="8-32 UNC"),
    Flange("WR-75", "UBR 120", "square", 38.30, E=14.25, F=13.21, hole=4.085, imperial="6-32 UNC"),
    Flange("WR-62", "UBR 140", "square", 33.30, E=12.14, F=12.63, hole=4.085, imperial="6-32 UNC"),
    Flange("WR-51", "UBR 180", "square", 30.10, E=11.25, F=10.29, hole=4.085, imperial="6-32 UNC"),
    Flange("WR-42", "UBR 220 (UG-595/U)", "square", 22.41, E=8.51, F=8.13, hole=3.07, imperial="4-40 UNC"),
    Flange("WR-34", "UBR 260", "square", 22.10, E=7.90, F=7.50, hole=3.07, imperial="4-40 UNC"),
    # Flann "Waveguide and Flange Data" (12/2025): A 19.05, E 6.73, F 6.35, 4 × Ø2.98; Mi-Wave: 4-40 screws
    Flange("WR-28", "UG-599/U", "square", 19.05, E=6.73, F=6.35, hole=2.98, imperial="4-40 UNC"),
    Flange("WR-22", "UG-383/U", "round", 28.55, pcd=23.81, imperial="4-40 UNC", boss=12.70),
    Flange("WR-19", "UG-383/U mod.", "round", 28.55, pcd=23.81, imperial="4-40 UNC", boss=12.70),
    Flange("WR-15", "UG-385/U", "round", 19.05, pcd=14.29, imperial="4-40 UNC", boss=9.53),
    Flange("WR-12", "UG-387/U", "round", 19.05, pcd=14.29, imperial="4-40 UNC", boss=9.53),
    Flange("WR-10", "UG-387/U mod.", "round", 19.05, pcd=14.29, imperial="4-40 UNC", boss=9.53),
    Flange("WR-8", "UG-387/U mod.", "round", 19.05, pcd=14.29, imperial="4-40 UNC", boss=9.53),
    Flange("WR-6", "UG-387/U mod.", "round", 19.05, pcd=14.29, imperial="4-40 UNC", boss=9.53),
    Flange("WR-5", "UG-387/U mod.", "round", 19.05, pcd=14.29, imperial="4-40 UNC", boss=9.53),
    Flange("WR-4", "UG-387/U mod.", "round", 19.05, pcd=14.29, imperial="4-40 UNC", boss=9.53),
    Flange("WR-3", "UG-387/U mod.", "round", 19.05, pcd=14.29, imperial="4-40 UNC", boss=9.53),
]}

# screws: major diameter, tap drill, clearance drill (normal fit)
SCREWS = {
    "M2": (2.0, 1.6, 2.4), "2-56 UNC": (2.184, 1.78, 2.6),
    "M2.5": (2.5, 2.05, 2.8), "3-48 UNC": (2.515, 1.99, 2.9), "M3": (3.0, 2.5, 3.2), "M4": (4.0, 3.3, 4.3),
    "4-40 UNC": (2.845, 2.26, 3.0), "6-32 UNC": (3.505, 2.70, 3.7), "8-32 UNC": (4.166, 3.45, 4.3),
}
PITCH = {"M2": 0.4, "M2.5": 0.45, "M3": 0.5, "M4": 0.7, "2-56 UNC": 25.4 / 56, "3-48 UNC": 25.4 / 48,
         "4-40 UNC": 25.4 / 40, "6-32 UNC": 25.4 / 32, "8-32 UNC": 25.4 / 32}

# ---- screws holding the λ/4 plate on the feed (user's choice, IZ0JNY) ----
PLATE_SCREWS_10GHZ = ["M3", "M4"]              # 10 GHz band
PLATE_SCREWS_HIGH = ["M2.5", "M2"]             # 24 GHz and up (first = default); M3 is too big on WR-42
TEN_GHZ_MAX = 15.0                             # below this the 10 GHz choices apply
CBORE_MAX_FRACTION = 0.70                       # plate → feed counterbore reaching this share of the plate: warn
                                                # (40 % in the first 1.1.0 build; Ivan 2026-12-05: «lamatura 70%», his own
                                                # 24 GHz plate, M2.5 Ø5.5 × 2.5 in 3.59 mm = 69.6 %, works)
CBORE_MIN_LEFT_24 = 1.0                         # at 24 GHz: warn when less than this is left under the head (Ivan,
                                                # 2026-12-05: «sotto 1 mm per i 24 GHz, sono feed molto leggeri»)


def is_24ghz(f_ghz: float | None) -> bool:
    return f_ghz is not None and 18.0 <= f_ghz < 30.0


def cbore_too_deep(depth: float, plate_t: float, f_ghz: float | None) -> bool:
    """Plate → feed counterbore worth a yellow warning: at 24 GHz less than 1 mm left under the head, elsewhere
    a counterbore reaching 70 % of the plate."""
    if is_24ghz(f_ghz):
        return plate_t - depth < CBORE_MIN_LEFT_24 - 1e-9
    return depth >= CBORE_MAX_FRACTION * plate_t - 1e-9
SCREW_FACTOR = 2.0                             # screw length = 2 × plate thickness, commercial (IZ0JNY)
# imperial equivalents (nearest UNC size): M2→#2-56 (Ø2.18), M2.5→#3-48 (Ø2.51, less common than 4-40),
# M3→#4-40 (Ø2.84), M4→#8-32 (Ø4.17)
UNC_FOR_METRIC = {"M2": "2-56 UNC", "M2.5": "3-48 UNC", "M3": "4-40 UNC", "M4": "8-32 UNC"}
# commercial lengths: metric (ISO 4762) and inch (ASME B18.3) socket head cap screws
LENGTHS_MM = [10, 12, 14, 16, 18, 20, 25]
LENGTHS_IN = [(3 / 8, '3/8"'), (1 / 2, '1/2"'), (5 / 8, '5/8"'), (3 / 4, '3/4"'), (7 / 8, '7/8"'), (1.0, '1"')]


def plate_screw_options(f_ghz: float | None) -> list[str]:
    """Metric sizes offered for the plate → feed screws at this frequency (first = default)."""
    return PLATE_SCREWS_10GHZ if f_ghz is not None and f_ghz < TEN_GHZ_MAX else PLATE_SCREWS_HIGH


def plate_screw_name(metric: str, system: str) -> str:
    return UNC_FOR_METRIC[metric] if system == "imperial" else metric


def screw_length(plate_t: float, system: str = "metric") -> tuple[float, str]:
    """Plate → feed screw length: SCREW_FACTOR × plate thickness rounded to the nearest commercial length
    (10, 12, 14, 16, 18, 20, 25 mm; inch screws 3/8 … 1 inch). Returns (mm, label)."""
    target = SCREW_FACTOR * plate_t
    if system == "imperial":
        v, lab = min(LENGTHS_IN, key=lambda x: (abs(x[0] * 25.4 - target), -x[0]))
        return v * 25.4, lab
    v = min(LENGTHS_MM, key=lambda x: (abs(x - target), -x))
    return float(v), f"{v} mm"
# commercial lengths of the short socket head cap screws (ISO 4762 / ASME B18.3) for the waveguide screws
GUIDE_LENGTHS_MM = [4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 25, 30, 35, 40]
GUIDE_LENGTHS_IN = [(1 / 8, '1/8"'), (3 / 16, '3/16"'), (1 / 4, '1/4"'), (5 / 16, '5/16"'), (3 / 8, '3/8"'),
                    (7 / 16, '7/16"'), (1 / 2, '1/2"'), (5 / 8, '5/8"'), (3 / 4, '3/4"'), (7 / 8, '7/8"'),
                    (1.0, '1"'), (1.25, '1-1/4"'), (1.5, '1-1/2"')]


def pick_length(screw: str, grip: float, thread_min: float, thread_max: float,
                system: str = "metric") -> tuple[float, str, float, float] | None:
    """Longest commercial socket-head length L with grip + thread_min ≤ L ≤ grip + thread_max (grip = material
    under the head that the screw only crosses). Returns (mm, label, thread length, washer thickness under the
    head, 0 = none) or None."""
    opts = ([(v * 25.4, lab) for v, lab in GUIDE_LENGTHS_IN] if system == "imperial" or "UNC" in screw
            else [(float(v), f"{v} mm") for v in GUIDE_LENGTHS_MM])
    # the nearest commercial length that does not bottom out: the longest one within grip + thread_max; a much
    # shorter thread than thread_min (less than 60 % of it) is no solution
    lo = min(thread_min, thread_max) * 0.6
    for w in (0.0, WASHER_T.get(screw, 0.5), 2 * WASHER_T.get(screw, 0.5)):
        # no exact length: the next longer screw with one flat washer under the head (two at most), as for the
        # screws threaded in the plate (10 GHz UNC, feed side: 8-32 × 5/8" + #8 washer 0.81 mm)
        fit = [o for o in opts if o[0] - w <= grip + thread_max + 1e-9]
        if fit and fit[-1][0] - w - grip >= lo - 1e-9:
            L, lab = fit[-1]
            return L, lab, round(L - w - grip, 1), w
    return None


def feed_side_screw_length(screw: str, base_grip: float, plate_t: float, flange_t: float,
                           system: str = "metric"):
    """Screws from the feed side: base under the head + plate, thread in the waveguide flange (blind, ≤ flange − 0.5)."""
    d = SCREWS[screw][0]
    return pick_length(screw, base_grip + plate_t, min(max(1.5 * d, 3.0), flange_t - 0.5), flange_t - 0.5, system)


def base_tap_screw_length(screw: str, flange_t: float, plate_t: float, base_t: float, system: str = "metric"):
    """Waveguide screws threaded through the feed base: flange + plate, thread in the base (tip ≤ base face)."""
    d = SCREWS[screw][0]
    return pick_length(screw, flange_t + plate_t, min(max(1.5 * d, 3.0), base_t - 0.3), base_t - 0.3, system)


def guide_screw_length(screw: str, flange_t: float, plate_t: float, room_after: float = 0.0,
                       system: str = "metric") -> tuple[float, str, float, float] | None:
    """Waveguide screws threaded into the plate (blind: the tip must not reach the feed base, `room_after` mm of
    relief hole beyond the plate allowed). The longest commercial length whose tip stays 0.5 mm inside the plate
    (or the relief), with at least 60 % of 1.5 × d of thread. Returns (mm, label, thread in the plate, washer
    thickness under the head, 0 = none) or None when no commercial length fits, not even with a washer."""
    d = SCREWS[screw][0]
    # as pick_length: a thread down to 60 % of the wanted 1.5 × d is still a solution (WR-90, 8-32 × 1/2" in a
    # 9 mm plate: 6 mm of thread = 1.4 × d, refused before), the longest length is always preferred
    lo = flange_t + 0.6 * min(max(1.5 * d, 3.0), plate_t - 0.5)
    hi = flange_t + plate_t + room_after - 0.5
    opts = ([(v * 25.4, lab) for v, lab in GUIDE_LENGTHS_IN] if system == "imperial" or "UNC" in screw
            else [(float(v), f"{v} mm") for v in GUIDE_LENGTHS_MM])
    fit = [o for o in opts if lo - 1e-9 <= o[0] <= hi + 1e-9]
    w = 0.0
    if not fit:
        # no exact length: the next longer screw with one flat washer under the head (ISO 7089 / SAE), as done
        # at the bench (WR-42, 4.6 mm flange, 3.6 mm plate: 4-40 × 5/16" + #4 washer 0.81 mm)
        for w in (WASHER_T.get(screw, 0.5), 2 * WASHER_T.get(screw, 0.5)):     # one washer, else two
            fit = [o for o in opts if lo - 1e-9 <= o[0] - w <= hi + 1e-9]
            if fit:
                break
        if not fit:
            return None
    L, lab = fit[-1]
    return L, lab, round(min(L - w - flange_t, plate_t), 1), w


# flat washers: outer diameter, ISO 7089 (metric) and SAE narrow (#2 … #8), mm (drawn in the 3D detail, 1.1.0)
WASHER_OD = {"M2": 5.0, "M2.5": 6.0, "M3": 7.0, "M4": 9.0, "2-56 UNC": 6.4, "3-48 UNC": 7.1, "4-40 UNC": 7.9,
             "6-32 UNC": 9.5, "8-32 UNC": 11.1}
# flat washers: ISO 7089 (metric) and SAE narrow (#2 … #8) thickness, mm
WASHER_T = {"M2": 0.3, "M2.5": 0.5, "M3": 0.5, "M4": 0.8, "2-56 UNC": 0.5, "3-48 UNC": 0.81, "4-40 UNC": 0.81,
            "6-32 UNC": 0.81, "8-32 UNC": 0.81}


# counterbores for the plate → feed screws: socket head cap screws ISO 4762 / ASME B18.3 (head Ø, height)
# → counterbore Ø, depth. M2.5: Ø5.5 × 2.5 as in IZ0JNY's WR-42 plate. Check against the screws you buy.
HEADS = {"M2": (3.8, 2.0), "M2.5": (4.5, 2.5), "M3": (5.5, 3.0), "M4": (7.0, 4.0), "2-56 UNC": (3.56, 2.18),
         "3-48 UNC": (4.09, 2.51), "4-40 UNC": (4.65, 2.84), "6-32 UNC": (5.46, 3.51), "8-32 UNC": (6.86, 4.17)}
CBORE = {"M2": (4.4, 2.1), "M2.5": (5.5, 2.5), "M3": (6.5, 3.1), "M4": (8.0, 4.4),
         # UNC: standard inch counterbores for socket head cap screws (Ø × depth, fractions of an inch; Ivan 2026-12-03)
         "2-56 UNC": (4.763, 2.381), "3-48 UNC": (5.556, 2.778), "4-40 UNC": (5.556, 3.175),
         "6-32 UNC": (7.144, 3.969), "8-32 UNC": (7.938, 4.763)}
# plate → feed screws: Phillips FLAT (countersunk) head, flush in the plate (IZ0JNY, 0.4.19).
# ISO 7046-1 (90°): head Ø dk, height k; UNC flat head 82° (ASME B18.6.3). Countersink Ø = dk + 0.2 mm.
CSK = {"M2": (3.8, 1.2, 90), "M2.5": (4.7, 1.5, 90), "M3": (5.5, 1.65, 90), "M4": (8.4, 2.7, 90),
       "2-56 UNC": (4.37, 1.3, 82), "3-48 UNC": (5.05, 1.5, 82), "4-40 UNC": (5.72, 1.7, 82), "8-32 UNC": (8.43, 2.5, 82)}
# plate → feed screws with a Phillips PAN head (ISO 7045 / ASME B18.6.3): head Ø, height; in a counterbore
# Ø + 0.4 × height + 0.1 (Ivan, 2026-12-03: M2 Phillips on the thin 24 GHz plates, M2.5 still selectable)
PAN = {"M2": (4.0, 1.6), "M2.5": (5.0, 2.0), "M3": (5.6, 2.4), "M4": (8.0, 3.1), "2-56 UNC": (4.24, 1.57),
       "3-48 UNC": (4.83, 1.80), "4-40 UNC": (5.38, 1.98), "6-32 UNC": (6.4, 2.3), "8-32 UNC": (8.0, 2.8)}


def pan_cbore(screw: str) -> tuple[float, float]:
    dk, k = PAN[screw]
    return round(dk + 0.4, 1), round(k + 0.1, 1)


METRIC_FOR = {"4-40 UNC": "M3", "6-32 UNC": "M3", "8-32 UNC": "M4"}
METRIC_MIN_CLEAR = 0.05       # a metric screw must be at least this much thinner than the flange hole, else M2.5   # passes the standard's clearance holes (M3 on UG-595 as IZ0JNY)
DOWEL_HOLE_ROUND = 1.65          # MIL round flanges, for Ø1.549/1.562 pins
# the two pins of a MIL round flange stick out of its face by about 0.100" (2.54 mm; pins 1.56 × 7.92 mm pressed into
# the flange): they cross the λ/4 plate and enter the feed base only by what is left (Ivan, 2026-12-04: «the
# alignment pins are MUCH shorter» than the ones drawn through plate and base)
DOWEL_PROTRUSION_ROUND = 2.54
DOWEL_PIN_SQUARE = 2.0           # alignment pins added by FeedLab on square flanges (Ø2 m6, holes Ø2 H7)


def hole_role(h) -> str:
    """'flange' (holes of the waveguide flange), 'plate' (plate → feed fixing), 'pin' (alignment)."""
    c = h.callout or ""
    return "plate" if c.startswith("FISSAGGIO") else "pin" if (c.startswith("PIN") or h.kind in ("dowel", "pin")) else "flange"


ROLE_COLOR = {"flange": "k", "plate": "m", "pin": "#6c757d"}     # pins: grey (never green, Ivan)
ROLE_LEGEND = {"flange": "nero = fori della flangia della guida", "plate": "magenta = fissaggio piastrina → base del feed",
               "pin": "grigio = pin di allineamento"}


def role_legend(holes, tr=lambda x: x) -> str:
    """Legend of the hole colours actually present in the view (translated with `tr`)."""
    roles = [r for r in ("flange", "plate", "pin") if any(hole_role(h) == r for h in holes)]
    return " · ".join(tr(ROLE_LEGEND[r]) for r in roles)


@dataclass
class Hole:
    x: float
    y: float
    dia: float                   # drilled diameter in the part
    kind: str                    # "tap" | "dowel" (guide pins) | "pin" (plate–feed pins) | "cbore" (counterbored)
    callout: str                 # text for the drawing
    depth: float | None = None   # None = through
    cb_dia: float = 0.0          # counterbore (kind "cbore")
    cb_depth: float = 0.0


@dataclass
class Mount:
    flange: Flange
    screw: str
    polarization: str            # "V" | "H" (H rotates the pattern 90°)
    plate_holes: list = field(default_factory=list)
    feed_holes: list = field(default_factory=list)
    engagement: float = 0.0      # thread length in the feed flange
    pin_protrusion: float = 0.0  # MIL round flanges: how far the alignment pins stick out of the flange face
    warnings: list = field(default_factory=list)
    plate_screw: str = ""        # screws holding the plate on the feed (heads in counterbores, WR side)
    screw_len: float = 0.0       # their length (mm), 0 = not set (plate thickness unknown)
    screw_len_label: str = ""
    tap_depth: float = 0.0       # threaded depth in the feed flange
    screw_in: float = 0.0        # length of screw inside the feed (screw length − grip in the plate)
    stack: bool = False          # round MIL flange: guide screws through the plate into the feed, no plate screws
    keep_min: tuple | None = None   # feed base size of the full drilling, kept when the base is left solid
    feed_cbore: bool = False     # through holes in the base: screws from the feed side (head in a counterbore or on the base)
    base_holes: str = "flange"   # "flange" | "clear" | "tap" | "none" (see mount)
    thread: str = ""             # thread of the base holes (base_holes "tap")
    guide_in: float = 0.0        # length of the flange screw inside / through the feed base
    plate_head: str = ""         # plate→feed screws: "allen" (counterbore) | "flat" (countersink) | "pan" (Phillips pan head, counterbore)
    plate_grip_cut: float = 0.0  # depth of their counterbore (the grip is the plate under the head)

    @property
    def plate_radius(self) -> float:
        return max((math.hypot(h.x, h.y) + max(h.dia, h.cb_dia) / 2 for h in self.plate_holes), default=0.0)

    def plate_body_min(self) -> float:
        """The plate keeps its λ/4 thickness (flush countersunk screws): nothing to add."""
        return 0.0

    @property
    def radius(self) -> float:
        """Outermost hole edge from the axis (feed flange must cover it with margin)."""
        return max((math.hypot(h.x, h.y) + max(h.dia, h.cb_dia) / 2 for h in self.feed_holes), default=0.0)

    def feed_flange_min(self) -> tuple[float, float]:
        """(diameter, thickness) the feed base needs for these holes."""
        if self.keep_min:                         # base left solid: as large as with its holes, to drill them later
            return self.keep_min
        d_major = SCREWS[self.thread or self.screw][0]
        guide = [h for h in self.feed_holes if h.kind in ("tap", "cbore_back") and h.depth is None]
        r_need = max((math.hypot(h.x, h.y) + max(h.dia, h.cb_dia) / 2 for h in self.feed_holes), default=0.0)
        t_need = 2.5                              # Ivan, 2026-12-04: the automatic base starts from 2.5 mm
        if self.feed_cbore:                       # through holes: counterbore + 1.5 mm seat, or head on the base
            cb = max((h.cb_depth for h in guide if h.kind == "cbore_back"), default=0.0)
            if not cb:
                head = HEADS.get(self.screw, (2 * d_major, 0))[0] / 2
                r_need = max(r_need, max(math.hypot(h.x, h.y) for h in guide) + head)
            t_need = max(t_need, cb + 1.5)
        elif self.base_holes == "tap":            # threaded through: the thread engagement is the base
            t_need = max(t_need, self.guide_in)
        pin_d = max((h.depth or 0.0 for h in self.feed_holes if h.kind in ("dowel", "pin")), default=0.0)
        if pin_d:                                 # blind dowel holes: 0.8 mm of metal under them
            t_need = max(t_need, pin_d + 0.8)
        if self.plate_screw:                      # blind tapped holes of the plate→feed screws
            drill = max((h.depth or 0.0 for h in self.feed_holes if h.kind == "tap" and h.depth), default=0.0)
            t_need = max(t_need, self.engagement + 1.0, drill + 0.8)
        return 2 * (r_need + max(1.5, 0.75 * d_major)), t_need


# inch drills (Ivan, 2026-12-03: with UNC screws every hole is a standard inch drill): number drills #1…#60 and
# fractions in 1/64"; tap drills for 75 % thread (Machinery's Handbook)
NUMBER_DRILLS = {1: .2280, 2: .2210, 3: .2130, 4: .2090, 5: .2055, 6: .2040, 7: .2010, 8: .1990, 9: .1960, 10: .1935,
                 11: .1910, 12: .1890, 13: .1850, 14: .1820, 15: .1800, 16: .1770, 17: .1730, 18: .1695, 19: .1660,
                 20: .1610, 21: .1590, 22: .1570, 23: .1540, 24: .1520, 25: .1495, 26: .1470, 27: .1440, 28: .1405,
                 29: .1360, 30: .1285, 31: .1200, 32: .1160, 33: .1130, 34: .1110, 35: .1100, 36: .1065, 37: .1040,
                 38: .1015, 39: .0995, 40: .0980, 41: .0960, 42: .0935, 43: .0890, 44: .0860, 45: .0820, 46: .0810,
                 47: .0785, 48: .0760, 49: .0730, 50: .0700, 51: .0670, 52: .0635, 53: .0595, 54: .0550, 55: .0520,
                 56: .0465, 57: .0430, 58: .0420, 59: .0410, 60: .0400}
TAP_DRILL_IN = {"2-56 UNC": "#50", "3-48 UNC": "#47", "4-40 UNC": "#43", "6-32 UNC": "#36", "8-32 UNC": "#29"}


def _frac(n64: int) -> str:
    g = math.gcd(n64, 64)
    return f'{n64 // g}/{64 // g}"'


def _inch_drills() -> list[tuple[str, float]]:
    out = [(f"#{k}", v) for k, v in NUMBER_DRILLS.items()] + [(_frac(k), k / 64) for k in range(1, 33)]
    return sorted(out, key=lambda x: x[1])


def inch_drill(d_mm: float, name: str | None = None) -> tuple[str, float, float]:
    """Standard inch drill: the named one, or the smallest one not smaller than d_mm (0.01 mm tolerance).
    Returns (name, inch, mm)."""
    drills = _inch_drills()
    if name:
        v = dict(drills)[name]
        return name, v, round(v * 25.4, 3)
    for n, v in drills:
        if v * 25.4 >= d_mm - 0.01:
            return n, v, round(v * 25.4, 3)
    n, v = drills[-1]
    return n, v, round(v * 25.4, 3)


def clear_drill_in(d_mm: float, wg: str | None = None) -> tuple[str, float, float]:
    """Inch drill for a through hole of d_mm; the flange's own hole (rounded up to 0.1 mm by flange_hole) snaps from
    its standard value (Ø3.05 → #31 0.120")."""
    if wg and abs(d_mm - flange_hole(wg)) < 1e-6:
        d_mm = FLANGES[wg].hole or MIL_HOLE
    return inch_drill(d_mm)


def _to_inch_drills(m: "Mount", wg: str) -> None:
    """UNC screws: every through hole becomes the next standard inch drill, every tapped hole the standard tap drill
    of its thread; the callouts name the drill («punta #43 = 0.089"»). Dowel holes stay as they are (H7 reamed)."""
    import re

    def _cb(mo):           # counterbore/countersink Ø with the inch value, 2 decimals («Ø5.556 prof. 2.778» before)
        d = float(mo.group(2))
        out = f'{mo.group(1)}Ø{d:.2f} ({d / 25.4:.3f}")'
        return out + (f" prof. {float(mo.group(4)):.2f}" if mo.group(3) else "")

    for h in m.plate_holes + m.feed_holes:
        h.callout = re.sub(r'(lamatura |svasatura \d+° )Ø(\d+(?:\.\d+)?)(?![\d."]| \()( prof\. (\d+(?:\.\d+)?))?', _cb,
                           h.callout)
        if h.kind == "tap":
            th = next((t for t in TAP_DRILL_IN if t in h.callout), None)
            if th is None:
                continue
            n, v, mm = inch_drill(0, TAP_DRILL_IN[th])
            h.callout = re.sub(r"preforo Ø[0-9.]+", f'preforo Ø{mm:.2f} = punta {n}, {v:.3f}"', h.callout)
            h.dia = mm
        elif h.kind in ("clear", "cbore", "cbore_back", "csk"):
            n, v, mm = clear_drill_in(h.dia, wg)
            old = h.dia
            h.dia = mm
            h.callout = re.sub(r"Ø%s passante" % re.escape(f"{old:g}"), f'Ø{mm:.2f} passante (punta {n}, {v:.3f}")',
                               h.callout, count=1)
        elif h.kind in ("dowel", "pin") and '"' not in h.callout:
            # reamed pin holes keep their size, but with UNC screws they show the inch value too (Ivan's rule:
            # both units on holes and screws; the drilling table had «Ø1.65 prof. 3» only, check 1.0.4)
            h.callout = re.sub(r"Ø%s(?![\d.])" % re.escape(f"{h.dia:g}"), f'Ø{h.dia:g} ({h.dia / 25.4:.3f}")',
                               h.callout, count=1)


def screw_for(wg: str, system: str = "metric") -> str:
    """Thread in the plate for the waveguide's screws: the UNC screw of the standard (the default in the app), or
    its metric replacement. Round MIL flanges (4-40 in Ø3.05 holes) take M2.5: M3 would have only 0.05 mm of
    clearance in the standard holes, and the hole pattern and diameters of the flange never change. Same rule
    for every flange: the metric equivalent of the UNC screw (4-40 → M3, 6-32 → M3, 8-32 → M4), or M2.5 when the
    standard hole leaves it less than 0.05 mm (round MIL Ø3.05, UG-599 Ø2.98)."""
    fl = FLANGES[wg]
    if system == "imperial":
        return fl.imperial
    m = METRIC_FOR[fl.imperial]
    return m if _passes(m, wg) else "M2.5"


def _passes(screw: str, wg: str) -> bool:
    """True when the screw passes the standard holes of the flange with more than METRIC_MIN_CLEAR of play."""
    return (FLANGES[wg].hole or MIL_HOLE) > SCREWS[screw][0] + METRIC_MIN_CLEAR + 1e-9


def _rot(x, y, pol):
    return (x, y) if pol == "V" else (-y, x)


PIN_FROM_GHZ = 47.0             # alignment pins plate ↔ feed from 47 GHz up (IZ0JNY)


# feed-base holes at the positions of the waveguide flange (IZ0JNY, 0.4.19)
BASE_HOLE_MODES = ("flange", "clear", "tap", "none")
# through holes "maggiorati": medium-fit clearance (ISO 273 / ASME B18.2.8) for the flange screw
CLEAR_MEDIUM = {"M2": 2.4, "M2.5": 2.9, "M3": 3.4, "M4": 4.5, "2-56 UNC": 2.6, "3-48 UNC": 2.9, "4-40 UNC": 3.4,
                "6-32 UNC": 3.9, "8-32 UNC": 4.5}
BASE_THREADS_10GHZ = ["M4", "M3"]
BASE_THREADS_HIGH = ["M3", "M2.5", "M2"]
MIL_HOLE = 3.05                  # clearance holes of the round MIL flanges (4-40, Ø0.120")


def flange_hole(wg: str) -> float:
    """Through-hole diameter of the standard flange, rounded UP to the tenth of a millimetre
    (3.07 → 3.1, 4.255 → 4.3, 4.085 → 4.1, MIL 3.05 → 3.1)."""
    fl = FLANGES[wg]
    return math.ceil((fl.hole or MIL_HOLE) * 10 - 1e-6) / 10


def max_hole_dia(wg: str, feed_input_diam: float = 0.0, edge: float = 1.0) -> float:
    """Largest through hole at the flange positions that keeps `edge` mm of metal to the nearest edge:
    outline of the plate/base (flange size), the circular guide and the neighbouring holes."""
    fl = FLANGES[wg]
    if fl.shape == "square":
        to_out = min(fl.A / 2 - fl.F, fl.A / 2 - fl.E)
        r = math.hypot(fl.E, fl.F)
        neighbour = 2 * min(fl.E, fl.F)
    else:
        to_out = fl.A / 2 - fl.pcd / 2
        r = fl.pcd / 2
        neighbour = 2 * r * math.sin(math.pi / 8)        # dowel hole at 45°
    lim = [to_out - edge, neighbour / 2 - edge]
    if feed_input_diam:
        lim.append(r - feed_input_diam / 2 - edge)
    # never below the standard flange hole (the round MIL flanges leave only ~0.8 mm outside it)
    return max(math.floor(2 * max(min(lim), 0.5) * 10) / 10, flange_hole(wg))


def clear_hole(wg: str, system: str = "metric") -> float:
    """Proposed diameter of the enlarged through holes (medium clearance of the flange screw)."""
    return round(min(max(CLEAR_MEDIUM.get(screw_for(wg, system), flange_hole(wg) + 0.3), flange_hole(wg) + 0.2),
                     max_hole_dia(wg)), 2)


def base_thread_options(wg: str, f_ghz: float | None, system: str = "metric") -> list[str]:
    """Threads offered for the feed-base holes: 10 GHz M4/M3, 24 GHz M3/M2.5/M2 (or the UNC equivalents);
    round MIL flanges: 4-40 UNC, or M2.5 with metric screws (the flange holes stay the standard Ø3.05 mm).
    The flange's own UNC screw (4-40, 6-32, 8-32) is always in the list."""
    if FLANGES[wg].shape == "round":
        # the standard screw first; smaller threads also pass the Ø3.05 flange holes (Ivan, 2026-12-03: M2 too)
        small = ["3-48 UNC", "2-56 UNC"] if system == "imperial" else ["M2"]
        std = screw_for(wg, system)
        opts = [std] + [x for x in small if x != std and SCREWS[x][0] < SCREWS[std][0]]
    else:
        met = BASE_THREADS_10GHZ if f_ghz is not None and f_ghz < TEN_GHZ_MAX else BASE_THREADS_HIGH
        opts = [s for s in (plate_screw_name(x, system) for x in met) if _passes(s, wg)]   # through the flange holes
    # the flange's own UNC screw is always offered (Ivan, 2026-12-11: WR-22/UG-383 with metric screws offered only
    # M2.5/M2, no 4-40): the first choice with inch screws, the last one with metric screws
    std_unc = FLANGES[wg].imperial
    if std_unc not in opts:
        opts = [std_unc] + opts if system == "imperial" else opts + [std_unc]
    return opts


def mount(wg: str, system: str = "metric", polarization: str = "V", feed_input_diam: float = 0.0,
          f_ghz: float | None = None, plate_screw: str | None = None, plate_t: float | None = None,
          base_holes: str = "flange", hole_dia: float | None = None, thread: str | None = None,
          cbore: bool = False, cb_depth: float | None = None, cb_dia: float | None = None,
          pins: bool = True, plate_head: str = "allen", plate_tap: bool = False,
          plate_hole_dia: float | None = None, plate_cb_dia: float | None = None,
          plate_cb_depth: float | None = None, guide_screw: str | None = None, drill: str = "both",
          screw_clear_diam: float | None = None) -> Mount:
    """Holes of the plate and of the feed base for waveguide `wg`.

    The 4 holes of the standard flange are reproduced, at the same positions, in the plate and in the feed base:
      base_holes "flange": through, same diameter as the flange holes;
                 "clear":  through, enlarged (hole_dia, proposed = medium clearance) — also in the plate: the feed
                           is screwed onto the external waveguide (relay, LNA) with screws from the feed side;
                 "tap":    threaded through in the base (thread; 10 GHz M4/M3, 24 GHz M3/M2.5/M2, UNC equivalents),
                           the plate keeps the flange-size holes.
                 "none":   no hole in the base at the flange positions (only with plate_tap: the waveguide screws
                           end in the plate). With plate_tap, "flange"/"clear" are plain through holes in the base
                           that only leave room for the tip of the waveguide screws (no screw from the feed side).
      cbore: through holes only — counterbore for the screw head on the horn side of the base.
      plate_screw: square flanges — 4 extra screws plate→feed in the free spots, heads in counterbores of the
                   plate (WR side), blind tapped holes in the feed. None = no plate screws.
      pins: round MIL flanges — the 4 dowel holes of the flange, through the plate and into the base.
      plate_head: plate→feed screws "allen" (socket head in a counterbore), "flat" (Phillips countersunk), "pan" (Phillips pan head) or "auto"
                  (allen, flat when the plate is too thin for the counterbore).
      plate_tap: the flange holes are threaded in the plate (the waveguide screws into the plate).
      plate_hole_dia: diameter of the flange holes in the plate when they are through (default: as the base, or the
                      flange hole); plate_cb_dia / plate_cb_depth: counterbore of the plate→feed screws.
      guide_screw: waveguide screw chosen by the user (metric or UNC, whatever the system; Ivan 2026-12-04), None =
                   the flange's own screw (screw_for). Yellow warnings when it does not pass the flange holes or
                   is smaller than the standard one.
      drill: where the holes are made (Ivan, 2026-12-09: «fori solo sulla piastrina e non sul feed, e viceversa»):
             "both" (plate and feed base), "plate" (the feed base stays solid: you drill it yourself, e.g. at
             assembly), "feed" (the plate stays without holes)."""
    if wg not in FLANGES:
        raise ValueError(f"nessuna flangia standard in tabella per {wg}")
    if base_holes not in BASE_HOLE_MODES:
        raise ValueError(f"fori della base: {base_holes}?")
    fl = FLANGES[wg]
    if base_holes == "none" and not plate_tap:        # the waveguide screws must end somewhere: in the plate
        base_holes = "flange"
    if plate_tap and base_holes != "tap":             # waveguide screwed into the plate: no screw from the feed side
        cbore = False
    std_screw = screw_for(wg, system)                 # the waveguide flange screw
    screw = guide_screw if guide_screw in SCREWS else std_screw
    m = Mount(fl, screw, polarization)
    if screw != std_screw:
        from . import i18n
        hole = fl.hole or MIL_HOLE
        if SCREWS[screw][0] >= hole - 1e-9:
            m.warnings.append(i18n.tr("vite {s} (Ø{d:g} mm) più grossa dei fori Ø{h:g} mm della flangia {wg}: non passa, "
                                      "usa una vite più piccola o allarga i fori della flangia")
                              .format(s=screw, d=SCREWS[screw][0], h=hole, wg=wg))
        elif not _passes(screw, wg):
            m.warnings.append(i18n.tr("vite {s} quasi uguale ai fori Ø{h:g} mm della flangia {wg}: gioco minimo, può "
                                      "non entrare").format(s=screw, h=hole, wg=wg))
        elif SCREWS[screw][0] < SCREWS[std_screw][0] - 1e-9:
            m.warnings.append(i18n.tr("vite {s} più piccola della vite standard {std} della flangia {wg}: più gioco nei "
                                      "fori della flangia, serraggio più debole").format(s=screw, std=std_screw, wg=wg))
    m.stack = True                                    # the flange screws always go through the plate
    m.base_holes = base_holes
    if fl.note:
        m.warnings.append(fl.note)
    if fl.shape == "square":
        screw_xy = [(sx * fl.F, sy * fl.E) for sx in (1, -1) for sy in (1, -1)]
        dowel_xy = []
    else:
        r = fl.pcd / 2
        screw_xy = [(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in (0, 90, 180, 270)]
        dowel_xy = [(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in (45, 135, 225, 315)]
    d_fl = flange_hole(wg)
    if base_holes == "tap":
        opts = base_thread_options(wg, f_ghz, system)
        thread = thread if thread in opts else opts[0]
        m.thread = thread
        if thread != opts[0] and fl.shape == "round" and SCREWS[thread][0] < SCREWS[opts[0]][0]:
            from . import i18n
            m.warnings.append(i18n.tr("filetto {th} più piccolo della vite standard {std} della flangia: usa viti {th} "
                                      "(più gioco nei fori della flangia, serraggio più debole)")
                              .format(th=thread, std=opts[0]))
        d_major, tap, _ = SCREWS[thread]
        d_plate = d_fl
        m.engagement = m.tap_depth = m.guide_in = round(max(1.5 * d_major, 3.0), 1)
    elif base_holes == "none":
        d_hole = d_plate = d_fl
        cb_d = cb_k = 0.0
    else:
        d_max = max_hole_dia(wg, feed_input_diam)
        d_min = round(SCREWS[screw][0] + 0.1, 1)
        d_def = d_fl if base_holes == "flange" else clear_hole(wg, system)
        d_hole = round(min(max(float(hole_dia or d_def), d_min), d_max), 2)
        d_plate = d_hole
        m.feed_cbore = not plate_tap                  # screws from the feed side, through base and plate
        cb_d, cb_k = (CBORE.get(screw, (round(HEADS.get(screw, (d_hole * 1.8, 0))[0] + 0.6, 1), 3.0))
                      if cbore else (0.0, 0.0))
        if cbore and cb_depth:
            cb_k = round(max(0.5, float(cb_depth)), 2)
        if cbore and cb_dia:
            cb_d = round(max(float(cb_dia), d_hole + 0.2), 2)
    if plate_hole_dia:                 # user's plate holes (through): between the screw size and 1 mm from the edge
        d_plate = round(min(max(float(plate_hole_dia), round(SCREWS[screw][0] + 0.1, 1)),
                            max_hole_dia(wg, feed_input_diam)), 2)
    for x, y in screw_xy:
        x, y = _rot(x, y, polarization)
        if plate_tap:
            _, p_tap, _ = SCREWS[screw]
            m.plate_holes.append(Hole(x, y, p_tap, "tap", f"FLANGIA GUIDA: {screw} filettato passante 6H (preforo Ø{p_tap:g})"))
        else:
            m.plate_holes.append(Hole(x, y, d_plate, "clear", f"FLANGIA GUIDA: Ø{d_plate:g} passante"))
        if base_holes == "tap":
            m.feed_holes.append(Hole(x, y, tap, "tap", f"FLANGIA GUIDA: {thread} filettato passante (preforo Ø{tap:g})"))
        elif base_holes == "none":
            pass                                      # the waveguide screws end in the plate
        elif plate_tap:                               # only room for the tip of the waveguide screws
            m.feed_holes.append(Hole(x, y, d_hole, "clear", f"FLANGIA GUIDA: Ø{d_hole:g} passante (sfogo viti della guida)"))
        else:
            m.feed_holes.append(Hole(x, y, d_hole, "cbore_back",
                                     f"FLANGIA GUIDA: Ø{d_hole:g} passante, lamatura Ø{cb_d:g} prof. {cb_k:g} lato tromba"
                                     if cbore else f"FLANGIA GUIDA: Ø{d_hole:g} passante", cb_dia=cb_d, cb_depth=cb_k))
    if pins and dowel_xy:
        into = DOWEL_PROTRUSION_ROUND - float(plate_t or 0.0)      # pin length left past the plate
        d_feed = round(into + 0.5, 1) if into > 0.2 else 0.0       # blind hole with 0.5 mm of room at the bottom
        m.pin_protrusion = DOWEL_PROTRUSION_ROUND
        for x, y in dowel_xy:
            x, y = _rot(x, y, polarization)
            m.plate_holes.append(Hole(x, y, DOWEL_HOLE_ROUND, "dowel", f"PIN ALLINEAMENTO: Ø{DOWEL_HOLE_ROUND:g} passante (pin Ø1.56)"))
            if d_feed:
                m.feed_holes.append(Hole(x, y, DOWEL_HOLE_ROUND, "dowel",
                                         f"PIN ALLINEAMENTO: Ø{DOWEL_HOLE_ROUND:g} prof. {d_feed:g} (pin Ø1.56)", depth=d_feed))
    if plate_screw and fl.shape == "square":
        choices = plate_screw_options(f_ghz)
        metric = plate_screw if plate_screw in choices else (
            next((k for k, v in UNC_FOR_METRIC.items() if v == plate_screw), choices[0]))
        # feed and plate place these screws with the same rule: both give the larger of the feed's input Ø and
        # the plate's circular Ø (screw_clear_diam), so the holes coincide when the two differ (10 GHz project
        # with its own plate Ø: feed holes at 19 mm, plate holes at 15.5 mm, check 0.9.7)
        _plate_screws(m, system, max(feed_input_diam, float(screw_clear_diam or 0.0)), wg,
                      screw=plate_screw_name(metric, system), plate_t=plate_t,
                      head=plate_head, cb_dia=plate_cb_dia, cb_depth=plate_cb_depth, f_ghz=f_ghz)
    if system == "imperial":
        _to_inch_drills(m, wg)
    if drill == "plate":                              # feed base left solid
        m.keep_min = m.feed_flange_min()
        m.feed_holes = []
        m.base_holes = "none"
        m.feed_cbore = False
    elif drill == "feed":                             # plate left without holes
        m.plate_holes = []
    # interference with the feed's circular input guide
    if feed_input_diam:
        for h in m.feed_holes:
            gap = math.hypot(h.x, h.y) - max(h.dia, h.cb_dia) / 2 - feed_input_diam / 2
            if gap < 0.8:
                m.warnings.append(f"Ø{h.dia:g}: distanza dalla guida circolare Ø{feed_input_diam:.2f} di soli {gap:.2f} mm, "
                                  "troppo vicino, usa una flangia più grande o una guida diversa")
                break
    return m


def _plate_screws(m: Mount, system: str, feed_input_diam: float, wg: str, n_ang: int = 36,
                  screw: str | None = None, plate_t: float | None = None, head: str = "allen",
                  cb_dia: float | None = None, cb_depth: float | None = None, f_ghz: float | None = None) -> None:
    """Four Phillips flat-head (countersunk) screws holding the plate on the feed (θ + k·90°), heads flush in
    countersinks on the WR side: the plate keeps its thickness. Smallest radius whose countersinks keep ≥ 0.6 mm
    from every other hole, from the circular guide and from the WR aperture, and ≥ 1 mm from the outline of the
    plate (the flange size). Symmetric positions first (axes, diagonals); other angles only as a last resort."""
    from .waveguide import RECT_WG
    screw = screw or ("M2.5" if system != "imperial" else "2-56 UNC")
    d_major, tap, clear = SCREWS[screw]
    dk, k, ang = CSK[screw]
    if head == "auto":
        # socket head in a counterbore, unless the plate is so thin that less than 0.8 mm would be left under the
        # head (24 GHz, Skobelev / Pickett-Potter plates ≈ 3.2 mm): then M2 (2-56) Phillips pan heads, lower
        # (Ivan, 2026-12-03)
        cbk = float(cb_depth) if cb_depth else CBORE[screw][1]
        head = "allen"
        switched = None                                   # index of the «piastrina sottile» warning, if any
        # at 24 GHz the same 1 mm left under the head as the counterbore warning (Ivan 2026-12-05), so that the
        # automatic choice never ends up with a «counterbore too deep» warning (axial corrugated, 3.40 mm plate)
        min_left = CBORE_MIN_LEFT_24 if is_24ghz(f_ghz) else 0.8
        if plate_t and cbk > plate_t - min_left + 1e-9:
            head, old = "pan", screw
            screw = "2-56 UNC" if "UNC" in screw else "M2"
            d_major, tap, clear = SCREWS[screw]
            dk, k, ang = CSK[screw]
            cb_dia = cb_depth = None
            from . import i18n
            m.warnings.append(i18n.tr("piastrina sottile ({t:.2f} mm): viti piastrina → feed {s} a testa cilindrica Phillips "
                                      "(testa Ø{d:g} × {k:g} mm) invece di {o} a brugola, la cui lamatura avrebbe lasciato "
                                      "meno di {m:g} mm sotto la testa")
                              .format(t=plate_t, s=screw, d=PAN[screw][0], k=PAN[screw][1], o=old, m=min_left))
            switched = len(m.warnings) - 1
    else:
        switched = None
    if head == "flat":
        cs_d = round(dk + 0.2, 1)                             # countersink diameter at the surface
        cs_k = round((cs_d - clear) / 2 / math.tan(math.radians(ang / 2)), 2)   # countersink depth
        grip_cut = 0.0                                        # flush: the whole plate is the grip
    else:                                                     # socket head (or Phillips pan head) in a counterbore
        cs_d, cs_k = pan_cbore(screw) if head == "pan" else CBORE[screw]
        if cb_dia:
            cs_d = round(max(float(cb_dia), clear + 0.2), 2)
        if cb_depth:
            cs_k = round(max(0.5, float(cb_depth)), 2)
        grip_cut = cs_k
    w = RECT_WG.get(wg)
    a, b = (w.a_mm, w.b_mm) if w else (0.0, 0.0)
    if m.polarization == "H":
        a, b = b, a
    others = [(h.x, h.y, max(h.dia, h.cb_dia)) for h in m.plate_holes]
    def ok(x, y):
        if math.hypot(x, y) - cs_d / 2 < feed_input_diam / 2 + 0.6:
            return False
        if abs(x) < a / 2 + cs_d / 2 + 0.6 and abs(y) < b / 2 + cs_d / 2 + 0.6:
            return False
        return all(math.hypot(x - ox, y - oy) > (cs_d + od) / 2 + 0.6 for ox, oy, od in others)

    r = feed_input_diam / 2 + cs_d / 2 + 0.6
    eng = max(2.0 * d_major, 4.0)
    L, L_lab = 0.0, ""
    if plate_t:
        # screw length = 2 × plate thickness, commercial; grip = plate under the head
        L, L_lab = screw_length(plate_t, system)
        eng = L - (plate_t - grip_cut)
        if eng < 1.5 * d_major:
            m.warnings.append(f"{screw} × {L_lab}: filetto nel feed di soli {eng:.1f} mm (< 1.5 d)")
        if cs_k > plate_t - (0.5 if head == "flat" else 0.8):
            from . import i18n
            tpl = ("svasatura {s} profonda {k:.2f} mm in una piastrina di {t:.2f} mm: usa viti più piccole o aumenta "
                   "lo spessore della piastrina") if head == "flat" else \
                  ("lamatura {s} profonda {k:.2f} mm in una piastrina di {t:.2f} mm: usa viti più piccole o aumenta "
                   "lo spessore della piastrina")
            m.warnings.append(i18n.tr(tpl).format(s=screw, k=cs_k, t=plate_t))
        elif head != "flat" and cbore_too_deep(cs_k, plate_t, f_ghz):
            # the counterbore eats a large part of the plate (e.g. M4 Ø8 × 4.4 in 9.3 mm, Ivan 2026-12-03)
            from . import i18n
            csk_k = round((dk + 0.2 - clear) / 2 / math.tan(math.radians(ang / 2)), 1)
            if switched is not None:
                # the screws were just made smaller because the plate is thin: one warning, not two that contradict
                # each other («M2 instead of M2.5» and «better smaller screws», 24 GHz, Ivan 2026-12-04)
                m.warnings[switched] += i18n.tr("; la sua lamatura ({k:.1f} mm, {p:.0f}% della piastrina) lascia {r:.1f} mm "
                                                "sotto la testa: per una piastrina più robusta scegli «Testa piana Phillips "
                                                "svasata» nelle opzioni avanzate (svasatura {c:.1f} mm)").format(
                    k=cs_k, p=100 * cs_k / plate_t, r=plate_t - cs_k, c=csk_k)
            else:
                m.warnings.append(i18n.tr("lamatura {s} profonda {k:.1f} mm su {t:.2f} mm di piastrina ({p:.0f}%): sotto la "
                                          "testa restano solo {r:.1f} mm. Meglio viti più piccole o la testa piana "
                                          "svasata (svasatura profonda {c:.1f} mm)")
                                  .format(s=screw, k=cs_k, t=plate_t, p=100 * cs_k / plate_t, r=plate_t - cs_k, c=csk_k))
    # hole in the feed (IZ0JNY): even whole millimetres; the thread must reach the screw end and stops
    # 3 pitches (≥ 1 mm) before the bottom of the blind hole (tap lead)
    lead = max(1.0, 3 * PITCH.get(screw, 0.5))
    drill_d = float(2 * math.ceil((eng + lead) / 2 - 1e-9))
    tap_d = drill_d - lead
    r = math.ceil(r * 2 - 1e-9) / 2                          # radius on a 0.5 mm grid (9.0 on WR-42, as IZ0JNY)
    cands = [(r + 0.5 * j, th) for th in (0.0, math.pi / 4) for j in range(120)]
    cands += [(r + 0.1 * j, 0.5 * math.pi * i / (n_ang // 4)) for j in range(600) for i in range(n_ang // 4)]
    std = "ISO 7046" if ang == 90 else "UNC 82°"
    for r, th in cands:
        pts = [(r * math.cos(th + q * math.pi / 2), r * math.sin(th + q * math.pi / 2)) for q in range(4)]
        if all(ok(x, y) for x, y in pts):
            for x, y in pts:
                lab = f" × {L_lab}" if L_lab else ""
                m.plate_holes.append(
                    Hole(x, y, clear, "csk", f"FISSAGGIO PIASTRINA: Ø{clear:g} passante, svasatura {ang}° Ø{cs_d:g} lato guida "
                                             f"({screw}{lab} testa piana Phillips {std})", cb_dia=cs_d, cb_depth=cs_k)
                    if head == "flat" else
                    Hole(x, y, clear, "cbore", f"FISSAGGIO PIASTRINA: Ø{clear:g} passante, lamatura Ø{cs_d:g} prof. {cs_k:g} "
                                               f"lato guida ({screw}{lab} " +
                         ("testa cilindrica Phillips ISO 7045)" if head == "pan" else "a brugola ISO 4762)"),
                         cb_dia=cs_d, cb_depth=cs_k))
                m.feed_holes.append(Hole(x, y, tap, "tap", f"FISSAGGIO PIASTRINA: {screw} filetto prof. {tap_d:.1f} "
                                         f"(preforo Ø{tap:g} prof. {drill_d:.0f})", depth=drill_d))
            m.plate_screw = screw
            m.engagement = eng
            m.tap_depth = tap_d
            m.screw_in = eng
            m.screw_len, m.screw_len_label = L, L_lab
            m.plate_head, m.plate_grip_cut = head, grip_cut
            return
    m.warnings.append(f"nessuna posizione libera per le viti piastrina→feed {screw}")


def _alignment_pins(m: Mount, feed_input_diam: float, wg: str, n_ang: int = 72) -> None:
    """Two dowel pins between plate and feed (needed from 47 GHz up): pressed in the feed (Ø H7, m6 pin),
    sliding fit through the plate (Ø H7). Placed at θ and θ+180° at the smallest free radius."""
    from .waveguide import RECT_WG
    d = 1.5 if m.flange.A < 25 else 2.0
    w = RECT_WG.get(wg)
    a, b = (w.a_mm, w.b_mm) if w else (0.0, 0.0)
    if m.polarization == "H":
        a, b = b, a
    others = [(h.x, h.y, max(h.dia, h.cb_dia)) for h in m.plate_holes]

    def ok(x, y):
        if math.hypot(x, y) - d / 2 < feed_input_diam / 2 + 1.0:
            return False
        if abs(x) < a / 2 + d / 2 + 1.0 and abs(y) < b / 2 + d / 2 + 1.0:
            return False
        return all(math.hypot(x - ox, y - oy) > (d + od) / 2 + 0.6 for ox, oy, od in others)

    r = max(feed_input_diam / 2, math.hypot(a, b) / 2) + d / 2 + 1.0
    for _ in range(600):
        for i in range(n_ang // 2):
            th = math.pi / 4 + math.pi * i / (n_ang // 2)        # start on the diagonal
            x, y = r * math.cos(th), r * math.sin(th)
            if ok(x, y) and ok(-x, -y):
                for sx in (1, -1):
                    m.plate_holes.append(Hole(sx * x, sx * y, d, "pin", f"Ø{d:g} H7 passante, spina Ø{d:g} m6 (centraggio)"))
                    m.feed_holes.append(Hole(sx * x, sx * y, d, "pin", f"Ø{d:g} H7 prof. {2 * d + 1:g}, spina Ø{d:g} m6 piantata",
                                             depth=2 * d + 1))
                return
        r += 0.1
    m.warnings.append("nessuna posizione libera per le spine di centraggio piastra–feed")
