# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Palace on another Linux machine, reached with SSH: the home PC on the local network, an always-on PC lent by a
friend or another user, or an online server (for example a Contabo VPS). Nothing is installed on the user's PC.

What the user gives once: the address, the user name and the password. FeedLab then
  * makes its own SSH key (ed25519, in its settings folder) and copies the public half into ~/.ssh/authorized_keys
    of the other machine, so the password is used once and never saved;
  * remembers the machine's fingerprint (its own known_hosts file) and refuses to connect if it changes;
  * checks the machine (Linux x86-64, cores, RAM, free disk, Palace);
  * installs Palace in ~/.local/share/FeedLab-Palace/palace (the same ready-made archive as on Linux: nothing to
    install with apt, no root needed). The other machine downloads it itself; without internet there, FeedLab
    uploads it;
  * for each analysis: the mesh is made here (Gmsh), mesh.msh + palace.json go to ~/FeedLab-Palace/jobs/<job>,
    Palace runs there with nohup (it goes on if the connection drops or FeedLab is closed), FeedLab follows the
    log and brings back postpro/ and palace.log; then the folder over there is deleted.

The machine needs only: Linux x86-64 (Ubuntu 24.04 LTS tested), the SSH server (`sudo apt install openssh-server`)
and a user. Needs the paramiko package (in the PRO builds).
"""
from __future__ import annotations

import json
import posixpath
import re
import shlex
import socket
import stat
import time
from pathlib import Path

from . import openems_local as oel

REMOTE_ROOT = ".local/share/FeedLab-Palace/palace"      # relative to the user's home over there
REMOTE_JOBS = "FeedLab-Palace/jobs"
KEY_NAME = "palace_ssh_key"
KNOWN = "palace_known_hosts"
SETTING = "palace_remote"                               # {"host", "port", "user", "label", "kind"}
KINDS = {"home": "🏠 PC Linux in rete (casa, un amico)", "cloud": "☁️ Server online (es. Contabo)"}


class RemoteError(RuntimeError):
    pass


# ------------------------------------------------------------------ settings and key
def config() -> dict:
    c = oel.load_settings().get(SETTING) or {}
    return c if c.get("host") and c.get("user") else {}


def save_config(host: str, user: str, port: int = 22, kind: str = "home", label: str = "") -> dict:
    c = {"host": host.strip(), "user": user.strip(), "port": int(port or 22), "kind": kind, "label": label.strip()}
    oel.save_settings(**{SETTING: c})
    return c


def forget() -> None:
    """Forget the machine (the key stays: it can be reused for another one)."""
    oel.save_settings(**{SETTING: {}})


def key_path() -> Path:
    return oel.config_dir() / KEY_NAME


def ensure_key() -> tuple[Path, str]:
    """FeedLab's own SSH key: (private key file, public line «ssh-ed25519 AAAA... FeedLab»)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    p = key_path()
    if p.exists():
        k = serialization.load_ssh_private_key(p.read_bytes(), password=None)
    else:
        k = Ed25519PrivateKey.generate()
        p.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                                      serialization.NoEncryption()))
        try:
            p.chmod(0o600)
        except OSError:
            pass
    pub = k.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()
    return p, pub + " FeedLab-Palace"


def parse_address(s: str) -> tuple[str, str, int]:
    """«ivan@192.168.1.50:2222», «192.168.1.50», «server.example.org» -> (user or '', host, port)."""
    s = (s or "").strip()
    s = re.sub(r"^ssh://", "", s)
    user = ""
    if "@" in s:
        user, s = s.rsplit("@", 1)
    port = 22
    m = re.match(r"^\[(.+)\](?::(\d+))?$", s) or re.match(r"^([^:]+)(?::(\d+))?$", s)
    if m:
        s, port = m.group(1), int(m.group(2) or 22)
    return user, s.strip(), port


# ------------------------------------------------------------------ connection
def _client():
    import paramiko
    c = paramiko.SSHClient()
    kh = oel.config_dir() / KNOWN
    if kh.exists():
        c.load_host_keys(str(kh))
    return c, kh


def connect(cfg: dict | None = None, password: str | None = None, timeout: float = 15, trust_new: bool = False):
    """An open paramiko SSHClient. With a password (first time): logs in with it and copies FeedLab's key.
    trust_new: accept and remember a machine never seen before (first connection, after the user saw it)."""
    import paramiko
    cfg = cfg or config()
    if not cfg:
        raise RemoteError("nessuna macchina Linux impostata")
    c, kh = _client()

    class _Policy(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            if not trust_new:
                raise RemoteError("macchina mai vista: premi «Collega» per riconoscerla")
            client.get_host_keys().add(hostname, key.get_name(), key)
            client.save_host_keys(str(kh))

    c.set_missing_host_key_policy(_Policy())
    kp, pub = ensure_key()
    try:
        if password:
            c.connect(cfg["host"], port=int(cfg.get("port") or 22), username=cfg["user"], password=password,
                      timeout=timeout, banner_timeout=timeout, auth_timeout=timeout, look_for_keys=False,
                      allow_agent=False)
            _authorize(c, pub)
        else:
            c.connect(cfg["host"], port=int(cfg.get("port") or 22), username=cfg["user"], key_filename=str(kp),
                      timeout=timeout, banner_timeout=timeout, auth_timeout=timeout, look_for_keys=False,
                      allow_agent=False)
    except paramiko.BadHostKeyException as e:
        raise RemoteError("ATTENZIONE: la macchina %s non è più quella di prima (impronta cambiata). Se l'hai "
                          "reinstallata, premi «Dimentica la macchina» e collegala di nuovo." % cfg["host"]) from e
    except paramiko.AuthenticationException as e:
        raise RemoteError("utente o password non accettati" if password else
                          "la chiave di FeedLab non è accettata: scrivi la password e premi «Collega»") from e
    except (socket.timeout, TimeoutError) as e:
        raise RemoteError("%s non risponde (acceso? indirizzo giusto? SSH attivo?)" % cfg["host"]) from e
    except (socket.gaierror, OSError) as e:
        raise RemoteError("non raggiungo %s: %s" % (cfg["host"], e)) from e
    except paramiko.SSHException as e:
        raise RemoteError("SSH: %s" % e) from e
    return c


def fingerprint(c) -> str:
    """SHA256 fingerprint of the machine's key, as ssh-keygen -l shows it."""
    import base64
    import hashlib
    k = c.get_transport().get_remote_server_key()
    return "%s SHA256:%s" % (k.get_name(), base64.b64encode(hashlib.sha256(k.asbytes()).digest()).decode().rstrip("="))


def _authorize(c, pub: str) -> None:
    body = pub.split()[1]
    cmd = ("umask 077; mkdir -p ~/.ssh && touch ~/.ssh/authorized_keys && "
           "(grep -q %s ~/.ssh/authorized_keys || echo %s >> ~/.ssh/authorized_keys)"
           % (shlex.quote(body), shlex.quote(pub)))
    rc, out = run(c, cmd, timeout=30)
    if rc != 0:
        raise RemoteError("non riesco a copiare la chiave di FeedLab: " + out[-300:])


def run(c, cmd: str, timeout: float = 120) -> tuple[int, str]:
    """(exit code, stdout+stderr) of a shell command over there."""
    _, so, se = c.exec_command(cmd, timeout=timeout)
    out = so.read().decode("utf-8", "ignore") + se.read().decode("utf-8", "ignore")
    return so.channel.recv_exit_status(), out


def first_connect(address: str, user: str, password: str, kind: str = "home", label: str = "") -> dict:
    """The «Collega» button: address (also user@host:port), user, password -> key copied, machine saved.
    Returns {'ok', 'fingerprint', 'message'}."""
    u, host, port = parse_address(address)
    user = (user or u).strip()
    if not host or not user:
        raise RemoteError("scrivi l'indirizzo e il nome utente")
    cfg = {"host": host, "user": user, "port": port}
    c = connect(cfg, password=password or None, trust_new=True)
    try:
        fp = fingerprint(c)
    finally:
        c.close()
    save_config(host, user, port, kind, label)
    return {"ok": True, "fingerprint": fp, "message": "Collegato a %s@%s (chiave di FeedLab copiata)" % (user, host)}


# ------------------------------------------------------------------ checks and detection
def _probe(c) -> dict:
    script = ("uname -sm; nproc; awk '/MemTotal/{print $2}' /proc/meminfo; df -Pk ~ | awk 'NR==2{print $4}'; "
              "(cat %s/VERSION 2>/dev/null && test -x %s/bin/palace-x86_64.bin && echo PALACE) || echo NOPALACE; "
              "(command -v curl || command -v wget || echo NODL) | tail -1; "
              ". /etc/os-release 2>/dev/null; echo \"$PRETTY_NAME\"" % (REMOTE_ROOT, REMOTE_ROOT))
    rc, out = run(c, script, timeout=60)
    ln = out.strip().splitlines()
    p = {"os": ln[0] if ln else "?", "cores": 0, "ram_gb": 0.0, "free_gb": 0.0, "palace": "", "dl": "",
         "distro": ln[-1] if ln else ""}
    try:
        p["cores"] = int(ln[1])
        p["ram_gb"] = int(ln[2]) / 2 ** 20
        p["free_gb"] = int(ln[3]) / 2 ** 20
        if "PALACE" in ln:
            i = ln.index("PALACE")
            p["palace"] = ln[i - 1].strip() if i > 4 else "?"
        p["dl"] = "" if "NODL" in out else posixpath.basename(ln[-2].strip())
    except (ValueError, IndexError):
        pass
    return p


def checks(password: str | None = None) -> list[dict]:
    """What the other machine has, each with ok / detail / how to fix (like palace_local.checks)."""
    cfg = config()
    if not cfg:
        return [{"name": "Macchina Linux", "ok": False, "detail": "non impostata",
                 "fix": "Scrivi indirizzo, utente e password e premi «Collega»."}]
    out = []
    try:
        c = connect(cfg, password=password)
    except RemoteError as e:
        return [{"name": "Collegamento SSH", "ok": False, "detail": str(e),
                 "fix": "Controlla che la macchina sia accesa e raggiungibile, che il server SSH sia attivo "
                        "(sudo apt install openssh-server) e che l'indirizzo sia giusto."}]
    try:
        p = _probe(c)
    finally:
        c.close()
    out.append({"name": "Collegamento SSH", "ok": True, "detail": "%s@%s" % (cfg["user"], cfg["host"]), "fix": ""})
    x86 = p["os"].endswith("x86_64")
    out.append({"name": "Linux a 64 bit (x86-64)", "ok": x86 and p["os"].startswith("Linux"),
                "detail": "%s — %s" % (p["distro"] or p["os"], p["os"]),
                "fix": "Palace di FeedLab è per Linux su processori Intel/AMD a 64 bit (non ARM)."})
    out.append({"name": "Processori", "ok": p["cores"] >= 4 if p["cores"] else None, "detail": str(p["cores"]),
                "fix": "Con meno di 4 core le analisi diventano lente."})
    out.append({"name": "Memoria RAM", "ok": p["ram_gb"] >= 15 if p["ram_gb"] else None,
                "detail": "%.0f GB" % p["ram_gb"] if p["ram_gb"] else "?",
                "fix": "Con meno di 16 GB si simula il feed con la maglia «Prova veloce»; per la parabola intera "
                       "servono 32 GB."})
    out.append({"name": "Spazio libero", "ok": p["free_gb"] >= 5 if p["free_gb"] else None,
                "detail": "%.0f GB" % p["free_gb"] if p["free_gb"] else "?",
                "fix": "Servono circa 1 GB per Palace più 1–3 GB per ogni simulazione in corso."})
    out.append({"name": "Palace", "ok": bool(p["palace"]), "detail": ("versione " + p["palace"]) if p["palace"]
                else "non installato", "fix": "Premi «Installa Palace su quella macchina»."})
    return out


def find() -> dict:
    """Like palace_local.find(): {'ok', 'where': 'remote', 'version', 'root', 'message', 'cores'}"""
    cfg = config()
    if not cfg:
        return {"ok": False, "where": "", "version": "", "root": "", "message": "Nessuna macchina Linux collegata"}
    name = "%s@%s" % (cfg["user"], cfg["host"])
    try:
        c = connect(cfg)
        try:
            p = _probe(c)
            _, home = run(c, "echo $HOME", timeout=20)
        finally:
            c.close()
    except Exception as e:                         # noqa: BLE001
        return {"ok": False, "where": "", "version": "", "root": "", "message": "%s: %s" % (name, e)}
    if p["palace"]:
        return {"ok": True, "where": "remote", "version": p["palace"], "cores": p["cores"],
                "root": posixpath.join(home.strip(), REMOTE_ROOT),
                "message": "Palace %s pronto su %s (%d core, %.0f GB)" % (p["palace"], name, p["cores"], p["ram_gb"])}
    return {"ok": False, "where": "", "version": "", "root": "", "message": "%s collegato, Palace non installato" % name}


# ------------------------------------------------------------------ installation over there
def install(tar_path: str | Path | None = None, log=print, progress=None) -> dict:
    """Puts Palace on the other machine. Without a local archive: the other machine downloads it from GitHub;
    if it cannot (no internet, no curl/wget), FeedLab downloads it here and uploads it."""
    from . import palace_local
    c = connect()
    try:
        _, home = run(c, "echo $HOME", timeout=20)
        home = home.strip()
        dest = posixpath.join(home, posixpath.dirname(REMOTE_ROOT))
        tgz = posixpath.join(dest, "palace.tar.gz")
        run(c, "mkdir -p %s" % shlex.quote(dest), timeout=30)
        got = False
        if tar_path is None:
            a = _linux_asset()
            log("Il PC Linux scarica %s (%.0f MB) da %s" % (a["name"], a["size"] / 1e6, a["tag"]))
            dl = ("(command -v curl >/dev/null && curl -fsSL -o {t} {u}) || "
                  "(command -v wget >/dev/null && wget -q -O {t} {u})").format(t=shlex.quote(tgz),
                                                                               u=shlex.quote(a["url"]))
            rc, out = run(c, dl, timeout=3600)
            got = rc == 0
            if not got:
                log("Il PC Linux non riesce a scaricarlo (%s): lo scarico qui e lo mando" % out.strip()[-200:])
                import tempfile
                tar_path = Path(tempfile.gettempdir()) / a["name"]
                oel.download(a["url"], tar_path, progress=progress)
        if not got:
            tar_path = Path(tar_path)
            if not palace_local.ASSET_RE.match(tar_path.name):
                raise RemoteError("serve l'archivio palace-…-linux-x86_64.tar.gz")
            log("Mando %s (%.0f MB)" % (tar_path.name, tar_path.stat().st_size / 1e6))
            sf = c.open_sftp()
            try:
                sf.put(str(tar_path), tgz, callback=(lambda d, t: progress(d / t if t else 0)) if progress else None)
            finally:
                sf.close()
        rc, out = run(c, "cd {d} && rm -rf palace && tar -xzf palace.tar.gz && rm -f palace.tar.gz && "
                         "test -x palace/bin/palace-x86_64.bin".format(d=shlex.quote(dest)), timeout=900)
        if rc != 0:
            raise RemoteError("archivio non estratto: " + out[-300:])
        rc, out = run(c, "cd %s && bin/mpiexec -n 1 bin/palace-x86_64.bin --help" % shlex.quote(
            posixpath.join(home, REMOTE_ROOT)), timeout=300)
        ok = "palace" in out.lower() or "usage" in out.lower()
    finally:
        c.close()
    f = find()
    f["test"] = {"ok": ok, "message": "Palace parte" if ok else out[-400:]}
    log(f["message"])
    log("Prova: " + f["test"]["message"])
    return f


def _linux_asset() -> dict:
    """The newest Linux Palace archive (the same one native Linux installs), whatever system this PC runs."""
    from . import palace_local
    old = palace_local.IS_WIN
    try:
        palace_local.IS_WIN = False                 # latest_asset picks the archive for "this system"
        return palace_local.latest_asset()
    finally:
        palace_local.IS_WIN = old


# ------------------------------------------------------------------ runs
INPUTS = ("mesh.msh", "palace.json")


def _remote_job(home: str, jd: Path) -> str:
    return posixpath.join(home, REMOTE_JOBS, jd.name)


def _get_tree(sf, rdir: str, ldir: Path) -> None:
    ldir.mkdir(parents=True, exist_ok=True)
    for a in sf.listdir_attr(rdir):
        r = posixpath.join(rdir, a.filename)
        if stat.S_ISDIR(a.st_mode or 0):
            _get_tree(sf, r, ldir / a.filename)
        else:
            sf.get(r, str(ldir / a.filename))


def run_palace(jd: str | Path, np_: int = 0, threads: int = 0, poll: float = 10.0, give_up_h: float = 48.0) -> int:
    """Runs Palace for the job folder on the other machine (blocking, like palace_local.run_palace): upload, nohup
    start, follow, bring back postpro/ and palace.log. A dropped connection is retried (the run goes on over
    there) for up to give_up_h hours."""
    jd = Path(jd)
    cfg = config()
    c = connect(cfg)
    _, home = run(c, "echo $HOME", timeout=20)
    home = home.strip()
    root = posixpath.join(home, REMOTE_ROOT)
    rj = _remote_job(home, jd)
    rc, out = run(c, "nproc && test -x %s/bin/palace-x86_64.bin" % shlex.quote(root), timeout=30)
    if rc != 0:
        c.close()
        raise RemoteError("Palace non è installato su %s" % cfg["host"])
    cores = int(out.split()[0])
    n = np_ or max(1, min(16, cores // 2 if cores >= 8 else cores))
    t = threads or 1
    run(c, "rm -rf {d} && mkdir -p {d}".format(d=shlex.quote(rj)), timeout=60)
    sf = c.open_sftp()
    for f in INPUTS:
        sf.put(str(jd / f), posixpath.join(rj, f))
    sf.close()
    inner = ("export OMP_NUM_THREADS={t}; {r}/bin/mpiexec -n {n} {r}/bin/palace-x86_64.bin palace.json "
             "> palace.log 2>&1; echo $? > palace.rc").format(t=t, n=n, r=shlex.quote(root))
    # "cd || exit" on its own line: with «cd && nohup … &» the whole list would go in the background holding the
    # SSH channel open until Palace ends
    start = ("cd {d} || exit 1\nnohup setsid sh -c {i} > /dev/null 2>&1 < /dev/null &\necho $! > {d}/palace.pid"
             .format(d=shlex.quote(rj), i=shlex.quote(inner)))
    run(c, start, timeout=60)
    t0 = time.time()
    (jd / "palace_remote.json").write_text(json.dumps({"host": cfg["host"], "user": cfg["user"], "dir": rj,
                                                       "start": t0, "np": n, "threads": t}))
    code = None
    fails = 0
    while code is None:
        time.sleep(poll)
        if (jd / "STOP").exists():
            _kill(c, rj)
            code = 143
            break
        try:
            if c is None:
                c = connect(cfg)
            r, out = run(c, "cat {d}/palace.rc 2>/dev/null; tail -c 20000 {d}/palace.log 2>/dev/null"
                         .format(d=shlex.quote(rj)), timeout=60)
            first, _, logtail = out.partition("\n")
            if re.fullmatch(r"-?\d+", first.strip()):
                code = int(first.strip())
            else:
                logtail = out
            (jd / "palace.log").write_text(logtail)        # progress here while it runs
            fails = 0
        except Exception:                          # noqa: BLE001 - network: try again, Palace goes on over there
            fails += 1
            try:
                c.close()
            except Exception:                      # noqa: BLE001
                pass
            c = None
            if time.time() - t0 > give_up_h * 3600:
                raise RemoteError("collegamento con %s perso da troppo tempo" % cfg["host"])
            time.sleep(min(300, 10 * fails))
    if c is None:
        c = connect(cfg)
    try:
        sf = c.open_sftp()
        try:
            sf.get(posixpath.join(rj, "palace.log"), str(jd / "palace.log"))
            try:
                _get_tree(sf, posixpath.join(rj, "postpro"), jd / "postpro")
            except IOError:
                pass
        finally:
            sf.close()
        if code == 0:
            run(c, "rm -rf %s" % shlex.quote(rj), timeout=120)
    finally:
        c.close()
    peak = None
    try:
        m = re.search(r"^Total\s+\S+\s+\S+\s+(\S+)\s*$", (jd / "palace.log").read_text(errors="ignore"), re.M)
        peak = m.group(1) if m else None
    except Exception:                              # noqa: BLE001
        pass
    (jd / "palace_stats.json").write_text(json.dumps({"palace_s": time.time() - t0, "np": n, "threads": t,
                                                      "peak_memory": peak, "where": "remote", "host": cfg["host"],
                                                      "cores": cores}))
    return code


def _kill(c, rj: str) -> None:
    try:
        run(c, "p=$(cat {d}/palace.pid 2>/dev/null) && kill -TERM -- -$p 2>/dev/null; kill $p 2>/dev/null; "
               "pkill -f {q} 2>/dev/null; true".format(d=shlex.quote(rj), q=shlex.quote(rj)), timeout=30)
    except Exception:                              # noqa: BLE001
        pass


def reap() -> int:
    """Stops runs left over there by jobs stopped here (the stop button kills FeedLab's runner before it can tell
    the other machine). Called when a new run starts and when the tab opens. Returns how many were stopped."""
    cfg = config()
    if not cfg:
        return 0
    n = 0
    try:
        c = connect(cfg, timeout=8)
    except Exception:                              # noqa: BLE001
        return 0
    try:
        _, home = run(c, "echo $HOME", timeout=20)
        jobs = posixpath.join(home.strip(), REMOTE_JOBS)
        rc, out = run(c, "cd %s 2>/dev/null && for d in */; do test -f \"$d/palace.rc\" || echo \"${d%%/}\"; done"
                      % shlex.quote(jobs), timeout=30)
        wd = oel.work_dir()
        for name in out.split():
            if (wd / name / "STOP").exists() or not (wd / name).exists():
                _kill(c, posixpath.join(jobs, name))
                run(c, "rm -rf %s" % shlex.quote(posixpath.join(jobs, name)), timeout=60)
                n += 1
    finally:
        c.close()
    return n
