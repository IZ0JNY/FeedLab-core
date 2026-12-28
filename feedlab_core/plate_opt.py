"""Matching plate and feed as ONE system, sized with openEMS (feedback 2026-12-05).

The λ/4 plate of `feedlab_core.plate` matches the WR to a *perfect* circular guide: behind it a feed that reflects
(S11 −15…−25 dB) keeps its reflection, and the plate's own residual adds to it. Seen as one system, the plate can be
re-sized so that its reflection cancels the feed's one at f0: total S11 far lower.

No closed-form model gets this right (a line model of the plate, calibrated on the OE2IGL design, moved the plate
the wrong way: −8.8 dB instead of −17.9 dB in openEMS). So the plate is sized by openEMS itself: the whole stack
WR | plate | feed is simulated and the aperture width a and the λ/4 thickness t are corrected with Newton steps on
the complex S11 at f0 (Jacobian from two perturbed plates, then Broyden updates: one run per step).

`solve()` is plain Python with no FeedLab import: its source is copied into the stand-alone job script
(`driver_script`) that the openEMS queue runs, so it works with the openEMS interpreter alone.
"""
from __future__ import annotations

import inspect
import json
from pathlib import Path


def solve(evaluate, a0, t0, target_db=-40.0, max_runs=10, log=print):
    """Newton/Broyden on (a, t) so that evaluate(a, t) -> complex S11 at f0 goes to zero.
    Returns (a, t, s11, history) of the best plate found; history = [(a, t, s11), ...] in run order."""
    import math
    hist = []

    def F(a, t):
        g = complex(evaluate(a, t))
        hist.append((a, t, g))
        log("plate a %.4f mm  t %.4f mm  ->  S11 %.1f dB" % (a, t, 20 * math.log10(abs(g) + 1e-15)))
        return g

    def best():
        return min(hist, key=lambda h: abs(h[2]))

    lim = 10 ** (target_db / 20.0)
    a, t = float(a0), float(t0)
    g = F(a, t)
    if abs(g) < lim:
        return a, t, g, hist
    da, dt = 0.02 * a, 0.04 * t
    ga, gt = F(a + da, t), F(a, t + dt)
    J = [[(ga - g).real / da, (gt - g).real / dt], [(ga - g).imag / da, (gt - g).imag / dt]]
    # start from the best of the three plates simulated so far
    a, t, g = best()
    r = 1.0                                         # trust radius (shrinks after a step that made S11 worse)
    while len(hist) < max_runs:
        det = J[0][0] * J[1][1] - J[0][1] * J[1][0]
        if abs(det) < 1e-30:
            break
        sa = (-g.real * J[1][1] + g.imag * J[0][1]) / det
        st = (-g.imag * J[0][0] + g.real * J[1][0]) / det
        k = min(1.0, r * 0.10 * a / max(abs(sa), 1e-12), r * 0.20 * t / max(abs(st), 1e-12))   # trust region
        sa, st = k * sa, k * st
        if abs(sa) < 2e-4 and abs(st) < 2e-4:       # 0.2 µm: below any machining tolerance
            break
        g1 = F(a + sa, t + st)
        # Broyden update of the Jacobian with the step just made
        y = (g1.real - g.real - (J[0][0] * sa + J[0][1] * st), g1.imag - g.imag - (J[1][0] * sa + J[1][1] * st))
        n2 = sa * sa + st * st
        J = [[J[0][0] + y[0] * sa / n2, J[0][1] + y[0] * st / n2], [J[1][0] + y[1] * sa / n2, J[1][1] + y[1] * st / n2]]
        if abs(g1) < abs(g):
            a, t, g = a + sa, t + st, g1
            r = min(1.0, 2.0 * r)
            if abs(g) < lim:
                break
        else:
            r *= 0.5
    a, t, g = best()
    return a, t, g, hist


def solve_steps(evaluate, x0, target_db=-40.0, max_runs=16, log=print):
    """Stepped plate (n windows): Newton/Broyden on x = [a1 … an, t1 … tn] so that evaluate(x) -> [S11 at f1 … fn]
    (n complex values, n frequencies across the band) all go to zero: 2n real equations, 2n unknowns, so n zeros
    of S11 spread over the band (a Chebyshev-like match, the point of more steps).
    Returns (x, s11_list, history) of the best plate found (smallest worst |S11|); history = [(x, s11_list), ...]."""
    import math
    n2 = len(x0)
    hist = []

    def worst(g):
        return max(abs(v) for v in g)

    def F(x):
        g = [complex(v) for v in evaluate(list(x))]
        hist.append((list(x), g))
        log("plate " + " ".join("%.4f" % v for v in x) + "  ->  S11 max %.1f dB"
            % (20 * math.log10(worst(g) + 1e-15)))
        return g

    def R(g):
        return [v.real for v in g] + [v.imag for v in g]

    def lin(J, b):                                  # Gaussian elimination with partial pivoting: J d = b
        A = [row[:] + [bb] for row, bb in zip(J, b)]
        m = len(A)
        for c in range(m):
            p = max(range(c, m), key=lambda r: abs(A[r][c]))
            if abs(A[p][c]) < 1e-30:
                return None
            A[c], A[p] = A[p], A[c]
            for r in range(c + 1, m):
                f = A[r][c] / A[c][c]
                for k in range(c, m + 1):
                    A[r][k] -= f * A[c][k]
        d = [0.0] * m
        for c in range(m - 1, -1, -1):
            d[c] = (A[c][m] - sum(A[c][k] * d[k] for k in range(c + 1, m))) / A[c][c]
        return d

    def best():
        return min(hist, key=lambda h: worst(h[1]))

    lim = 10 ** (target_db / 20.0)
    x = [float(v) for v in x0]
    g = F(x)
    if worst(g) < lim:
        return x, g, hist
    n = n2 // 2
    steps = [0.02 * x[i] if i < n else 0.04 * x[i] for i in range(n2)]
    r0 = R(g)
    J = [[0.0] * n2 for _ in range(n2)]
    for j in range(n2):
        if len(hist) >= max_runs:
            return best()[0], best()[1], hist
        xj = list(x); xj[j] += steps[j]
        rj = R(F(xj))
        for i in range(n2):
            J[i][j] = (rj[i] - r0[i]) / steps[j]
    x, g = best()
    r = 1.0
    while len(hist) < max_runs:
        d = lin(J, [-v for v in R(g)])
        if d is None:
            break
        k = min([1.0] + [r * (0.10 if i < n else 0.20) * abs(x[i]) / max(abs(d[i]), 1e-12) for i in range(n2)])
        d = [k * v for v in d]
        if max(abs(v) for v in d) < 2e-4:          # 0.2 µm: below any machining tolerance
            break
        x1 = [a + b for a, b in zip(x, d)]
        g1 = F(x1)
        y = [u - v - sum(J[i][j] * d[j] for j in range(n2)) for i, (u, v) in enumerate(zip(R(g1), R(g)))]
        dd = sum(v * v for v in d)
        J = [[J[i][j] + y[i] * d[j] / dd for j in range(n2)] for i in range(n2)]
        if worst(g1) < worst(g):
            x, g = x1, g1
            r = min(1.0, 2.0 * r)
            if worst(g) < lim:
                break
        else:
            r *= 0.5
    x, g = best()
    return x, g, hist


def step_freqs(f0: float, n: int, half_band: float = 0.02) -> list[float]:
    """Frequencies where a plate of n windows is asked to have zero S11: f0 for one window, n points evenly over
    f0 (1 ± half_band) for more (inside the ±3 % sweep of the plate-and-feed run)."""
    if n <= 1:
        return [float(f0)]
    return [f0 * (1 - half_band + 2 * half_band * k / (n - 1)) for k in range(n)]


_DRIVER = r'''# FeedLab: λ/4 plate sized together with the feed by openEMS (auto-generated, stand-alone).
# Runs WR | plate | feed several times, changing the plate aperture a and thickness t (Newton/Broyden) until the
# total S11 at f0 is below the target; then the best run's results become this job's results.json and the plate
# found is written to plate_opt.json.
import json, math, os, shutil, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
P = json.loads(@@PARAMS@@)
TEMPLATE = open(os.path.join(HERE, "_sim_template.py"), encoding="utf-8").read()

def status(stage, **kw):
    kw.update(stage=stage, t=time.time())
    with open(os.path.join(HERE, "status.json.tmp"), "w") as fh:
        json.dump(kw, fh)
    os.replace(os.path.join(HERE, "status.json.tmp"), os.path.join(HERE, "status.json"))

RUNS = []
CACHE = list(P.get("cache") or [])                    # runs of an earlier, interrupted job: replayed, not re-run
LAST = [0.0]                                          # duration of the last openEMS run (s)

class OutOfTime(Exception):
    pass

def evaluate(a, t):
    n = len(RUNS) + 1
    for c in CACHE:
        if abs(c["a"] - a) < 1e-9 and abs(c["t"] - t) < 1e-9:
            RUNS.append(dict(c, n=n, dir=None, cached=True))
            print("FEEDLAB:PLATE run %d a=%.4f t=%.4f (from the earlier job)" % (n, a, t), flush=True)
            return complex(c["s11_re"], c["s11_im"])
    if P.get("deadline") and time.time() + 1.1 * LAST[0] > P["deadline"]:
        raise OutOfTime()
    t_start = time.time()
    d = os.path.join(HERE, "plate_%02d" % n)
    os.makedirs(d, exist_ok=True)
    cfg = json.loads(P["config"])                     # the whole payload: geometry + config
    pl = cfg["config"]["plate"]
    pl["a"], pl["thickness"] = float(a), float(t)
    pl["body_t"] = max(float(t), float(P["body_min"]))
    src = TEMPLATE.replace("@@CONFIG_JSON@@", json.dumps(cfg))
    with open(os.path.join(d, "sim.py"), "w", encoding="utf-8") as fh:
        fh.write(src)
    status("fdtd", part="plate %d / max %d" % (n, P["max_runs"]), plate_a=a, plate_t=t)
    print("FEEDLAB:PLATE run %d a=%.4f t=%.4f" % (n, a, t), flush=True)
    rc = subprocess.call([sys.executable, "-u", "sim.py"], cwd=d)
    LAST[0] = time.time() - t_start
    if rc != 0 or not os.path.exists(os.path.join(d, "results.json")):
        raise RuntimeError("openEMS run %d failed (rc %s)" % (n, rc))
    r = json.load(open(os.path.join(d, "results.json")))
    g = s11_at(r, P["f0"])
    RUNS.append({"n": n, "a": a, "t": t, "s11_re": g.real, "s11_im": g.imag, "s11_db": 20 * math.log10(abs(g) + 1e-15),
                 "dir": d})
    with open(os.path.join(HERE, "plate_opt.json"), "w") as fh:
        json.dump({"runs": RUNS, "params": P, "done": False}, fh, indent=1)
    return g

def s11_at(r, f0):
    f, re_, im_ = r["freq_ghz"], r["s11_re"], r["s11_im"]
    i = min(range(len(f) - 1), key=lambda k: abs(0.5 * (f[k] + f[k + 1]) - f0))
    w = (f0 - f[i]) / (f[i + 1] - f[i]) if f[i + 1] != f[i] else 0.0
    return complex(re_[i] + w * (re_[i + 1] - re_[i]), im_[i] + w * (im_[i + 1] - im_[i]))

def evaluate_steps(x):
    """Stepped plate: x = [a1 … an, t1 … tn] -> S11 at the n frequencies P["freqs"]."""
    ns = len(x) // 2
    n = len(RUNS) + 1
    for c in CACHE:
        if c.get("x") and len(c["x"]) == len(x) and all(abs(u - v) < 1e-9 for u, v in zip(c["x"], x)):
            RUNS.append(dict(c, n=n, dir=None, cached=True))
            print("FEEDLAB:PLATE run %d (from the earlier job)" % n, flush=True)
            return [complex(u, v) for u, v in zip(c["s11_re"], c["s11_im"])]
    if P.get("deadline") and time.time() + 1.1 * LAST[0] > P["deadline"]:
        raise OutOfTime()
    t_start = time.time()
    d = os.path.join(HERE, "plate_%02d" % n)
    os.makedirs(d, exist_ok=True)
    cfg = json.loads(P["config"])
    pl = cfg["config"]["plate"]
    for k, q in enumerate(pl["sections"]):
        q["a"], q["thickness"] = float(x[k]), float(x[ns + k])
    pl["a"], pl["thickness"] = float(x[0]), float(sum(x[ns:]))
    pl["body_t"] = max(pl["thickness"], float(P["body_min"]))
    src = TEMPLATE.replace("@@CONFIG_JSON@@", json.dumps(cfg))
    with open(os.path.join(d, "sim.py"), "w", encoding="utf-8") as fh:
        fh.write(src)
    status("fdtd", part="plate %d / max %d" % (n, P["max_runs"]), plate_x=list(x))
    print("FEEDLAB:PLATE run %d x=%s" % (n, " ".join("%.4f" % v for v in x)), flush=True)
    rc = subprocess.call([sys.executable, "-u", "sim.py"], cwd=d)
    LAST[0] = time.time() - t_start
    if rc != 0 or not os.path.exists(os.path.join(d, "results.json")):
        raise RuntimeError("openEMS run %d failed (rc %s)" % (n, rc))
    r = json.load(open(os.path.join(d, "results.json")))
    g = [s11_at(r, f) for f in P["freqs"]]
    RUNS.append({"n": n, "x": list(x), "a": x[0], "t": sum(x[ns:]), "s11_re": [v.real for v in g],
                 "s11_im": [v.imag for v in g], "s11_db": 20 * math.log10(max(abs(v) for v in g) + 1e-15), "dir": d})
    with open(os.path.join(HERE, "plate_opt.json"), "w") as fh:
        json.dump({"runs": RUNS, "params": P, "done": False}, fh, indent=1)
    return g

@@SOLVE@@

@@SOLVE_STEPS@@

try:
    secs = None
    if P.get("steps", 1) > 1:
        x0 = [q["a"] for q in P["sections"]] + [q["thickness"] for q in P["sections"]]
        x, g, hist = solve_steps(evaluate_steps, x0, P["target_db"], P["max_runs"])
        ns = len(x) // 2
        a, t = x[0], sum(x[ns:])
        secs = [{"a": x[k], "t": x[ns + k]} for k in range(ns)]
        bestrun = min(RUNS, key=lambda r: r["s11_db"])
    else:
        a, t, g, hist = solve(evaluate, P["a0"], P["t0"], P["target_db"], P["max_runs"])
        bestrun = min(RUNS, key=lambda r: abs(complex(r["s11_re"], r["s11_im"])))
    if bestrun.get("dir"):
        res = json.load(open(os.path.join(bestrun["dir"], "results.json")))
        res.setdefault("meta", {})["plate_opt"] = {"a": a, "thickness": t, "s11_f0_db": bestrun["s11_db"],
                                                   **({"sections": secs} if secs else {})}
        with open(os.path.join(HERE, "results.json"), "w") as fh:
            json.dump(res, fh)
    out = {"runs": RUNS, "params": P, "done": True, "a": a, "thickness": t, "body_t": max(t, P["body_min"]),
           "s11_f0_db": bestrun["s11_db"], "std_s11_f0_db": RUNS[0]["s11_db"],
           **({"sections": secs, "freqs": P["freqs"]} if secs else {})}
    with open(os.path.join(HERE, "plate_opt.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    status("done", s11_f0_db=bestrun["s11_db"], plate_a=a, plate_t=t)
    print("plate: a %.4f mm, t %.4f mm, S11 at f0 %.1f dB (standard plate %.1f dB)"
          % (a, t, bestrun["s11_db"], RUNS[0]["s11_db"]), flush=True)
except OutOfTime:
    # time budget over (CI job limit): the runs made so far go into plate_opt.json; a new job with them in
    # P["cache"] replays them and goes on from there
    with open(os.path.join(HERE, "plate_opt.json"), "w") as fh:
        json.dump({"runs": RUNS, "params": P, "done": False, "partial": True}, fh, indent=1)
    status("partial", runs=len(RUNS))
    print("FEEDLAB:PLATE out of time after %d runs: resume with these as cache" % len(RUNS), flush=True)
    sys.exit(3)
except Exception as e:
    status("error", error=str(e))
    raise
'''


def driver_script(job_dir: Path, sim_script: Path, f0: float, plate: dict, *, body_min: float = 0.0,
                  target_db: float = -40.0, max_runs: int = 10, name: str = "plate_opt.py",
                  cache: list | None = None, deadline: float = 0.0) -> Path:
    """Turn the deep-analysis script just written in job_dir (stack WR | plate | feed, config embedded) into a
    template and write the driver that runs it for each plate. Returns the driver's path.
    cache: runs of an interrupted job ({a, t, s11_re, s11_im, s11_db}), replayed instead of simulated again;
    deadline: epoch seconds after which no new run starts (the driver stops with exit code 3 and done False)."""
    from .openems_sim import config_of_script
    src = Path(sim_script).read_text(encoding="utf-8")
    cfg_json, tpl = config_of_script(src)
    (Path(job_dir) / "_sim_template.py").write_text(tpl, encoding="utf-8")
    steps = len(plate.get("sections") or []) or 1
    if steps > 1 and max_runs == 10:
        max_runs = 2 * steps + 1 + 4 * steps       # Jacobian (2n + 1 runs), then Newton/Broyden steps
    params = {"config": cfg_json, "f0": float(f0), "a0": float(plate["a"]), "t0": float(plate["thickness"]),
              "body_min": float(body_min), "target_db": float(target_db), "max_runs": int(max_runs),
              "plate": plate, "cache": list(cache or []), "deadline": float(deadline or 0.0), "steps": steps,
              **({"sections": plate["sections"], "freqs": step_freqs(float(f0), steps)} if steps > 1 else {})}
    drv = (_DRIVER.replace("@@PARAMS@@", repr(json.dumps(params))).replace("@@SOLVE@@", inspect.getsource(solve))
           .replace("@@SOLVE_STEPS@@", inspect.getsource(solve_steps)))
    p = Path(job_dir) / name
    p.write_text(drv, encoding="utf-8")
    return p


def result(job_dir) -> dict | None:
    """plate_opt.json of a finished plate-and-feed job (None if missing or not finished)."""
    try:
        d = json.loads((Path(job_dir) / "plate_opt.json").read_text(encoding="utf-8"))
        return d if d.get("done") else None
    except Exception:
        return None
