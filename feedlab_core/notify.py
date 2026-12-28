# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""mm-FeedLab, build 0.9: a notification on the phone when a simulation on a server ends (Ivan 9/12/2026, in place of the
web status page). The server sends it itself through ntfy.sh, so it arrives with the PC switched off too: no
account, no token, only a topic name nobody can guess. The phone subscribes to it in the free ntfy app.

The message says only the feed, the solver, the server's number and the result: no addresses, users or paths.
"""
from __future__ import annotations

import secrets
import string

from . import openems_local as oel
from . import product

SETTING = "ntfy_topic"
SERVER = "https://ntfy.sh"
REMOTE_FILE = "FeedLab-Palace/ntfy"        # in the server user's home: the topic (one line), absent = no notification
NOTE_FILE = "notify.json"                  # in each job folder over there: what the message says about the job


def topic() -> str:
    return str(oel.load_settings().get(SETTING) or "").strip()


def new_topic() -> str:
    """«fl-» and 10 random letters and digits, short enough to write by hand (Ivan 10/12/2026: «lunghissimo»);
    36^10 ≈ 3.7·10^15: nobody finds it by trying."""
    a = string.ascii_lowercase + string.digits
    return "fl-" + "".join(secrets.choice(a) for _ in range(10))


def valid(t: str) -> bool:
    return bool(t) and 6 <= len(t) <= 64 and all(ch.isalnum() or ch in "-_" for ch in t)


def set_topic(t: str) -> None:
    t = (t or "").strip()
    if t and not valid(t):
        raise ValueError("nome non valido: lettere, cifre, - e _ (6–64 caratteri)")
    oel.save_settings(**{SETTING: t})


def subscribe_url(t: str | None = None) -> str:
    return "%s/%s" % (SERVER, t or topic())


def app_url(t: str | None = None) -> str:
    """The link that opens the ntfy app already subscribed (Android: ntfy://host/topic, docs.ntfy.sh/subscribe/phone):
    the QR code holds this, not the web page (Ivan 10/12/2026: «apre pagina web sul cell»)."""
    host = SERVER.split("://", 1)[-1].rstrip("/")
    return "ntfy://%s/%s?display=%s" % (host, t or topic(), product.NAME)


def job_note(meta: dict, server_name: str) -> dict:
    """What the message says about a job: «Dual-Flare 24.048 GHz · Palace · Server 1»."""
    try:
        from .geometry import feed_name
        from . import i18n
        feed = "%s %g GHz" % (i18n.tr(feed_name(meta.get("kind", ""))), float(meta.get("f_ghz") or 0))
    except Exception:                              # noqa: BLE001
        feed = str(meta.get("kind", ""))
    import time
    sol = "Palace" if meta.get("solver") == "palace" else "openEMS"
    tz = -(time.altzone if time.localtime().tm_isdst > 0 else time.timezone) // 60    # the PC's clock, not the server's
    est = meta.get("est_time_s")
    try:
        k, _ = oel.time_calibration()
        est = float(est) * (k if meta.get("solver") != "palace" else 1.0) if est else None
    except Exception:                              # noqa: BLE001
        pass
    return {"text": " · ".join(x for x in (feed, sol, server_name.split(" · ")[0]) if x),
            "f0": float(meta.get("f_ghz") or 0), "tz_min": tz, "est_s": est}


# run by the queue over there at the start and at the end of each job (sh; python3 only to write the message):
#   ▶ <feed> · <solver> · Server N · partita · fine prevista HH:MM
#   ✅ … · finita in 2 min · S11 −26,7 dB · D 12,9 dBi            ❌ … · errore: <short reason>
# nothing for a job stopped from FeedLab; no addresses or paths in the text. curl or, without it, python3.
NOTIFY_SH = r"""
notify() {
  T=$(cat "$HOME/@@FILE@@" 2>/dev/null | tr -cd 'A-Za-z0-9_-')
  if [ -z "$T" ]; then echo "$(date '+%F %T') $(basename "$PWD") $1 nessun canale" >> "$HOME/FeedLab-Palace/notify.log" 2>/dev/null; return 0; fi
  [ -f STOP ] && return 0
  M=$(python3 - "$1" <<'PY' 2>/dev/null
import csv, glob, json, math, re, sys, time
what = sys.argv[1]
try:
    n = json.load(open("notify.json"))
except Exception:
    n = {"text": "FeedLab", "f0": 0}
now = time.time()
def hhmm(t):
    k = 60 * float(n.get("tz_min") or 0)
    same = time.gmtime(t + k)[:3] == time.gmtime(now + k)[:3]
    return time.strftime("%H:%M" if same else "%d/%m %H:%M", time.gmtime(t + k))
def dur(s):
    s = max(0, int(s))
    return "%d min" % max(1, round(s / 60)) if s < 5400 else "%dh%02d" % (s // 3600, s % 3600 // 60)
def num(x):
    return ("%.1f" % x).replace(".", ",").replace("-", "−")
if what == "start":
    est = n.get("est_s")
    print("▶ %s · partita" % n["text"] + (" · fine prevista %s" % hhmm(now + float(est)) if est else "")); sys.exit()
try:
    took = " in " + dur(now - float(open("started").read().split()[0]))
except Exception:
    took = ""
if int(what or 1) != 0:
    why = ""
    for f in ("palace.log", "run.log"):
        try:
            lines = [l.strip() for l in open(f, errors="replace").read().splitlines()[-200:] if l.strip()]
        except Exception:
            continue
        err = [l for l in lines if re.search(r"error|errore|fail|killed|abort", l, re.I)]
        why = (err or lines or [""])[-1]
        break
    why = " ".join(w for w in why.split() if "/" not in w and "\\" not in w and not re.match(r"\d+\.\d+\.\d+\.\d+", w))
    print("❌ %s · errore%s" % (n["text"], took) + (": " + why[:100] if why else "")); sys.exit()
s11 = dmax = None
for f in ("results.json", "status.json"):
    try:
        d = json.load(open(f))
    except Exception:
        continue
    s11 = s11 if s11 is not None else d.get("s11_f0_db")
    dmax = dmax if dmax is not None else d.get("Dmax_dbi")
if s11 is None:
    for f in glob.glob("postpro/**/port-S.csv", recursive=True):
        try:
            rows = list(csv.reader(open(f)))
            h = [c.strip() for c in rows[0]]
            k = ([i for i, c in enumerate(h) if "S[1][1]" in c and "dB" in c] or [1])[0]
            s11 = float(min(rows[1:], key=lambda r: abs(float(r[0]) - n["f0"]))[k]); break
        except Exception:
            pass
out = "✅ %s · finita%s" % (n["text"], took)
if s11 is not None and math.isfinite(float(s11)):
    out += " · S11 %s dB" % num(float(s11))
if dmax is not None and math.isfinite(float(dmax)):
    out += " · D %s dBi" % num(float(dmax))
print(out)
PY
)
  [ -n "$M" ] || M="@@APP@@: simulazione ($1)"
  if command -v curl >/dev/null 2>&1; then
    curl -s -m 30 -H "Title: @@APP@@" --data-binary "$M" "@@SERVER@@/$T" > /dev/null 2>&1
  else
    python3 -c "import sys,urllib.request as u; u.urlopen(u.Request(sys.argv[1], sys.argv[2].encode(), {'Title': '@@APP@@'}), timeout=30)" "@@SERVER@@/$T" "$M" > /dev/null 2>&1
  fi
  k=$?
  # what was sent, to which channel and how it went (Ivan 10/12/2026: an end notification never arrived)
  echo "$(date '+%F %T') $(basename "$PWD") $1 canale=$T esito=$k $M" >> "$HOME/FeedLab-Palace/notify.log" 2>/dev/null
  return 0
}
""".replace("@@FILE@@", REMOTE_FILE).replace("@@SERVER@@", SERVER)


def push_topic(c, t: str | None = None) -> None:
    """Write (or remove, without a topic) the topic file on a connected server."""
    import shlex
    from .palace_remote import run
    t = topic() if t is None else t
    if t:
        run(c, "mkdir -p ~/FeedLab-Palace && printf '%%s\\n' %s > ~/%s" % (shlex.quote(t), REMOTE_FILE), timeout=30)
    else:
        run(c, "rm -f ~/%s" % REMOTE_FILE, timeout=30)


def push_all(t: str | None = None) -> list[str]:
    """The topic on every enabled server. Returns the names of the servers that could not be reached."""
    from . import servers
    bad = []
    for s in servers.all_servers():
        if not s["enabled"]:
            continue
        try:
            push_topic(servers.conn(s), t)          # the shared connection
        except Exception:                          # noqa: BLE001
            servers.drop(s)
            bad.append(servers.name(s))
    return bad


def push_all_bg(t: str | None = None) -> None:
    """push_all in the background: the page (and the QR code) shows at once (Ivan 10/12/2026: the QR came late)."""
    import threading
    threading.Thread(target=push_all, args=(t,), daemon=True, name="feedlab-ntfy").start()


def test_from_servers(t: str | None = None) -> list[tuple[str, bool, str]]:
    """A test message sent by each enabled server itself (what a real one does): [(server, ok, detail)]."""
    import shlex
    from . import servers
    from .palace_remote import connect, run
    t = topic() if t is None else t
    out = []
    for s in servers.all_servers():
        if not s["enabled"]:
            continue
        nm = servers.name(s).split(" · ")[0]
        msg = "🔔 Prova da %s: le notifiche di %s arrivano" % (nm, product.NAME)
        try:
            c = connect(s, timeout=10)
            try:
                push_topic(c, t)
                rc, o = run(c, "curl -s -m 30 -H 'Title: %s' --data-binary %s %s" % (
                    product.NAME,                     shlex.quote(msg), shlex.quote(subscribe_url(t))), timeout=45)
            finally:
                c.close()
            ok = rc == 0 and '"id"' in o
            out.append((servers.name(s), ok, "" if ok else (o.strip()[-200:] or "curl %d" % rc)))
        except Exception as e:                     # noqa: BLE001
            out.append((servers.name(s), False, str(e)))
    return out


def qr_svg(text: str, size: int = 220) -> str | None:
    """The QR code of `text` as SVG (segno or qrcode, if installed); None without either."""
    try:
        import segno
        import io
        b = io.BytesIO()
        segno.make(text, error="m").save(b, kind="svg", scale=max(2, size // 40), border=2)
        return b.getvalue().decode()
    except Exception:                              # noqa: BLE001
        pass
    try:
        import io
        import qrcode
        import qrcode.image.svg
        img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=max(4, size // 33))
        b = io.BytesIO()
        img.save(b)
        return b.getvalue().decode()
    except Exception:                              # noqa: BLE001
        return None


def app_links() -> dict:
    return {"android": "https://play.google.com/store/apps/details?id=io.heckel.ntfy",
            "ios": "https://apps.apple.com/app/ntfy/id1625396347"}

