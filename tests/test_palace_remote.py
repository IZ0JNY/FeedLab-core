# SPDX-License-Identifier: GPL-3.0-or-later
"""Palace on another Linux machine over SSH (palace_remote). The full round trip runs only with
FEEDLAB_TEST_SSH=user:password@host:port pointing at a test SSH server with Palace (or a stand-in) installable."""
import os
import time

import pytest

paramiko = pytest.importorskip("paramiko")


@pytest.fixture
def cfgdir(tmp_path, monkeypatch):
    monkeypatch.setenv("FEEDLAB_CONFIG", str(tmp_path / "cfg"))
    monkeypatch.setenv("FEEDLAB_HOME", str(tmp_path / "home"))
    return tmp_path


def test_parse_address():
    from feedlab_core.palace_remote import parse_address
    assert parse_address("192.168.1.50") == ("", "192.168.1.50", 22)
    assert parse_address(" ivan@192.168.1.50:2222 ") == ("ivan", "192.168.1.50", 2222)
    assert parse_address("ssh://root@vmi123.contaboserver.net") == ("root", "vmi123.contaboserver.net", 22)
    assert parse_address("[fe80::1]:2200") == ("", "fe80::1", 2200)


def test_key_made_once_and_reused(cfgdir):
    from feedlab_core import palace_remote as pr
    p1, pub1 = pr.ensure_key()
    p2, pub2 = pr.ensure_key()
    assert p1 == p2 and pub1 == pub2 and pub1.startswith("ssh-ed25519 ") and pub1.endswith(" FeedLab-Palace")
    paramiko.Ed25519Key.from_private_key_file(str(p1))      # paramiko can use it


def test_where_defaults_to_remote_and_dispatches(cfgdir):
    from feedlab_core import palace_local as pl
    assert pl.where() == "remote"
    f = pl.find()
    assert not f["ok"] and "Nessuna macchina" in f["message"]
    pl.set_where("pc")
    assert pl.where() == "pc"
    pl.set_where("nonsense")
    assert pl.where() == "remote"


def test_unreachable_machine_is_reported(cfgdir):
    from feedlab_core import palace_remote as pr
    pr.save_config("127.0.0.1", "nobody", port=1)
    rows = pr.checks()
    assert rows[0]["name"] == "Collegamento SSH" and rows[0]["ok"] is False


@pytest.mark.skipif(not os.environ.get("FEEDLAB_TEST_SSH"), reason="needs a test SSH server")
def test_round_trip(cfgdir):
    from feedlab_core import openems_local as oel
    from feedlab_core import palace_remote as pr
    cred, addr = os.environ["FEEDLAB_TEST_SSH"].rsplit("@", 1)
    user, pw = cred.split(":", 1)
    r = pr.first_connect(addr, user, pw)
    assert r["ok"] and r["fingerprint"].startswith("ssh-")
    assert pr.connect() is not None                                # the key works without the password
    if os.environ.get("FEEDLAB_TEST_PALACE_TAR"):
        assert pr.install(os.environ["FEEDLAB_TEST_PALACE_TAR"], log=lambda m: None)["ok"]
    jd = oel.work_dir() / time.strftime("%Y%m%d-%H%M%S_palace_test")
    jd.mkdir(parents=True)
    (jd / "mesh.msh").write_text("mesh")
    (jd / "palace.json").write_text("{}")
    assert pr.run_palace(jd, poll=1) == 0
    assert (jd / "postpro" / "port-S.csv").exists()


def test_build_progress_parsed():
    from feedlab_core.palace_remote import _parse_build
    b = _parse_build("running\n[ 45%]\n12\nlast lines of the log")
    assert b["state"] == "running" and b["progress"] == "45% (12 parti pronte)"
    assert _parse_build("\n\n\n")["state"] == ""
    assert _parse_build("error\n\n0\nERRORE: cmake")["tail"].endswith("cmake")


def test_build_script_filled():
    from feedlab_core import palace_remote as pr
    s = pr.BUILD_SCRIPT.replace("@@TAG@@", pr.PALACE_TAG)
    assert "awslabs/palace.git" in s and "mpicc.openmpi" in s and "palace-x86_64.bin" in s and "patchelf" in s


def test_background_job_reads_the_programs_settings(tmp_path, monkeypatch):
    """The queue runner and its jobs run without product.configure(): they must still find the remote machine
    saved by mm-FeedLab (settings folder «mm-FeedLab», not «FeedLab»; Ivan 9/12/2026)."""
    import json
    import subprocess
    import sys
    from pathlib import Path
    from feedlab_core import openems_local as oel, palace_remote as pr, product
    monkeypatch.delenv("FEEDLAB_CONFIG", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "appdata"))
    monkeypatch.setenv("FEEDLAB_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(product, "DIRNAME", "mm-FeedLab")
    monkeypatch.setattr(oel, "_spawn_detached", lambda *a, **k: None)
    pr.save_config("77.0.0.1", "root", kind="server")
    jd = oel.work_dir() / "job1"
    jd.mkdir(parents=True)
    (jd / "job.json").write_text(json.dumps({"script": "run_palace.py"}))
    qid = oel.start_batch([jd], sys.executable, oel.OpenEMSInstall())
    env = json.loads((oel.work_dir() / f"queue_{qid}.json").read_text())["env"]
    assert env["FEEDLAB_CONFIG"] == str(oel.config_dir())
    child = {**os.environ, **env}
    out = subprocess.run([sys.executable, "-c", "from feedlab_core import palace_remote as p; print(p.config()['host'])"],
                         env=child, capture_output=True, text=True, cwd=str(Path(__file__).resolve().parent.parent))
    assert out.stdout.strip() == "77.0.0.1", out.stderr


def test_palace_job_eta_and_resume(cfgdir, monkeypatch):
    """A Palace job shows a rough time left from its mesh, and one whose follower died is followed again."""
    import json
    import time as _t
    from feedlab_core import openems_local as oel, palace_local
    jd = oel.work_dir() / "20261209-163600_palace_iz0jny_24.048GHz_iz0jny"
    jd.mkdir(parents=True)
    (jd / "job.json").write_text(json.dumps({"solver": "palace", "kind": "iz0jny", "f_ghz": 24.048, "quality": "Buona",
                                             "mesh": {"unknowns_est": 1.8e6}, "est_time_s": 1200.0}))
    (jd / "runner.json").write_text(json.dumps({"state": "running", "pid": 999999, "runner_pid": 999998,
                                                "start": _t.time() - 300}))
    (jd / "status.json").write_text(json.dumps({"stage": "fdtd"}))
    monkeypatch.setattr(oel, "recently_active", lambda d: True)
    j = oel.job_state(jd)
    assert j["state"] == "running" and j["eta_rough"] and 800 < j["eta_s"] < 1000 and 0.2 < j["progress"] < 0.3
    monkeypatch.setattr(oel, "recently_active", lambda d: False)
    (jd / "palace_remote.json").write_text(json.dumps({"host": "h", "dir": "/root/x", "start": _t.time() - 300}))
    started = []
    monkeypatch.setattr(oel, "start_batch", lambda dirs, *a, **k: started.extend(dirs))
    assert palace_local.resume_interrupted() == [jd.name] and started == [jd]
    assert palace_local.resume_interrupted() == []          # not again within 10 minutes


FAKE_MPIEXEC = r"""#!/bin/sh
# stand-in for mpiexec + Palace: a few seconds of work, then postpro/port-S.csv; order of the runs in ~/order.log
echo "start $(basename $(pwd)) $(date +%s.%N)" >> "$HOME/order.log"
echo "Palace stand-in"; sleep 3
mkdir -p postpro && echo "f,S11" > postpro/port-S.csv
echo "end $(basename $(pwd)) $(date +%s.%N)" >> "$HOME/order.log"
echo "Total 1 2 1.0G"
"""


@pytest.mark.skipif(not os.environ.get("FEEDLAB_TEST_SSH"), reason="needs a test SSH server")
def test_server_queue_runs_jobs_one_after_the_other(cfgdir):
    """Jobs sent together run one at a time over there, in order, without anyone following them; followers started
    later (FeedLab reopened the next morning) bring the results back."""
    import json
    from feedlab_core import openems_local as oel
    from feedlab_core import palace_remote as pr
    cred, addr = os.environ["FEEDLAB_TEST_SSH"].rsplit("@", 1)
    user, pw = cred.split(":", 1)
    pr.first_connect(addr, user, pw)
    c = pr.connect()
    _, home = pr.run(c, "echo $HOME")
    root = home.strip() + "/" + pr.REMOTE_ROOT
    pr.run(c, f"rm -rf ~/order.log ~/{pr.REMOTE_JOBS}; mkdir -p {root}/bin")
    sf = c.open_sftp()
    with sf.open(root + "/bin/mpiexec", "w") as fh:
        fh.write(FAKE_MPIEXEC)
    with sf.open(root + "/bin/palace-x86_64.bin", "w") as fh:
        fh.write("#!/bin/sh\n")
    sf.close()
    pr.run(c, f"chmod +x {root}/bin/*")
    c.close()
    jds = []
    for i in range(3):
        jd = oel.work_dir() / f"20261209-2200{i:02d}_palace_test"
        jd.mkdir(parents=True)
        (jd / "mesh.msh").write_text("mesh")
        (jd / "palace.json").write_text("{}")
        pr.submit_palace(jd)
        jds.append(jd)
    # nobody follows: the queue alone runs all three, one after the other
    t0 = time.time()
    while time.time() - t0 < 60:
        c = pr.connect()
        _, log = pr.run(c, "cat ~/order.log 2>/dev/null")
        c.close()
        if log.count("end ") == 3:
            break
        time.sleep(1)
    ev = [ln.split() for ln in log.split("\n") if ln.strip()]
    assert [e[0] for e in ev] == ["start", "end"] * 3, log           # never two at the same time
    assert [e[1] for e in ev[::2]] == [j.name for j in jds]          # in the order they were sent
    for jd in jds:                                                    # the next morning: results come back
        assert pr.run_palace(jd, poll=0.5) == 0
        assert (jd / "postpro" / "port-S.csv").exists()
        assert json.loads((jd / "palace_stats.json").read_text())["where"] == "remote"


@pytest.mark.skipif(not os.environ.get("FEEDLAB_TEST_SSH"), reason="needs a test SSH server")
def test_stop_a_job_waiting_in_the_server_queue(cfgdir):
    from feedlab_core import openems_local as oel
    from feedlab_core import palace_remote as pr
    cred, addr = os.environ["FEEDLAB_TEST_SSH"].rsplit("@", 1)
    user, pw = cred.split(":", 1)
    pr.first_connect(addr, user, pw)
    c = pr.connect()
    pr.run(c, f"rm -rf ~/order.log ~/{pr.REMOTE_JOBS}")
    c.close()
    jds = []
    for i in range(2):
        jd = oel.work_dir() / f"20261209-2300{i:02d}_palace_test"
        jd.mkdir(parents=True)
        (jd / "mesh.msh").write_text("mesh")
        (jd / "palace.json").write_text("{}")
        jds.append(jd)
    for jd in jds:
        pr.submit_palace(jd)
    pr.stop_remote(jds[1])                 # stopped while the first one runs: it never starts
    time.sleep(6)
    c = pr.connect()
    _, log = pr.run(c, "cat ~/order.log")
    c.close()
    assert jds[0].name in log and jds[1].name not in log


def test_watch_survives_local_write_error(tmp_path, monkeypatch):
    """A local slip in on_poll (e.g. cp1252 cannot write 'ω') must not be taken for a lost network."""
    import json
    from feedlab_core import palace_remote as pr
    (tmp_path / "palace_remote.json").write_text(json.dumps({"dir": "/root/FeedLab-Palace/jobs/x"}))
    monkeypatch.setattr(pr, "config", lambda: {"host": "h", "user": "u"})

    class C:
        def close(self):
            pass
    monkeypatch.setattr(pr, "connect", lambda cfg: C())
    monkeypatch.setattr(pr, "run", lambda c, cmd, timeout=0: (0, "@@RC 0\n@@STARTED 5\n@@POS 0\n@@OUT\nω ⁻¹"))

    def bad(*a):
        raise UnicodeEncodeError("charmap", "ω", 0, 1, "x")
    assert pr.watch(tmp_path, "true", bad, poll=0) == 0


def test_peak_memory_skips_time_report():
    from feedlab_core.palace_local import peak_memory
    log = ("Elapsed Time Report (s)   Min.   Max.  Avg.\nTotal     8064.615  8064.627   8064.622\n\n"
           "Peak Memory Per-Node  Total Total HWM\nTotal     18.3G  18.3G  18.3G\n")
    assert peak_memory(log) == "18.3G"
