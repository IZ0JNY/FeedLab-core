# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""openEMS on the Linux machine already set up for Palace (mm-FeedLab only, optional; Ivan 9/12/2026: «visto che
abbiamo contabo mettiamo openEMS pure su di lui»).

  * installation: openEMS-Project (tag OPENEMS_TAG) built over there with its own update_openEMS.sh, Python bindings
    in its venv (~/.local/share/FeedLab-openEMS/venv), in the background (nohup): 10-20 minutes, once;
  * runs: the job folder made here (the same script as on this PC) goes into the queue over there (palace_remote's:
    one job at a time, in the order they arrived, also with this PC switched off); here a small follower copies
    status.json and run.log back while it runs, then results.json and the other outputs (not sim_data: gigabytes,
    only needed for --post) and deletes the folder over there;
  * a follower that died (FeedLab closed, PC restarted) is started again by palace_local.resume_interrupted.
"""
from __future__ import annotations

import json
import posixpath
import shlex
import stat
import sys
import time
from pathlib import Path

from . import openems_local as oel
from . import palace_remote as pr

OPENEMS_TAG = "v0.37.0"
REMOTE_ROOT = ".local/share/FeedLab-openEMS"            # relative to the user's home over there
BUILD_DIR = "FeedLab-Palace/build-openems"
WHERE = "openems_where"                                 # setting: "pc" | "remote"
FOLLOW = "remote_follow.py"
SKIP_UP = {"runner.json", "status.json", "run.log", "STOP", "palace_remote.json", "resumed.json", FOLLOW}
SKIP_DOWN = {"sim_data", "run.sh", "rc", "pid", "started", "STOP", "job.json", "web.json"}
APT = ("build-essential git cmake libhdf5-dev libtinyxml-dev libboost-all-dev libcgal-dev libvtk9-dev python3-dev "
       "python3-pip python3-setuptools python3-setuptools-scm cython3 python3-numpy python3-h5py python3-matplotlib "
       "python3-venv")
BUILD_SCRIPT = r"""#!/bin/sh
# openEMS for mm-FeedLab, built on this machine (written by FeedLab-core openems_remote)
B="$HOME/@@BUILD@@"; P="$HOME/@@ROOT@@"
fail() { echo "ERRORE: $*"; echo error > "$B/STATE"; exit 1; }
echo running > "$B/STATE"
SUDO=""
if [ "$(id -u)" != 0 ]; then
  if sudo -n true 2>/dev/null; then SUDO="sudo -n"; fi
fi
need=""
for t in cmake git g++ make python3 bash; do command -v $t >/dev/null || need="$need $t"; done
python3 -c "import venv, ensurepip" 2>/dev/null || need="$need python3-venv"
[ -f /usr/include/hdf5/serial/hdf5.h ] || [ -f /usr/include/hdf5.h ] || need="$need hdf5"
[ -f /usr/include/tinyxml.h ] || need="$need tinyxml"
[ -d /usr/include/boost ] || need="$need boost"
[ -d /usr/include/CGAL ] || need="$need cgal"
ls -d /usr/include/vtk-* >/dev/null 2>&1 || need="$need vtk"
if [ -n "$need" ]; then
  if [ "$(id -u)" = 0 ] || [ -n "$SUDO" ]; then
    echo "Installo i pacchetti per compilare openEMS:$need"
    export DEBIAN_FRONTEND=noninteractive
    $SUDO apt-get update -q || fail "apt-get update"
    $SUDO apt-get install -y -q --no-install-recommends @@APT@@ || fail "apt-get install"
  else
    fail "mancano$need e questo utente non è amministratore: chi gestisce la macchina scriva una volta «sudo apt install @@APT@@», poi riprova"
  fi
fi
cd "$B" || fail "cartella"
rm -rf src
git clone -q --recursive --depth 1 --shallow-submodules --branch @@TAG@@ https://github.com/thliebig/openEMS-Project.git src \
  || fail "scaricamento di openEMS da GitHub"
cd src || fail "src"
# the install folder can be a link to a bigger disk (a server with a small / and a /data partition): empty it,
# do not delete the link (found on a Debian 13 server, 9/12/2026)
if [ -L "$P" ]; then mkdir -p "$(readlink -f "$P")" && find "$(readlink -f "$P")" -mindepth 1 -delete; else rm -rf "$P"; fi
bash ./update_openEMS.sh "$P" --python --disable-GUI --skip-dep-check --njobs=$(nproc) || fail "compilazione"
[ -x "$P/bin/openEMS" ] || fail "openEMS non trovato dopo la compilazione"
cd "$B"
LD_LIBRARY_PATH="$P/lib" "$P/venv/bin/python" -c "import CSXCAD, openEMS; print('binding Python ok')" \
  || fail "i binding Python di openEMS non si importano"
echo "@@TAG@@" | sed 's/^v//' > "$P/VERSION"
rm -rf src
echo ok > "$B/STATE"
echo "OPENEMS_PRONTO"
"""
PROBE = ('echo "@@STATE $(cat ~/{b}/STATE 2>/dev/null)"; '
         'echo "@@VERSION $(test -x ~/{r}/bin/openEMS && test -x ~/{r}/venv/bin/python && cat ~/{r}/VERSION 2>/dev/null)"; '
         'echo "@@PCT $(grep -o \'\\[ *[0-9]*%\\]\' ~/{b}/build.log 2>/dev/null | tail -1)"; '
         'echo "@@STEP $(grep -E \'^(compiling|configuring|installing|bootstrapping) \' ~/{b}/build.log 2>/dev/null | tail -1)"; '
         'echo @@TAIL; tail -c 600 ~/{b}/build.log 2>/dev/null').format(b=BUILD_DIR, r=REMOTE_ROOT)


# ------------------------------------------------------------------ where openEMS runs
def where() -> str:
    """"remote" only in a program with Palace, with a machine connected and openEMS chosen there."""
    from . import product
    if not product.FULL_WAVE or not product.SERVERS or not pr.config():
        return "pc"
    return "remote" if oel.load_settings().get(WHERE) == "remote" else "pc"


def set_where(w: str) -> None:
    oel.save_settings(**{WHERE: "remote" if w == "remote" else "pc"})


# ------------------------------------------------------------------ installation over there
def _parse(out: str) -> dict:
    import re
    head, _, tail = out.partition("@@TAIL\n")
    v = dict(re.findall(r"^@@(\w+) ?(.*)$", head, re.M))
    pct = (v.get("PCT") or "").strip().strip("[]").strip()
    step = (v.get("STEP") or "").strip()
    step = step.replace("/src/", "/").split("/")[-1].split()[0] if step else ""
    prog = " ".join(x for x in (pct, step) if x) or "appena partita"
    st_ = (v.get("STATE") or "").strip()
    return {"state": st_ if st_ in ("running", "ok", "error") else "", "version": (v.get("VERSION") or "").strip(),
            "progress": prog, "tail": tail.strip()}


def state(c=None, cfg: dict | None = None) -> dict:
    """{'version' (installed, '' if not), 'state' of the build (running/ok/error/''), 'progress', 'tail'}"""
    if c is None:                                  # shared connection (Ivan 10/12/2026: pages too slow)
        from . import servers
        _, out = servers.run_shared(cfg or pr.config(), PROBE, timeout=40)
    else:
        _, out = pr.run(c, PROBE, timeout=40)
    return _parse(out)


def checks(cfg: dict | None = None) -> list[dict]:
    """The openEMS row(s) for the machine's checks (like palace_remote.checks)."""
    try:
        s = state(cfg=cfg)
    except Exception as e:                         # noqa: BLE001
        return [{"name": "openEMS sul server", "ok": False, "detail": str(e), "fix": ""}]
    if s["state"] == "running":
        return [{"name": "openEMS sul server", "ok": None, "detail": "in compilazione: " + s["progress"], "fix": "",
                 "building": True}]
    if not s["version"] and s["state"] == "error":
        return [{"name": "openEMS sul server", "ok": False, "detail": "compilazione non riuscita: " + s["tail"][-300:],
                 "fix": "Premi di nuovo «Installa openEMS sul server» (riprova da capo)."}]
    return [{"name": "openEMS sul server", "ok": bool(s["version"]),
             "detail": ("versione " + s["version"]) if s["version"] else "non installato",
             "fix": "" if s["version"] else "Premi «Installa openEMS sul server» (10–20 minuti, una volta sola)."}]


def build_script() -> str:
    return (BUILD_SCRIPT.replace("@@BUILD@@", BUILD_DIR).replace("@@ROOT@@", REMOTE_ROOT)
            .replace("@@APT@@", APT).replace("@@TAG@@", OPENEMS_TAG))


def start_build(c=None, cfg: dict | None = None) -> dict:
    """Starts building openEMS over there, in the background (it goes on if FeedLab is closed)."""
    own = c is None
    c = c or pr.connect(cfg)
    try:
        _, home = pr.run(c, "echo $HOME", timeout=20)
        b = posixpath.join(home.strip(), BUILD_DIR)
        s = state(c)
        if s["state"] == "running" and pr.run(c, "pgrep -f %s/build.sh >/dev/null" % BUILD_DIR, timeout=20)[0] == 0:
            return {"ok": False, "building": True, "message": "openEMS è già in compilazione sul server"}
        pr.run(c, "mkdir -p %s" % shlex.quote(b), timeout=30)
        sf = c.open_sftp()
        try:
            with sf.open(posixpath.join(b, "build.sh"), "w") as fh:
                fh.write(build_script())
        finally:
            sf.close()
        pr.run(c, "cd {d} || exit 1\necho running > STATE\nnohup setsid sh {d}/build.sh > {d}/build.log 2>&1 "
                  "< /dev/null &\ntrue".format(d=shlex.quote(b)), timeout=30)
    finally:
        if own:
            c.close()
    return {"ok": False, "building": True,
            "message": "Compilazione di openEMS avviata sul server: circa 10–20 minuti, una volta sola. Va avanti "
                       "anche se chiudi mm-FeedLab: premi «Ricontrolla» per vedere a che punto è."}


def build_log(tail_bytes: int = 12000, cfg: dict | None = None) -> str:
    c = pr.connect(cfg, timeout=10)
    try:
        _, out = pr.run(c, "tail -c %d ~/%s/build.log 2>/dev/null" % (tail_bytes, BUILD_DIR), timeout=60)
    finally:
        c.close()
    return out


# ------------------------------------------------------------------ runs
def run_sh(root: str, script: str) -> str:
    r = shlex.quote(root)
    # the bindings were built with RUNPATH to the install folder; LD_LIBRARY_PATH anyway (moved or older installs)
    return ("export OPENEMS_INSTALL_PATH={r} PATH={r}/bin:$PATH LD_LIBRARY_PATH={r}/lib:{r}/lib64:$LD_LIBRARY_PATH "
            "PYTHONIOENCODING=utf-8 MPLBACKEND=Agg\n"
            "{r}/venv/bin/python -u {s} > run.log 2>&1").format(r=r, s=shlex.quote(script))


def prepare(jd: str | Path) -> None:
    """Make a job folder run over there: its script becomes the follower (the openEMS script is kept)."""
    jd = Path(jd)
    meta = json.loads((jd / "job.json").read_text(encoding="utf-8"))
    if meta.get("script") == FOLLOW:
        return
    meta["remote_script"] = meta["script"]
    meta["script"] = FOLLOW
    meta["where"] = "remote"
    app = str(Path(__file__).resolve().parents[1])
    (jd / FOLLOW).write_text(FOLLOW_SCRIPT.replace("@@APP@@", app), encoding="utf-8")
    (jd / "job.json").write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")


FOLLOW_SCRIPT = '''# openEMS on the server (auto-generated by FeedLab-core): in the queue over there, followed from here.
import os, sys
sys.path.insert(0, r"@@APP@@")
from feedlab_core.openems_remote import run_job
sys.exit(run_job(os.path.dirname(os.path.abspath(__file__))))
'''


def submit(jd: str | Path, c=None, cfg: dict | None = None) -> str:
    """Copy the job to the server and put it in the queue there (FeedLab may then be closed, the PC switched off).
    Without cfg: the first free server with openEMS (servers.pick)."""
    from . import servers
    jd = Path(jd)
    prepare(jd)
    meta = json.loads((jd / "job.json").read_text(encoding="utf-8"))
    cfg = cfg or servers.pick("openems")
    own = c is None
    c = c or pr.connect(cfg)
    try:
        _, home = pr.run(c, "echo $HOME", timeout=20)
        root = posixpath.join(home.strip(), REMOTE_ROOT)
        if pr.run(c, "test -x %s/venv/bin/python && test -x %s/bin/openEMS" % (shlex.quote(root), shlex.quote(root)),
                  timeout=20)[0] != 0:
            raise pr.RemoteError("openEMS non è installato su %s (%s)" % (servers.name(cfg), cfg.get("host")))
        files = [f.name for f in jd.iterdir() if f.is_file() and f.name not in SKIP_UP and not f.name.endswith(".tmp")]
        return pr.submit_job(jd, files, run_sh(root, meta["remote_script"]), {"solver": "openems"}, c=c, cfg=cfg)
    finally:
        if own:
            c.close()


def _status(jd: Path, **kw) -> None:
    d = dict(time=time.time(), **kw)
    tmp = jd / "status.json.tmp"
    tmp.write_text(json.dumps(d), encoding="utf-8")
    tmp.replace(jd / "status.json")


def _get_outputs(sf, rdir: str, ldir: Path) -> None:
    ldir.mkdir(parents=True, exist_ok=True)
    for a in sf.listdir_attr(rdir):
        if a.filename in SKIP_DOWN:
            continue
        r = posixpath.join(rdir, a.filename)
        if stat.S_ISDIR(a.st_mode or 0):
            _get_outputs(sf, r, ldir / a.filename)
        else:
            sf.get(r, str(ldir / a.filename))


def run_job(jd: str | Path, poll: float = 10.0, give_up_h: float = 48.0) -> int:
    """The follower (the job's script here): in the queue over there if not yet, follow, bring the outputs back."""
    from . import servers
    jd = Path(jd)
    info = oel.read_json(jd / "palace_remote.json")
    if not info.get("dir"):
        submit(jd)
        info = oel.read_json(jd / "palace_remote.json")
        cfg = servers.for_job(info)
        print("openEMS: simulazione inviata a %s (%s)" % (servers.name(cfg), cfg.get("host")), flush=True)
    else:
        cfg = servers.for_job(info)
        print("openEMS: seguo la simulazione già inviata a %s (%s)" % (servers.name(cfg), cfg.get("host")), flush=True)
    seen = {"started": None}

    def on_poll(started, pos, out):
        if not started:
            _status(jd, stage="server_queue", waiting_before=pos)
            return
        if seen["started"] is None:
            pr.mark_started(jd, started)
        seen["started"] = started
        st_, _, log = out.partition("@@LOG\n")
        try:
            d = json.loads(st_.strip() or "{}")
        except ValueError:
            d = {}
        if d:
            d.pop("pid", None)
            _status(jd, **{k: v for k, v in d.items() if k != "time"})
        if log.strip():
            (jd / "run.log").write_text(log, encoding="utf-8")

    code = pr.watch(jd, "cat status.json 2>/dev/null; echo; echo @@LOG; tail -c 40000 run.log 2>/dev/null",
                    on_poll, poll=poll, give_up_h=give_up_h)
    if code == 143:
        return code
    c = pr.connect(cfg)
    try:
        sf = c.open_sftp()
        try:
            _get_outputs(sf, info["dir"], jd)
        finally:
            sf.close()
        if code == 0 and (jd / "results.json").exists():
            pr.run(c, "rm -rf %s" % shlex.quote(info["dir"]), timeout=120)
    finally:
        c.close()
    return code


def start(job_dirs: list, start_at: float | None = None, name: str = "") -> str:
    """All the jobs go to the server's queue now (the PC may then be switched off); here only the followers, which
    do not wait for this PC's own openEMS runs. A job that cannot be sent now is sent by its follower."""
    from . import servers
    sent: dict = {}                                # jobs given to each server in this round: the next goes elsewhere
    for jd in job_dirs:
        prepare(jd)
        if (Path(jd) / "palace_remote.json").exists():
            continue
        try:
            cfg = servers.pick("openems", extra_load=sent)
            submit(jd, cfg=cfg)
            sent[cfg.get("id", "")] = sent.get(cfg.get("id", ""), 0) + 1
        except Exception as e:                     # noqa: BLE001 - its follower tries again
            print("openEMS remote submit:", e, file=sys.stderr)
    py = oel.own_python() or sys.executable
    return oel.start_batch(job_dirs, py, oel.OpenEMSInstall(), name=name, wait_others=False, _local=True)
