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
import os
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
    """Server 1 (the first enabled server of the list, FeedLab PRO 0.9: servers.py); {} if none."""
    from . import servers
    return servers.first()


def save_config(host: str, user: str, port: int = 22, kind: str = "home", label: str = "") -> dict:
    """Add the machine to the list of servers (or update it). Returns it."""
    from . import servers
    return servers.add(host, user, port, kind, label)


def forget(cfg: dict | None = None) -> None:
    """Forget a server (default: Server 1). The key stays: it can be reused for another one."""
    from . import servers
    cfg = cfg or config()
    if cfg.get("id"):
        servers.remove(cfg["id"])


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


def load_private_key(data: bytes, passphrase: str | None = None):
    """A paramiko key from the bytes of a private key file (OpenSSH or PEM: ed25519, RSA, ECDSA)."""
    import io
    import paramiko
    txt = data.decode("utf-8", "ignore")
    if "PuTTY-User-Key-File" in txt:
        raise RemoteError("chiave in formato PuTTY (.ppk): aprila con PuTTYgen e salvala con «Conversions → Export "
                          "OpenSSH key», poi scegli quel file")
    err = None
    for cls in [getattr(paramiko, n) for n in ("Ed25519Key", "RSAKey", "ECDSAKey") if hasattr(paramiko, n)]:
        try:
            return cls.from_private_key(io.StringIO(txt), password=passphrase or None)
        except paramiko.PasswordRequiredException as e:
            raise RemoteError("la chiave è protetta da una frase: scrivila nel campo «Frase della chiave»") from e
        except Exception as e:                     # noqa: BLE001 - try the next type
            err = e
    if passphrase and re.search(r"checkint|decrypt|bad pass|password", str(err), re.I):
        raise RemoteError("frase della chiave sbagliata")
    raise RemoteError("non riesco a leggere la chiave (%s)" % err)


def connect(cfg: dict | None = None, password: str | None = None, timeout: float = 15, trust_new: bool = False,
            pkey=None):
    """An open paramiko SSHClient. With a password or an existing key of the user (pkey, first time): logs in with
    it and copies FeedLab's key, then FeedLab enters only with its own (neither is saved).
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
        elif pkey is not None:                     # «Usa una chiave esistente» (servers with keys only, Ivan 9/12)
            c.connect(cfg["host"], port=int(cfg.get("port") or 22), username=cfg["user"], pkey=pkey,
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
                          "il server non accetta questa chiave per questo utente" if pkey is not None else
                          "la chiave di FeedLab non è accettata: scrivi la password e premi «Collega»") from e
    except (socket.timeout, TimeoutError) as e:
        raise RemoteError("%s non risponde (acceso? indirizzo giusto? SSH attivo?)" % cfg["host"]) from e
    except (socket.gaierror, OSError) as e:
        raise RemoteError("non raggiungo %s: %s" % (cfg["host"], str(e).replace("[Errno None] ", ""))) from e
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


def first_connect(address: str, user: str, password: str, kind: str = "home", label: str = "",
                  key_data: bytes | None = None, key_pass: str | None = None) -> dict:
    """The «Collega» button: address (also user@host:port), user, password or an existing private key (key_data)
    -> FeedLab's key copied, machine saved. Returns {'ok', 'fingerprint', 'message'}."""
    u, host, port = parse_address(address)
    user = (user or u).strip()
    if not host or not user:
        raise RemoteError("scrivi l'indirizzo e il nome utente")
    cfg = {"host": host, "user": user, "port": port}
    pkey = load_private_key(key_data, key_pass) if key_data else None
    c = connect(cfg, password=None if pkey else (password or None), trust_new=True, pkey=pkey)
    try:
        fp = fingerprint(c)
    finally:
        c.close()
    srv = save_config(host, user, port, kind, label)
    return {"ok": True, "fingerprint": fp, "server": srv,
            "message": "Collegato a %s@%s (chiave di FeedLab copiata)" % (user, host)}


# ------------------------------------------------------------------ checks and detection
def _probe(c) -> dict:
    script = ("uname -sm; nproc; awk '/MemTotal/{print $2}' /proc/meminfo; df -Pk ~ | awk 'NR==2{print $4}'; "
              "(cat %s/VERSION 2>/dev/null && test -x %s/bin/palace-x86_64.bin && echo PALACE) || echo NOPALACE; "
              "(command -v curl || command -v wget || echo NODL) | tail -1; "
              ". /etc/os-release 2>/dev/null; echo \"$PRETTY_NAME\"" % (REMOTE_ROOT, REMOTE_ROOT))
    script = BUILD_PROBE + script
    rc, out = run(c, script, timeout=60)
    head, _, out = out.partition("@@END_BUILD@@\n")
    ln = out.strip().splitlines()
    p = {"build": _parse_build(head), "os": ln[0] if ln else "?", "cores": 0, "ram_gb": 0.0, "free_gb": 0.0, "palace": "", "dl": "",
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


def checks(password: str | None = None, cfg: dict | None = None) -> list[dict]:
    """What the other machine has, each with ok / detail / how to fix (like palace_local.checks)."""
    cfg = cfg or config()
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
        p["mpi"] = run(c, "cat %s/MPI 2>/dev/null" % REMOTE_ROOT, timeout=20)[1].strip()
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
    b = p["build"]
    if not p["palace"] and b["state"] == "running":
        out.append({"name": "Palace", "ok": None, "detail": "in compilazione sulla macchina: " + b["progress"],
                    "fix": "", "building": True})
    elif not p["palace"] and b["state"] == "error":
        out.append({"name": "Palace", "ok": False, "detail": "compilazione non riuscita: " + b["tail"][-300:],
                    "fix": "Premi di nuovo «Installa Palace su quella macchina» (riprova da capo)."})
    else:
        out.append({"name": "Palace", "ok": bool(p["palace"]), "detail": ("versione " + p["palace"]) if p["palace"]
                    else "non installato", "fix": "Premi «Installa Palace su quella macchina»."})
    if p["palace"] and b["state"] == "running":
        out.append({"name": "Nuova compilazione", "ok": None, "detail": "in corso sulla macchina: " + b["progress"],
                    "fix": "", "building": True})
    elif p["palace"] and p.get("mpi") != "openmpi":
        out.append({"name": "Calcolo in parallelo", "ok": None,
                    "detail": "no: un processo solo (MPICH di Ubuntu 24.04 non va in parallelo)",
                    "fix": "Premi «Ricompila Palace con OpenMPI»: usa tutti i core, 30–60 minuti una volta sola.",
                    "rebuild": True})
    return out


def find(cfg: dict | None = None) -> dict:
    """Like palace_local.find(): {'ok', 'where': 'remote', 'version', 'root', 'message', 'cores'}. Without cfg: the
    first server of the list with Palace ready (FeedLab PRO 0.9: more servers)."""
    if cfg is None:
        from . import servers
        lst = [s for s in servers.all_servers() if s["enabled"]]
        res = None
        for s in lst:
            res = find(s)
            if res["ok"]:
                return res
        return res or find({})
    if not cfg:
        return {"ok": False, "where": "", "version": "", "root": "", "message": "Nessuna macchina Linux collegata"}
    name = "%s@%s" % (cfg["user"], cfg["host"])
    from . import servers
    try:
        c = servers.conn(cfg)                      # shared connection (Ivan 10/12/2026: pages too slow)
        p = _probe(c)
        _, home = run(c, "echo $HOME", timeout=20)
    except Exception as e:                         # noqa: BLE001
        servers.drop(cfg)
        return {"ok": False, "where": "", "version": "", "root": "", "message": "%s: %s" % (name, e)}
    if p["palace"]:
        return {"ok": True, "where": "remote", "version": p["palace"], "cores": p["cores"],
                "root": posixpath.join(home.strip(), REMOTE_ROOT),
                "message": "Palace %s pronto su %s (%d core, %.0f GB)" % (p["palace"], name, p["cores"], p["ram_gb"])}
    if p["build"]["state"] == "running":
        return {"ok": False, "where": "", "version": "", "root": "", "building": True,
                "message": "%s: Palace in compilazione sulla macchina (%s)" % (name, p["build"]["progress"])}
    return {"ok": False, "where": "", "version": "", "root": "", "message": "%s collegato, Palace non installato" % name}


# ------------------------------------------------------------------ installation over there
def install(tar_path: str | Path | None = None, log=print, progress=None, cfg: dict | None = None) -> dict:
    """Puts Palace on the other machine. Without a local archive: the other machine downloads it from GitHub;
    if it cannot (no internet, no curl/wget), FeedLab downloads it here and uploads it."""
    from . import palace_local
    cfg = cfg or config()
    c = connect(cfg)
    try:
        _, home = run(c, "echo $HOME", timeout=20)
        home = home.strip()
        dest = posixpath.join(home, posixpath.dirname(REMOTE_ROOT))
        tgz = posixpath.join(dest, "palace.tar.gz")
        run(c, "mkdir -p %s" % shlex.quote(dest), timeout=30)
        got = False
        if tar_path is None:
            try:
                a = _linux_asset()
            except Exception:                      # noqa: BLE001 - no published archive: build it over there
                log("Nessun archivio pronto di Palace: lo compilo sulla macchina")
                return start_build(c, log=log)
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
        rc, out = run(c, "cd %s && \"$(readlink -f bin/mpiexec)\" -n 1 bin/palace-x86_64.bin --help" % shlex.quote(
            posixpath.join(home, REMOTE_ROOT)), timeout=300)
        ok = "palace" in out.lower() or "usage" in out.lower()
    finally:
        c.close()
    f = find(cfg)
    f["test"] = {"ok": ok, "message": "Palace parte" if ok else out[-400:]}
    log(f["message"])
    log("Prova: " + f["test"]["message"])
    return f


# ------------------------------------------------------------------ building Palace over there (no archive published)
# Palace (awslabs) with its CMake superbuild (MFEM, hypre, PETSc/SLEPc, ... downloaded and built by it) and MPICH
# from the distribution: about 30-60 minutes on 8 cores, once. Needs root (online servers log in as root) or sudo
# without password for the compilers; otherwise the owner of the machine installs them once (the message says how).
PALACE_TAG = "v0.20.0"
BUILD_DIR = "FeedLab-Palace/build"
# OpenMPI, not MPICH: Ubuntu 24.04's libmpich talks PMIx while its mpiexec.hydra gives PMI-1, so every process ran
# alone («Running with 1 MPI process» ×4, four whole copies of the run until the memory was full: Ivan's Contabo,
# 9/12/2026). patchelf: the binaries are built in palace.new and then moved, their RUNPATH is set to $ORIGIN.
APT = ("build-essential gfortran cmake git pkg-config libopenmpi-dev openmpi-bin libopenblas-dev liblapack-dev "
       "python3 curl ca-certificates patchelf")
# rmaps_base_oversubscribe: OpenMPI counts physical cores only and refused 4 processes on a 4-vCPU machine
# («not enough slots available», CI 9/12/2026); virtual servers often show vCPUs as hyperthreads. OpenMPI 5
# (Debian 13) starts the processes with PRRTE, which ignores the OMPI_ setting: PRTE_MCA_… does it there
MPI_ENV = ("OMPI_ALLOW_RUN_AS_ROOT=1 OMPI_ALLOW_RUN_AS_ROOT_CONFIRM=1 OMPI_MCA_rmaps_base_oversubscribe=1 "
           "PRTE_MCA_rmaps_default_mapping_policy=:oversubscribe "
           "OMPI_MCA_pml=ob1 OMPI_MCA_btl=self,vader "
           "OMPI_MCA_btl_vader_single_copy_mechanism=none UCX_TLS=self,sm")
BUILD_PROBE = ('echo "$(cat ~/{b}/STATE 2>/dev/null)"; '
               'echo "$(grep -o \'\\[ *[0-9]*%\\]\' ~/{b}/build.log 2>/dev/null | tail -1)"; '
               'echo "$(grep -c \'Built target\\|Completed\' ~/{b}/build.log 2>/dev/null)"; '
               'tail -c 600 ~/{b}/build.log 2>/dev/null; echo; echo @@END_BUILD@@; '.format(b=BUILD_DIR))
BUILD_SCRIPT = r"""#!/bin/sh
# Palace for FeedLab, built on this machine (written by FeedLab-core palace_remote)
B="$HOME/@@BUILD@@"; P="$HOME/@@ROOT@@"
fail() { echo "ERRORE: $*"; echo error > "$B/STATE"; exit 1; }
# MPI on one machine: shared memory only (MPICH's UCX network layer failed to start on some virtual servers,
# «ucx_init init_worker Input/output error», which broke PETSc's configure test)
export UCX_TLS=self,sm
# OpenMPI on one machine, also as root (PETSc's configure runs MPI programs)
export @@MPIENV@@
echo running > "$B/STATE"
SUDO=""
if [ "$(id -u)" != 0 ]; then
  if sudo -n true 2>/dev/null; then SUDO="sudo -n"; fi
fi
need=""
for t in cmake git gfortran mpicc.openmpi mpirun.openmpi g++ make pkg-config patchelf; do command -v $t >/dev/null || need="$need $t"; done
[ -f /usr/include/x86_64-linux-gnu/openblas-pthread/cblas.h ] || [ -f /usr/include/x86_64-linux-gnu/cblas.h ] || need="$need openblas"
if [ -n "$need" ]; then
  if [ "$(id -u)" = 0 ] || [ -n "$SUDO" ]; then
    echo "Installo i compilatori: @@APT@@"
    export DEBIAN_FRONTEND=noninteractive
    $SUDO apt-get update -q || fail "apt-get update"
    $SUDO apt-get install -y -q @@APT@@ || fail "apt-get install"
  else
    fail "mancano$need e questo utente non è amministratore: chi gestisce la macchina scriva una volta «sudo apt install @@APT@@», poi riprova"
  fi
fi
cd "$B" || fail "cartella"
rm -rf src b
git clone -q --depth 1 --branch @@TAG@@ https://github.com/awslabs/palace.git src || fail "scaricamento di Palace da GitHub"
N=$(nproc)
cmake -S src -B b -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$P.new"   -DMPI_C_COMPILER=mpicc.openmpi -DMPI_CXX_COMPILER=mpicxx.openmpi -DMPI_Fortran_COMPILER=mpif90.openmpi || fail "cmake"
cmake --build b -j "$N" || fail "compilazione"
[ -x "$P.new/bin/palace-x86_64.bin" ] || fail "palace-x86_64.bin non trovato dopo la compilazione"
ln -sf "$(command -v mpirun.openmpi)" "$P.new/bin/mpiexec"
for f in "$P.new"/bin/* "$P.new"/lib*/*.so*; do
  [ -f "$f" ] && [ ! -L "$f" ] && patchelf --set-rpath '$ORIGIN/../lib:$ORIGIN/../lib64:$ORIGIN' "$f" 2>/dev/null
done
echo openmpi > "$P.new/MPI"
echo "@@TAG@@" | sed 's/^v//' > "$P.new/VERSION"
rm -rf "$P" && mv "$P.new" "$P" || fail "installazione"
rm -rf src b
echo ok > "$B/STATE"
echo "PALACE_PRONTO"
"""


def _parse_build(head: str) -> dict:
    ln = head.split("\n")
    st = (ln[0].strip() if ln else "")
    pct = ln[1].strip().strip("[]").strip() if len(ln) > 1 else ""
    try:
        n = int(ln[2].strip()) if len(ln) > 2 and ln[2].strip() else 0
    except ValueError:
        n = 0
    tail = "\n".join(ln[3:]).strip()
    prog = (pct + " " if pct else "") + ("(%d parti pronte)" % n if n else "appena partita")
    return {"state": st if st in ("running", "ok", "error") else "", "progress": prog.strip(), "tail": tail}


def build_script() -> str:
    return (BUILD_SCRIPT.replace("@@BUILD@@", BUILD_DIR).replace("@@ROOT@@", REMOTE_ROOT)
            .replace("@@APT@@", APT).replace("@@TAG@@", PALACE_TAG).replace("@@MPIENV@@", MPI_ENV))


def start_build(c=None, log=print, cfg: dict | None = None) -> dict:
    """Starts building Palace on the other machine (in the background, nohup: it goes on if FeedLab is closed).
    The checks show the progress; when it ends Palace is found like an installed one."""
    own = c is None
    c = c or connect(cfg)
    try:
        _, home = run(c, "echo $HOME", timeout=20)
        b = posixpath.join(home.strip(), BUILD_DIR)
        rc, out = run(c, "cat %s/STATE 2>/dev/null" % shlex.quote(b), timeout=20)
        if out.strip() == "running":
            rc2, _ = run(c, "pgrep -f FeedLab-Palace/build/build.sh >/dev/null", timeout=20)
            if rc2 == 0:
                return {"ok": False, "building": True, "message": "Palace è già in compilazione sulla macchina"}
        run(c, "mkdir -p %s" % shlex.quote(b), timeout=30)
        script = build_script()
        sf = c.open_sftp()
        try:
            with sf.open(posixpath.join(b, "build.sh"), "w") as fh:
                fh.write(script)
        finally:
            sf.close()
        run(c, "cd {d} || exit 1\necho running > STATE\nnohup setsid sh {d}/build.sh > {d}/build.log 2>&1 < /dev/null &\n"
               "true".format(d=shlex.quote(b)), timeout=30)
    finally:
        if own:
            c.close()
    log("Compilazione di Palace avviata sulla macchina")
    return {"ok": False, "building": True,
            "message": "Compilazione di Palace avviata sulla macchina: ci vogliono circa 30–60 minuti, una volta sola. "
                       "Puoi chiudere mm-FeedLab: va avanti da sola. Premi «Ricontrolla» per vedere a che punto è."}


def remote_log(which: str = "build", tail_bytes: int = 12000, cfg: dict | None = None) -> str:
    """What the other machine's terminal shows: the build of Palace ("build") or the last analysis ("job"), the
    last tail_bytes (0 = the whole file). For the «terminal» window of the tab and for debugging."""
    from . import servers
    if which in ("build", "openems"):
        f = "~/%s/build.log" % (BUILD_DIR if which == "build" else BUILD_DIR + "-openems")
        pre = ""
    else:                                      # the job running in the queue now, else the newest one
        pre = ('d=""; for x in $(ls -1d ~/{j}/*/ 2>/dev/null | sort -r); do '
               'if [ -f "$x/started" ] && [ ! -f "$x/rc" ]; then d=$x; break; fi; done; '
               '[ -n "$d" ] || d=$(ls -td ~/{j}/*/ 2>/dev/null | head -1); '
               'f="${{d}}palace.log"; [ -f "$f" ] || f="${{d}}run.log"; echo "== $(basename "$d")"; ').format(j=REMOTE_JOBS)
        f = '"$f"'
    cmd = pre + (("tail -c %d %s 2>/dev/null" % (tail_bytes, f)) if tail_bytes else ("cat %s 2>/dev/null" % f))
    _, out = servers.run_shared(cfg or config(), cmd, timeout=60)   # shared connection (Ivan 10/12: page too slow)
    return out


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


# ------------------------------------------------------------------ the queue over there (PRO, Ivan 9/12/2026)
# «lanciamo la sera e la mattina troviamo le simulazioni»: every job (Palace or openEMS) is copied to the other machine
# at once, with its run.sh, and a queue there runs them one after the other in the order they arrived, also with the
# PC that sent them switched off. One queue at a time (flock); a new job only wakes it.
QUEUE_SCRIPT = r"""#!/bin/sh
# FeedLab's queue on this machine (written by FeedLab-core palace_remote): runs the jobs of ~/@@JOBS@@ one after
# the other, in the order they arrived (folder names start with date and time); at the end of each, a notification
# on the phone if one is set (feedlab_core.notify)
@@NOTIFY@@
J="$HOME/@@JOBS@@"
while :; do
  next=""
  for d in $(ls -1 "$J" 2>/dev/null | sort); do
    [ -f "$J/$d/run.sh" ] || continue
    if [ -f "$J/$d/rc" ] || [ -f "$J/$d/STOP" ]; then continue; fi
    next="$J/$d"; break
  done
  [ -n "$next" ] || exit 0
  if ! cd "$next"; then continue; fi
  date +%s > started
  notify start
  setsid sh ./run.sh > /dev/null 2>&1 < /dev/null &
  echo $! > pid
  wait $!
  r=$?
  echo $r > rc
  notify "$r"
done
"""


def _jobs_dir(home: str) -> str:
    return posixpath.join(home, REMOTE_JOBS)


def kick(c, home: str) -> None:
    """Make sure the queue over there is running (it ends by itself when no job is left)."""
    base = posixpath.dirname(_jobs_dir(home))
    sf = c.open_sftp()
    try:
        with sf.open(posixpath.join(base, "queue.sh"), "w") as fh:
            from .notify import NOTIFY_SH
            fh.write(QUEUE_SCRIPT.replace("@@JOBS@@", REMOTE_JOBS).replace("@@NOTIFY@@", NOTIFY_SH.strip()))
    finally:
        sf.close()
    # -w 30: a queue just ending lets this one start; a queue busy with a long job keeps the lock and finds the new
    # job by itself when the current one ends
    run(c, "cd {b} || exit 1\nnohup setsid flock -w 30 {b}/queue.lock sh {b}/queue.sh >> {b}/queue.log 2>&1 "
           "< /dev/null &\ntrue".format(b=shlex.quote(base)), timeout=30)


def submit_job(jd: str | Path, files: list, run_sh: str, extra: dict | None = None, c=None,
               cfg: dict | None = None) -> str:
    """Copy a job folder's files to the other machine and put it in the queue there. files: names in jd (or
    (local path, remote name)); run_sh: the shell commands, run in the job's folder over there. Returns the folder
    over there; palace_remote.json here says where it is (stop, resume)."""
    jd = Path(jd)
    cfg = cfg or config()
    own = c is None
    c = c or connect(cfg)
    try:
        _, home = run(c, "echo $HOME", timeout=20)
        home = home.strip()
        rj = _remote_job(home, jd)
        run(c, "rm -rf {d} && mkdir -p {d}".format(d=shlex.quote(rj)), timeout=60)
        sf = c.open_sftp()
        try:
            for f in files:
                loc, name = (f if isinstance(f, (tuple, list)) else (jd / f, f))
                sf.put(str(loc), posixpath.join(rj, name))
            meta = oel.read_json(jd / "job.json", tries=3)
            try:                                   # for the status page on the server (web_status, PRO)
                from .geometry import feed_name
                from . import i18n
                title = "%s %g GHz" % (i18n.tr(feed_name(meta.get("kind", ""))), float(meta.get("f_ghz") or 0))
            except Exception:                      # noqa: BLE001
                title = str(meta.get("kind", ""))
            with sf.open(posixpath.join(rj, "web.json"), "w") as fh:
                fh.write(json.dumps({"title": title, "label": meta.get("label", ""), "quality": meta.get("quality", ""),
                                     "cells": meta.get("cells_per_lambda"), "est_time_s": meta.get("est_time_s"),
                                     "solver": meta.get("solver", "openems"), "submitted": time.time()}))
            try:                                   # the phone notification at the end (FeedLab PRO 0.9)
                from . import notify, servers
                with sf.open(posixpath.join(rj, notify.NOTE_FILE), "w") as fh:
                    fh.write(json.dumps(notify.job_note(meta, servers.name(cfg) if cfg.get("id") else ""),
                                        ensure_ascii=False))
                notify.push_topic(c)
            except Exception:                      # noqa: BLE001 - never blocks the job
                pass
            with sf.open(posixpath.join(rj, "run.sh.tmp"), "w") as fh:
                fh.write("#!/bin/sh\ncd %s || exit 1\n%s\n" % (shlex.quote(rj), run_sh))
            sf.rename(posixpath.join(rj, "run.sh.tmp"), posixpath.join(rj, "run.sh"))   # the queue sees it whole
        finally:
            sf.close()
        (jd / "palace_remote.json").write_text(json.dumps({"host": cfg["host"], "user": cfg["user"],
                                                           "port": int(cfg.get("port") or 22), "sid": cfg.get("id", ""),
                                                           "dir": rj, "submitted": time.time(), **(extra or {})}), encoding="utf-8")
        kick(c, home)
    finally:
        if own:
            c.close()
    return rj


def watch(jd: str | Path, extra_cmd: str, on_poll, poll: float = 10.0, give_up_h: float = 48.0, c=None) -> int:
    """Follow a job over there until it ends: on_poll(started, waiting_before, extra_output) at every poll (started:
    epoch seconds of its start there, 0 while it waits in the queue). Returns its exit code (143 = stopped here).
    A dropped connection is retried for up to give_up_h hours: the job goes on over there."""
    jd = Path(jd)
    info = oel.read_json(jd / "palace_remote.json")
    from . import servers
    rj, cfg = info["dir"], servers.for_job(info)
    jobs, me = posixpath.dirname(rj), posixpath.basename(rj)
    q = shlex.quote
    probe = ("cd {d} 2>/dev/null || {{ echo '@@RC 255'; exit 0; }}; "
             "echo \"@@RC $(cat rc 2>/dev/null || cat palace.rc 2>/dev/null)\"; "
             "echo \"@@STARTED $(cat started 2>/dev/null || (test -f palace.pid && echo 1))\"; "
             "n=0; for x in $(ls -1 {j} | sort); do [ \"$x\" = {m} ] && break; "
             "if [ -f {j}/$x/run.sh ] && [ ! -f {j}/$x/rc ] && [ ! -f {j}/$x/STOP ]; then n=$((n+1)); fi; done; "
             "echo \"@@POS $n\"; echo @@OUT; ").format(d=q(rj), j=q(jobs), m=q(me))
    t0, fails, code = time.time(), 0, None
    while code is None:
        if (jd / "STOP").exists():
            try:
                c = c or connect(cfg)
                _kill(c, rj)
            except Exception:                      # noqa: BLE001 - stop_remote does it too
                pass
            code = 143
            break
        try:
            c = c or connect(cfg)
            _, out = run(c, probe + extra_cmd, timeout=90)
            head, _, rest = out.partition("@@OUT\n")
            vals = dict(re.findall(r"^@@(\w+) ?(.*)$", head, re.M))
            rc = vals.get("RC", "").strip()
            st = vals.get("STARTED", "").strip()
            started = float(st) if re.fullmatch(r"\d+(\.\d+)?", st) else 0.0
            if started == 1.0:                     # an older run started without the queue: start unknown
                started = float(info.get("start") or info.get("submitted") or time.time())
            try:
                on_poll(started, int(vals.get("POS") or 0), rest)
            except Exception as e:                 # noqa: BLE001 - a local slip must not look like a lost network
                print("aggiornamento locale non riuscito: %s" % e, flush=True)
            if re.fullmatch(r"-?\d+", rc):
                code = int(rc)
                break
            fails = 0
        except Exception:                          # noqa: BLE001 - network: try again, the job goes on over there
            fails += 1
            try:
                c.close()
            except Exception:                      # noqa: BLE001
                pass
            c = None
            if time.time() - t0 > give_up_h * 3600:
                raise RemoteError("collegamento con %s perso da troppo tempo" % cfg["host"])
            time.sleep(min(300, 10 * fails))
            continue
        time.sleep(poll)
    if c is not None:
        c.close()
    return code


def mark_started(jd: Path, started: float) -> None:
    """The job began over there: elapsed time and the estimate of the time left count from then."""
    p = Path(jd) / "runner.json"
    d = oel.read_json(p)
    if started and abs(float(d.get("start") or 0) - started) > 1:
        d["start"] = started
        try:
            tmp = p.with_suffix(".json.tmp2")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            os.replace(tmp, p)
        except OSError:
            pass


def palace_run_sh(root: str, n: int, t: int) -> str:
    # mpiexec through its real path: MPICH's mpiexec.hydra looks for hydra_pmi_proxy next to the name it was started
    # with, and bin/mpiexec is a link to the system one («execvp error on file …/bin/hydra_pmi_proxy», then it hangs:
    # Ivan's first run on the Contabo, 9/12/2026)
    # LD_LIBRARY_PATH: installs built before 0.7.5 have a RUNPATH pointing to palace.new (libceed.so not found)
    return ("export OMP_NUM_THREADS={t} {e}\nexport LD_LIBRARY_PATH={r}/lib:{r}/lib64:$LD_LIBRARY_PATH\n"
            "M=$(readlink -f {r}/bin/mpiexec)\n"
            "\"$M\" -n {n} {r}/bin/palace-x86_64.bin palace.json "
            "> palace.log 2>&1\nrc=$?\necho $rc > palace.rc\nexit $rc").format(t=t, n=n, r=shlex.quote(root),
                                                                              e=MPI_ENV)


def layout(cores: int, mpi: str, np_: int = 0, threads: int = 0) -> tuple[int, int]:
    """(MPI processes, threads each). Palace built with OpenMPI: processes on half the cores (memory). Built with
    Ubuntu's MPICH (before 0.7.5): it cannot run in parallel, so one process with all the cores as threads."""
    if mpi.strip() == "openmpi":
        return (np_ or max(1, min(16, cores // 2 if cores >= 8 else cores))), (threads or 1)
    return 1, (threads or max(1, cores))


def submit_palace(jd: str | Path, np_: int = 0, threads: int = 0, c=None, cfg: dict | None = None) -> str:
    """Put a Palace job in the queue over there (FeedLab may then be closed and the PC switched off). Without cfg:
    the first free server with Palace (servers.pick)."""
    jd = Path(jd)
    if cfg is None:
        from . import servers
        cfg = servers.pick("palace")
    own = c is None
    c = c or connect(cfg)
    try:
        _, home = run(c, "echo $HOME", timeout=20)
        root = posixpath.join(home.strip(), REMOTE_ROOT)
        rc, out = run(c, "test -x {r}/bin/palace-x86_64.bin && nproc && (cat {r}/MPI 2>/dev/null || echo mpich)"
                      .format(r=shlex.quote(root)), timeout=30)
        if rc != 0:
            raise RemoteError("Palace non è installato su %s" % cfg["host"])
        w = out.split()
        cores = int(w[0])
        n, t = layout(cores, w[1] if len(w) > 1 else "", np_, threads)
        return submit_job(jd, list(INPUTS) + [(jd / "job.json", "fl_job.json")], palace_run_sh(root, n, t),
                          {"np": n, "threads": t, "cores": cores}, c=c, cfg=cfg)
    finally:
        if own:
            c.close()


def run_palace(jd: str | Path, np_: int = 0, threads: int = 0, poll: float = 10.0, give_up_h: float = 48.0) -> int:
    """Runs Palace for the job folder on the other machine (blocking, like palace_local.run_palace): in the queue
    there (if not already), follow, bring back postpro/ and palace.log. Also follows again a job whose follower
    here died (FeedLab or the PC were closed): Palace went on over there."""
    jd = Path(jd)
    from . import servers
    info = oel.read_json(jd / "palace_remote.json")
    if not info.get("dir"):
        submit_palace(jd, np_, threads)
        info = oel.read_json(jd / "palace_remote.json")
        cfg = servers.for_job(info)
        print("Palace: analisi inviata a %s (%s)" % (servers.name(cfg), cfg["host"]), flush=True)
    else:
        cfg = servers.for_job(info)
        print("Palace: seguo l'analisi già inviata a %s (%s)" % (servers.name(cfg), cfg["host"]), flush=True)
    rj, n, t, cores = info["dir"], info.get("np"), info.get("threads"), info.get("cores")
    from . import palace_sim
    seen = {"started": None}

    def on_poll(started, pos, out):
        if not started:
            palace_sim.status(jd, "server_queue", waiting_before=pos)
        elif seen["started"] is None:
            mark_started(jd, started)
            palace_sim.status(jd, "fdtd", note="Palace")
        seen["started"] = started or None
        if out.strip():                            # progress here while it runs (UTF-8: Palace writes ω, ⁻¹…)
            try:
                (jd / "palace.log").write_text(out, encoding="utf-8", errors="replace")
            except OSError:
                pass

    code = watch(jd, "tail -c 20000 palace.log 2>/dev/null", on_poll, poll=poll, give_up_h=give_up_h)
    t0 = float(seen["started"] or info.get("start") or info.get("submitted") or time.time())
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
        from . import palace_local
        peak = palace_local.peak_memory((jd / "palace.log").read_text(encoding="utf-8", errors="ignore"))
    except Exception:                              # noqa: BLE001
        pass
    (jd / "palace_stats.json").write_text(json.dumps({"palace_s": time.time() - t0, "np": n, "threads": t,
                                                      "peak_memory": peak, "where": "remote", "host": cfg["host"],
                                                      "server": servers.name(cfg),
                                                      "cores": cores}), encoding="utf-8")
    return code


def _kill(c, rj: str) -> None:
    try:
        # STOP first: a job still waiting in the queue over there never starts
        run(c, "touch {d}/STOP 2>/dev/null; p=$(cat {d}/pid 2>/dev/null || cat {d}/palace.pid 2>/dev/null) && "
               "kill -TERM -- -$p 2>/dev/null; kill $p 2>/dev/null; pkill -f {q} 2>/dev/null; true"
            .format(d=shlex.quote(rj), q=shlex.quote(rj)), timeout=30)
    except Exception:                              # noqa: BLE001
        pass


def orphans(cfg: dict) -> list[dict]:
    """Jobs in the queue folder of a server that this PC has no folder for any more (a line deleted from the
    list, another installation): [{"name", "dir", "done", "web"}]. Not those stopped (STOP)."""
    c = connect(cfg, timeout=8)
    try:
        _, home = run(c, "echo $HOME", timeout=20)
        jobs = posixpath.join(home.strip(), REMOTE_JOBS)
        _forget_deleted(c, jobs)
        _, out = run(c, "cd %s 2>/dev/null && for d in */; do d=${d%%/}; [ -f \"$d/run.sh\" ] || continue; "
                        "[ -f \"$d/STOP\" ] && continue; r=0; { [ -f \"$d/rc\" ] || [ -f \"$d/palace.rc\" ]; } && r=1; "
                        "echo \"@@J $d $r $(head -c 2000 $d/web.json 2>/dev/null | tr -d '\\n')\"; done" % shlex.quote(jobs),
                     timeout=30)
    finally:
        c.close()
    wd = oel.work_dir()
    out_l = []
    for m in re.finditer(r"^@@J (\S+) (\d) ?(.*)$", out, re.M):
        name = m.group(1)
        if (wd / name).exists():
            continue
        try:
            web = json.loads(m.group(3) or "{}")
        except ValueError:
            web = {}
        out_l.append({"name": name, "dir": posixpath.join(jobs, name), "done": m.group(2) == "1", "web": web})
    return out_l


def _forget_deleted(c, jobs: str) -> None:
    """Jobs deleted on this PC while their server did not answer (openems_local.delete_job): deleted over there now,
    so they never come back as «orphans»."""
    path = oel.work_dir() / oel.DELETED_ON_SERVER
    with oel._DEL_LOCK:
        gone = oel.read_json(path, tries=1).get("dirs") or [] if path.exists() else []
        mine = [d for d in gone if posixpath.dirname(d.rstrip("/")) == jobs]
        if not mine:
            return
        for d in mine:
            try:
                _kill(c, d)
                run(c, "rm -rf %s" % shlex.quote(d), timeout=60)
                gone.remove(d)
            except Exception:                          # noqa: BLE001 - tried again at the next check
                pass
        path.write_text(json.dumps({"dirs": gone}), encoding="utf-8")


def adopt(cfg: dict, o: dict) -> Path:
    """Takes a server job back in the list of this PC (orphans): its folder here again, then its follower brings
    the results back like for any other job. Returns the job folder."""
    jd = oel.work_dir() / o["name"]
    jd.mkdir(parents=True, exist_ok=False)
    c = connect(cfg, timeout=10)
    try:
        sf = c.open_sftp()
        try:
            there = set(sf.listdir(o["dir"]))         # sftp.get of a missing file leaves an empty one here
            for f in ("job.json", "fl_job.json", "feed.json", "palace.json", "mesh_info.json", "web.json",
                      "notify.json"):
                if f in there:
                    sf.get(posixpath.join(o["dir"], f), str(jd / f))
            if o.get("web", {}).get("solver", "openems") == "openems":   # its scripts, to analyse the results here
                for a in sf.listdir_attr(o["dir"]):
                    if a.filename.endswith(".py") and not (jd / a.filename).exists():
                        try:
                            sf.get(posixpath.join(o["dir"], a.filename), str(jd / a.filename))
                        except IOError:
                            pass
        finally:
            sf.close()
    finally:
        c.close()
    web = oel.read_json(jd / "web.json")
    if (jd / "fl_job.json").exists():              # 0.9.6 on: the PC's own job.json, sent with the job
        (jd / "fl_job.json").replace(jd / "job.json")
    if not (jd / "job.json").exists():             # Palace before 0.9.6: rebuilt from the name and web.json
        note = oel.read_json(jd / "notify.json")
        m = re.match(r"\d{8}-\d{6}_palace_(.+?)_([\d.]+)GHz", o["name"])
        kind = m.group(1) if m else ""
        f0 = float(note.get("f0") or (m.group(2) if m else 0) or 0)
        from . import palace_sim
        app = str(Path(__file__).resolve().parents[1])
        (jd / "palace_run.py").write_text(palace_sim.JOB_SCRIPT.replace("@@APP@@", app), encoding="utf-8")
        meta = {"label": web.get("label") or kind, "study": "Palace", "kind": kind, "f_ghz": f0,
                "created": float(web.get("submitted") or time.time()), "script": "palace_run.py", "solver": "palace",
                "params": {}, "cells_per_lambda": None, "quality": web.get("quality", ""), "project": {},
                "est_time_s": web.get("est_time_s"), "mesh": {}}
        (jd / "job.json").write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")
    elif web.get("solver") == "palace" and not (jd / "palace_run.py").exists():
        from . import palace_sim
        app = str(Path(__file__).resolve().parents[1])
        (jd / "palace_run.py").write_text(palace_sim.JOB_SCRIPT.replace("@@APP@@", app), encoding="utf-8")
    meta = oel.read_json(jd / "job.json")
    if meta.get("solver", "openems") == "openems":  # the follower of openEMS jobs on a server, with this PC's paths
        from . import openems_remote
        app = str(Path(__file__).resolve().parents[1])
        (jd / openems_remote.FOLLOW).write_text(openems_remote.FOLLOW_SCRIPT.replace("@@APP@@", app), encoding="utf-8")
        meta["script"], meta["where"] = openems_remote.FOLLOW, "remote"
        (jd / "job.json").write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")
    (jd / "palace_remote.json").write_text(json.dumps({"host": cfg["host"], "user": cfg["user"],
                                                       "port": int(cfg.get("port") or 22), "sid": cfg.get("id", ""),
                                                       "dir": o["dir"], "submitted": float(web.get("submitted") or 0),
                                                       "adopted": time.time(),
                                                       **({"solver": "openems"} if meta.get("solver", "openems") == "openems" else {})}), encoding="utf-8")
    (jd / "resumed.json").write_text(json.dumps({"at": time.time()}), encoding="utf-8")
    oel.start_batch([jd], oel.own_python() or sys.executable, oel.OpenEMSInstall(), wait_others=False)
    return jd


def stop_remote(jd: str | Path) -> None:
    """The stop button for a Palace job on the other machine: its run there is stopped and its folder deleted."""
    info = json.loads((Path(jd) / "palace_remote.json").read_text(encoding="utf-8"))
    from . import servers
    c = connect(servers.for_job(info), timeout=10)
    try:
        _kill(c, info["dir"])
        run(c, "rm -rf %s" % shlex.quote(info["dir"]), timeout=60)
    finally:
        c.close()


def reap() -> int:
    """Stops runs left over there by jobs stopped here (the stop button kills FeedLab's runner before it can tell
    the other machine). Called when a new run starts and when the tab opens. Returns how many were stopped.
    Every server of the list (FeedLab PRO 0.9)."""
    from . import servers
    return sum(_reap_one(s) for s in servers.all_servers())


def _reap_one(cfg: dict) -> int:
    n = 0
    try:
        c = connect(cfg, timeout=8)
    except Exception:                              # noqa: BLE001
        return 0
    try:
        _, home = run(c, "echo $HOME", timeout=20)
        jobs = posixpath.join(home.strip(), REMOTE_JOBS)
        rc, out = run(c, "cd %s 2>/dev/null && for d in */; do [ -d \"$d\" ] || continue; test -f \"$d/palace.rc\" || test -f \"$d/rc\" || echo \"${d%%/}\"; done"
                      % shlex.quote(jobs), timeout=30)
        wd = oel.work_dir()
        for name in out.split():
            # only jobs stopped here. A job whose folder is gone from the PC (deleted from the list) is left alone
            # over there: it ends and can be taken back (orphans/adopt). Before 0.9.6 it was killed and deleted
            # (Ivan 10/12/2026 deleted two lines and launched Palace again)
            if (wd / name / "STOP").exists():
                _kill(c, posixpath.join(jobs, name))
                run(c, "rm -rf %s" % shlex.quote(posixpath.join(jobs, name)), timeout=60)
                n += 1
    finally:
        c.close()
    return n
