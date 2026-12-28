"""openEMS on this PC: guided installation, detection, Python bindings and background simulations.

Everything here is optional: FeedLab works without openEMS. This module lets the user

  * install openEMS with a guided procedure (latest official Windows build from GitHub, unpacked in a
    user folder — no administrator rights — plus OPENEMS_INSTALL_PATH and the Python bindings);
  * find an existing installation and a Python interpreter whose openEMS bindings import;
  * run full-wave jobs in the background, one after the other, detached from the app: closing FeedLab
    does not stop a simulation; on reopening, the jobs and their progress are found again;
  * collect variants in a queue (coda.json) and start it later, now or at a set time (e.g. the night):
    the variants run one after the other and their results are compared at the end.

Command line (used by the Windows installer and handy for debugging):
    python -m feedlab_core.openems_local status
    python -m feedlab_core.openems_local install [--target DIR] [--zip FILE] [--status FILE] [--no-test]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import product

IS_WIN = os.name == "nt"
RELEASES_API = "https://api.github.com/repos/thliebig/openEMS-Project/releases"
RELEASES_PAGE = "https://github.com/thliebig/openEMS-Project/releases"
EXE = "openEMS.exe" if IS_WIN else "openEMS"
NO_WINDOW = 0x08000000 if IS_WIN else 0          # CREATE_NO_WINDOW
DETACHED = 0x00000008 | 0x00000200 if IS_WIN else 0   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


# ------------------------------------------------------------------ settings & folders
def config_dir() -> Path:
    base = os.environ.get("APPDATA") if IS_WIN else os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    p = Path(os.environ.get("FEEDLAB_CONFIG", Path(base or Path.home()) / product.DIRNAME))
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_settings() -> dict:
    try:
        return json.loads((config_dir() / "settings.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(**kw) -> dict:
    s = load_settings()
    s.update({k: v for k, v in kw.items()})
    (config_dir() / "settings.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    return s


def work_dir() -> Path:
    """Where simulations are stored: Documents/FeedLab/openEMS (or FEEDLAB_HOME/openEMS)."""
    s = load_settings()
    if s.get("work_dir"):
        p = Path(s["work_dir"])
    else:
        home = Path(os.environ.get("FEEDLAB_HOME", Path.home() / "Documents" / product.DIRNAME))
        p = home / "openEMS"
    p.mkdir(parents=True, exist_ok=True)
    return p


def default_install_dir() -> Path:
    if IS_WIN:
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs" / "openEMS"
    return Path.home() / "opt" / "openEMS"


# ------------------------------------------------------------------ detection
@dataclass
class OpenEMSInstall:
    root: str | None = None            # folder with openEMS(.exe) and the DLLs
    exe: str | None = None
    appcsxcad: str | None = None
    wheels: list = field(default_factory=list)
    version: str = ""
    source: str = ""                   # how it was found

    @property
    def found(self) -> bool:
        return bool(self.exe)

    def wheel_tags(self) -> list[str]:
        tags = set()
        for w in self.wheels:
            m = re.search(r"-(cp\d+)-", Path(w).name)
            if m:
                tags.add(m.group(1))
        return sorted(tags)


def _exe_in(d: Path) -> Path | None:
    for cand in (d / EXE, d / "bin" / EXE):
        if cand.is_file():
            return cand
    return None


def _scan_root(d: Path) -> Path | None:
    """Folder that contains openEMS(.exe) — d itself, d/bin or one level below (zip with a top folder)."""
    if not d or not d.is_dir():
        return None
    e = _exe_in(d)
    if e:
        return e.parent
    try:
        for sub in sorted(d.iterdir()):
            if sub.is_dir():
                e = _exe_in(sub)
                if e:
                    return e.parent
    except OSError:
        pass
    return None


def _version_of(root: Path) -> str:
    for f in ("README.txt", "readme.txt", "VERSION", "version.txt"):
        p = root / f
        if p.is_file():
            m = re.search(r"v?(\d+\.\d+\.\d+(?:[-.\w]*)?)", p.read_text(errors="ignore", encoding="utf-8")[:4000])
            if m:
                return m.group(1)
    s = load_settings()
    return s.get("openems_version", "")


def find_install(root: str | Path | None = None) -> OpenEMSInstall:
    cands: list[tuple[Path, str]] = []
    if root:
        cands.append((Path(root), "scelta utente"))
    s = load_settings()
    if s.get("openems_root"):
        cands.append((Path(s["openems_root"]), "impostazioni FeedLab"))
    if os.environ.get("OPENEMS_INSTALL_PATH"):
        cands.append((Path(os.environ["OPENEMS_INSTALL_PATH"]), "OPENEMS_INSTALL_PATH"))
    cands.append((default_install_dir(), "cartella predefinita"))
    if IS_WIN:
        for d in (r"C:\openEMS", r"C:\opt\openEMS", r"C:\opt", r"C:\Program Files\openEMS", r"C:\tools\openEMS"):
            cands.append((Path(d), "percorso standard"))
    else:
        for d in ("/usr/local", "/usr", str(Path.home() / "opt" / "openEMS")):
            cands.append((Path(d), "percorso standard"))
    w = shutil.which("openEMS")
    if w:
        cands.append((Path(w).parent, "PATH"))
    for d, src in cands:
        r = _scan_root(d)
        if r:
            exe = r / EXE
            app = next((p for p in (r / "AppCSXCAD.exe", r / "AppCSXCAD") if p.is_file()), None)
            wheels = sorted(set(glob.glob(str(r / "python" / "*.whl")) + glob.glob(str(r / "*.whl"))
                                + glob.glob(str(r.parent / "python" / "*.whl"))))
            return OpenEMSInstall(str(r), str(exe), str(app) if app else None, wheels, _version_of(r), src)
    return OpenEMSInstall()


def sim_env(inst: OpenEMSInstall | None = None) -> dict:
    env = os.environ.copy()
    inst = inst or find_install()
    if inst.root:
        env["OPENEMS_INSTALL_PATH"] = inst.root
        env["PATH"] = inst.root + os.pathsep + env.get("PATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONHOME", None)
    return env


def prepare_dll_path(inst: OpenEMSInstall) -> None:
    """Make the openEMS DLLs importable in this process (Windows)."""
    if inst.root:
        os.environ["OPENEMS_INSTALL_PATH"] = inst.root
        if inst.root not in os.environ.get("PATH", ""):
            os.environ["PATH"] = inst.root + os.pathsep + os.environ.get("PATH", "")
        if IS_WIN and hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(inst.root)
            except OSError:
                pass


# ------------------------------------------------------------------ Python interpreters
def own_python() -> str | None:
    """The interpreter running FeedLab (the bundled one in the Windows app), if it is a real python."""
    if getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable)
    alt = exe.with_name("python.exe")
    if IS_WIN and exe.name.lower() != "python.exe" and alt.exists():     # pythonw.exe / FeedLab.exe
        return str(alt)
    return str(exe)


def python_candidates() -> list[str]:
    out: list[str] = []

    def add(p):
        if p and Path(p).is_file() and str(Path(p)) not in out:
            out.append(str(Path(p)))

    add(load_settings().get("python"))
    add(own_python())
    if IS_WIN:
        try:
            r = subprocess.run(["py", "-0p"], capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW)
            for line in r.stdout.splitlines():
                m = re.search(r"([A-Za-z]:\\.*python(?:w)?\.exe)", line, re.I)
                if m:
                    add(m.group(1))
        except Exception:
            pass
        la = os.environ.get("LOCALAPPDATA", "")
        for pat in (la + r"\Programs\Python\Python3*\python.exe", r"C:\Python3*\python.exe",
                    r"C:\Program Files\Python3*\python.exe", str(Path.home() / r"miniconda3\python.exe"),
                    str(Path.home() / r"anaconda3\python.exe"), r"C:\ProgramData\miniconda3\python.exe"):
            for p in sorted(glob.glob(pat), reverse=True):
                add(p)
    for n in ("python3", "python"):
        add(shutil.which(n))
    return out


def py_tag(python: str) -> str:
    try:
        r = subprocess.run([python, "-c", "import sys;print('cp%d%d' % sys.version_info[:2])"], capture_output=True,
                           text=True, timeout=30, creationflags=NO_WINDOW)
        return r.stdout.strip()
    except Exception:
        return ""


MIN_PYTHON = (3, 10)        # FeedLab itself (pyproject requires-python)


def py_info(python: str) -> dict:
    """Version tag (cp313), full version and bits (32/64) of an interpreter; empty dict if it does not run."""
    try:
        r = subprocess.run([python, "-c", "import sys, struct;print('cp%d%d' % sys.version_info[:2], "
                            "'%d.%d.%d' % sys.version_info[:3], struct.calcsize('P') * 8)"],
                           capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        tag, ver, bits = r.stdout.split()
        return {"tag": tag, "version": ver, "bits": int(bits)}
    except Exception:
        return {}


def tag_version(tag: str) -> tuple | None:
    """'cp313' -> (3, 13)."""
    m = re.fullmatch(r"cp(\d)(\d+)", tag or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def _dotted(tag: str) -> str:
    v = tag_version(tag)
    return f"{v[0]}.{v[1]}" if v else tag


def python_support(info: dict | str, inst: OpenEMSInstall | None = None) -> dict:
    """Can openEMS' wheels go into this Python? `info` is py_info() or just a tag like 'cp313'.

    status: ok · too_old · too_new · missing (in the range but no wheel) · bits32 · feedlab_old (below 3.10) ·
    unknown (the interpreter does not run) · no_wheels (openEMS ships no wheels: e.g. compiled on Linux,
    nothing to compare with). `need` is the Python version to install when the status is not ok."""
    info = {"tag": info} if isinstance(info, str) else dict(info or {})
    tag = info.get("tag", "")
    v = tag_version(tag)
    tags = sorted((t for t in (inst.wheel_tags() if inst else []) if tag_version(t)), key=tag_version)
    out = {"tag": tag, "python": _dotted(tag), "available": [_dotted(t) for t in tags], "need": "",
           "bits": info.get("bits")}
    newest = _dotted(tags[-1]) if tags else ""
    if not v:
        return {**out, "status": "unknown", "ok": False, "need": newest}
    if v < MIN_PYTHON:
        return {**out, "status": "feedlab_old", "ok": False, "need": newest or "%d.%d" % MIN_PYTHON}
    if not tags:
        return {**out, "status": "no_wheels", "ok": True}
    if tag not in tags:
        st = "too_old" if v < tag_version(tags[0]) else "too_new" if v > tag_version(tags[-1]) else "missing"
        return {**out, "status": st, "ok": False, "need": newest}
    amd64 = any("amd64" in Path(w).name or "x86_64" in Path(w).name for w in inst.wheels)
    if info.get("bits") == 32 and amd64:
        return {**out, "status": "bits32", "ok": False, "need": out["python"]}
    return {**out, "status": "ok", "ok": True}


SUPPORT_TEXTS = {
    "ok": "Python {py} compatibile con le wheel di {oe}.",
    "no_wheels": "Python {py}: {oe} non include wheel Python, la compatibilità si vede solo dall'importazione.",
    "unknown": "Questo Python non si avvia: impossibile leggerne la versione.",
    "feedlab_old": "Python {py} è troppo vecchio: FeedLab richiede Python 3.10 o più recente. "
                   "Installa Python {need} (64 bit) da python.org.",
    "too_old": "Python {py} è troppo vecchio per le wheel di {oe} (disponibili per Python {av}). "
               "Installa Python {need} (64 bit) da python.org: FeedLab lo trova da solo e ci installa i binding.",
    "too_new": "Python {py} è troppo recente per le wheel di {oe} (disponibili fino a Python {need}). "
               "Aggiorna openEMS all'ultima versione; se non basta, installa Python {need} (64 bit) da python.org.",
    "missing": "Per Python {py} non c'è una wheel di {oe} (disponibili per Python {av}). "
               "Installa Python {need} (64 bit) da python.org: FeedLab lo trova da solo e ci installa i binding.",
    "bits32": "Python {py} è a 32 bit: le wheel di {oe} sono solo a 64 bit. Installa Python {need} a 64 bit da python.org.",
}


def support_message(sup: dict, version: str = "") -> str:
    """One line, in the interface language, on what is wrong and what to do."""
    from . import i18n
    t = SUPPORT_TEXTS.get(sup.get("status"), "")
    return i18n.tr(t).format(py=sup.get("python", ""), need=sup.get("need", ""),
                             oe=f"openEMS {version}" if version else "openEMS",
                             av=", ".join(sup.get("available") or []) or "—") if t else ""


def supported_pythons(inst: OpenEMSInstall) -> list[str]:
    """Interpreters on this PC that openEMS' wheels can go into."""
    return [p for p in python_candidates() if python_support(py_info(p), inst)["status"] == "ok"]


_CHECK = ("import sys, os\n"
          "r = os.environ.get('OPENEMS_INSTALL_PATH')\n"
          "if r and hasattr(os, 'add_dll_directory'):\n"
          "    try: os.add_dll_directory(r)\n"
          "    except OSError: pass\n"
          "import numpy, CSXCAD, openEMS\n"
          "import h5py\n"
          "from openEMS import openEMS as _O\n"
          "print('OK', 'cp%d%d' % sys.version_info[:2], getattr(openEMS, '__version__', '?'), "
          "getattr(CSXCAD, '__version__', '?'), int(hasattr(_O, 'AddCircWaveGuidePort')))\n")


def check_bindings(python: str, inst: OpenEMSInstall | None = None, timeout: float = 60) -> dict:
    """Does `import CSXCAD, openEMS, h5py` work with this interpreter?"""
    inst = inst or find_install()
    try:
        r = subprocess.run([python, "-c", _CHECK], capture_output=True, text=True, timeout=timeout,
                           env=sim_env(inst), creationflags=NO_WINDOW)
    except Exception as e:
        return {"ok": False, "python": python, "error": str(e)}
    out = (r.stdout + r.stderr).strip()
    if r.returncode == 0 and out.startswith("OK"):
        parts = out.split()
        # openEMS 0.0.36 and older have no AddCircWaveGuidePort: the scripts of the round feeds need it
        return {"ok": True, "python": python, "tag": parts[1], "openems": parts[2], "csxcad": parts[3],
                "circ_port": len(parts) < 5 or parts[4] == "1"}
    last = out.splitlines()[-1] if out else f"exit {r.returncode}"
    return {"ok": False, "python": python, "error": last, "tag": py_tag(python)}


def find_working_python(inst: OpenEMSInstall | None = None) -> dict | None:
    inst = inst or find_install()
    for p in python_candidates():
        c = check_bindings(p, inst)
        if c["ok"]:
            return c
    return None


def matching_wheels(inst: OpenEMSInstall, tag: str) -> list[str]:
    return [w for w in inst.wheels if f"-{tag}-" in Path(w).name]


def install_bindings(python: str, inst: OpenEMSInstall, log=print) -> bool:
    """pip-install the openEMS/CSXCAD wheels shipped with openEMS (matching this Python) plus h5py."""
    info = py_info(python)
    tag = info.get("tag", "")
    sup = python_support(info, inst)
    if sup["status"] not in ("ok", "no_wheels"):
        log(support_message(sup, inst.version))
        return False
    wh = matching_wheels(inst, tag)
    if not wh:
        log(f"Nessuna wheel per {tag} in {inst.root}\\python (disponibili: {', '.join(inst.wheel_tags()) or 'nessuna'}).")
        return False
    cmd = [python, "-m", "pip", "install", "--upgrade", "--disable-pip-version-check", "--no-warn-script-location"]
    cmd += wh + ["h5py", "numpy"]
    log("pip install " + " ".join(Path(w).name for w in wh) + " h5py numpy")
    r = subprocess.run(cmd, capture_output=True, text=True, env=sim_env(inst), creationflags=NO_WINDOW)
    log((r.stdout + r.stderr)[-3000:])
    return r.returncode == 0


def auto_bindings(own: str | None, inst: OpenEMSInstall, log=lambda m: None) -> dict | None:
    """Every new version of the program comes with a fresh Python: the openEMS bindings pip-installed into the old
    one are gone, and the app said «openEMS' Python bindings do not import yet» with a button. When openEMS is
    installed and its wheels fit the program's own Python, put them back without asking (Ivan, 2026-12-09).
    Returns the working Python (as find_working_python) or None when it cannot be done by itself: the caller
    keeps its usual notice and button for that case. Call it once per session, not at every rerun."""
    if not (own and inst.found):
        return None
    info = py_info(own)
    if not python_support(info, inst)["ok"] or not matching_wheels(inst, info.get("tag", "")):
        return None
    if not install_bindings(own, inst, log=log):
        return None
    return find_working_python(inst)


# ------------------------------------------------------------------ download & guided install
def _http_json(url: str, timeout: float = 30):
    import urllib.request
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "FeedLab"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def pick_windows_asset(release: dict) -> dict | None:
    assets = [a for a in release.get("assets", []) if a.get("name", "").lower().endswith(".zip")]

    def score(a):
        n = a["name"].lower()
        return (("win" in n) * 4 + ("64" in n) * 2 + ("msvc" in n) * 1 - ("src" in n or "source" in n) * 10)
    assets = [a for a in assets if score(a) > 0]
    return max(assets, key=score) if assets else None


def latest_release(include_prerelease: bool = False, timeout: float = 30) -> dict:
    """Latest openEMS release with a Windows zip: {tag, name, url, size, published, page}."""
    rels = _http_json(RELEASES_API + "?per_page=15", timeout=timeout)
    for rel in rels:
        if rel.get("draft") or (rel.get("prerelease") and not include_prerelease):
            continue
        a = pick_windows_asset(rel)
        if a:
            return {"tag": rel["tag_name"], "name": a["name"], "url": a["browser_download_url"], "size": a.get("size", 0),
                    "published": rel.get("published_at", ""), "page": rel.get("html_url", RELEASES_PAGE)}
    raise RuntimeError("nessuna release openEMS con zip per Windows trovata")


def version_tuple(v: str) -> tuple:
    """'0.37.0_msvc', 'v0.37.0', '0.0.36-93' -> (0, 37, 0, ...): numeric parts for comparison"""
    m = re.search(r"(\d+)\.(\d+)\.(\d+)(?:-(\d+))?", v or "")
    return tuple(int(x) for x in m.groups(default="0")) if m else ()


def newer_release(installed: str, max_age_h: float = 24.0, fetch=None) -> dict | None:
    """The latest openEMS release if it is newer than `installed`, else None. Asked to GitHub at most once a day
    (cached in the FeedLab settings); offline or rate-limited -> None, silently."""
    if fetch is None and os.environ.get("FEEDLAB_NO_UPDATE_CHECK"):
        return None
    s = load_settings()
    cached = s.get("openems_latest") or {}
    rel = cached.get("release")
    if not rel or time.time() - float(cached.get("t", 0)) > max_age_h * 3600:
        try:
            rel = fetch() if fetch else latest_release(timeout=5)
            save_settings(openems_latest={"t": time.time(), "release": rel})
        except Exception:
            if not rel:
                return None
    mine, new = version_tuple(installed), version_tuple(rel.get("tag", ""))
    return rel if mine and new and new > mine else None


def download(url: str, dest: Path, progress=None, chunk: int = 1 << 16) -> Path:
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "FeedLab"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as fh:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            b = r.read(chunk)
            if not b:
                break
            fh.write(b)
            done += len(b)
            if progress:
                progress(done, total)
    return dest


def extract(zip_path: Path, target: Path) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        for m in z.infolist():                      # refuse paths escaping the target folder
            p = (target / m.filename).resolve()
            if not str(p).startswith(str(target.resolve())):
                raise RuntimeError(f"percorso non valido nello zip: {m.filename}")
        z.extractall(target)
    root = _scan_root(target)
    if not root:
        raise RuntimeError(f"{EXE} non trovato nello zip estratto in {target}")
    return root


def set_user_env(name: str, value: str) -> bool:
    """Persistent user environment variable (HKCU\\Environment), like `setx`."""
    if not IS_WIN:
        return False
    try:
        import ctypes
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_EXPAND_SZ, value)
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, None)
        return True
    except Exception:
        return False


class StatusFile:
    """Progress of the guided install, readable by the app while it runs in another process."""

    def __init__(self, path: Path | None):
        self.path = Path(path) if path else None
        self.d = {"step": "", "steps_done": [], "progress": 0.0, "log": [], "state": "running", "error": ""}

    def set(self, **kw):
        self.d.update(kw)
        self._write()

    def log(self, msg: str):
        print(msg, flush=True)
        self.d["log"] = (self.d["log"] + [str(msg)])[-200:]
        self._write()

    def _write(self):
        if self.path:
            tmp = self.path.with_suffix(".tmp")
            for i in range(40):
                try:
                    tmp.write_text(json.dumps(self.d), encoding="utf-8")
                    os.replace(tmp, self.path)
                    break
                except OSError:
                    time.sleep(0.05)


INSTALL_STEPS = ["release", "download", "extract", "env", "bindings", "verify", "test"]
STEP_LABELS = {"release": "Cerco l'ultima versione", "download": "Scarico openEMS", "extract": "Estraggo i file",
               "env": "Imposto OPENEMS_INSTALL_PATH", "bindings": "Installo i binding Python",
               "verify": "Verifico l'importazione", "test": "Simulazione di prova"}


def guided_install(target: str | Path | None = None, zip_path: str | Path | None = None, python: str | None = None,
                   status_path: str | Path | None = None, run_test: bool = True, prerelease: bool = False) -> dict:
    """The whole guided procedure. Returns the final status dictionary."""
    st = StatusFile(status_path)
    target = Path(target) if target else default_install_dir()
    python = python or own_python() or (python_candidates() or [None])[0]
    try:
        rel = None
        if not zip_path:
            st.set(step="release", progress=0.02)
            rel = latest_release(prerelease)
            st.log(f"openEMS {rel['tag']} — {rel['name']} ({rel['size'] / 1e6:.0f} MB)")
            st.set(step="download", steps_done=["release"], release=rel)
            zip_path = Path(tempfile.gettempdir()) / rel["name"]

            def prog(done, total):
                if total:
                    st.d["progress"] = 0.05 + 0.55 * done / total
                    if done == total or done % (8 << 20) < (1 << 16):
                        st.set(downloaded_mb=done / 1e6, total_mb=total / 1e6)
            download(rel["url"], Path(zip_path), prog)
            st.log(f"Scaricato in {zip_path}")
        st.set(step="extract", steps_done=["release", "download"], progress=0.62)
        root = extract(Path(zip_path), target)
        st.log(f"openEMS estratto in {root}")
        save_settings(openems_root=str(root), openems_version=(rel or {}).get("tag", ""))
        st.set(step="env", steps_done=["release", "download", "extract"], progress=0.7, root=str(root))
        if set_user_env("OPENEMS_INSTALL_PATH", str(root)):
            st.log("Variabile OPENEMS_INSTALL_PATH impostata per l'utente")
        os.environ["OPENEMS_INSTALL_PATH"] = str(root)
        inst = find_install(root)
        st.set(step="bindings", steps_done=INSTALL_STEPS[:4], progress=0.75)
        st.log(f"Wheel Python incluse: {', '.join(inst.wheel_tags()) or 'nessuna'}")
        if python:
            st.log(support_message(python_support(py_info(python), inst), inst.version))
        ok = False
        if python:
            chk = check_bindings(python, inst)
            if chk["ok"]:
                ok = True
                st.log("Binding già presenti in " + python)
            else:
                ok = install_bindings(python, inst, st.log)
        if not ok:
            for p in python_candidates():
                if p != python and python_support(py_info(p), inst)["status"] == "ok":
                    st.log(f"Provo con {p}")
                    if install_bindings(p, inst, st.log):
                        python, ok = p, True
                        break
        st.set(step="verify", steps_done=INSTALL_STEPS[:5], progress=0.85)
        chk = check_bindings(python, inst) if python else {"ok": False, "error": "nessun Python"}
        if not chk["ok"]:
            sup = python_support(py_info(python), inst) if python else {}
            hint = support_message(sup, inst.version) if sup and not sup["ok"] else \
                f"servono Python {', '.join(_dotted(t) for t in inst.wheel_tags())} (64 bit)"
            raise RuntimeError("i binding Python di openEMS non si importano: " + chk.get("error", "") + " — " + hint)
        save_settings(python=python)
        st.log(f"openEMS {chk['openems']} / CSXCAD {chk['csxcad']} importati con {python}")
        if run_test:
            st.set(step="test", steps_done=INSTALL_STEPS[:6], progress=0.9)
            t = quick_test(python, inst, log=st.log)
            st.log(f"Simulazione di prova completata in {t['seconds']:.0f} s (S11 = {t['s11_db']:.1f} dB)")
        st.set(step="done", steps_done=INSTALL_STEPS, progress=1.0, state="done", python=python, root=str(root))
    except Exception as e:
        st.set(state="error", error=f"{type(e).__name__}: {e}")
        st.log("ERRORE: " + str(e))
    return st.d


def quick_test(python: str, inst: OpenEMSInstall, log=print, timeout: float = 900) -> dict:
    """Tiny real FDTD run (open circular guide, coarse mesh) to prove the chain works end to end."""
    from . import geometry
    from .openems_sim import DeepConfig, make_deep_script
    geo = geometry.build("open_circular", 10.368, fD=0.35)
    d = Path(tempfile.mkdtemp(prefix="feedlab_oems_test_"))
    cfg = DeepConfig(cells_per_lambda=10, nr_ts=20000, end_db=25, n_freq=21, ff_freqs=[10.368], sphere=False,
                     theta_step=5.0, pad_lambda=0.3, openems_root=inst.root or "", label="test")
    script = make_deep_script(geo, d, cfg)
    t0 = time.time()
    r = subprocess.run([python, "-u", str(script)], cwd=str(d), capture_output=True, text=True, timeout=timeout,
                       env=sim_env(inst), creationflags=NO_WINDOW)
    if r.returncode != 0 or not (d / "results.json").exists():
        log((r.stdout + r.stderr)[-2000:])
        raise RuntimeError("la simulazione di prova non è riuscita (vedi log)")
    st = read_json(d / "status.json")
    return {"seconds": time.time() - t0, "s11_db": st.get("s11_f0_db", float("nan")), "dir": str(d)}


def start_guided_install(target: str | Path | None = None, zip_path: str | None = None, run_test: bool = True) -> Path:
    """Launch guided_install in a separate process; returns the status file the app polls."""
    status = config_dir() / "openems_install_status.json"
    if status.exists():
        status.unlink()
    py = own_python() or sys.executable
    cmd = [py, "-m", "feedlab_core.openems_local", "install", "--status", str(status)]
    if target:
        cmd += ["--target", str(target)]
    if zip_path:
        cmd += ["--zip", str(zip_path)]
    if not run_test:
        cmd += ["--no-test"]
    _spawn_detached(cmd, cwd=str(Path(__file__).resolve().parent.parent), log=config_dir() / "openems_install.log")
    return status


def read_status(path: str | Path) -> dict | None:
    return read_json(path) or None


# ------------------------------------------------------------------ background jobs
_RUNNER = r'''# FeedLab queue runner (auto-generated, stdlib only): runs openEMS jobs one after the other.
# A queue can wait for a start time (start_at, e.g. the night) and for the queues started before it (after):
# two openEMS runs never share the PC.
import json, os, subprocess, sys, time
QF = sys.argv[1]
WD = os.path.dirname(QF)
q = json.load(open(QF, encoding="utf-8"))
env = os.environ.copy(); env.update(q.get("env", {}))
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
def put(jd, **kw):
    p = os.path.join(jd, "runner.json")
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        d = {}
    d.update(kw)
    for i in range(40):                      # Windows: retry while the app is reading runner.json
        try:
            with open(p + ".tmp", "w", encoding="utf-8") as fh:
                fh.write(json.dumps(d))
            os.replace(p + ".tmp", p)
            break
        except OSError:
            time.sleep(0.05)
def save_q(**kw):
    try:
        d = json.load(open(QF, encoding="utf-8"))
    except Exception:
        d = dict(q)
    d.update(kw)
    for i in range(40):
        try:
            with open(QF + ".tmp", "w", encoding="utf-8") as fh:
                fh.write(json.dumps(d, indent=1))
            os.replace(QF + ".tmp", QF)
            break
        except OSError:
            time.sleep(0.05)
def stopped():
    return os.path.exists(os.path.join(WD, "STOP_" + q["id"]))
def ntfy(jd, msg):                           # phone notification (ntfy), when switched on in mm-FeedLab
    n = q.get("ntfy") or {}
    if not n.get("url"):
        return
    try:
        import urllib.request as u
        txt = (n.get("notes", {}).get(jd) or "FeedLab") + " \u00b7 " + msg  # ASCII only: the file must run whatever the PC code page
        u.urlopen(u.Request(n["url"], txt.encode("utf-8"), {"Title": n.get("app") or "FeedLab"}), timeout=15)
    except Exception:
        pass
def mins(s):
    s = max(0, int(s))
    return "%d min" % max(1, round(s / 60)) if s < 5400 else "%dh%02d" % (s // 3600, s % 3600 // 60)
def busy(qid):
    # a queue started before this one is still at work: not finished and active in the last 3 minutes
    try:
        o = json.load(open(os.path.join(WD, "queue_" + qid + ".json"), encoding="utf-8"))
    except Exception:
        return False
    if o.get("finished") or os.path.exists(os.path.join(WD, "STOP_" + qid)):
        return False
    now = time.time()
    for jd in o.get("jobs", []):
        for f in ("run.log", "status.json", "runner.json"):
            try:
                if now - os.path.getmtime(os.path.join(jd, f)) < 180:
                    return True
            except OSError:
                pass
    return False
save_q(runner_pid=os.getpid())
for jd in q["jobs"]:
    put(jd, state="queued", runner_pid=os.getpid(), queue=q["id"], start_at=q.get("start_at"))
last = 0.0
while not stopped() and (time.time() < (q.get("start_at") or 0) or any(busy(x) for x in q.get("after", []))):
    if time.time() - last > 60:              # keep the jobs visibly alive while they wait
        for jd in q["jobs"]:
            put(jd, state="queued", runner_pid=os.getpid())
        last = time.time()
    time.sleep(2)
for jd in q["jobs"]:
    if stopped():
        put(jd, state="stopped"); continue
    script = os.path.join(jd, q["scripts"][jd])
    log = open(os.path.join(jd, "run.log"), "w")
    t0 = time.time()
    p = subprocess.Popen([q["python"], "-u", script], cwd=jd, stdout=log, stderr=subprocess.STDOUT, env=env,
                         creationflags=NO_WINDOW)
    put(jd, state="running", pid=p.pid, start=t0, runner_pid=os.getpid())
    ntfy(jd, "\u25b6 partita")
    rc = p.wait(); log.close()
    ok = rc == 0 and os.path.exists(os.path.join(jd, "results.json"))
    stopped_ = os.path.exists(os.path.join(jd, "STOP"))
    if not ok and not stopped_ and not (0 <= rc <= 255) and os.path.exists(os.path.join(jd, "palace_remote.json")):
        # the follower of a job on a server was killed here (PC switched off or restarted: Windows gives
        # 1073807364): the job goes on over there and FeedLab follows it again at its next start
        put(jd, state="reconnect", rc=rc)
        continue
    put(jd, state="done" if ok else ("stopped" if stopped_ else "error"), rc=rc, end=time.time())
    if ok:
        ntfy(jd, "\u2705 finita in " + mins(time.time() - t0))
    elif not stopped_:
        ntfy(jd, "\u274c errore")
save_q(finished=time.time())
'''


def _spawn_detached(cmd: list, cwd: str, log: Path | None = None) -> subprocess.Popen:
    out = open(log, "w", encoding="utf-8") if log else subprocess.DEVNULL
    kw = dict(cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, close_fds=True)
    if IS_WIN:
        kw["creationflags"] = DETACHED | NO_WINDOW
    else:
        kw["start_new_session"] = True
    return subprocess.Popen(cmd, **kw)


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", s).strip("_")[:60] or "job"


def create_job(geo, cfg, label: str = "", study: str = "", project: dict | None = None,
               plate_opt: dict | None = None) -> Path:
    """plate_opt: {"body_min": mm} to size the λ/4 plate of cfg.plate together with the feed (feedlab_core.plate_opt):
    the job runs the stack several times and its script is the driver plate_opt.py."""
    from .openems_sim import make_deep_script, mesh_estimate
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = _slug(f"{stamp}_{geo.kind}_{geo.f_ghz:g}GHz_{label}")
    jd = work_dir() / name
    i = 1
    while jd.exists():
        jd = work_dir() / f"{name}_{i}"
        i += 1
    cfg.label = label
    inst = find_install()
    cfg.openems_root = inst.root or ""
    script = make_deep_script(geo, jd, cfg)
    if plate_opt is not None and cfg.plate:
        from . import plate_opt as _po
        script = _po.driver_script(jd, script, geo.f_ghz, cfg.plate, body_min=float(plate_opt.get("body_min") or 0.0))
    meta = {"label": label or geo.kind, "study": study, "kind": geo.kind, "f_ghz": geo.f_ghz, "created": time.time(),
            "script": script.name, "params": {k: v for k, v in geo.params.items() if isinstance(v, (int, float))},
            "cells_per_lambda": cfg.cells_per_lambda, "project": project or {},
            **({"plate_opt": {"wg": cfg.plate.get("wg"), "a0": cfg.plate.get("a"), "t0": cfg.plate.get("thickness"),
                              "b": cfg.plate.get("b"), "circ_diam": cfg.plate.get("circ_diam"),
                              "corner_r": cfg.plate.get("corner_r"),
                              **({"sections": cfg.plate["sections"]} if cfg.plate.get("sections") else {})}}
               if plate_opt is not None and cfg.plate else {})}
    try:
        meta["est_time_s"] = 60.0 * float(mesh_estimate(geo, cfg)["time_min"])     # uncalibrated, for calibration
        if "plate_opt" in meta:                  # typically 5-7 runs (3 to start, then Newton/Broyden steps)
            n_ = len(cfg.plate.get("sections") or []) or 1  # stepped plate: 2n + 1 runs to start, then steps
            meta["est_time_s"] *= PLATE_OPT_RUNS if n_ == 1 else 2 * n_ + 1 + 2 * n_
    except Exception:
        pass
    (jd / "job.json").write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")
    return jd


def rf_params(params: dict) -> dict:
    """The numeric quotes of a feed that shape its field: not the base/flange of the mounting (its outline and
    thickness come from the sidebar and the assembly tab and do not touch the guide or the horn)."""
    return {k: v for k, v in params.items() if isinstance(v, (int, float)) and not isinstance(v, bool)
            and not k.startswith(("flange_", "base_"))}


PLATE_OPT_RUNS = 7     # typical number of openEMS runs of a plate-and-feed job (at most 10)


def plate_opt_jobs(kind: str, f_ghz: float, params: dict, plate: dict) -> list[dict]:
    """Finished plate-and-feed jobs (feedlab_core.plate_opt) of this feed geometry and this standard plate, newest first:
    each with its result (plate_opt.json: a, thickness, S11 at f0 of the standard and of the optimised plate).
    Only the job folders with a plate_opt.py are read, so this is cheap enough for every rerun of the app."""
    from . import plate_opt as _po
    out = []
    try:
        dirs = sorted((d for d in work_dir().iterdir() if (d / "plate_opt.json").exists()), reverse=True)
    except OSError:
        return out
    for jd in dirs:
        meta = read_json(jd / "job.json", tries=1) or {}
        po = meta.get("plate_opt")
        if not po or meta.get("kind") != kind or abs(float(meta.get("f_ghz") or 0) - f_ghz) > 1e-6 \
                or po.get("wg") != plate.get("wg"):
            continue
        if any(abs(float(po.get(k) or 0) - float(plate.get(v) or 0)) > 1e-3
               for k, v in (("a0", "a"), ("t0", "thickness"), ("b", "b"), ("circ_diam", "circ_diam"),
                            ("corner_r", "corner_r"))):
            continue
        ps, qs = po.get("sections") or [], plate.get("sections") or []
        if len(ps) != len(qs) or any(abs(float(u[k]) - float(v[k])) > 1e-3 for u, v in zip(ps, qs)
                                     for k in ("a", "b", "corner_r", "thickness")):
            continue                                  # another number of steps, or other windows
        jp = meta.get("params") or {}
        if any(k not in jp or abs(float(jp[k]) - float(v)) > 1e-6 for k, v in rf_params(params).items()):
            continue
        r = _po.result(jd)
        if r:
            out.append({**r, "dir": str(jd), "label": meta.get("label"), "cells_per_lambda": meta.get("cells_per_lambda")})
    return out


def start_batch(job_dirs: list[Path], python: str, inst: OpenEMSInstall | None = None,
                start_at: float | None = None, name: str = "", wait_others: bool = True, _local: bool = False) -> str:
    """Run the jobs one after the other in a detached process (they survive closing FeedLab).
    start_at: epoch seconds of the start (e.g. tonight), None = now. The queue also waits for the queues
    already at work, so that two openEMS runs never share the PC.
    mm-FeedLab with openEMS on the server (openems_remote.where() == "remote"): the openEMS jobs go to the server's
    queue at once and only their followers run here."""
    if not _local:
        try:
            from . import openems_remote
            remote = openems_remote.where() == "remote"
        except Exception:                                 # noqa: BLE001 - no paramiko: this PC
            remote = False
        if remote:
            oems = [j for j in job_dirs if read_json(Path(j) / "job.json", tries=1).get("solver", "openems") == "openems"]
            if oems:
                rest = [j for j in job_dirs if j not in oems]
                qid = openems_remote.start(oems, start_at=start_at, name=name)
                if rest:
                    qid = start_batch(rest, python, inst, start_at, name, wait_others, _local=True)
                return qid
    inst = inst or find_install()
    wd = work_dir()
    runner = wd / "_queue_runner.py"
    runner.write_text(_RUNNER, encoding="utf-8")
    qid = time.strftime("%Y%m%d%H%M%S")
    while (wd / f"queue_{qid}.json").exists():           # two queues in the same second
        qid = str(int(qid) + 1)
    jobs = [str(Path(j).resolve()) for j in job_dirs]
    scripts = {j: json.loads((Path(j) / "job.json").read_text(encoding="utf-8"))["script"] for j in jobs}
    env = {"OPENEMS_INSTALL_PATH": inst.root or "", "PYTHONIOENCODING": "utf-8",
           # the jobs run outside the program, where product.configure() was never called: they must read the
           # program's own settings (Palace's remote machine and SSH key) and folders, not those of the default
           # name «FeedLab» (Palace job: «nessuna macchina Linux impostata», Ivan 9/12/2026)
           "FEEDLAB_CONFIG": str(config_dir()),
           "FEEDLAB_HOME": os.environ.get("FEEDLAB_HOME") or str(Path.home() / "Documents" / product.DIRNAME)}
    if inst.root:
        env["PATH"] = inst.root + os.pathsep + os.environ.get("PATH", "")
    # wait_others=False: jobs that run on another machine (only followed from here) do not wait for this PC's
    after = [x["id"] for x in queues() if x["active"]] if wait_others else []
    q = {"id": qid, "python": python, "jobs": jobs, "scripts": scripts, "env": env, "created": time.time(),
         "start_at": float(start_at) if start_at else None, "after": after, "name": name}
    if wait_others:                    # simulations on this PC: phone notification too (Ivan 10/12/2026)
        try:
            from . import notify
            tp = notify.topic()
            if tp:
                q["ntfy"] = {"app": product.NAME, "url": "%s/%s" % (notify.SERVER, tp),
                             "notes": {j: notify.job_note(read_json(Path(j) / "job.json"), "PC")["text"] for j in jobs}}
        except Exception:              # noqa: BLE001
            pass
    qf = wd / f"queue_{qid}.json"
    qf.write_text(json.dumps(q, indent=1), encoding="utf-8")
    for j in jobs:
        (Path(j) / "runner.json").write_text(json.dumps({"state": "queued", "queue": qid, "start_at": q["start_at"]}), encoding="utf-8")
    _spawn_detached([python, str(runner), str(qf)], cwd=str(wd), log=wd / f"queue_{qid}.log")
    if wait_others:                                       # simulations on this PC: their state to the web page
        try:
            from . import web_status
            web_status.start_pusher()
        except Exception:                                 # noqa: BLE001 - optional
            pass
    return qid


# ------------------------------------------------------------------ queue of variants (built now, run later)
PENDING_FILE = "coda.json"


def _pending_path() -> Path:
    return work_dir() / PENDING_FILE


def pending() -> list[str]:
    """Job folders added to the queue and not started yet, in run order (missing folders dropped)."""
    d = read_json(_pending_path(), default=[])
    return [j for j in (d if isinstance(d, list) else []) if (Path(j) / "job.json").exists()]


def _save_pending(jobs: list[str]) -> None:
    p = _pending_path()
    p.write_text(json.dumps(jobs, indent=1), encoding="utf-8")


def queue_add(job_dirs: list[Path]) -> int:
    """Add prepared jobs (create_job) to the queue still to be started; returns how many are in it."""
    jobs = pending()
    for j in job_dirs:
        j = str(Path(j).resolve())
        if j not in jobs:
            jobs.append(j)
            (Path(j) / "runner.json").write_text(json.dumps({"state": "pending"}), encoding="utf-8")
    _save_pending(jobs)
    return len(jobs)


def queue_move(jd: str | Path, step: int) -> None:
    jobs = pending()
    jd = str(Path(jd).resolve())
    if jd in jobs:
        i = jobs.index(jd)
        k = min(max(i + step, 0), len(jobs) - 1)
        jobs.insert(k, jobs.pop(i))
        _save_pending(jobs)


def queue_remove(jd: str | Path) -> None:
    """Take a variant out of the queue and delete its folder (it was never run)."""
    jd = str(Path(jd).resolve())
    _save_pending([j for j in pending() if j != jd])
    delete_job(jd)


def queue_clear() -> None:
    for j in pending():
        delete_job(j)
    _save_pending([])


def queue_estimate_s(jobs: list[str] | None = None) -> float:
    """Estimated duration of the queue on this PC (calibrated on the simulations already done)."""
    k, _ = time_calibration()
    return sum(float(read_json(Path(j) / "job.json").get("est_time_s") or 0.0)
               for j in (pending() if jobs is None else jobs)) * k


def queue_start(python: str, inst: OpenEMSInstall | None = None, start_at: float | None = None) -> str | None:
    """Start the queue (now or at start_at): its variants run one after the other; the queue is emptied."""
    jobs = pending()
    if not jobs:
        return None
    qid = start_batch(jobs, python, inst, start_at=start_at, name="coda")
    _save_pending([])
    return qid


def next_time(hh: int, mm: int, now: float | None = None) -> float:
    """Epoch seconds of the next hh:mm (today, or tomorrow if it is already past)."""
    now = time.time() if now is None else now
    t = time.localtime(now)
    at = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, hh, mm, 0, 0, 0, -1))
    return at + 86400 if at <= now else at


def queues(last: int = 20) -> list[dict]:
    """The queues started on this PC, newest first: id, name, start time, jobs, counts of each state, active."""
    out = []
    try:
        files = sorted(work_dir().glob("queue_*.json"), reverse=True)[:last]
    except OSError:
        return out
    for f in files:
        q = read_json(f, tries=3)
        if not q or not q.get("jobs"):
            continue
        jobs = [j for j in q["jobs"] if (Path(j) / "job.json").exists()]
        states = [job_state(j)["state"] for j in jobs]
        count = {s: states.count(s) for s in set(states)}
        active = not q.get("finished") and any(s in ("queued", "running") for s in states)
        out.append({"id": q.get("id", f.stem[6:]), "name": q.get("name", ""), "created": q.get("created"),
                    "start_at": q.get("start_at"), "jobs": jobs, "count": count, "active": active,
                    "finished": q.get("finished"), "done": [j for j, s in zip(jobs, states) if s == "done"]})
    return out


def stop_queue(qid: str) -> None:
    """Stop a queue: the running simulation is stopped and the next ones are skipped."""
    (work_dir() / f"STOP_{qid}").write_text("stop", encoding="utf-8")
    q = read_json(work_dir() / f"queue_{qid}.json")
    for j in q.get("jobs", []):
        if read_json(Path(j) / "runner.json").get("state") == "running":
            stop_job(j)


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    if IS_WIN:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259                                           # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    try:                                   # a dead child not yet reaped by its parent (zombie) is not alive
        with open("/proc/%d/stat" % int(pid), encoding="utf-8") as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return True


_TS = re.compile(r"Timestep:\s*(\d+)")
_EN = re.compile(r"Energy:\s*~?\s*([0-9.eE+-]+)\s*\(\s*-?\s*([0-9.]+)\s*dB\)")
_SPEED = re.compile(r"Speed:\s*([0-9.]+)\s*MC/s")
_MAXTS = re.compile(r"[Mm]ax\.? (?:number of )?timesteps:?\s*(\d+)")
_LINE = re.compile(r"\[@\s*(?:(\d+)h)?\s*(?:(\d+)m)?\s*(\d+)s\]\s*Timestep:\s*(\d+).*?Energy:.*?\(\s*-?\s*([0-9.]+)\s*dB\)")


def decay_eta(log: str, end_db: float, max_ts: int = 0, window_s: float = 600.0) -> float | None:
    """Seconds left to the end of an openEMS run from how fast it is going NOW: the energy falls by some dB per minute
    (measured over the last window_s seconds of the log) and must reach end_db; or the time steps run out first.
    The old estimate (elapsed x (1 - progress) / progress) stood still for half an hour near the end of a 100 cells/λ
    run (Ivan 9/12/2026: «left 12 min» at −36, −38 dB)."""
    pts = [((int(h or 0) * 60 + int(m or 0)) * 60 + int(sec), int(ts), float(db))
           for h, m, sec, ts, db in _LINE.findall(log)]
    if len(pts) < 3:
        return None
    t1, ts1, db1 = pts[-1]
    if db1 >= end_db - 0.05:                       # threshold reached: only the port and the far field are left
        return 30.0
    old = [p for p in pts if p[0] <= t1 - window_s] or pts[:1]
    t0, ts0, db0 = old[-1]
    if t1 - t0 < 30:
        return None
    rate = (db1 - db0) / (t1 - t0)                 # dB per second (the energy falls: dB grows)
    left = []
    if rate > 1e-5 and db1 < end_db:
        left.append((end_db - db1) / rate)
    if max_ts and ts1 > ts0:
        left.append((max_ts - ts1) * (t1 - t0) / (ts1 - ts0))
    return max(30.0, min(left)) if left else None


def _tail(p: Path, n: int = 40000) -> str:
    try:
        with open(p, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - n))
            return fh.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def read_json(p: str | Path, default=None, tries: int = 20):
    """Read a JSON file another process replaces atomically (on Windows the read can hit the replace)."""
    p = Path(p)
    for i in range(tries):
        if not p.exists():
            return {} if default is None else default
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            time.sleep(0.05)
    return {} if default is None else default


ACTIVE_WINDOW_S = 180.0


def recently_active(jd: str | Path, window_s: float = ACTIVE_WINDOW_S) -> bool:
    """The job wrote its log or status in the last few minutes. Used next to the PID check, which on some
    Windows set-ups cannot see the detached processes: a job is called interrupted only once it has gone quiet."""
    jd = Path(jd)
    now = time.time()
    for f in ("run.log", "status.json", "runner.json"):
        try:
            if now - (jd / f).stat().st_mtime < window_s:
                return True
        except OSError:
            pass
    return False


def _mtime(p: Path):
    try:
        return p.stat().st_mtime
    except OSError:
        return None


def follower_killed(rc) -> bool:
    """Exit code of a process killed from outside (Windows shutdown or restart 1073807364 = 0x40010004, Ctrl+C
    0xC000013A, a POSIX signal < 0), not of a simulation that ended: exit codes of the job itself are 0-255."""
    try:
        return not (0 <= int(rc) <= 255)
    except (TypeError, ValueError):
        return False


def _user_stopped(jd: Path, run: dict) -> bool:
    """Stopped by the user: the job itself, or its queue (⏹️ on the queue writes only STOP_<queue>). Such a job is
    never followed again on the server (Ivan 11/12/2026: «47G offset07 cand1», stopped on 10/12, would have been
    picked up every 2 minutes by mm-FeedLab, build 1.0 as «on the server, reconnecting»)."""
    q = run.get("queue")
    return (jd / "STOP").exists() or bool(q and (jd.parent / f"STOP_{q}").exists())


def job_state(jd: str | Path) -> dict:
    jd = Path(jd)
    meta = read_json(jd / "job.json")
    run = read_json(jd / "runner.json")
    stt = read_json(jd / "status.json")
    cfg = {}
    try:
        cfg = json.loads((jd / "feed.json").read_text(encoding="utf-8"))["config"]
    except Exception:
        pass
    state = run.get("state", "nuovo")
    if (jd / "results.json").exists() and stt.get("stage") == "done":
        state = "done"
    elif stt.get("stage") == "error":
        state = "error"
    elif state == "error" and follower_killed(run.get("rc")) and (jd / "palace_remote.json").exists() \
            and not _user_stopped(jd, run):
        state = "reconnect"                        # marked «error» by mm-FeedLab, build 0.9.8 and older (Ivan 11/12/2026)
    elif state in ("running", "queued"):
        alive = pid_alive(run.get("pid")) or pid_alive(run.get("runner_pid")) or recently_active(jd)
        if not alive:
            state = "stopped" if _user_stopped(jd, run) else "interrotto"
            if state == "interrotto" and (jd / "palace_remote.json").exists():
                # on a server: only the follower here is gone (FeedLab closed or updated), the job goes on over there
                # and the follower is started again (palace_local.resume_interrupted). Never a failed one (Ivan
                # 10/12/2026: «perché si sono interrotte?»)
                state = "reconnect"
    log = _tail(jd / "run.log")
    ts = [int(x) for x in _TS.findall(log)]
    en = _EN.findall(log)
    sp = _SPEED.findall(log)
    mx = _MAXTS.findall(log)
    end_db = float(cfg.get("end_db", 40))
    stage = stt.get("stage", "")
    e_db = float(en[-1][1]) if en else 0.0
    prog = {"": 0.0, "setup": 0.02, "fdtd": 0.05, "port": 0.9, "nf2ff": 0.93, "antc": 0.98, "done": 1.0, "error": 0.0}.get(stage, 0.0)
    if stage == "fdtd":
        f_e = min(1.0, e_db / end_db) if e_db > 0 else 0.0
        f_t = ts[-1] / int(mx[-1]) if (ts and mx) else 0.0
        prog = 0.05 + 0.85 * max(f_e, f_t)
    start = run.get("start")
    elapsed = (run.get("end") or time.time()) - start if start else stt.get("elapsed", 0)
    eta = elapsed * (1 - prog) / prog if 0.06 < prog < 1 and state == "running" else None
    if state == "running" and stage == "fdtd":
        e2 = decay_eta(log, end_db, int(mx[-1]) if mx else 0)
        if e2 is not None:
            eta = e2 + 0.04 * elapsed               # + port and far field after the time steps
    eta_rough = False
    if stage == "server_queue":                    # waiting in the queue of the other machine: not started yet
        eta, prog = None, 0.0
    est = meta.get("est_time_s")
    if meta.get("solver") == "palace" and not est and (meta.get("mesh") or {}).get("unknowns_est"):
        est = palace_time_s(meta["mesh"]["unknowns_est"])
    if state == "running" and est and stage != "server_queue" and (meta.get("solver") == "palace" or eta is None):
        # no progress to measure yet (openEMS' first minutes) or never (Palace): the estimate made at the start,
        # shown as «circa» (Ivan 9/12/2026: «mettiamo tempo stimato alla fine»)
        eta, eta_rough = max(60.0, float(est) - elapsed), True
        if meta.get("solver") == "palace" and stage != "nf2ff":
            prog = min(0.95, elapsed / float(est))
    return {"dir": str(jd), "name": jd.name, "label": meta.get("label", jd.name), "study": meta.get("study", ""),
            "kind": meta.get("kind", ""), "f_ghz": meta.get("f_ghz"), "created": meta.get("created", 0),
            "cells_per_lambda": meta.get("cells_per_lambda"), "params": meta.get("params", {}),
            "solver": meta.get("solver", "openems"), "quality": meta.get("quality", ""), "mesh": meta.get("mesh") or {},
            "state": state, "stage": stage, "progress": prog, "timestep": ts[-1] if ts else None,
            "energy_db": -e_db if en else None, "speed_mcs": float(sp[-1]) if sp else None,
            "elapsed_s": elapsed, "eta_s": eta, "eta_rough": eta_rough, "waiting_before": stt.get("waiting_before"), "error": stt.get("error", ""), "summary": stt,
            "has_results": (jd / "results.json").exists(), "log_tail": log[-4000:],
            "queue": run.get("queue"), "start_at": run.get("start_at"), "est_s": est,
            "started": start, "ended": _ended(run, stt, start, jd, state),
            "where": "remote" if (meta.get("where") == "remote" or (jd / "palace_remote.json").exists()) else "pc",
            "server": _server_name(jd), "project": meta.get("project") or {}}


def dish_text(project: dict | None) -> str:
    """«offset Ø 240 cm f/D 0.69» from the dish saved with a run ("" when the run kept none)."""
    d = (project or {}).get("dish") or {}
    try:
        D, fD = float(d["D_mm"]), float(d["fD"])
    except (KeyError, TypeError, ValueError):
        return ""
    kind = "offset" if d.get("kind") == "offset" else "prime focus"
    return f"{kind} Ø {D / 10:g} cm f/D {fD:.2f}"


def run_name(j: dict, solver: bool = True) -> str:
    """The name of a simulation everywhere (③, ④, Servers, legends): feed and frequency, its own label, the dish it
    was made for, solver with cells/λ or mesh (Ivan 11/12/2026: «più specifici coi nomi delle simulazioni, mettiamoci
    f/D, etc.»). `j` is a job of list_jobs() or a job.json."""
    from . import i18n
    from .geometry import feed_name
    kind = j.get("kind") or ""
    feed = i18n.tr(feed_name(kind))
    parts = [f"{feed} {float(j.get('f_ghz') or 0):g} GHz"]
    lab = (j.get("label") or "").strip()
    if lab and lab not in (kind, feed_name(kind), feed, "Palace") and lab.lower() not in feed.lower():
        parts.append(lab)
    dt = dish_text(j.get("project"))
    if dt:
        parts.append(dt)
    if (j.get("solver") or "openems") == "palace":
        q = i18n.tr("maglia {q}").format(q=i18n.tr(j.get("quality") or "Buona"))
        parts.append(f"Palace {q}" if solver else q)
    else:
        c = j.get("cells_per_lambda")
        cl = f"{c} " + i18n.tr("celle/λ") if c else ""
        parts.append(" ".join(x for x in ("openEMS" if solver else "", cl) if x))
    return " · ".join(x for x in parts if x)


def _ended(run: dict, stt: dict, start, jd: Path, state: str):
    """When the run ended. runner.json keeps the end of an earlier follower when a server run is followed again
    (Ivan 11/12/2026: Palace «finale band» started 23:35 with its end at 22:44 and no end shown): then the time of
    the last status (the results written) is the end."""
    end = run.get("end")
    if end and start and end < start:
        end = None
    if not end and state in ("done", "error", "stopped", "interrotto"):
        end = stt.get("t") or (_mtime(jd / "results.json") if state == "done" else None)
        if end and start and end < start:
            end = None
    return end


def _server_name(jd: Path) -> str:
    """«Server 2 · casa»: the server a job was sent to (mm-FeedLab, build 0.9), "" for a job on this PC."""
    info = read_json(jd / "palace_remote.json", tries=2)
    if not info.get("host"):
        return ""
    try:
        from . import servers
        return servers.name(servers.for_job(info))
    except Exception:                              # noqa: BLE001
        return info.get("host", "")


def time_calibration(jobs: list[dict] | None = None, last: int = 10) -> tuple[float, int]:
    """(factor, n): median of real / estimated duration of the last `last` completed simulations on this PC
    (their folder is local), so that the estimate of new runs follows this machine. (1.0, 0) without data."""
    jobs = list_jobs() if jobs is None else jobs
    ratios = []
    for j in jobs:
        if j["state"] != "done":
            continue
        est = read_json(Path(j["dir"]) / "job.json").get("est_time_s")
        real = (j.get("summary") or {}).get("total_s")
        if est and real and est > 0 and real > 0:
            ratios.append(float(real) / float(est))
        if len(ratios) >= last:
            break
    if not ratios:
        return 1.0, 0
    ratios.sort()
    m = len(ratios) // 2
    med = ratios[m] if len(ratios) % 2 else 0.5 * (ratios[m - 1] + ratios[m])
    return min(20.0, max(0.05, med)), len(ratios)


PALACE_BAND_SOLVES = 7     # frequencies solved for real by the adaptive sweep of a band (tolerance 1e-3: 5-10)


def palace_time_s(unknowns: float, solves: int = 1) -> float:
    """Palace, order 2: one frequency measured 2026-12 on 4 cores, ~0.45 M unknowns in 140-180 s. A band (adaptive
    sweep) solves several frequencies for real, each with its own multigrid set-up: on the Contabo, 1.7 M unknowns,
    about 10 minutes each (9/12/2026, the app had said 18 minutes for the whole band)."""
    return 180.0 * (float(unknowns) / 0.45e6) ** 1.3 * max(1, int(solves))


def list_jobs() -> list[dict]:
    out = []
    for jd in sorted(work_dir().iterdir(), reverse=True):
        if jd.is_dir() and (jd / "job.json").exists():
            try:
                out.append(job_state(jd))
            except Exception:
                pass
    return out


def active_jobs() -> list[dict]:
    """The simulations at work on this PC, newest first: running, or waiting to start (a queue set for a later
    hour too). Light enough for every rerun of the page: only the jobs whose runner says running/queued get their
    full state (and a dead runner makes them «interrotto», so they no longer count)."""
    out = []
    try:
        dirs = sorted(work_dir().iterdir(), reverse=True)
    except OSError:
        return out
    for jd in dirs:
        if not jd.is_dir() or read_json(jd / "runner.json", tries=3).get("state") not in ("running", "queued"):
            continue
        try:
            j = job_state(jd)
        except Exception:
            continue
        if j["state"] in ("running", "queued"):
            out.append(j)
    return out


def stop_all() -> int:
    """Stop every simulation at work on this PC (the running one and the ones waiting in its queues).
    Returns how many were stopped."""
    jobs = active_jobs()
    for q in {j["queue"] for j in jobs if j.get("queue")}:
        stop_queue(q)
    for j in jobs:
        stop_job(j["dir"])
    return len(jobs)


def stop_job(jd: str | Path) -> None:
    jd = Path(jd)
    (jd / "STOP").write_text("stop", encoding="utf-8")
    run = read_json(jd / "runner.json")
    q = run.get("queue")
    if q:
        (work_dir() / f"STOP_{q}").write_text("stop", encoding="utf-8")       # the rest of the queue is skipped
    if (jd / "palace_remote.json").exists():          # Palace on another machine: stop it there too
        try:
            from . import palace_remote
            palace_remote.stop_remote(jd)
        except Exception:                                # noqa: BLE001 - the stop here still goes on
            pass
    pid = run.get("pid")
    if pid and pid_alive(pid):
        if IS_WIN:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        else:
            import signal
            try:
                os.kill(int(pid), signal.SIGTERM)
            except OSError:
                pass


def delete_job(jd: str | Path) -> None:
    """Deletes a job folder; a job sent to a server is deleted over there too (in the background: the network
    never holds the page), so nothing is left running or taking disk space there (mm-FeedLab, build 0.9.6)."""
    jd = Path(jd).resolve()
    if work_dir().resolve() not in jd.parents:
        return
    info = read_json(jd / "palace_remote.json", tries=1) if (jd / "palace_remote.json").exists() else {}
    shutil.rmtree(jd, ignore_errors=True)
    if info.get("dir"):
        import threading

        def work():
            try:
                from . import palace_remote, servers
                c = palace_remote.connect(servers.for_job(info), timeout=10)
                try:
                    palace_remote._kill(c, info["dir"])
                    palace_remote.run(c, "rm -rf %s" % shlex.quote(info["dir"]), timeout=60)
                finally:
                    c.close()
            except Exception:                      # noqa: BLE001 - server unreachable now: deleted there later,
                with _DEL_LOCK:                    # at its next check (palace_remote.orphans), never offered back
                    gone = read_json(work_dir() / DELETED_ON_SERVER, tries=1).get("dirs") or []
                    if info["dir"] not in gone:
                        (work_dir() / DELETED_ON_SERVER).write_text(json.dumps({"dirs": gone + [info["dir"]]}), encoding="utf-8")
        threading.Thread(target=work, daemon=True).start()


DELETED_ON_SERVER = "deleted_on_server.json"       # jobs deleted here while their server did not answer
_DEL_LOCK = __import__("threading").Lock()


def open_folder(path: str | Path) -> None:
    if IS_WIN:
        os.startfile(str(path))  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def preview_geometry(script: str | Path, python: str, inst: OpenEMSInstall | None = None,
                     wait_s: float = 45.0) -> dict:
    """Open the model in AppCSXCAD (no simulation). The script builds the model, starts AppCSXCAD and exits:
    wait for it and return {"ok", "rc", "log", "error"} so that a failure (old openEMS, missing API, wrong
    Python) is shown in FeedLab instead of nothing happening. The full output is kept in preview.log."""
    script = Path(script)
    logf = script.parent / "preview.log"
    with open(logf, "w", encoding="utf-8", errors="replace") as out:
        p = subprocess.Popen([python, "-u", str(script), "--preview"], cwd=str(script.parent), env=sim_env(inst),
                             stdout=out, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        try:
            rc = p.wait(timeout=wait_s)
        except subprocess.TimeoutExpired:
            rc = None                                    # still building: AppCSXCAD will open by itself
    log = _tail(logf, 20000)
    err = ""
    if rc not in (0, None):
        lines = [x for x in log.strip().splitlines() if x.strip()]
        err = lines[-1] if lines else f"exit {rc}"
    return {"ok": rc in (0, None), "rc": rc, "log": log, "error": err, "log_path": str(logf)}


# ------------------------------------------------------------------ status summary / CLI
def summary() -> dict:
    inst = find_install()
    py = find_working_python(inst) if inst.found else None
    own = own_python()
    return {"install": asdict(inst), "wheel_tags": inst.wheel_tags(), "python_ok": py,
            "own_support": python_support(py_info(own), inst) if own else None,
            "own_python": own_python(), "own_tag": py_tag(own_python()) if own_python() else "",
            "work_dir": str(work_dir()), "default_dir": str(default_install_dir())}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="feedlab_core.openems_local")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    i = sub.add_parser("install")
    i.add_argument("--target")
    i.add_argument("--zip")
    i.add_argument("--python")
    i.add_argument("--status")
    i.add_argument("--no-test", action="store_true")
    i.add_argument("--prerelease", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(json.dumps(summary(), indent=1))
        return 0
    d = guided_install(a.target, a.zip, a.python, a.status, not a.no_test, a.prerelease)
    print("RISULTATO:", d["state"], d.get("error", ""))
    return 0 if d["state"] == "done" else 1


if __name__ == "__main__":
    sys.exit(main())


EARLY_PROGRESS = 0.3       # below it the time left of a running openEMS comes from the calibrated estimate


def _queue_k(jobs: list[dict], key: str) -> float:
    """Real / estimated time of the openEMS runs that ended where `key` runs ("pc" or "srv:<name>"); those of every
    place if that one has none yet; 1 without any."""
    def mine(j):
        k_ = ("srv:" + (j.get("server") or "?")) if j.get("where") == "remote" else "pc"
        return (j.get("solver") or "openems") == "openems" and k_ == key
    k, n = time_calibration([j for j in jobs if mine(j)])
    if not n:
        k, n = time_calibration([j for j in jobs if (j.get("solver") or "openems") == "openems"])
    return k, n


def queue_times(jobs: list[dict], now: float | None = None) -> None:
    """Adds "start_in_s" / "end_in_s" (seconds from now, "times_rough" when guessed) to the jobs still waiting:
    after the ones ahead of them on the same server (its queue runs one at a time; waiting_before counts the
    running one too) or on this PC (the queue of variants). A job ahead sent by another PC is not known here:
    it counts as long as the median of the known ones, and the time is marked rough (Ivan 9/12/2026: «quando
    metti due processi in coda vedi il tempo stimato?»)."""
    now = time.time() if now is None else now

    def left(j):
        if j.get("eta_s"):
            return float(j["eta_s"])
        if j.get("est_s"):
            return max(60.0, float(j["est_s"]) - float(j.get("elapsed_s") or 0))
        return None

    groups: dict[str, list[dict]] = {}
    for j in jobs:
        if j.get("state") not in ("running", "queued"):
            continue
        key = ("srv:" + (j.get("server") or "?")) if j.get("where") == "remote" else "pc"
        groups.setdefault(key, []).append(j)
    for key, g in groups.items():
        run_ = [j for j in g if j["state"] == "running" and j.get("stage") != "server_queue"]
        if key == "pc":
            wait = sorted((j for j in g if j["state"] == "queued"), key=lambda j: (j.get("created") or 0, j["name"]))
        else:
            wait = sorted((j for j in g if j.get("stage") == "server_queue"),
                          key=lambda j: (int(j.get("waiting_before") or 0), j["name"]))
        k, n_k = _queue_k(jobs, key)
        for j in g:                                # the estimate made at the start (100 MCells/s, every time step) is
            if j.get("est_s") and (j.get("solver") or "openems") == "openems" and not j.get("_k"):
                j["est_s"], j["_k"] = float(j["est_s"]) * k, k     # far too long on a server (Ivan 11/12/2026: 15 h
                if n_k and j in run_ and float(j.get("progress") or 0) < EARLY_PROGRESS:
                    # the first part of a run: the energy still grows and the time steps are a far cap, so the
                    # measured rate says nothing yet (Ivan 11/12/2026: «42.9 h left» 20 minutes after the start)
                    j["eta_s"] = max(60.0, j["est_s"] - float(j.get("elapsed_s") or 0))
                    j["eta_rough"] = True
        ests = sorted(float(j["est_s"]) for j in g if j.get("est_s"))   # said for 94 M cells, about 1 h for real)
        typical = ests[len(ests) // 2] if ests else None
        t, rough = 0.0, False
        for j in run_:
            r = left(j)
            if r is None:
                rough = True
                r = typical or 0.0
            t = max(t, r) if key == "pc" else t + r
        for i, j in enumerate(wait):
            if key != "pc":
                unknown = int(j.get("waiting_before") or 0) - len(run_) - i
                if unknown > 0:
                    if typical is None:
                        break
                    t, rough = t + unknown * typical, True
            elif (j.get("start_at") or 0) > now:
                t = max(t, float(j["start_at"]) - now)
            if not j.get("est_s"):
                break
            j["start_in_s"], j["times_rough"] = t, rough or bool(j.get("eta_rough"))
            t += float(j["est_s"])
            j["end_in_s"] = t
