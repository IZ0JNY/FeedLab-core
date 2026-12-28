# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""mm-FeedLab: a web page on the server, with password and HTTPS, to watch the simulations from a phone or another PC
(Ivan 9/12/2026, «Pagina web con password»; optional).

  * the page shows the server's queue (Palace and openEMS: waiting, running with time and log, finished) and what
    mm-FeedLab is doing on the PC (the PC sends its simulations' state to the server every minute while some run);
  * on the server: one Python file, standard library only (WEB_SERVER), run by systemd (it starts again after a
    restart of the server), port PORT. HTTPS with a Let's Encrypt certificate for <ip>.sslip.io when port 80 can be
    reached (certbot), otherwise a self-signed one (the browser asks once to accept it);
  * password: only its PBKDF2 hash is stored over there; the browser asks for it (HTTP Basic over HTTPS); after
    5 wrong tries from an address it waits 10 minutes.
FeedLab itself stays on the PC (Ivan 9/12/2026).
"""
from __future__ import annotations

import hashlib
import json
import os
import posixpath
import secrets
import shlex
import subprocess
import sys
import time
from pathlib import Path

from . import openems_local as oel
from . import product
from . import palace_remote as pr

PORT = 8443
WEB_DIR = "FeedLab-Palace/web"                          # relative to the user's home over there
SETTING = "web_status"                                  # {"url", "port", "installed"}
PUSH_EVERY_S = 60

WEB_SERVER = r'''#!/usr/bin/env python3
# @@APP@@ - status page (written by FeedLab-core web_status). Standard library only.
import base64, hashlib, hmac, html, json, os, ssl, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
JOBS = os.path.join(HOME, "@@JOBS@@")
CFG = json.load(open(os.path.join(HERE, "config.json")))
FAILS = {}

def check(auth):
    try:
        user, _, pw = base64.b64decode(auth.split(" ", 1)[1]).decode("utf-8").partition(":")
    except Exception:
        return False
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(CFG["salt"]), CFG["iter"]).hex()
    return hmac.compare_digest(h, CFG["hash"])

def rd(p, n=0):
    try:
        with open(p, "rb") as fh:
            if n:
                fh.seek(0, 2); fh.seek(max(0, fh.tell() - n))
            return fh.read().decode("utf-8", "ignore")
    except OSError:
        return ""

def fmt(s):
    s = int(max(0, s)); h, m = divmod(s // 60, 60)
    return ("%d h %02d min" % (h, m)) if h else ("%d min" % m)

def jobs():
    out = []
    try:
        names = sorted(os.listdir(JOBS))
    except OSError:
        names = []
    for n in names:
        d = os.path.join(JOBS, n)
        if not os.path.isfile(os.path.join(d, "run.sh")):
            continue
        rc = (rd(os.path.join(d, "rc")) or rd(os.path.join(d, "palace.rc"))).strip()
        started = rd(os.path.join(d, "started")).strip()
        stop = os.path.exists(os.path.join(d, "STOP"))
        palace = os.path.exists(os.path.join(d, "palace.json"))
        log = rd(os.path.join(d, "palace.log" if palace else "run.log"), 6000)
        st = {}
        try:
            st = json.loads(rd(os.path.join(d, "status.json")) or "{}")
        except ValueError:
            pass
        meta = {}
        for f in ("job.json", "web.json"):
            try:
                meta.update(json.loads(rd(os.path.join(d, f)) or "{}"))
            except ValueError:
                pass
        if stop:
            state = "fermata"
        elif rc:
            state = "finita" if rc == "0" else "errore (codice %s)" % rc
        elif started:
            state = "in corso"
        else:
            state = "in coda"
        el = time.time() - float(started) if started and not rc else None
        est = meta.get("est_time_s")
        out.append({"name": n, "solver": "Palace" if (palace or meta.get("solver") == "palace") else "openEMS", "state": state, "elapsed": el,
                    "est": est, "stage": st.get("stage", ""), "label": meta.get("label") or "", "title": meta.get("title") or "",
                    "grid": ("maglia " + meta["quality"]) if meta.get("quality") else (("%s celle/λ" % meta["cells"]) if meta.get("cells") else ""),
                    "f": meta.get("f_ghz"), "log": "\n".join(log.splitlines()[-12:])})
    return out

def machine():
    try:
        la = os.getloadavg()[0]
    except OSError:
        la = 0
    mem = {}
    for ln in rd("/proc/meminfo").splitlines():
        k, _, v = ln.partition(":")
        mem[k] = int(v.split()[0]) if v.split() else 0
    tot, av = mem.get("MemTotal", 0) / 2**20, mem.get("MemAvailable", 0) / 2**20
    return "carico CPU %.1f su %d core · RAM usata %.1f di %.0f GB" % (la, os.cpu_count() or 0, tot - av, tot)

CSS = """body{font-family:system-ui,sans-serif;margin:0;background:#f6f7f9;color:#222}
header{background:#1d2a3a;color:#fff;padding:12px 16px}header b{color:#f0a020}
main{padding:12px 16px;max-width:1100px}h2{font-size:1.1em;margin:18px 0 6px}
.c{background:#fff;border-radius:8px;padding:10px 12px;margin:8px 0;box-shadow:0 1px 3px #0002}
.s{font-weight:600}.run{color:#c46a00}.ok{color:#18803a}.err{color:#b3261e}.q{color:#555}
pre{background:#111;color:#ddd;padding:8px;border-radius:6px;overflow-x:auto;font-size:12px;white-space:pre-wrap}
small{color:#666}"""

def hm(t):
    # shown in the browser's own time zone (the server runs in UTC): the JavaScript at the end rewrites it
    return '<span class="t" data-t="%d">%s</span>' % (t, time.strftime("%H:%M", time.gmtime(t)) + " UTC")

JS = "<script>document.querySelectorAll('.t').forEach(function(e){e.textContent=new Date(1000*e.dataset.t)" \
     ".toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'})})</script>"

def page():
    rows = []
    for j in reversed(jobs()):
        cls = {"in corso": "run", "finita": "ok", "in coda": "q"}.get(j["state"], "err")
        t = ""
        if j["elapsed"] is not None:
            t = " · tempo " + fmt(j["elapsed"])
            if j["est"]:
                left = float(j["est"]) - j["elapsed"]
                t += " · resta ~" + fmt(max(60, left)) + " · fine ~" + hm(time.time() + max(60, left))
        elif j["state"] == "in coda" and j["est"]:
            t = " · durata stimata ~" + fmt(float(j["est"]))
        what = " · ".join(html.escape(x) for x in (j["title"] or (("%g GHz" % j["f"]) if j["f"] else ""), j["grid"],
                                                  j["label"]) if x)
        rows.append('<div class="c"><span class="s %s">%s</span> · <b>%s</b> %s%s<br><small>%s</small>%s</div>' % (
            cls, html.escape(j["state"]), j["solver"], what, t, html.escape(j["name"]),
            ("<pre>%s</pre>" % html.escape(j["log"])) if j["state"] == "in corso" and j["log"] else ""))
    pc = {}
    try:
        pc = json.loads(rd(os.path.join(HERE, "pc_status.json")) or "{}")
    except ValueError:
        pass
    pcs = []
    age = time.time() - float(pc.get("time") or 0)
    for j in pc.get("jobs", []):
        pcs.append('<div class="c"><span class="s">%s</span> · <b>%s</b> %s<br><small>%s%s</small></div>' % (
            html.escape(j.get("state", "")), html.escape(j.get("solver", "")), html.escape(j.get("title", "")),
            html.escape(j.get("detail", "")), (" · fine ~" + hm(float(j["end"]))) if j.get("end") else ""))
    pc_head = ("aggiornato %s fa" % fmt(age)) if pc.get("time") else "il PC non ha ancora mandato niente"
    if pc.get("time") and age > 300:
        pc_head += " (@@APP@@ chiuso o PC spento?)"
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,"
            "initial-scale=1'><meta http-equiv='refresh' content='30'><title>@@APP@@</title><style>%s</style>"
            "</head><body><header><b>@@APP@@</b> · simulazioni · aggiornata alle %s</header><main>"
            "<h2>☁️ Server</h2><small>%s</small>%s<h2>💻 PC (%s)</h2>%s"
            "<p><small>La pagina si aggiorna da sola ogni 30 secondi.</small></p></main>%s</body></html>") % (
        CSS, hm(time.time()), html.escape(machine()),
        "".join(rows) or "<div class='c'>Nessuna simulazione sul server.</div>", html.escape(pc_head),
        "".join(pcs) or "<div class='c'>Nessuna simulazione sul PC.</div>", JS)

class H(BaseHTTPRequestHandler):
    server_version = "FeedLab"
    sys_version = ""
    def log_message(self, *a):
        pass
    def do_GET(self):
        ip = self.client_address[0]
        n, t = FAILS.get(ip, (0, 0))
        if n >= 5 and time.time() - t < 600:
            self.send_response(429); self.end_headers(); return
        if not check(self.headers.get("Authorization", "")):
            if self.headers.get("Authorization"):
                FAILS[ip] = (n + 1, time.time())
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="@@APP@@", charset="UTF-8"')
            self.end_headers(); return
        FAILS.pop(ip, None)
        if self.path.startswith("/status.json"):
            body = json.dumps({"jobs": jobs(), "machine": machine()}).encode()
            ct = "application/json"
        else:
            body = page().encode("utf-8"); ct = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Strict-Transport-Security", "max-age=31536000")
        self.end_headers()
        self.wfile.write(body)

ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.minimum_version = ssl.TLSVersion.TLSv1_2
ctx.load_cert_chain(CFG["cert"], CFG["key"])

class S(ThreadingHTTPServer):
    daemon_threads = True
    def finish_request(self, request, client_address):
        # TLS handshake in the connection's own thread: a client that connects and stays silent blocks nobody
        request.settimeout(30)
        try:
            request = ctx.wrap_socket(request, server_side=True)
        except Exception:
            return
        self.RequestHandlerClass(request, client_address, self)

H.timeout = 30
S(("0.0.0.0", int(CFG["port"])), H).serve_forever()
'''

SETUP = r'''#!/bin/sh
# @@APP@@ status page: certificate + systemd service (written by FeedLab-core web_status)
W="$HOME/@@WEB@@"; IP="@@IP@@"; PORT=@@PORT@@
cd "$W" || exit 1
DOM="$(echo "$IP" | tr . -).sslip.io"
SUDO=""; [ "$(id -u)" = 0 ] || SUDO="sudo -n"
CERT=""; KEY=""
if command -v certbot >/dev/null || $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -q certbot >/dev/null 2>&1; then
  if $SUDO certbot certonly --standalone --non-interactive --agree-tos --register-unsafely-without-email -d "$DOM" >certbot.log 2>&1; then
    CERT="/etc/letsencrypt/live/$DOM/fullchain.pem"; KEY="/etc/letsencrypt/live/$DOM/privkey.pem"
    # renewals: the page is restarted to load the new certificate
    $SUDO sh -c "mkdir -p /etc/letsencrypt/renewal-hooks/deploy && printf '#!/bin/sh\nsystemctl restart feedlab-web\n' > /etc/letsencrypt/renewal-hooks/deploy/feedlab-web && chmod +x /etc/letsencrypt/renewal-hooks/deploy/feedlab-web"
  fi
fi
if [ -z "$CERT" ]; then
  DOM="$IP"
  [ -f self.crt ] || openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=$IP" -addext "subjectAltName=IP:$IP" \
     -keyout self.key -out self.crt >/dev/null 2>&1 || { echo "ERRORE certificato"; exit 1; }
  chmod 600 self.key
  CERT="$W/self.crt"; KEY="$W/self.key"
fi
python3 - "$CERT" "$KEY" "$PORT" <<'EOF'
import json, sys
p = "config.json"; c = json.load(open(p)); c.update(cert=sys.argv[1], key=sys.argv[2], port=int(sys.argv[3]))
json.dump(c, open(p, "w"));
EOF
chmod 600 config.json
$SUDO sh -c "cat > /etc/systemd/system/feedlab-web.service" <<EOF
[Unit]
Description=@@APP@@ status page
After=network-online.target
[Service]
User=$(id -un)
ExecStart=/usr/bin/python3 $W/feedlab_web.py
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
EOF
$SUDO systemctl daemon-reload && $SUDO systemctl enable feedlab-web >/dev/null 2>&1 && $SUDO systemctl restart feedlab-web || { echo "ERRORE systemd"; exit 1; }
if command -v ufw >/dev/null && $SUDO ufw status 2>/dev/null | grep -q "Status: active"; then $SUDO ufw allow $PORT/tcp >/dev/null; fi
sleep 2
systemctl is-active feedlab-web >/dev/null || { journalctl -u feedlab-web -n 20 --no-pager; echo "ERRORE avvio"; exit 1; }
echo "URL https://$DOM:$PORT/"
'''


def config() -> dict:
    return oel.load_settings().get(SETTING) or {}


def hash_password(pw: str, salt: bytes | None = None, it: int = 200_000) -> dict:
    salt = salt or secrets.token_bytes(16)
    return {"salt": salt.hex(), "iter": it, "hash": hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, it).hex()}


def install(password: str, c=None, port: int = PORT) -> dict:
    """Puts the page on the server (or changes its password). Returns {'ok', 'url', 'message', 'self_signed'}."""
    if len(password) < 8:
        raise ValueError("La password deve avere almeno 8 caratteri")
    cfg = pr.config()
    own = c is None
    c = c or pr.connect(cfg)
    try:
        _, home = pr.run(c, "echo $HOME", timeout=20)
        w = posixpath.join(home.strip(), WEB_DIR)
        pr.run(c, "mkdir -p %s && chmod 700 %s" % (shlex.quote(w), shlex.quote(w)), timeout=20)
        sf = c.open_sftp()
        try:
            with sf.open(posixpath.join(w, "feedlab_web.py"), "w") as fh:
                fh.write(WEB_SERVER.replace("@@JOBS@@", pr.REMOTE_JOBS).replace("@@APP@@", product.NAME))
            with sf.open(posixpath.join(w, "config.json"), "w") as fh:
                fh.write(json.dumps({**hash_password(password), "port": port}))
            with sf.open(posixpath.join(w, "setup.sh"), "w") as fh:
                fh.write(SETUP.replace("@@APP@@", product.NAME).replace("@@WEB@@", WEB_DIR).replace("@@IP@@", cfg["host"]).replace("@@PORT@@", str(port)))
        finally:
            sf.close()
        rc, out = pr.run(c, "sh %s/setup.sh 2>&1" % shlex.quote(w), timeout=300)
    finally:
        if own:
            c.close()
    url = ""
    for ln in out.splitlines():
        if ln.startswith("URL "):
            url = ln[4:].strip()
    if rc != 0 or not url:
        raise pr.RemoteError("pagina web non avviata: " + out.strip()[-500:])
    self_signed = ".sslip.io" not in url
    oel.save_settings(**{SETTING: {"url": url, "port": port, "installed": time.time(), "self_signed": self_signed}})
    return {"ok": True, "url": url, "self_signed": self_signed}


def uninstall(c=None) -> None:
    own = c is None
    c = c or pr.connect()
    try:
        pr.run(c, 'S=""; [ "$(id -u)" = 0 ] || S="sudo -n"; $S systemctl disable --now feedlab-web 2>/dev/null; '
                  '$S rm -f /etc/systemd/system/feedlab-web.service; rm -rf ~/%s; true' % WEB_DIR, timeout=60)
    finally:
        if own:
            c.close()
    oel.save_settings(**{SETTING: {}})


# ------------------------------------------------------------------ what the PC is doing, sent to the page
def pc_summary(jobs: list | None = None) -> dict:
    jobs = oel.list_jobs() if jobs is None else jobs
    out = []
    for j in jobs:
        if j.get("where") == "remote" or j["state"] not in ("running", "queued"):
            continue
        from .geometry import feed_name
        from . import i18n
        grid = (i18n.tr("maglia {q}").format(q=i18n.tr(j.get("quality") or "Buona")) if j.get("solver") == "palace"
                else "%s celle/λ" % j.get("cells_per_lambda"))
        title = " · ".join(x for x in ("%s %g GHz" % (i18n.tr(feed_name(j.get("kind", ""))), float(j.get("f_ghz") or 0)),
                                       grid, j.get("label", "") if j.get("label") != j.get("kind") else "") if x)
        el = int(j.get("elapsed_s") or 0)
        det, end = "", None
        if j["state"] == "running":
            det = "tempo %d:%02d" % (el // 60, el % 60)
            if j.get("energy_db"):
                det += " · %.0f dB" % j["energy_db"]
            if j.get("eta_s"):
                det += " · resta %s%d min" % ("~" if j.get("eta_rough") else "", j["eta_s"] // 60)
                end = time.time() + j["eta_s"]
            det += " · %d%%" % int(100 * float(j.get("progress") or 0))
        elif j.get("est_s"):
            det = "durata stimata ~%d min" % (float(j["est_s"]) // 60)
        out.append({"state": {"running": "in corso", "queued": "in coda"}[j["state"]],
                    "end": end if j["state"] == "running" and j.get("eta_s") else None,
                    "solver": "Palace" if j.get("solver") == "palace" else "openEMS", "title": title, "detail": det})
    return {"time": time.time(), "jobs": out}


def push(summary: dict | None = None, c=None) -> bool:
    """Send the PC's state to the page (a small JSON file over SSH). False when there is no page or no server."""
    if not config().get("url") or not pr.config():
        return False
    summary = summary or pc_summary()
    own = c is None
    try:
        c = c or pr.connect(timeout=10)
    except Exception:                              # noqa: BLE001
        return False
    try:
        _, home = pr.run(c, "echo $HOME", timeout=20)
        p = posixpath.join(home.strip(), WEB_DIR, "pc_status.json")
        sf = c.open_sftp()
        try:
            with sf.open(p + ".tmp", "w") as fh:
                fh.write(json.dumps(summary))
            sf.posix_rename(p + ".tmp", p)
        finally:
            sf.close()
        return True
    except Exception:                              # noqa: BLE001
        return False
    finally:
        if own:
            c.close()


def _pusher_pid_file() -> Path:
    return oel.work_dir() / "_web_push.json"


def start_pusher() -> None:
    """A small background process that sends the PC's state every minute while simulations run on the PC (also with
    FeedLab closed); it ends by itself 5 minutes after the last one."""
    if not config().get("url"):
        return
    d = oel.read_json(_pusher_pid_file(), tries=1)
    if d.get("pid") and oel.pid_alive(d["pid"]) and time.time() - float(d.get("beat") or 0) < 3 * PUSH_EVERY_S:
        return
    app = str(Path(__file__).resolve().parents[1])
    py = oel.own_python() or sys.executable
    env = os.environ.copy()
    env.update({"PYTHONPATH": app, "FEEDLAB_CONFIG": str(oel.config_dir()),
                "FEEDLAB_HOME": os.environ.get("FEEDLAB_HOME") or str(Path.home() / "Documents" / oel.product.DIRNAME)})
    kw = dict(cwd=str(oel.work_dir()), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, close_fds=True, env=env)
    if oel.IS_WIN:
        kw["creationflags"] = oel.DETACHED | oel.NO_WINDOW
    else:
        kw["start_new_session"] = True
    subprocess.Popen([py, "-m", "feedlab_core.web_status", "pusher"], **kw)


def pusher_loop() -> None:
    idle_since = None
    pf = _pusher_pid_file()
    while True:
        pf.write_text(json.dumps({"pid": os.getpid(), "beat": time.time()}), encoding="utf-8")
        s = pc_summary()
        push(s)
        if s["jobs"]:
            idle_since = None
        else:
            idle_since = idle_since or time.time()
            if time.time() - idle_since > 300:
                break
        time.sleep(PUSH_EVERY_S)
    try:
        pf.unlink()
    except OSError:
        pass


if __name__ == "__main__":
    if sys.argv[1:] == ["pusher"]:
        pusher_loop()
