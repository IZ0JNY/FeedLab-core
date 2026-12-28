"""Text files are written and read as UTF-8 everywhere: on Windows the default is cp1252, and the «·» of the ntfy
line made the PC queue runner a file Python could not read («SyntaxError: Non-UTF-8 code '\\xb7'», 0.9.7)."""
import ast
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent / "feedlab_core"


def _calls_without_encoding(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call) or any(k.arg in ("encoding", None) for k in n.keywords):
            continue
        f = n.func
        if isinstance(f, ast.Attribute) and f.attr in ("write_text", "read_text"):
            out.append(n.lineno)
        elif isinstance(f, ast.Name) and f.id == "open":
            mode = n.args[1] if len(n.args) > 1 else next((k.value for k in n.keywords if k.arg == "mode"), None)
            if isinstance(mode, ast.Constant) and "b" in str(mode.value):
                continue
            out.append(n.lineno)
    return out


def test_every_text_file_is_utf8():
    bad = {p.name: ln for p in sorted(PKG.glob("*.py")) if (ln := _calls_without_encoding(p))}
    assert not bad, bad


def test_generated_scripts_are_ascii_and_compile():
    from feedlab_core import openems_local, openems_remote
    for name, src in (("queue runner", openems_local._RUNNER), ("follow", openems_remote.FOLLOW_SCRIPT)):
        assert src.isascii(), name
        compile(src, name, "exec")


def test_queue_runner_written_by_start_batch_runs(tmp_path, monkeypatch):
    """start_batch writes _queue_runner.py: Python must be able to read it back (it never started on Windows)."""
    import json
    import subprocess
    import sys
    from feedlab_core import openems_local
    monkeypatch.setenv("FEEDLAB_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FEEDLAB_CONFIG", str(tmp_path / "cfg"))
    jd = tmp_path / "home" / "openEMS" / "job1"
    jd.mkdir(parents=True)
    (jd / "job.json").write_text(json.dumps({"script": "sim.py", "solver": "openems", "label": "Dual-Flare · 24 GHz"}),
                                 encoding="utf-8")
    spawned = []
    monkeypatch.setattr(openems_local, "_spawn_detached", lambda cmd, **kw: spawned.append(cmd))
    openems_local.start_batch([jd], sys.executable, openems_local.OpenEMSInstall(root=""), _local=True,
                              wait_others=False)
    runner = spawned[0][1]
    raw = open(runner, "rb").read()
    assert raw.isascii()
    out = subprocess.run([sys.executable, "-c", "import sys; compile(open(sys.argv[1], 'rb').read(), sys.argv[1], 'exec')",
                          runner], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
