# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""New-version notice shared by the FeedLab programs (mm-FeedLab, cm-FeedLab).

At start each program asks GitHub for the latest release of its own repository (product.REPO) and, if it is newer
than product.VERSION, shows what's new. It also tells when the OTHER program of the family has a new release
(Ivan 2026-12-06: «voglio che entrambi i software dicano se è uscita la nuova versione dell'altro»): the version of
the other program last announced is remembered in the settings folder, so each release of it is announced once.

Only the public GitHub API is contacted (no personal data is sent). Any network problem is silent.
Set FEEDLAB_NO_UPDATE_CHECK=1 to switch the check off.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

from feedlab_core import product

# the programs of the family: the one running is product.NAME, the others are its "siblings"
FAMILY = {
    "mm-FeedLab": {"repo": "IZ0JNY/FeedLab-mm",
                   "it": "feed per le bande millimetriche, da 24 a 241 GHz",
                   "en": "feeds for the millimetre bands, 24 to 241 GHz"},
    "cm-FeedLab": {"repo": "IZ0JNY/FeedLab-cm",
                   "it": "feed per le bande centimetriche, da 23 a 3 cm (1,2–10 GHz)",
                   "en": "feeds for the centimetre bands, 23 to 3 cm (1.2–10 GHz)"},
}

# headings of the release-notes sections (windows/RELEASE_NOTES.md)
_SECTION = {"it": "Novità", "en": "What's new"}

TEXTS = {
    "title": {"it": "🆕 Nuova versione disponibile", "en": "🆕 New version available"},
    "own": {"it": "**{name} {new}** è disponibile (stai usando la {cur}).",
            "en": "**{name} {new}** is available (you are using {cur})."},
    "whats_new": {"it": "Cosa c’è di nuovo", "en": "What’s new"},
    "see_notes": {"it": "Vedi le note di rilascio su GitHub.", "en": "See the release notes on GitHub."},
    "download": {"it": "⬇️ Scarica la nuova versione", "en": "⬇️ Download the new version"},
    "sibling": {"it": "È uscito **{name} {new}**: {about}.",
                "en": "**{name} {new}** is out: {about}."},
    "sibling_dl": {"it": "⬇️ Scarica {name}", "en": "⬇️ Download {name}"},
    "button": {"it": "🔄 Controlla aggiornamenti", "en": "🔄 Check for updates"},
    "button_help": {"it": "chiede a GitHub se ci sono versioni più nuove di {names}",
                    "en": "asks GitHub whether there are newer versions of {names}"},
    "up_to_date": {"it": "Hai già l'ultima versione di {name}.", "en": "You already have the latest {name}."},
    "sibling_latest": {"it": "Ultima versione di **{name}**: {new} ({about}).",
                       "en": "Latest **{name}**: {new} ({about})."},
    "offline": {"it": "Impossibile contattare GitHub ({e}). Controlla la connessione o scarica da {url}",
                "en": "Cannot reach GitHub ({e}). Check the connection or download from {url}"},
    "close": {"it": "Chiudere questa finestra per continuare (✕ in alto a destra).",
              "en": "Close this window to continue (✕ top right)."},
}


def text(key: str, lang: str = "it", **kw) -> str:
    t = TEXTS[key].get(lang) or TEXTS[key]["en"]
    return t.format(**kw) if kw else t


def releases_url(repo: str | None = None) -> str:
    return f"https://github.com/{repo or product.REPO}/releases"


def siblings() -> list[str]:
    """The other programs of the family (never the one that is running)."""
    return [n for n in FAMILY if n != product.NAME and FAMILY[n]["repo"] != product.REPO]


def about(name: str, lang: str = "it") -> str:
    f = FAMILY.get(name, {})
    return f.get(lang) or f.get("en", "")


def version_tuple(v: str) -> tuple[int, ...]:
    """'v0.4.15' / '0.4.15' → (0, 4, 15); anything after the numbers (e.g. '-beta') is ignored."""
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", v or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def is_newer(latest: str, current: str) -> bool:
    a, b = version_tuple(latest), version_tuple(current)
    return bool(a) and bool(b) and a > b


def notes_for(body: str, lang: str = "it") -> str:
    """The 'what's new' section of the release notes in the given language (the whole text if not found)."""
    body = (body or "").replace("\r\n", "\n")
    title = _SECTION.get(lang, _SECTION["en"])
    lines = body.split("\n")
    for i, line in enumerate(lines):
        if line.startswith("#") and title.lower() in line.lower():
            out = []
            for nxt in lines[i + 1:]:
                if re.match(r"#{1,3} ", nxt):
                    break
                out.append(nxt)
            return "\n".join(out).strip()
    return body.strip()


LAST_ERROR: str | None = None          # why the last check failed (shown by the manual check in the sidebar)


def _contexts():
    """TLS contexts to try, best first.
    1. truststore: the certificate check is done by Windows itself (CryptoAPI), exactly like the browser. It
       downloads missing root certificates on demand and accepts the certificate an antivirus with "HTTPS
       scanning" (or a company proxy) puts in front of GitHub. The embedded Python of the Windows build reads the
       Windows store on its own and fails in both cases (CERTIFICATE_VERIFY_FAILED).
    2. Python's default (system store) and 3. certifi's bundle, for Linux/macOS and as a fallback."""
    import ssl
    try:
        import truststore
        yield "truststore", truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        pass
    yield "system", None
    try:
        import certifi
        yield "certifi", ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return


def _powershell_json(url: str, timeout: float) -> dict | None:
    """Last resort on Windows: let PowerShell (Windows' own HTTP and certificate stack) fetch the JSON."""
    import subprocess
    import sys
    if sys.platform != "win32":
        return None
    cmd = ("[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12;"
           f"(Invoke-WebRequest -UseBasicParsing -Headers @{{'User-Agent'='FeedLab-update-check'}} '{url}').Content")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True,
                       timeout=timeout + 10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RuntimeError((r.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or "PowerShell")
    return json.loads(r.stdout.decode("utf-8"))


def latest_release(repo: str | None = None, timeout: float = 6.0) -> dict | None:
    """{'version', 'url', 'body'} of the latest GitHub release of `repo` (default: the running program's), or None
    (offline, disabled, no release yet, any error)."""
    global LAST_ERROR
    LAST_ERROR = None
    if os.environ.get("FEEDLAB_NO_UPDATE_CHECK"):
        LAST_ERROR = "FEEDLAB_NO_UPDATE_CHECK"
        return None
    repo = repo or product.REPO
    api = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(api, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "FeedLab-update-check"})
    errors = []
    data = None
    for name, ctx in _contexts():
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                data = json.loads(r.read().decode("utf-8"))
            break
        except Exception as ex:
            errors.append(f"{name}: {type(ex).__name__}: {ex}")
    if data is None:
        try:
            data = _powershell_json(api, timeout)
        except Exception as ex:
            errors.append(f"powershell: {type(ex).__name__}: {ex}")
    if data is None:
        LAST_ERROR = " | ".join(errors) or "?"
        return None
    return {"version": data.get("tag_name", ""), "url": data.get("html_url") or releases_url(repo),
            "body": data.get("body") or ""}


def check(current: str | None = None, lang: str = "it") -> dict | None:
    """{'version', 'url', 'notes'} when the running program has a newer release, else None."""
    rel = latest_release()
    if not rel or not is_newer(rel["version"], current or product.VERSION):
        return None
    return {"version": rel["version"].lstrip("v"), "url": rel["url"], "notes": notes_for(rel["body"], lang)}


# ------------------------------------------------------------------ the other program of the family
def _seen_file():
    from feedlab_core.openems_local import config_dir
    return config_dir() / "updates_seen.json"


def _load_seen() -> dict:
    try:
        return json.loads(_seen_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def mark_seen(items: list[dict]) -> None:
    """Remember the sibling versions just announced, so each one is shown only once."""
    if not items:
        return
    seen = _load_seen()
    seen.update({i["name"]: i["version"] for i in items})
    try:
        _seen_file().write_text(json.dumps(seen, indent=1), encoding="utf-8")
    except Exception:
        pass


def sibling_releases(lang: str = "it", only_new: bool = True) -> list[dict]:
    """Latest release of each other program: [{'name', 'version', 'url', 'about'}]. With only_new, only the ones
    not announced yet (a version different from the one remembered). No release / offline → nothing."""
    seen = _load_seen() if only_new else {}
    out = []
    for name in siblings():
        rel = latest_release(FAMILY[name]["repo"])
        if not rel or not version_tuple(rel["version"]):
            continue
        v = rel["version"].lstrip("v")
        if only_new and seen.get(name) == v:
            continue
        out.append({"name": name, "version": v, "url": rel["url"], "about": about(name, lang)})
    return out


# ------------------------------------------------------------------ Streamlit
def startup_notice(st, lang: str = "it") -> None:
    """Once per session: one window with the program's new version and/or the other program's new release."""
    key = "_feedlab_update_notice"
    if key in st.session_state:
        return
    own = check(lang=lang)
    sib = sibling_releases(lang)
    st.session_state[key] = (own, sib)
    if not own and not sib:
        return
    mark_seen(sib)

    @st.dialog(text("title", lang), width="large")
    def _popup():
        if own:
            st.markdown(text("own", lang, name=product.NAME, new=own["version"], cur=product.VERSION))
            st.markdown(f"**{text('whats_new', lang)}**")
            st.markdown(own["notes"] or text("see_notes", lang))
            st.link_button(text("download", lang), own["url"])
        for i, s in enumerate(sib):
            if own or i:
                st.divider()
            st.markdown(text("sibling", lang, name=s["name"], new=s["version"], about=s["about"]))
            st.link_button(text("sibling_dl", lang, name=s["name"]), s["url"])
        st.markdown("<div style='text-align:center;font-weight:600;margin-top:0.8em'>"
                    + text("close", lang) + "</div>", unsafe_allow_html=True)

    _popup()


def sidebar_check(st, lang: str = "it") -> None:
    """The «Check for updates» button: the running program and the other program(s) of the family."""
    sep = {"it": " e ", "en": " and "}.get(lang, " and ")
    names = sep.join([product.NAME] + siblings())
    if not st.button(text("button", lang), key="upd_btn", help=text("button_help", lang, names=names)):
        return
    own = check(lang=lang)
    err = LAST_ERROR
    if own:
        st.markdown(text("own", lang, name=product.NAME, new=own["version"], cur=product.VERSION))
        st.link_button(text("download", lang), own["url"])
    elif err:
        st.warning(text("offline", lang, e=err, url=releases_url()))
        return
    else:
        st.success(text("up_to_date", lang, name=product.NAME))
    sib = sibling_releases(lang, only_new=False)
    for s in sib:
        st.markdown(text("sibling_latest", lang, name=s["name"], new=s["version"], about=s["about"]))
        st.link_button(text("sibling_dl", lang, name=s["name"]), s["url"])
    mark_seen(sib)
