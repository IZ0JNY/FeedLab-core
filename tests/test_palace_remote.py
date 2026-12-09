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
    assert "awslabs/palace.git" in s and "mpicc.mpich" in s and "palace-x86_64.bin" in s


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
