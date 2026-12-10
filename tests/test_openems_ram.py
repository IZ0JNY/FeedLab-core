"""RAM check before an openEMS run and the plain cause of a run that ran out of memory."""
from feedlab_core import openems_local as L


def test_failure_kind_reads_out_of_memory():
    assert L.failure_kind("Create FDTD operator (compressed SSE + multi-threading)\nFailed to allocate aligned memory\n") == "ram"
    assert L.failure_kind("terminate called after throwing an instance of 'std::bad_alloc'") == "ram"
    assert L.failure_kind("Timestep: 100 Energy: 1e-3 (- 20.0 dB)") == ""
    assert L.failure_kind("") == ""


def test_ram_verdict():
    ram = {"total_mb": 16000.0, "avail_mb": 9000.0}
    assert L.ram_verdict(5000, ram) == "ok"
    assert L.ram_verdict(10000, ram) == "tight"
    assert L.ram_verdict(70000, ram) == "too_much"
    assert L.ram_verdict(70000, {"total_mb": None, "avail_mb": None}) == "ok"


def test_system_ram_shape():
    r = L.system_ram()
    assert set(r) == {"total_mb", "avail_mb"}
    assert r["total_mb"] is None or r["total_mb"] > 0
