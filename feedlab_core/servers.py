# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""mm-FeedLab: more than one Linux server for Palace and openEMS (Ivan 9/12/2026: «Server 1, Server 2… nella rete
di casa o fuori»).

  * the list of servers lives in the settings («servers»); the single machine of the builds before 0.9
    (setting «palace_remote») becomes «Server 1» the first time;
  * a server is named by its place in the list (Server 1, Server 2…), with an optional note of the user;
  * probe(): one SSH round trip that tells system (Ubuntu / Debian and version), cores, RAM, disk, CPU use, the
    installed Palace / openEMS / OpenMPI versions and the queue over there (running and waiting jobs);
  * pick(): the first free server that has the solver installed (otherwise the one with the shortest queue);
  * for_job(): the server a job was sent to (palace_remote.json), to follow, stop or resume it there;
  * install_script(): the shell script that installs what a server is missing, for its distribution, to run by hand
    when FeedLab cannot (no sudo without password).
"""
from __future__ import annotations

import json
import re
import shlex
import threading
import time

from . import openems_local as oel
from . import product

SETTING = "servers"
OLD_SETTING = "palace_remote"                       # one machine, builds before 0.9
# tested for real: Ubuntu 24.04 (online server, 9/12/2026) and Debian 13 (server lent by a friend, 9/12/2026)
SUPPORTED = {"ubuntu": ("22.04", "24.04", "26.04"), "debian": ("12", "13")}
TESTED = {("ubuntu", "24.04"), ("debian", "13")}
_CACHE: dict = {}


# ------------------------------------------------------------------ the list
def _norm(s: dict) -> dict:
    return {"id": str(s.get("id") or ""), "host": str(s.get("host", "")).strip(), "user": str(s.get("user", "")).strip(),
            "port": int(s.get("port") or 22), "kind": s.get("kind") or "home", "label": str(s.get("label") or "").strip(),
            "enabled": s.get("enabled", True) is not False}


def all_servers() -> list[dict]:
    """The servers in their order (Server 1 first). The machine of older builds becomes Server 1."""
    if not product.SERVERS:                        # a program that computes on this PC only
        return []
    st = oel.load_settings()
    lst = st.get(SETTING)
    if lst is None:
        old = st.get(OLD_SETTING) or {}
        lst = [dict(old, id="s1")] if old.get("host") and old.get("user") else []
        if lst:
            oel.save_settings(**{SETTING: lst})
    return [_norm(s) for s in lst if s.get("host") and s.get("user")]


def name(cfg: dict) -> str:
    """«Server 2» (its place in the list), with the user's note: «Server 2 · casa»."""
    for i, s in enumerate(all_servers(), 1):
        if same(s, cfg):
            return "Server %d" % i + (" · " + s["label"] if s["label"] else "")
    return "%s@%s" % (cfg.get("user", "?"), cfg.get("host", "?"))


def same(a: dict, b: dict) -> bool:
    if a.get("id") and b.get("id"):
        return a["id"] == b["id"]
    return (a.get("host"), a.get("user"), int(a.get("port") or 22)) == (b.get("host"), b.get("user"),
                                                                       int(b.get("port") or 22))


def get(sid: str) -> dict:
    return next((s for s in all_servers() if s["id"] == sid), {})


def _save(lst: list[dict]) -> None:
    oel.save_settings(**{SETTING: lst})
    # older code paths (and the 0.8 web page pusher) read the single machine: keep it as Server 1
    first = next((s for s in lst if s.get("enabled", True)), None)
    oel.save_settings(**{OLD_SETTING: ({k: first[k] for k in ("host", "user", "port", "kind", "label")}
                                       if first else {})})
    _CACHE.clear()


def add(host: str, user: str, port: int = 22, kind: str = "home", label: str = "") -> dict:
    """Add a server (or update the one with the same address and user). Returns it."""
    lst = all_servers()
    new = _norm({"host": host, "user": user, "port": port, "kind": kind, "label": label})
    for s in lst:
        if same(s, new):
            s.update(kind=kind, label=label.strip() or s["label"])
            _save(lst)
            return s
    ids = {s["id"] for s in lst}
    n = 1
    while "s%d" % n in ids:
        n += 1
    new["id"] = "s%d" % n
    lst.append(new)
    _save(lst)
    return new


def update(sid: str, **kw) -> None:
    lst = all_servers()
    for s in lst:
        if s["id"] == sid:
            s.update({k: v for k, v in kw.items() if k in ("label", "kind", "enabled", "host", "user", "port")})
    _save(lst)


def remove(sid: str) -> None:
    _save([s for s in all_servers() if s["id"] != sid])


def move(sid: str, up: bool) -> None:
    lst = all_servers()
    i = next((k for k, s in enumerate(lst) if s["id"] == sid), None)
    j = (i - 1) if up else (i + 1) if i is not None else None
    if i is not None and 0 <= j < len(lst):
        lst[i], lst[j] = lst[j], lst[i]
        _save(lst)


def first() -> dict:
    return next((s for s in all_servers() if s["enabled"]), {})


def for_job(info: dict) -> dict:
    """The server a job was sent to (palace_remote.json: id, host, user, port); {} if it is no longer in the list."""
    if not info.get("host"):
        return {}
    for s in all_servers():
        if (info.get("sid") and s["id"] == info["sid"] and s["host"] == info["host"]) or \
                (s["host"] == info["host"] and s["user"] == info.get("user", s["user"]) and
                 s["port"] == int(info.get("port") or s["port"])):
            return s
    # removed from the list meanwhile: still reachable with what the job remembers (the key and the fingerprint stay)
    return _norm({"id": "", "host": info["host"], "user": info.get("user", ""), "port": info.get("port") or 22})


# ------------------------------------------------------------------ home network or internet (from the address)
_IP: dict = {}


def address(cfg: dict) -> tuple[str, str]:
    """(IP address, "lan" | "internet"): the address resolved here, and whether it is in the private ranges of a home
    network (192.168.x, 10.x, 172.16–31.x, also 100.64/10 of the VPNs). Ivan 9/12/2026: «si vede indirizzo IP? se
    fuori o se in casa LAN?»."""
    import ipaddress
    import socket
    h = cfg.get("host", "")
    if h not in _IP:
        try:
            ip = socket.getaddrinfo(h, None)[0][4][0]
        except OSError:
            ip = ""
        _IP[h] = ip
    ip = _IP[h]
    try:
        a = ipaddress.ip_address(ip)
        lan = a.is_private or a in ipaddress.ip_network("100.64.0.0/10")
        if a.is_loopback:
            lan = True
    except ValueError:
        return ip or h, (cfg.get("kind") == "home" and "lan") or "internet"
    return ip, "lan" if lan else "internet"


# ------------------------------------------------------------------ what a server has (one SSH round trip)
def _probe_script() -> str:
    from . import openems_remote as orr
    from . import palace_remote as pr
    p, o, j = pr.REMOTE_ROOT, orr.REMOTE_ROOT, pr.REMOTE_JOBS
    return (
        '. /etc/os-release 2>/dev/null; echo "@@OS $PRETTY_NAME"; echo "@@ID $ID"; echo "@@VER $VERSION_ID"\n'
        'echo "@@KERNEL $(uname -r)"; echo "@@ARCH $(uname -sm)"; echo "@@CORES $(nproc)"\n'
        'echo "@@MODEL $(grep -m1 "model name" /proc/cpuinfo | cut -d: -f2)"\n'
        "awk '/MemTotal/{t=$2}/MemAvailable/{a=$2}END{print \"@@MEM\",t,a}' /proc/meminfo\n"
        # the disk where the simulations run: the jobs folder (often a link to a bigger partition, e.g. 120 GB on
        # a VM whose / is 15 GB, Ivan 10/12/2026), else the FeedLab folder, else the home
        "x=~; for y in ~/FeedLab-Palace ~/{j}; do [ -e \"$y\" ] && x=$y; done; "
        "df -Pk \"$x/\" | awk 'NR==2{print \"@@DISK\",$2,$4,$6}'\n"
        "a=$(head -1 /proc/stat); sleep 0.4; b=$(head -1 /proc/stat)\n"
        "echo \"$a\" \"$b\" | awk '{t1=0;for(i=2;i<=9;i++)t1+=$i;i1=$5+$6;t2=0;for(i=13;i<=20;i++)t2+=$i;i2=$16+$17;"
        "d=t2-t1; printf \"@@CPU %.0f\\n\", (d>0 ? 100*(1-(i2-i1)/d) : 0)}'\n"
        'echo "@@UP $(cut -d. -f1 /proc/uptime)"\n'
        'echo "@@PALACE $(test -x ~/{p}/bin/palace-x86_64.bin && (cat ~/{p}/VERSION 2>/dev/null || echo "?"))"\n'
        'echo "@@PMPI $(cat ~/{p}/MPI 2>/dev/null)"\n'
        'echo "@@OPENEMS $(test -x ~/{o}/bin/openEMS && test -x ~/{o}/venv/bin/python && (cat ~/{o}/VERSION 2>/dev/null || echo "?"))"\n'
        'echo "@@OMPI $( (mpirun.openmpi --version || mpirun --version) 2>/dev/null | head -1)"\n'
        'echo "@@PBUILD $(cat ~/FeedLab-Palace/build/STATE 2>/dev/null)"\n'
        'echo "@@OBUILD $(cat ~/FeedLab-Palace/build-openems/STATE 2>/dev/null)"\n'
        'if [ "$(id -u)" = 0 ]; then echo "@@SUDO root"; elif sudo -n true 2>/dev/null; then echo "@@SUDO yes"; '
        'else echo "@@SUDO no"; fi\n'
        'for d in $(ls -1 ~/{j} 2>/dev/null | sort); do x=~/{j}/$d; [ -f $x/run.sh ] || continue; '
        '[ -f $x/rc ] && continue; [ -f $x/STOP ] && continue; '
        # cores in use NOW: CPU ticks of the job's processes over half a second (ps pcpu is the average since the
        # start, «2 core» for openEMS that runs on all 16, Ivan 10/12/2026), in hundredths of a core
        'if [ -f $x/started ]; then g=$(cat $x/pid 2>/dev/null); r=0; c=0; '
        'if [ -n "$g" ]; then t1=$(for q in $(pgrep -g "$g"); do cut -d")" -f2 /proc/$q/stat 2>/dev/null; done | awk \'{s+=$12+$13}END{print s+0}\'); '
        'sleep 0.5; t2=$(for q in $(pgrep -g "$g"); do cut -d")" -f2 /proc/$q/stat 2>/dev/null; done | awk \'{s+=$12+$13}END{print s+0}\'); '
        'r=$(ps -o rss= -g "$g" 2>/dev/null | awk \'{r+=$1}END{print r+0}\'); c=$(( (t2 - t1) * 200 / $(getconf CLK_TCK) )); fi; '
        'echo "@@RUN $d $(cat $x/started) $r $c $(tr -d \'\\n\' < $x/web.json 2>/dev/null)"; '
        'else echo "@@WAIT $d $(tr -d \'\\n\' < $x/web.json 2>/dev/null)"; fi; done\n'
    ).replace("{p}", p).replace("{o}", o).replace("{j}", j)


def parse_probe(out: str) -> dict:
    v: dict = {}
    run, wait = [], []
    for ln in out.splitlines():
        m = re.match(r"^@@(\w+) ?(.*)$", ln)
        if not m:
            continue
        k, val = m.group(1), m.group(2).strip()
        if k == "RUN":
            w = val.split(" ", 4)
            nums = [int(x) if re.fullmatch(r"\d+", x) else 0 for x in (w + ["", "", ""])[1:4]]
            run.append({"job": w[0], "started": float(nums[0]), "rss_gb": nums[1] / 2 ** 20,
                        "cores_used": nums[2] / 100.0, **_web(w[4] if len(w) > 4 else "")})
        elif k == "WAIT":
            w = val.split(" ", 1)
            wait.append({"job": w[0], **_web(w[1] if len(w) > 1 else "")})
        else:
            v[k] = val

    def num(k, i=0, f=float):
        try:
            return f(v.get(k, "").split()[i])
        except (ValueError, IndexError):
            return 0
    om = re.search(r"(\d+\.\d+(\.\d+)?)", v.get("OMPI", ""))
    did, ver = v.get("ID", "").lower(), v.get("VER", "")
    return {"ok": True, "os": v.get("OS", "") or "?", "distro": did, "version": ver, "kernel": v.get("KERNEL", ""),
            "arch": v.get("ARCH", ""), "cores": num("CORES", f=int), "cpu_model": " ".join(v.get("MODEL", "").split()),
            "ram_gb": num("MEM") / 2 ** 20, "ram_free_gb": num("MEM", 1) / 2 ** 20,
            "disk_gb": num("DISK") / 2 ** 20, "free_gb": num("DISK", 1) / 2 ** 20, "cpu_pct": num("CPU", f=int),
            "disk_mount": (v.get("DISK", "").split() + ["", "", ""])[2],
            "uptime_s": num("UP", f=int), "palace": v.get("PALACE", ""), "palace_mpi": v.get("PMPI", ""),
            "openems": v.get("OPENEMS", ""), "openmpi": om.group(1) if om and re.search(r"Open ?MPI|OpenRTE", v.get("OMPI", "")) else "",
            "palace_build": v.get("PBUILD", ""), "openems_build": v.get("OBUILD", ""), "sudo": v.get("SUDO", ""),
            "supported": ver in SUPPORTED.get(did, ()), "tested": (did, ver) in TESTED,
            "running": run, "waiting": wait, "time": time.time()}


def _web(s: str) -> dict:
    try:
        d = json.loads(s) if s.strip() else {}
    except ValueError:
        d = {}
    return {"title": d.get("title", ""), "solver": d.get("solver", "openems"), "est_time_s": d.get("est_time_s")}


# ------------------------------------------------------------------ live state, never on the page's time
# Ivan 10/12/2026 «è lentissima questa pagina»: every rerun opened a new SSH connection to every server and waited
# for its probe. Now one SSH connection per server stays open and is reused, and the probe runs in a background
# thread: the page only reads the last result (latest) and never waits for the network.
_POOL: dict = {}
_POOL_LOCK = threading.Lock()
_KEY_LOCKS: dict = {}
_BUSY: set = set()


def conn(cfg: dict, timeout: float = 10):
    """The open SSH connection to this server, made once and reused (keep-alive every 30 s)."""
    from . import palace_remote as pr
    k = _key(cfg)
    with _POOL_LOCK:
        lock = _KEY_LOCKS.setdefault(k, threading.Lock())
    with lock:
        c = _POOL.get(k)
        if c is not None:
            t = c.get_transport()
            if t is not None and t.is_active():
                return c
            drop(cfg)
        c = pr.connect(cfg, timeout=timeout)
        t = c.get_transport()
        if t is not None:
            t.set_keepalive(30)
        _POOL[k] = c
        return c


def drop(cfg: dict) -> None:
    """Forget (and close) the shared connection, e.g. after an error: the next call makes a new one."""
    c = _POOL.pop(_key(cfg), None)
    if c is not None:
        try:
            c.close()
        except Exception:                           # noqa: BLE001
            pass


def run_shared(cfg: dict, cmd: str, timeout: float = 60) -> tuple[int, str]:
    """Run a command on the shared connection; one new try with a fresh connection if the old one died."""
    from . import palace_remote as pr
    try:
        return pr.run(conn(cfg), cmd, timeout=timeout)
    except Exception:                               # noqa: BLE001
        drop(cfg)
        return pr.run(conn(cfg), cmd, timeout=timeout)


def probe(cfg: dict, timeout: float = 10, c=None) -> dict:
    """What the server has and is doing now; {'ok': False, 'error'} when it does not answer. Waits for the
    network: the page uses latest() instead."""
    from . import palace_remote as pr
    try:
        out = pr.run(c, _probe_script(), timeout=60)[1] if c is not None else run_shared(cfg, _probe_script())[1]
    except Exception as e:                          # noqa: BLE001
        p = {"ok": False, "error": str(e), "time": time.time()}
        _CACHE[_key(cfg)] = p
        return p
    p = parse_probe(out)
    _CACHE[_key(cfg)] = p
    return p


def _key(cfg: dict) -> tuple:
    return cfg.get("host"), cfg.get("user"), int(cfg.get("port") or 22)


def refresh(cfg: dict) -> None:
    """Probe this server again in the background (one probe at a time per server)."""
    k = _key(cfg)
    with _POOL_LOCK:
        if k in _BUSY:
            return
        _BUSY.add(k)

    def _go():
        try:
            probe(dict(cfg))
        finally:
            _BUSY.discard(k)
    threading.Thread(target=_go, daemon=True, name="feedlab-probe-%s" % (cfg.get("host") or "")).start()


def latest(cfg: dict, max_age: float = 8, wait: float = 0) -> dict:
    """The last probe of this server, at once; a new one starts in the background when it is older than max_age.
    {'ok': None, 'loading': True} until the first one arrives (or wait up to «wait» seconds for it)."""
    k = _key(cfg)
    p = _CACHE.get(k)
    if not p or time.time() - p.get("time", 0) > max_age:
        refresh(cfg)
    if not p and wait > 0:
        end = time.time() + wait
        while time.time() < end and not _CACHE.get(k):
            time.sleep(0.05)
        p = _CACHE.get(k)
    return p or {"ok": None, "loading": True, "time": 0}


_BG: dict = {}


def bg(key, fn, max_age: float = 30, wait: float = 4, default=None):
    """Last result of fn() at once, refreshed in a background thread when older than max_age: for anything a page
    shows that needs the network (Ivan 10/12/2026: no SSH while a page is drawn). Waits up to «wait» seconds only
    the very first time."""
    now = time.time()
    v = _BG.get(key)
    if (v is None or now - v[0] > max_age) and key not in _BUSY:
        _BUSY.add(key)

        def _go():
            try:
                r = fn()
            except Exception as e:                  # noqa: BLE001
                r = default if default is not None else {"ok": False, "error": str(e), "message": str(e)}
            finally:
                _BUSY.discard(key)
            _BG[key] = (time.time(), r)
        threading.Thread(target=_go, daemon=True, name="feedlab-bg").start()
    if v is None and wait > 0:
        end = time.time() + wait
        while time.time() < end and key not in _BG:
            time.sleep(0.05)
        v = _BG.get(key)
    return v[1] if v else default


def bg_forget(prefix=None) -> None:
    for k in [k for k in _BG if prefix is None or (isinstance(k, tuple) and k[0] == prefix)]:
        _BG.pop(k, None)


def cached(cfg: dict, max_age: float = 30) -> dict:
    p = _CACHE.get(_key(cfg))
    if p and time.time() - p.get("time", 0) < max_age:
        return p
    return probe(cfg)


def checks(p: dict) -> list[dict]:
    """«Controlla server»: the rows (ok True/False/None, detail, fix) from a probe."""
    if not p.get("ok"):
        return [{"name": "Collegamento SSH", "ok": False, "detail": p.get("error", "?"),
                 "fix": "Controlla che il server sia acceso e raggiungibile, che SSH sia attivo e che l'indirizzo "
                        "sia giusto. Se la chiave di FeedLab non è più accettata, collegalo di nuovo con la password."}]
    rows = [{"name": "Collegamento SSH", "ok": True, "detail": "chiave di FeedLab accettata", "fix": ""}]
    dname = {"ubuntu": "Ubuntu", "debian": "Debian"}.get(p["distro"], p["distro"] or "?")
    rows.append({"name": "Sistema", "ok": p["supported"] if p["distro"] in SUPPORTED else False,
                 "detail": "%s · kernel %s" % (p["os"], p["kernel"]) +
                           ("" if p["tested"] or not p["supported"] else " (supportato, non ancora provato)"),
                 "fix": "Sono supportati Ubuntu %s e Debian %s, su processori Intel/AMD a 64 bit."
                        % (" / ".join(SUPPORTED["ubuntu"]), " / ".join(SUPPORTED["debian"]))
                        if dname else ""})
    rows.append({"name": "Processori", "ok": p["cores"] >= 4 if p["cores"] else None,
                 "detail": "%d core%s" % (p["cores"], " · " + p["cpu_model"] if p["cpu_model"] else ""),
                 "fix": "Con meno di 4 core le simulazioni diventano lente."})
    rows.append({"name": "Memoria RAM", "ok": p["ram_gb"] >= 15 if p["ram_gb"] else None,
                 "detail": "%.0f GB (%.0f liberi)" % (p["ram_gb"], p["ram_free_gb"]),
                 "fix": "Con meno di 16 GB si usa la maglia «Prova veloce»; per la parabola intera servono 32 GB."})
    need = 5 if (p["palace"] and p["openems"]) else 25
    rows.append({"name": "Spazio libero", "ok": p["free_gb"] >= need if p["disk_gb"] else None,
                 "detail": "%.0f GB liberi su %.0f GB" % (p["free_gb"], p["disk_gb"]),
                 "fix": "Per compilare Palace e openEMS servono circa 25 GB liberi nella cartella dell'utente; poi "
                        "1–3 GB per ogni simulazione in corso."})
    rows.append({"name": "Amministratore", "ok": p["sudo"] in ("root", "yes"),
                 "detail": {"root": "utente root", "yes": "sudo senza password", "no": "no"}.get(p["sudo"], "?"),
                 "fix": "Per installare i pacchetti FeedLab usa sudo senza password. Altrimenti scarica lo script "
                        "di installazione qui sotto e fallo eseguire una volta a chi gestisce il server."})
    rows.append(_solver_row("Palace", p["palace"], p["palace_build"], "30–60 minuti"))
    if p["palace"] and p["palace_mpi"] != "openmpi":
        rows.append({"name": "Calcolo in parallelo", "ok": None, "detail": "no: Palace compilato con MPICH",
                     "fix": "Ricompila Palace: con OpenMPI usa tutti i core.", "rebuild": "palace"})
    rows.append({"name": "OpenMPI", "ok": bool(p["openmpi"]) if p["palace"] or p["openmpi"] else None,
                 "detail": ("versione " + p["openmpi"]) if p["openmpi"] else "non installato",
                 "fix": "Si installa insieme a Palace."})
    rows.append(_solver_row("openEMS", p["openems"], p["openems_build"], "10–20 minuti"))
    return rows


def _solver_row(n: str, ver: str, build: str, how_long: str) -> dict:
    if build == "running":
        return {"name": n, "ok": None, "detail": "in compilazione sul server", "fix": "", "building": n.lower()}
    if not ver and build == "error":
        return {"name": n, "ok": False, "detail": "compilazione non riuscita (vedi il terminale)",
                "fix": "Premi di nuovo «Installa %s» (riprova da capo)." % n, "install": n.lower()}
    return {"name": n, "ok": bool(ver), "detail": ("versione " + ver) if ver else "non installato",
            "fix": "" if ver else "Premi «Installa %s» (%s, una volta sola)." % (n, how_long),
            **({} if ver else {"install": n.lower()})}


# ------------------------------------------------------------------ where the next simulation goes
def ready_for(p: dict, solver: str) -> bool:
    return bool(p.get("ok") and (p.get("palace") if solver == "palace" else p.get("openems")))


CHOICE = "server_choice"     # settings: {solver: server id} chosen in «Nuova analisi»; missing/"" = first free


def chosen(solver: str) -> str:
    sid = (oel.load_settings().get(CHOICE) or {}).get(solver, "")
    return sid if sid and get(sid).get("enabled") else ""


def choose(solver: str, sid: str) -> None:
    ch = dict(oel.load_settings().get(CHOICE) or {})
    ch[solver] = sid or ""
    oel.save_settings(**{CHOICE: ch})


def pick(solver: str, extra_load: dict | None = None, max_age: float = 20) -> dict:
    """The server for a new simulation: the first one (in the list order) with the solver installed and nothing
    running or waiting; if all are busy, the one with the shortest queue. extra_load: {server id: jobs already sent
    in this round}. Raises palace_remote.RemoteError when no server can take it."""
    from . import palace_remote as pr
    sid = chosen(solver)
    if sid:                                       # the server chosen by the user: its queue, even if busy
        s = get(sid)
        p = cached(s, max_age)
        if ready_for(p, solver):
            return s
        raise pr.RemoteError("%s non è pronto per %s (%s)" % (name(s), {"palace": "Palace"}.get(solver, "openEMS"),
                                                              p.get("error") or "%s non installato" % solver))
    best, best_n = None, None
    seen = []
    for s in all_servers():
        if not s["enabled"]:
            continue
        p = cached(s, max_age)
        seen.append("%s: %s" % (name(s), p.get("error") or ("pronto" if ready_for(p, solver) else
                                                             "%s non installato" % solver)))
        if not ready_for(p, solver):
            continue
        n = len(p["running"]) + len(p["waiting"]) + (extra_load or {}).get(s["id"], 0)
        if n == 0:
            return s
        if best_n is None or n < best_n:
            best, best_n = s, n
    if best:
        return best
    raise pr.RemoteError("nessun server pronto per %s (%s)" % ({"palace": "Palace"}.get(solver, "openEMS"),
                                                               "; ".join(seen) or "nessun server impostato"))


# ------------------------------------------------------------------ remove Palace or openEMS (Ivan 10/12/2026)
UNINSTALL_BUSY = "Su {n} c'è un'installazione o una simulazione di {w} in corso: aspetta che finisca."


def uninstall_cmd(w: str) -> str:
    """Shell command that removes FeedLab's own Palace (or openEMS) and its build folder from the server.
    A folder that is a link (e.g. to a bigger disk) is emptied, not deleted. Packages (OpenMPI…) stay.
    Prints BUSY and touches nothing while a build or a simulation of that solver runs."""
    from . import openems_remote, palace_remote
    if w == "palace":
        dirs, build, run = (palace_remote.REMOTE_ROOT, palace_remote.BUILD_DIR), palace_remote.BUILD_DIR, r"palace-x86_64\.bin"
    else:
        dirs, build, run = (openems_remote.REMOTE_ROOT, openems_remote.BUILD_DIR), openems_remote.BUILD_DIR, r"bin/openEMS( |$)"
    q = " ".join('"$HOME/%s"' % d for d in dirs)
    busy = "[%s]%s/build\\.sh|[%s]%s" % (build[0], build[1:], run[0], run[1:])   # [x]… so pgrep skips this shell
    return ('if pgrep -f %s >/dev/null; then echo BUSY; exit 0; fi; '
            'for d in %s; do [ -e "$d" ] || continue; find "$d/" -mindepth 1 -delete; [ -L "$d" ] || rmdir "$d"; done; '
            'echo REMOVED' % (shlex.quote(busy), q))


def uninstall(s: dict, w: str) -> str:
    """Remove Palace or openEMS from server s; returns the message to show."""
    from . import i18n, palace_remote
    _, out = run_shared(s, uninstall_cmd(w), timeout=600)
    refresh(s)
    sw = "Palace" if w == "palace" else "openEMS"
    if "BUSY" in out:
        raise RuntimeError(i18n.tr(UNINSTALL_BUSY).format(n=name(s), w=sw))
    if "REMOVED" not in out:
        raise RuntimeError(out.strip()[-300:] or "?")
    return i18n.tr("{w} rimosso da {n}.").format(w=sw, n=name(s))


# ------------------------------------------------------------------ install script for what is missing
def install_script(p: dict, what: list[str] | None = None) -> str:
    """A shell script that installs, on this server's distribution, what it is missing (Palace with OpenMPI,
    openEMS): to run once by the server's owner, `sudo sh feedlab-install.sh` or as the user FeedLab logs in with
    (then it asks sudo for the packages). FeedLab sees the result as if it had installed them itself."""
    from . import openems_remote as orr
    from . import palace_remote as pr
    what = what or [w for w in ("palace", "openems") if not p.get(w)]
    did, ver = p.get("distro", ""), p.get("version", "")
    lines = ["#!/bin/sh",
             "# %s: installs %s on %s %s (generated %s)" % (product.NAME, " + ".join(what) or "nothing",
                                                                    did or "linux", ver, time.strftime("%Y-%m-%d")),
             "# Run it as the user FeedLab logs in with (it uses sudo for the packages), or as root.",
             "set -e"]
    pk = []
    if "palace" in what:
        pk += pr.APT.split()
    if "openems" in what:
        pk += orr.APT.split()
    if did == "debian":                              # minimal Debian: no sudo, no curl by default
        pk += ["sudo", "curl", "ca-certificates", "git"]
    pk = list(dict.fromkeys(pk))
    lines += ['S=""; [ "$(id -u)" = 0 ] || S=sudo',
              "export DEBIAN_FRONTEND=noninteractive",
              "$S apt-get update",
              "$S apt-get install -y --no-install-recommends " + " ".join(pk) if pk else "true"]
    for w in what:
        if w == "palace":
            d, script = pr.BUILD_DIR, pr.build_script()
        else:
            d, script = orr.BUILD_DIR, orr.build_script()
        lines += ['mkdir -p "$HOME/%s"' % d,
                  "cat > \"$HOME/%s/build.sh\" <<'FEEDLAB_EOF'" % d, script.rstrip("\n"), "FEEDLAB_EOF",
                  'echo "=== %s ==="' % w,
                  'sh "$HOME/{d}/build.sh" 2>&1 | tee "$HOME/{d}/build.log"'.format(d=d)]
    lines += ['echo "FeedLab: fatto. In %s premi «Controlla server»."' % product.NAME, ""]
    return "\n".join(lines)


DISK_HINT = ("Nella cartella dell'utente restano solo {g:.0f} GB liberi. Se sul disco del server c'è spazio non usato, "
             "chi gestisce il server può montarlo e collegarci le cartelle ~/FeedLab-Palace e ~/.local/share.")


def disk_hint(p: dict) -> str:
    """When the home is small but the disk is bigger: say how to give FeedLab the space (no change made)."""
    if p.get("ok") and p.get("disk_gb", 0) and p["free_gb"] < 25:
        from . import i18n
        return i18n.tr(DISK_HINT).format(g=p["free_gb"])
    return ""


def quote(s: str) -> str:
    return shlex.quote(s)
