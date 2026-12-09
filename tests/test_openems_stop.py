import json
import os
import re
import subprocess
import sys
import time

import pytest

from feedlab_core import openems_local, openems_stop


def test_both_languages():
    for k, t in openems_stop.TEXTS.items():
        assert set(t) == {"it", "en"}, k
        assert t["it"].strip() and t["en"].strip()
    assert "attendi la fine o fermala" in openems_stop.text("band_lock", "it")
    assert "wait for it to finish or stop it" in openems_stop.text("band_lock", "en")


def test_english_has_no_italian_leftovers():
    en = " ".join(openems_stop.text(k, "en") for k in openems_stop.TEXTS)
    for w in ("Ferma", "simulazione", " la ", " il ", " e ", " è ", "coda", "resta", "parte"):
        assert w not in en, w


@pytest.fixture
def wd(tmp_path, monkeypatch):
    monkeypatch.setenv("FEEDLAB_HOME", str(tmp_path))
    monkeypatch.setattr(openems_local, "load_settings", lambda: {})
    return openems_local.work_dir()


def _job(wd, name, state, pid=None, queue=None, kind="w2imu", f=24.048):
    jd = wd / name
    jd.mkdir()
    (jd / "job.json").write_text(json.dumps({"label": kind, "kind": kind, "f_ghz": f, "created": time.time()}))
    run = {"state": state, "pid": pid, "runner_pid": pid}
    if queue:
        run["queue"] = queue
    (jd / "runner.json").write_text(json.dumps(run))
    return jd


def test_idle_is_not_locked(wd):
    _job(wd, "a_done", "done")
    assert openems_local.active_jobs() == []
    assert not openems_stop.band_locked()


def test_running_and_queued_lock_the_band_and_stop_all(wd):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        (wd / "queue_q1.json").write_text(json.dumps({"id": "q1", "jobs": []}))
        _job(wd, "b_run", "running", pid=p.pid, queue="q1")
        _job(wd, "c_wait", "queued", pid=p.pid, queue="q1")
        _job(wd, "d_dead", "running", pid=None)          # runner gone and quiet for long: not at work
        os.utime(wd / "d_dead" / "runner.json", (time.time() - 3600,) * 2)
        os.utime(wd / "d_dead" / "job.json", (time.time() - 3600,) * 2)
        act = openems_local.active_jobs()
        assert {j["name"] for j in act} == {"b_run", "c_wait"}
        assert openems_stop.band_locked()
        line = openems_stop.describe(act, "en")
        assert "24.048 GHz" in line and "one more in the queue" in line
        assert openems_local.stop_all() == 2
        assert (wd / "STOP_q1").exists() and (wd / "b_run" / "STOP").exists()
        p.wait(timeout=10)
    finally:
        p.kill()


def test_describe_waiting_queue_shows_start_time(wd):
    jd = _job(wd, "e_wait", "queued", pid=os.getpid())
    r = json.loads((jd / "runner.json").read_text())
    r["start_at"] = time.time() + 3600
    (jd / "runner.json").write_text(json.dumps(r))
    line = openems_stop.describe(openems_local.active_jobs(), "it")
    assert re.search(r"parte alle \d\d:\d\d", line)
