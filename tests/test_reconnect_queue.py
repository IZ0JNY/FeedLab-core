"""mm-FeedLab, build 0.9.9 (Ivan 11/12/2026): a job on a server whose follower was killed when the PC was switched off is
followed again (never «error»); the queue times come from the real duration of the runs that ended."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FEEDLAB_CONFIG", str(tmp_path / "cfg"))
    monkeypatch.setenv("FEEDLAB_HOME", str(tmp_path / "home"))
    return tmp_path


def _job(root: Path, name: str, runner: dict, remote=True, est=None, status=None) -> Path:
    jd = root / name
    jd.mkdir(parents=True)
    (jd / "job.json").write_text(json.dumps({"label": name, "kind": "w2imu", "f_ghz": 47.088, "created": time.time(),
                                             "script": "f.py", "est_time_s": est}), encoding="utf-8")
    (jd / "runner.json").write_text(json.dumps(runner), encoding="utf-8")
    if remote:
        (jd / "palace_remote.json").write_text(json.dumps({"dir": "/x/" + name, "host": "h"}), encoding="utf-8")
    if status:
        (jd / "status.json").write_text(json.dumps(status), encoding="utf-8")
    return jd


def test_follower_killed_codes():
    from feedlab_core.openems_local import follower_killed
    assert follower_killed(1073807364) and follower_killed(3221225786) and follower_killed(-9)
    assert not follower_killed(0) and not follower_killed(1) and not follower_killed(255) and not follower_killed(None)


def test_old_error_of_a_killed_follower_is_reconnected(home):
    from feedlab_core.openems_local import job_state
    killed = _job(home, "a", {"state": "error", "rc": 1073807364})
    real = _job(home, "b", {"state": "error", "rc": 1})
    local = _job(home, "c", {"state": "error", "rc": 1073807364}, remote=False)
    stopped = _job(home, "d", {"state": "error", "rc": 1073807364})
    (stopped / "STOP").write_text("stop")
    failed_there = _job(home, "e", {"state": "error", "rc": 1073807364}, status={"stage": "error"})
    assert job_state(killed)["state"] == "reconnect"
    assert [job_state(x)["state"] for x in (real, local, stopped, failed_there)] == ["error"] * 4


def test_resume_takes_the_killed_follower_again(home, monkeypatch):
    from feedlab_core import openems_local as oel, palace_local
    jd = _job(oel.work_dir(), "a", {"state": "error", "rc": 1073807364})
    sent = []
    monkeypatch.setattr(oel, "start_batch", lambda jobs, *a, **k: sent.append([Path(j).name for j in jobs]))
    assert palace_local.resume_interrupted() == ["a"] and sent == [["a"]]
    assert palace_local.resume_interrupted() == []           # one try every 2 minutes
    assert (jd / "resumed.json").exists()


def test_runner_marks_a_killed_follower_reconnect(home):
    """The real queue runner: the follower of a server job dies of a signal (Linux) as it dies of the shutdown on
    Windows (1073807364): «reconnect», no end time, no error; a follower that fails for real stays «error»."""
    from feedlab_core import openems_local as oel
    wd = home / "wd"
    wd.mkdir()
    jobs = []
    for name, body, remote in (("killed", "import os, signal\nos.kill(os.getpid(), signal.SIGKILL)\n", True),
                               ("failed", "raise SystemExit(3)\n", True),
                               ("local", "import os, signal\nos.kill(os.getpid(), signal.SIGKILL)\n", False)):
        jd = _job(wd, name, {"state": "queued"}, remote=remote)
        (jd / "f.py").write_text(body, encoding="utf-8")
        jobs.append(str(jd))
    runner = wd / "_queue_runner.py"
    runner.write_text(oel._RUNNER, encoding="utf-8")
    qf = wd / "queue_1.json"
    qf.write_text(json.dumps({"id": "1", "python": sys.executable, "jobs": jobs, "scripts": {j: "f.py" for j in jobs},
                              "env": {}, "start_at": None, "after": []}), encoding="utf-8")
    subprocess.run([sys.executable, str(runner), str(qf)], cwd=wd, timeout=120, check=True)
    st = {Path(j).name: oel.read_json(Path(j) / "runner.json") for j in jobs}
    assert st["killed"]["state"] == "reconnect" and "end" not in st["killed"]
    assert st["failed"]["state"] == "error" and st["failed"]["rc"] == 3
    assert st["local"]["state"] == "error"
    assert oel.job_state(jobs[0])["state"] == "reconnect"


def test_queue_times_use_the_real_duration_of_the_server(home):
    """94 M cells: the start estimate said 15 h, the same server did such runs in about 1/15 of their estimate."""
    from feedlab_core.openems_local import queue_times
    done = []
    for i in range(3):
        jd = _job(home, "done%d" % i, {"state": "done"}, est=15 * 3600)
        done.append(dict(dir=str(jd), name=jd.name, state="done", where="remote", server="Server 1",
                         solver="openems", summary={"total_s": 3600.0 + 60 * i}))
    now = 1000.0
    run = dict(name="r", state="running", where="remote", server="Server 1", stage="fdtd", eta_s=600, est_s=54000, progress=0.5)
    wait = dict(name="w", state="running", where="remote", server="Server 1", stage="server_queue", waiting_before=1,
                est_s=54000, solver="openems")
    queue_times(done + [run, wait], now)
    assert wait["start_in_s"] == 600
    assert 3500 < wait["end_in_s"] - wait["start_in_s"] < 3800          # ~1 h, not 15 h
    other = dict(name="o", state="running", where="remote", server="Server 2", stage="server_queue", waiting_before=0,
                 est_s=54000, solver="openems")
    queue_times(done + [other], now)                     # no runs ended on Server 2: those of the other servers
    assert other["end_in_s"] < 4000


def test_time_left_at_the_start_of_a_run_follows_the_server(home):
    """20 minutes after the start the energy has not fallen yet: «42.9 h left» (Ivan 11/12/2026). Until 30 % the
    time left comes from the start estimate corrected by the runs ended on that server; later, from the run."""
    from feedlab_core.openems_local import queue_times
    done = []
    for i in range(3):
        jd = _job(home, "d%d" % i, {"state": "done"}, est=15 * 3600)
        done.append(dict(dir=str(jd), name=jd.name, state="done", where="remote", server="Server 2",
                         solver="openems", summary={"total_s": 3600.0}))
    early = dict(name="a", state="running", where="remote", server="Server 2", stage="fdtd", solver="openems",
                 eta_s=42.9 * 3600, est_s=15 * 3600, elapsed_s=1200, progress=0.07)
    queue_times(done + [early], 0.0)
    assert early["eta_s"] == 3600 - 1200 and early["eta_rough"]
    late = dict(name="b", state="running", where="remote", server="Server 2", stage="fdtd", solver="openems",
                eta_s=900, est_s=15 * 3600, elapsed_s=2400, progress=0.6)
    queue_times(done + [late], 0.0)
    assert late["eta_s"] == 900                          # measured on the run itself
    alone = dict(name="c", state="running", where="remote", server="Server 2", stage="fdtd", solver="openems",
                 eta_s=5000, est_s=15 * 3600, elapsed_s=600, progress=0.07)
    queue_times([alone], 0.0)                            # no finished run anywhere: nothing to correct with
    assert alone["eta_s"] == 5000


def test_run_name_says_feed_dish_and_solver():
    """Ivan 11/12/2026: «più specifici coi nomi delle simulazioni, mettiamoci f/D»."""
    from feedlab_core import i18n
    from feedlab_core.openems_local import run_name
    i18n.set_lang("it")
    j = {"kind": "eme_profiled", "f_ghz": 47.088, "label": "47G offset07 finale", "cells_per_lambda": 100,
         "project": {"dish": {"kind": "offset", "D_mm": 2400, "fD": 0.691}}}
    assert run_name(j) == "Feed a profilo libero 47.088 GHz · 47G offset07 finale · offset Ø 240 cm f/D 0.69 · openEMS 100 celle/λ"
    p = {"kind": "iz0jny", "f_ghz": 24.048, "label": "Dual-Flare, IZ0JNY", "solver": "palace", "quality": "Buona",
         "project": {}}
    assert run_name(p, solver=False) == "Dual-Flare, IZ0JNY 24.048 GHz · maglia Buona"
    i18n.set_lang("en")
    assert run_name(j).startswith("Free-profile feed 47.088 GHz · ")
    assert run_name(p) == "Dual-Flare, IZ0JNY 24.048 GHz · Palace mesh Good"
    i18n.set_lang("it")


def test_a_job_of_a_stopped_queue_is_never_followed_again(home, monkeypatch):
    """Ivan's «47G offset07 cand1» (10/12/2026): queued on a server, its queue stopped (only STOP_<queue> written),
    the files untouched since. It is «stopped», and mm-FeedLab, build 1.0 does not pick it up again every 2 minutes."""
    from feedlab_core import openems_local as oel, palace_local
    wd = oel.work_dir()
    jd = _job(wd, "cand1", {"state": "queued", "queue": "20261210195412", "start_at": None})
    other = _job(wd, "other", {"state": "queued", "queue": "20261210195999", "start_at": None})
    old = time.time() - 3600
    for d in (jd, other):
        for f in d.iterdir():
            os.utime(f, (old, old))
    (wd / "STOP_20261210195412").write_text("stop")
    assert job_state_of(jd) == "stopped" and job_state_of(other) == "reconnect"
    sent = []
    monkeypatch.setattr(oel, "start_batch", lambda jobs, *a, **k: sent.append([Path(j).name for j in jobs]))
    assert palace_local.resume_interrupted() == ["other"]


def job_state_of(jd):
    from feedlab_core.openems_local import job_state
    return job_state(jd)["state"]


def test_end_of_a_run_followed_again_is_its_last_status(home):
    """Ivan's Palace «finale band»: runner.json kept the end of an earlier follower (before its start); the end shown
    is the time of its last status, not an end before the start."""
    from feedlab_core.openems_local import job_state
    jd = _job(home, "fb", {"state": "done", "start": 1796942120.0, "end": 1796939089.8, "rc": 0},
              status={"stage": "done", "t": 1796976252.4, "total_s": 192.4})
    (jd / "results.json").write_text("{}")
    s = job_state(jd)
    assert s["started"] == 1796942120.0 and s["ended"] == pytest.approx(1796976252.4)
