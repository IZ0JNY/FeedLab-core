"""Real test of a simulation server, the way FeedLab PRO uses it (0.9): from this PC, over SSH with FeedLab's key,
a Palace job (Dual-Flare 24 GHz, mesh «Buona») and an openEMS job (same feed, 100 cells/λ) go into the server's
queue, are followed until the end and their results come back here. Prints the logs and the results side by side.

    python tools/prova_server.py HOST USER KEYFILE [--solo palace|openems] [--port 22]

Nothing is changed on the server except the two job folders in ~/FeedLab-Palace/jobs. Settings and job folders
here go to a temporary folder (the real FeedLab settings are not touched).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("host")
    a.add_argument("user")
    a.add_argument("key")
    a.add_argument("--port", type=int, default=22)
    a.add_argument("--solo", choices=["palace", "openems"], default="")
    a.add_argument("--f", type=float, default=24.048)
    args = a.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="feedlab-prova-"))
    os.environ["FEEDLAB_CONFIG"] = str(tmp / "cfg")
    os.environ["FEEDLAB_HOME"] = str(tmp / "home")
    (tmp / "cfg").mkdir()
    shutil.copy(args.key, tmp / "cfg" / "palace_ssh_key")

    from feedlab_core import geometry, servers, palace_remote, openems_local as oel
    cfg = servers.add(args.host, args.user, args.port, kind="internet")
    c = palace_remote.connect(cfg, trust_new=True)
    c.close()
    p = servers.probe(cfg)
    print("== server: %s %s · %s core · %s GB RAM · Palace %s (%s) · openEMS %s · %s" % (
        p.get("distro"), p.get("version"), p.get("cores"), p.get("ram_gb"), p.get("palace"), p.get("palace_mpi"),
        p.get("openems"), p.get("openmpi")), flush=True)
    geo = geometry.build("iz0jny", args.f, fD=0.55)
    out = {}

    if args.solo in ("", "palace"):
        from feedlab_core import palace_local, palace_sim
        print("== Palace: maglia «Buona» qui sul PC…", flush=True)
        t = time.time()
        jd = palace_local.create_job("prova server", lambda d: palace_sim.mesh_isolated(geo, d, div_air=6.0,
                                                                                         div_metal=16.0),
                                     args.f, kind="iz0jny", quality="Buona")
        print("   %s tetraedri, %.0f s" % (json.loads((jd / "job.json").read_text(encoding="utf-8"))["mesh"].get("n_tets"),
                                         time.time() - t), flush=True)
        t = time.time()
        rc = palace_remote.run_palace(jd, poll=20)
        log = (jd / "palace.log").read_text(errors="replace", encoding="utf-8") if (jd / "palace.log").exists() else ""
        print("== Palace rc %s in %.1f min\n%s\n...\n%s" % (rc, (time.time() - t) / 60, log[:2500], log[-2500:]),
              flush=True)
        if rc == 0:
            out["Palace"] = palace_sim.post(jd)

    if args.solo in ("", "openems"):
        from feedlab_core import openems_remote, openems_sim, deep_analysis
        print("== openEMS: 100 celle/λ, nella coda del server…", flush=True)
        jd = oel.create_job(geo, openems_sim.DeepConfig(cells_per_lambda=100), label="prova server")
        t = time.time()
        rc = openems_remote.run_job(jd, poll=20)
        log = (jd / "run.log").read_text(errors="replace", encoding="utf-8") if (jd / "run.log").exists() else ""
        print("== openEMS rc %s in %.1f min\n%s" % (rc, (time.time() - t) / 60, log[-3000:]), flush=True)
        if rc == 0:
            r = deep_analysis.load(str(jd))
            s = json.loads((jd / "status.json").read_text(encoding="utf-8")) if (jd / "status.json").exists() else {}
            out["openEMS"] = {"s11_f0_db": s.get("s11_f0_db"), "Dmax_dbi": s.get("Dmax_dbi"), "f0": r.f0}

    print("== risultati")
    for k, v in out.items():
        print(k, json.dumps(v, default=str)[:600])
    print("cartelle:", tmp)
    return 0 if out else 1


if __name__ == "__main__":
    sys.exit(main())
