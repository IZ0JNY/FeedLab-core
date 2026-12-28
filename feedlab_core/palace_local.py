# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Palace (frequency-domain FEM) on this PC: guided installation and runs, for feedlab_core.palace_sim.

Palace exists for Linux only. FeedLab installs a ready-made archive (built by .github/workflows/palace.yml, no
packages to install: MPICH, OpenBLAS, ... are inside):
  * Linux: unpacked in ~/.local/share/FeedLab-Palace/palace, run natively;
  * Windows: run inside WSL2 (the Linux of Windows 10/11). The only manual step is enabling WSL2 once
    (`wsl --install`, administrator + restart): FeedLab starts it for the user and checks the result.
    FeedLab imports its own small Linux (distribution FeedLabPalace, Palace in /opt/palace) and jobs read/write
    the Windows job folder through /mnt/c/...

Command line:
    python -m feedlab_core.palace_local status
    python -m feedlab_core.palace_local install [--tar FILE]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

from . import openems_local as oel
from . import product

IS_WIN = os.name == "nt"
NO_WINDOW = oel.NO_WINDOW
# where the Palace archives are published (as release assets): the program's own repository first, then cm-FeedLab
PALACE_REPOS = ("IZ0JNY/FeedLab-cm",)
ASSET_RE = re.compile(r"^palace-.*-linux-x86_64\.tar\.gz$")


def native_dir() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "FeedLab-Palace" / "palace"


# ------------------------------------------------------------------ WSL (Windows)
# FeedLab uses its OWN small Linux in WSL (distribution "FeedLabPalace", shared by all the FeedLab programs,
# imported from an archive with Palace already inside, /opt/palace): no Microsoft Store, no Linux user to create, nothing to type, and the user's other WSL
# distributions are not touched. The only manual step is enabling WSL once (administrator + restart).
DISTRO = "FeedLabPalace"
WSL_ROOT = "/opt/palace"
ROOTFS_RE = re.compile(r"^(cm-)?feedlab-wsl-.*\.tar\.gz$")


def _wsl(args: list[str], timeout: float = 60, input_: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["wsl.exe", *args], capture_output=True, timeout=timeout, input=input_,
                          creationflags=NO_WINDOW)


def _sh(cmd: str, timeout: float = 120) -> subprocess.CompletedProcess:
    """A command inside FeedLab's distribution, as root."""
    return _wsl(["-d", DISTRO, "-u", "root", "-e", "sh", "-c", cmd], timeout=timeout)


def _dec(b: bytes) -> str:
    """wsl.exe writes UTF-16 for its own messages and UTF-8 for the commands it runs."""
    if b[:2] in (b"\xff\xfe", b"\xfe\xff") or (len(b) > 1 and b[1:2] == b"\x00"):
        return b.decode("utf-16-le", "ignore").replace("\x00", "")
    return b.decode("utf-8", "ignore")


def _ps(cmd: str, timeout: float = 60) -> str:
    # -EncodedCommand: the quotes inside the command reach PowerShell untouched (with -Command they were mangled
    # and the PC checks came back empty on Windows, 2026-12-08)
    import base64
    enc = base64.b64encode(cmd.encode("utf-16-le")).decode("ascii")
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                       capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
    return (r.stdout or "").strip()


def distro_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "FeedLab-Palace" / "wsl"


def wsl_state() -> dict:
    """{'present': WSL enabled and working, 'distro': FeedLabPalace imported, 'version': 1|2, 'message'}"""
    if not IS_WIN:
        return {"present": False, "distro": False, "message": ""}
    if not shutil.which("wsl.exe"):
        return {"present": False, "distro": False, "message": "WSL non è attivo"}
    try:
        r = _wsl(["--list", "--verbose"], timeout=60)
        txt = _dec(r.stdout) + _dec(r.stderr)
    except Exception as e:                         # noqa: BLE001
        return {"present": False, "distro": False, "message": str(e)}
    if r.returncode != 0 and not re.search(r"NAME\s+STATE", txt):
        # "no installed distributions" also returns an error code but WSL itself works
        if re.search(r"no installed distributions|nessuna distribuzione|wsl --install", txt, re.I) is None:
            return {"present": False, "distro": False, "message": txt.strip()[:300]}
    m = re.search(r"^\*?\s*%s\s+\S+\s+(\d)" % DISTRO, txt, re.M)
    return {"present": True, "distro": bool(m), "version": int(m.group(1)) if m else None,
            "message": ("Linux di FeedLab pronto (WSL%s)" % m.group(1)) if m else "WSL attivo"}


def checks() -> list[dict]:
    """What the Windows PC needs, each with ok / detail / how to fix. Cheap: runs in a few seconds."""
    out = []
    if not IS_WIN:
        return out
    import platform
    build = int((platform.version().split(".") + ["0", "0", "0"])[2] or 0)
    out.append({"name": "Windows 10 (2004 o più recente) o Windows 11", "ok": build >= 19041,
                "detail": "build %d" % build,
                "fix": "Aggiorna Windows da Impostazioni → Windows Update (serve almeno la build 19041)."})
    try:
        info = json.loads(_ps("$c=Get-CimInstance Win32_ComputerSystem; $p=Get-CimInstance Win32_Processor | "
                              "Select-Object -First 1; $d=Get-CimInstance Win32_LogicalDisk -Filter \"DeviceID='C:'\"; "
                              "@{hyp=$c.HypervisorPresent; vt=$p.VirtualizationFirmwareEnabled; "
                              "ram=$c.TotalPhysicalMemory; free=$d.FreeSpace} | ConvertTo-Json", timeout=60))
    except Exception:                              # noqa: BLE001
        info = {}
    vt = bool(info.get("hyp") or info.get("vt"))
    out.append({"name": "Virtualizzazione attiva (BIOS/UEFI)", "ok": vt if info else None,
                "detail": "sì" if vt else ("no" if info else "non verificabile"),
                "fix": "Riavvia, entra nel BIOS/UEFI (di solito Canc, F2 o F10 all'accensione) e attiva «Intel VT-x», "
                       "«Intel Virtualization Technology» o «AMD-V / SVM Mode». Salva e riavvia."})
    ram = float(info.get("ram") or 0) / 2 ** 30
    out.append({"name": "Memoria RAM", "ok": ram >= 15 if ram else None, "detail": "%.0f GB" % ram if ram else "?",
                "fix": "Con meno di 16 GB si simula il feed con la maglia «Prova veloce»; per la parabola intera "
                       "servono 32 GB."})
    free = float(info.get("free") or 0) / 2 ** 30
    out.append({"name": "Spazio libero su C:", "ok": free >= 5 if free else None,
                "detail": "%.0f GB" % free if free else "?",
                "fix": "Servono circa 1 GB per Linux e Palace più 1–3 GB per ogni simulazione: libera spazio su C:."})
    st = wsl_state()
    out.append({"name": "WSL (Linux di Windows)", "ok": st["present"], "detail": st["message"],
                "fix": "Premi «Attiva WSL», conferma la richiesta di Windows, aspetta la fine e riavvia il PC."})
    out.append({"name": "Linux di FeedLab con Palace", "ok": st["distro"], "detail": st["message"],
                "fix": "Premi «Installa Palace»: FeedLab scarica e prepara tutto da solo."})
    return out


def start_wsl_install() -> bool:
    """Enables WSL as administrator (Windows asks for confirmation); a restart follows. FeedLab reopens by itself
    after the restart (RunOnce) and continues the installation."""
    if not IS_WIN:
        return False
    ps = ("Start-Process -Verb RunAs -Wait -FilePath wsl.exe -ArgumentList '--install','--no-distribution'")
    try:
        subprocess.Popen(["powershell.exe", "-NoProfile", "-Command", ps], creationflags=NO_WINDOW)
        oel.save_settings(palace_pending="after_wsl")
        _reopen_after_restart()
        return True
    except Exception:                              # noqa: BLE001
        return False


def _reopen_after_restart() -> None:
    """HKCU RunOnce: FeedLab opens once at the next logon (where the installation continues)."""
    try:
        import winreg
        py = Path(sys.executable)
        pyw = py.with_name("pythonw.exe") if py.with_name("pythonw.exe").exists() else py
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\RunOnce", 0,
                            winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "FeedLab-Palace", 0, winreg.REG_SZ, f'"{pyw}" -m feedlab.desktop')
    except Exception:                              # noqa: BLE001
        pass


def pending() -> str:
    return str(oel.load_settings().get("palace_pending") or "")


def to_wsl_path(p: str | Path) -> str:
    """C:\\Users\\x\\job -> /mnt/c/Users/x/job"""
    s = str(Path(p).resolve())
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", s)
    if not m:
        raise ValueError("percorso non su un disco Windows: " + s)
    return "/mnt/%s/%s" % (m.group(1).lower(), m.group(2).replace("\\", "/"))


# ------------------------------------------------------------------ where Palace runs
# "remote": another Linux machine over SSH (home PC, a friend's PC, an online server: palace_remote), the first
# choice; "pc": this PC (native on Linux, WSL on Windows: the «advanced» choice).
WHERE = {"remote": "Un PC Linux in rete o un server online (consigliato)", "pc": "Questo PC"}


def where() -> str:
    if not product.SERVERS:
        return "pc"
    w = str(oel.load_settings().get("palace_where") or "")
    return w if w in WHERE else "remote"


def set_where(w: str) -> None:
    oel.save_settings(palace_where=w if w in WHERE else "remote")


# ------------------------------------------------------------------ detection
def find() -> dict:
    """{'ok', 'where': 'native'|'wsl'|'remote'|'', 'version', 'root', 'message'}"""
    if where() == "remote":
        from . import palace_remote
        return palace_remote.find()
    return find_pc()


def find_pc() -> dict:
    """Palace on this PC (native or WSL)."""
    if IS_WIN:
        st = wsl_state()
        if not st["distro"]:
            return {"ok": False, "where": "", "version": "", "root": "", "wsl": st,
                    "message": ("WSL attivo, Palace non ancora installato" if st["present"]
                                else "Serve WSL (Linux di Windows): " + st["message"])}
        r = _sh(f"cat {WSL_ROOT}/VERSION && test -x {WSL_ROOT}/bin/palace-x86_64.bin", timeout=120)
        out = _dec(r.stdout).split()
        if r.returncode == 0 and out:
            return {"ok": True, "where": "wsl", "version": out[0], "root": WSL_ROOT, "wsl": st,
                    "message": "Palace %s nel Linux di FeedLab (WSL%s)" % (out[0], st.get("version") or "")}
        return {"ok": False, "where": "", "version": "", "root": "", "wsl": st,
                "message": "Linux di FeedLab presente ma senza Palace: reinstalla"}
    d = Path(os.environ.get("FEEDLAB_PALACE_DIR", native_dir()))
    exe = d / "bin" / "palace-x86_64.bin"
    if exe.exists():
        v = (d / "VERSION").read_text(encoding="utf-8").strip() if (d / "VERSION").exists() else "?"
        return {"ok": True, "where": "native", "version": v, "root": str(d), "message": f"Palace {v} in {d}"}
    return {"ok": False, "where": "", "version": "", "root": str(d), "message": "Palace non installato"}


# ------------------------------------------------------------------ installation
def find_downloaded() -> list[Path]:
    """The Palace archives for this system in the Downloads folder (also inside an extracted zip), newest first."""
    rx = ROOTFS_RE if IS_WIN else ASSET_RE
    base = Path(os.environ.get("FEEDLAB_DOWNLOADS") or Path.home() / "Downloads")
    out = []
    try:
        for p in list(base.glob("*.tar.gz")) + list(base.glob("*/*.tar.gz")):
            if rx.match(p.name) and p.is_file():
                out.append(p)
    except OSError:
        pass
    return sorted(out, key=lambda p: p.stat().st_mtime, reverse=True)


def latest_asset(timeout: float = 30) -> dict:
    """The newest release of FeedLab that carries the Palace archive for this system (pre-releases included:
    the test versions are pre-releases)."""
    rx = ROOTFS_RE if IS_WIN else ASSET_RE
    repos = [os.environ.get("FEEDLAB_PALACE_REPO") or product.REPO, *PALACE_REPOS]
    for repo in dict.fromkeys(r for r in repos if r):
        try:
            rels = oel._http_json(f"https://api.github.com/repos/{repo}/releases", timeout=timeout)
        except Exception:                          # noqa: BLE001 - try the next repository
            continue
        for rel in rels:
            for a in rel.get("assets", []):
                if rx.match(a.get("name", "")):
                    return {"tag": rel["tag_name"], "name": a["name"], "url": a["browser_download_url"],
                            "size": a.get("size", 0)}
    raise RuntimeError("nessuna release di FeedLab con l'archivio di Palace per questo sistema")


def install(tar_path: str | Path | None = None, log=print, progress=None) -> dict:
    """Linux: unpacks the Palace archive. Windows: imports FeedLab's Linux (archive with Palace inside) in WSL.
    With the remote choice: installs Palace on the other machine."""
    if where() == "remote":
        from . import palace_remote
        return palace_remote.install(tar_path, log=log, progress=progress)
    if tar_path is None:
        a = latest_asset()
        log("Scarico %s (%.0f MB) da %s" % (a["name"], a["size"] / 1e6, a["tag"]))
        tmp = Path(tempfile.gettempdir()) / a["name"]
        oel.download(a["url"], tmp, progress=progress)
        tar_path = tmp
    tar_path = Path(tar_path)
    if IS_WIN:
        st = wsl_state()
        if not st["present"]:
            raise RuntimeError("WSL non è attivo: premi «Attiva WSL», conferma, riavvia il PC e riprova")
        if not ROOTFS_RE.match(tar_path.name):
            raise RuntimeError("su Windows serve l'archivio feedlab-wsl-….tar.gz (Linux con Palace dentro)")
        if st["distro"]:
            _wsl(["--unregister", DISTRO], timeout=300)
        dd = distro_dir()
        if dd.exists():
            shutil.rmtree(dd, ignore_errors=True)
        dd.mkdir(parents=True, exist_ok=True)
        ver = os.environ.get("FEEDLAB_WSL_VERSION", "2")
        log("Preparo il Linux di FeedLab (WSL%s)..." % ver)
        r = _wsl(["--import", DISTRO, str(dd), str(tar_path), "--version", ver], timeout=1800)
        txt = (_dec(r.stdout) + _dec(r.stderr)).strip()
        if r.returncode != 0:
            hint = ""
            if re.search(r"virtuali|HCS_E_HYPERV|0x80370102|BIOS", txt, re.I):
                hint = (" — La virtualizzazione è spenta: attivala nel BIOS/UEFI (Intel VT-x o AMD-V/SVM) e riprova.")
            raise RuntimeError("importazione in WSL non riuscita: " + txt[:400] + hint)
        oel.save_settings(palace_pending="")
    else:
        d = native_dir()
        if d.exists():
            shutil.rmtree(d)
        d.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tar_path) as tf:
            tf.extractall(d.parent, filter="data")
    f = find_pc()
    log(f["message"])
    if f["ok"]:
        t = self_test()
        log("Prova: " + t["message"])
        f["test"] = t
    return f


def self_test() -> dict:
    """Palace starts and its MPI works (no simulation)."""
    try:
        r = _run_shell("bin/mpiexec -n 1 bin/palace-x86_64.bin --help", timeout=300)
        txt = _dec(r.stdout) + _dec(r.stderr)
        ok = "palace" in txt.lower() or "usage" in txt.lower()
        return {"ok": ok, "message": "Palace parte" if ok else txt[-400:]}
    except Exception as e:                         # noqa: BLE001
        return {"ok": False, "message": str(e)}


def _run_shell(cmd: str, timeout: float = 120) -> subprocess.CompletedProcess:
    f = find_pc()
    if not f["ok"]:
        raise RuntimeError(f["message"])
    if f["where"] == "wsl":
        return _sh(f"cd {WSL_ROOT} && {cmd}", timeout=timeout)
    return subprocess.run(["sh", "-c", cmd], cwd=f["root"], capture_output=True, timeout=timeout)


# ------------------------------------------------------------------ runs
def cpu_layout(np_: int = 0, threads: int = 0) -> tuple[int, int]:
    """MPI processes x OpenMP threads: by default one process per 2 cores, up to 8, 2 threads each... simply
    all physical-ish cores as MPI processes (what Palace prefers), threads 1."""
    n = os.cpu_count() or 2
    return (np_ or max(1, min(16, n // 2 if n >= 8 else n)), threads or 1)


def peak_memory(log: str) -> str | None:
    """Peak memory from palace.log ('18.3G'): the 'Estimated peak … Total' line, else the 'Total' row of the
    'Peak Memory' table (the first 'Total' row is the time report)."""
    m = re.findall(r"peak per-rank memory usage is:.*?Total\s+([\d.]+[KMGT])", log)
    if m:
        return m[-1]
    i = log.rfind("Peak Memory")
    if i >= 0:
        m2 = re.search(r"^\s*Total\s+.*?([\d.]+[KMGT])\s*$", log[i:], re.M)
        if m2:
            return m2.group(1)
    return None


def run_palace(jd: str | Path, np_: int = 0, threads: int = 0) -> int:
    """Runs Palace in the job folder (blocking): log in palace.log, time and peak memory in palace_stats.json."""
    jd = Path(jd)
    if where() == "remote" or (jd / "palace_remote.json").exists():   # a job sent to a server stays there
        from . import palace_remote
        return palace_remote.run_palace(jd, np_, threads)
    f = find_pc()
    if not f["ok"]:
        raise RuntimeError(f["message"])
    n, t = cpu_layout(np_, threads)
    root = f["root"]
    inner = (f"export OMP_NUM_THREADS={t}; cd '{{dir}}' && '{root}/bin/mpiexec' -n {n} "
             f"'{root}/bin/palace-x86_64.bin' palace.json > palace.log 2>&1")
    t0 = time.time()
    if f["where"] == "wsl":
        cmd = ["wsl.exe", "-d", DISTRO, "-u", "root", "-e", "sh", "-c", inner.format(dir=to_wsl_path(jd))]
        p = subprocess.Popen(cmd, cwd=str(jd), creationflags=NO_WINDOW)
    else:
        p = subprocess.Popen(["sh", "-c", inner.format(dir=str(jd))], cwd=str(jd))
    (jd / "palace_pid.json").write_text(json.dumps({"pid": p.pid, "start": t0, "np": n, "threads": t}), encoding="utf-8")
    rc = p.wait()
    peak = None
    try:
        peak = peak_memory((jd / "palace.log").read_text(encoding="utf-8", errors="ignore"))
    except Exception:                              # noqa: BLE001
        pass
    (jd / "palace_stats.json").write_text(json.dumps({"palace_s": time.time() - t0, "np": n, "threads": t,
                                                      "peak_memory": peak, "where": f["where"]}), encoding="utf-8")
    return rc


def create_job(label: str, mesh_fn, f0_ghz: float, band=None, kind: str = "", project: dict | None = None,
               order: int = 2, excite: int = 1, quality: str = "") -> Path:
    """A job folder next to the openEMS ones (same queue and job list): mesh_fn(job_dir) makes mesh.msh +
    mesh_info.json, then palace.json and the job script are written."""
    from . import palace_sim
    stamp = time.strftime("%Y%m%d-%H%M%S")
    jd = oel.work_dir() / oel._slug(f"{stamp}_palace_{kind}_{f0_ghz:g}GHz_{label}")
    jd.mkdir(parents=True, exist_ok=False)
    info = mesh_fn(jd)
    palace_sim.write_config(jd, f0_ghz, band=band, order=order, excite=excite)
    app = str(Path(__file__).resolve().parents[1])
    (jd / "palace_run.py").write_text(palace_sim.JOB_SCRIPT.replace("@@APP@@", app), encoding="utf-8")
    meta = {"label": label or kind, "study": "Palace", "kind": kind, "f_ghz": f0_ghz, "created": time.time(),
            "script": "palace_run.py", "solver": "palace", "params": {}, "cells_per_lambda": None,
            "quality": quality, "project": project or {},
            "est_time_s": oel.palace_time_s(info.get("unknowns_est") or 0, oel.PALACE_BAND_SOLVES if band else 1)
            if info.get("unknowns_est") else None, "mesh": {k: info.get(k) for k in ("n_tets", "unknowns_est", "ram_gb_est")}}
    (jd / "job.json").write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")
    return jd


def resume_interrupted() -> list[str]:
    """Palace runs on another machine whose follower here died (FeedLab closed badly, the PC restarted): Palace went
    on over there, so they are followed again and their results brought back. Returns the jobs resumed."""
    out = []
    for j in oel.list_jobs():
        jd = Path(j["dir"])
        if j["state"] not in ("interrotto", "reconnect") or not (jd / "palace_remote.json").exists() or (jd / "STOP").exists():
            continue
        mark = jd / "resumed.json"
        if time.time() - float(oel.read_json(mark).get("at") or 0) < 120:    # one try every 2 minutes
            continue
        mark.write_text(json.dumps({"at": time.time()}), encoding="utf-8")
        oel.start_batch([jd], oel.own_python() or sys.executable, oel.OpenEMSInstall(), wait_others=False)
        out.append(jd.name)
    return out


def start(job_dirs: list[Path]) -> str:
    """Queue the jobs in the same background runner as openEMS (they survive closing FeedLab)."""
    py = oel.own_python() or sys.executable
    if where() == "remote":
        # every job goes to the queue over there now: the PC may be switched off, the server goes on with all of
        # them; here only followers that bring the results back (Ivan 9/12/2026)
        from . import palace_remote, servers
        sent: dict = {}                            # first free server; the next job of the round goes to another
        for jd in job_dirs:
            if not (Path(jd) / "palace_remote.json").exists():
                cfg = servers.pick("palace", extra_load=sent)
                palace_remote.submit_palace(jd, cfg=cfg)
                sent[cfg.get("id", "")] = sent.get(cfg.get("id", ""), 0) + 1
        return oel.start_batch(job_dirs, py, oel.OpenEMSInstall(), wait_others=False)
    return oel.start_batch(job_dirs, py, oel.OpenEMSInstall())


def main(argv=None):
    ap = argparse.ArgumentParser(prog="feedlab_core.palace_local")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    i = sub.add_parser("install")
    i.add_argument("--tar")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(json.dumps(find(), indent=1))
    else:
        print(json.dumps(install(a.tar), indent=1, default=str))


if __name__ == "__main__":
    main()
