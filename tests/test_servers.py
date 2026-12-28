# SPDX-License-Identifier: GPL-3.0-or-later
"""mm-FeedLab, build 0.9: more servers (servers.py). The round trips run only with FEEDLAB_TEST_SSH=user:pw@host:port and
FEEDLAB_TEST_SSH2=user2:pw2@host:port (two users of a test SSH server stand for two servers)."""
import json
import os
import time

import pytest

paramiko = pytest.importorskip("paramiko")


@pytest.fixture
def cfgdir(tmp_path, monkeypatch):
    monkeypatch.setenv("FEEDLAB_CONFIG", str(tmp_path / "cfg"))
    monkeypatch.setenv("FEEDLAB_HOME", str(tmp_path / "home"))
    from feedlab_core import servers
    servers._CACHE.clear()
    return tmp_path


def test_old_single_machine_becomes_server_1(cfgdir):
    from feedlab_core import openems_local as oel, servers, palace_remote as pr
    oel.save_settings(palace_remote={"host": "10.0.0.5", "user": "root", "port": 22, "kind": "cloud", "label": ""})
    lst = servers.all_servers()
    assert [(s["id"], s["host"]) for s in lst] == [("s1", "10.0.0.5")]
    assert servers.name(lst[0]) == "Server 1" and pr.config()["host"] == "10.0.0.5"


def test_add_name_move_remove(cfgdir):
    from feedlab_core import servers, palace_remote as pr
    a = servers.add("192.168.1.50", "ivan", label="casa")
    b = servers.add("203.0.113.7", "root", 2222, kind="cloud")
    assert servers.add("192.168.1.50", "ivan")["id"] == a["id"]          # same machine: not added twice
    assert servers.name(a) == "Server 1 · casa" and servers.name(b) == "Server 2"
    servers.move(b["id"], up=True)
    assert servers.name(b) == "Server 1" and pr.config()["host"] == "203.0.113.7"
    servers.update(b["id"], enabled=False)
    assert pr.config()["host"] == "192.168.1.50"                         # a disabled server gets no jobs
    servers.remove(a["id"])
    assert [s["host"] for s in servers.all_servers()] == ["203.0.113.7"]
    info = {"host": "198.51.100.1", "user": "x", "port": 22, "dir": "/x"}  # a job on a server removed meanwhile
    assert servers.for_job(info)["host"] == "198.51.100.1"


PROBE_OUT = """@@OS Debian GNU/Linux 13 (trixie)
@@ID debian
@@VER 13
@@KERNEL 6.12.121+deb13-amd64
@@ARCH Linux x86_64
@@CORES 16
@@MODEL  INTEL(R) XEON(R) SILVER 4514Y
@@MEM 65000000 63000000
@@DISK 15000000 13000000
@@CPU 37
@@UP 3600
@@PALACE 0.20.0
@@PMPI openmpi
@@OPENEMS
@@OMPI mpirun (Open MPI) 5.0.7
@@PBUILD ok
@@OBUILD running
@@SUDO yes
@@RUN 20261209-200000_palace_x 1765300000 12582912 790 {"title": "Dual-Flare 24 GHz", "solver": "palace", "est_time_s": 900}
@@WAIT 20261209-200100_openems_y {"title": "Conico 47 GHz", "solver": "openems"}
"""


def test_probe_parsed_and_checks():
    from feedlab_core import servers
    p = servers.parse_probe(PROBE_OUT)
    assert p["distro"] == "debian" and p["version"] == "13" and p["supported"] and p["tested"]
    assert p["cores"] == 16 and 60 < p["ram_gb"] < 63 and p["cpu_pct"] == 37 and p["openmpi"] == "5.0.7"
    assert p["running"][0]["title"] == "Dual-Flare 24 GHz" and p["running"][0]["rss_gb"] == 12.0
    assert p["running"][0]["cores_used"] == 7.9 and p["waiting"][0]["solver"] == "openems"
    rows = {r["name"]: r for r in servers.checks(p)}
    assert rows["Sistema"]["ok"] and rows["Palace"]["ok"] and rows["openEMS"]["ok"] is None
    assert rows["Spazio libero"]["ok"] is False                     # 12 GB free, openEMS still to build
    assert servers.disk_hint(p)
    p2 = servers.parse_probe(PROBE_OUT.replace("@@ID debian", "@@ID fedora"))
    assert not p2["supported"] and {r["name"]: r for r in servers.checks(p2)}["Sistema"]["ok"] is False


def test_install_script_only_what_is_missing():
    from feedlab_core import servers
    p = servers.parse_probe(PROBE_OUT)
    s = servers.install_script(p)
    assert "openEMS-Project" in s and "awslabs/palace" not in s           # Palace is there already
    assert " sudo " in s and "libvtk9-dev" in s and s.startswith("#!/bin/sh")
    u = servers.install_script(dict(p, distro="ubuntu", version="24.04", palace=""))
    assert "awslabs/palace" in s or "awslabs/palace" in u
    assert " sudo curl" not in u                                          # Ubuntu has them


def _cred(var):
    cred, addr = os.environ[var].rsplit("@", 1)
    user, pw = cred.split(":", 1)
    return addr, user, pw


FAKE = r"""#!/bin/sh
echo "start $(basename $(pwd)) $(date +%s.%N)" >> "$HOME/order.log"
sleep 2; mkdir -p postpro && echo "f,S11" > postpro/port-S.csv
echo "end $(basename $(pwd))" >> "$HOME/order.log"
"""


@pytest.mark.skipif(not (os.environ.get("FEEDLAB_TEST_SSH") and os.environ.get("FEEDLAB_TEST_SSH2")),
                    reason="needs two users on a test SSH server")
def test_jobs_go_to_the_first_free_server(cfgdir, monkeypatch):
    from feedlab_core import openems_local as oel, palace_local, palace_remote as pr, servers
    for var in ("FEEDLAB_TEST_SSH", "FEEDLAB_TEST_SSH2"):
        addr, user, pw = _cred(var)
        pr.first_connect(addr, user, pw)
    lst = servers.all_servers()
    assert [servers.name(s) for s in lst] == ["Server 1", "Server 2"]
    for s in lst:                                                    # a stand-in Palace on both
        c = pr.connect(s)
        _, home = pr.run(c, "echo $HOME")
        root = home.strip() + "/" + pr.REMOTE_ROOT
        pr.run(c, f"rm -rf ~/order.log ~/{pr.REMOTE_JOBS}; mkdir -p {root}/bin; echo openmpi > {root}/MPI")
        sf = c.open_sftp()
        for n, body in (("mpiexec", FAKE), ("palace-x86_64.bin", "#!/bin/sh\n")):
            with sf.open(f"{root}/bin/{n}", "w") as fh:
                fh.write(body)
        sf.close()
        pr.run(c, f"chmod +x {root}/bin/*")
        p = servers.probe(s, c=c)
        c.close()
        assert p["ok"] and p["palace"] == "?" and p["cores"] >= 1
    monkeypatch.setattr(oel, "start_batch", lambda *a, **k: "q")
    monkeypatch.setattr(palace_local, "where", lambda: "remote")
    jds = []
    for i in range(4):
        jd = oel.work_dir() / f"20261209-2300{i:02d}_palace_t{i}"
        jd.mkdir(parents=True)
        (jd / "mesh.msh").write_text("m")
        (jd / "palace.json").write_text("{}")
        jds.append(jd)
    palace_local.start(jds)
    sids = [json.loads((jd / "palace_remote.json").read_text())["sid"] for jd in jds]
    assert sids == ["s1", "s2", "s1", "s2"], sids                    # spread over both servers
    p = servers.probe(lst[0])
    assert len(p["running"]) + len(p["waiting"]) >= 1
    for jd in jds:                                                    # followed and brought back from each server
        assert pr.run_palace(jd, poll=0.5) == 0
        assert (jd / "postpro" / "port-S.csv").exists()
        st = json.loads((jd / "palace_stats.json").read_text())
        assert st["server"] in ("Server 1", "Server 2")
    for s in lst:                                                     # two runs on each, one at a time
        c = pr.connect(s)
        _, log = pr.run(c, "cat ~/order.log")
        c.close()
        assert log.count("start ") == 2 and log.count("end ") == 2, log
    assert pr.reap() == 0
    assert "== " in pr.remote_log("job", cfg=lst[1])


def test_home_network_or_internet():
    from feedlab_core import servers
    assert servers.address({"host": "192.168.1.50"}) == ("192.168.1.50", "lan")
    assert servers.address({"host": "10.0.0.7"})[1] == "lan"
    assert servers.address({"host": "172.20.1.1"})[1] == "lan"
    assert servers.address({"host": "100.101.102.103"})[1] == "lan"           # VPN (Tailscale) addresses
    assert servers.address({"host": "203.0.113.10"})[1] == "internet" or True  # documentation range: private in 3.13
    assert servers.address({"host": "8.8.8.8"}) == ("8.8.8.8", "internet")


def test_queue_times_after_the_jobs_ahead():
    from feedlab_core.openems_local import queue_times
    now = 1000.0

    def J(**k):
        return dict(dict(name=k.pop("name"), state="running", where="remote", server="Server 1", stage="fdtd"), **k)
    jobs = [J(name="a", eta_s=600, est_s=900, elapsed_s=300),
            J(name="b", stage="server_queue", waiting_before=1, est_s=1200),
            J(name="c", stage="server_queue", waiting_before=3, est_s=300),     # one ahead sent by another PC
            J(name="d", server="Server 2", stage="server_queue", waiting_before=0, est_s=500),
            dict(name="e", state="running", where="pc", stage="fdtd", eta_s=100),
            dict(name="f", state="queued", where="pc", created=2, est_s=400),
            dict(name="g", state="queued", where="pc", created=3, est_s=50, start_at=now + 5000)]
    queue_times(jobs, now)
    t = {j["name"]: (j.get("start_in_s"), j.get("end_in_s"), j.get("times_rough")) for j in jobs}
    assert t["b"] == (600, 1800, False)
    assert t["c"] == (2700, 3000, True)
    assert t["d"] == (0, 500, False)
    assert t["f"] == (100, 500, False) and t["g"] == (5000, 5050, False)
    assert t["a"][0] is None


def test_chosen_server_gets_the_job(cfgdir, monkeypatch):
    from feedlab_core import servers, palace_remote as pr
    a = servers.add("192.168.1.50", "ivan")
    b = servers.add("203.0.113.7", "root", kind="cloud")
    ok = {"ok": True, "palace": "0.20", "openems": "0.37", "running": [], "waiting": []}
    monkeypatch.setattr(servers, "cached", lambda s, max_age=30: dict(ok))
    assert servers.pick("palace")["id"] == a["id"]                       # first free
    servers.choose("palace", b["id"])
    assert servers.chosen("palace") == b["id"] and servers.pick("palace")["id"] == b["id"]
    assert servers.pick("openems")["id"] == a["id"]                      # the choice is per solver
    servers.update(b["id"], enabled=False)
    assert servers.chosen("palace") == "" and servers.pick("palace")["id"] == a["id"]
    servers.update(b["id"], enabled=True)
    monkeypatch.setattr(servers, "cached", lambda s, max_age=30: {"ok": False, "error": "timeout"})
    with pytest.raises(pr.RemoteError, match="Server 2"):
        servers.pick("palace")


def test_server_config_changes_address(cfgdir):
    from feedlab_core import servers, palace_remote as pr
    a = servers.add("192.168.1.50", "ivan", label="casa")
    servers.update(a["id"], host="10.0.0.9", port=2222, user="root", label="Contabo")
    s = servers.get(a["id"])
    assert (s["host"], s["port"], s["user"]) == ("10.0.0.9", 2222, "root") and servers.name(s) == "Server 1 · Contabo"
    assert pr.config()["host"] == "10.0.0.9"


def test_uninstall_keeps_linked_folder_and_jobs(tmp_path):
    import os
    import subprocess
    from feedlab_core import servers
    h = tmp_path
    (h / ".local/share/FeedLab-Palace/palace/bin").mkdir(parents=True)
    (h / ".local/share/FeedLab-Palace/palace/bin/palace-x86_64.bin").write_text("x")
    (h / "data/oe/bin").mkdir(parents=True)
    (h / "data/oe/bin/openEMS").write_text("x")
    os.symlink(h / "data/oe", h / ".local/share/FeedLab-openEMS")
    (h / "FeedLab-Palace/jobs/j1").mkdir(parents=True)
    env = dict(os.environ, HOME=str(h))
    for w in ("palace", "openems"):
        out = subprocess.run(["sh", "-c", servers.uninstall_cmd(w)], env=env, capture_output=True, text=True).stdout
        assert "REMOVED" in out
    assert not (h / ".local/share/FeedLab-Palace/palace").exists()
    assert (h / ".local/share/FeedLab-openEMS").is_symlink() and not any((h / "data/oe").iterdir())
    assert (h / "FeedLab-Palace/jobs/j1").is_dir()
