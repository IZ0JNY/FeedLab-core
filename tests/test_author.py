"""Name and callsign of the user («Progettato da»): settings file, title block, DXF, project file."""
import json

import pytest

from feedlab_core import author


@pytest.fixture(autouse=True)
def _cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("FEEDLAB_CONFIG", str(tmp_path))


def test_empty_at_first_start():
    assert author.load() == {"name": "", "callsign": ""}
    assert not author.is_set()
    assert author.designed_by() == ""
    assert author.project_meta() is None
    assert author.dxf_line() == ""


def test_save_and_read_back():
    author.save("  Mario   Rossi ", " iz0abc ")
    assert author.load() == {"name": "Mario Rossi", "callsign": "IZ0ABC"}
    assert author.designed_by() == "Mario Rossi IZ0ABC"
    assert author.project_meta() == {"name": "Mario Rossi", "callsign": "IZ0ABC"}
    assert author.dxf_line("it") == "Progettato da: Mario Rossi IZ0ABC"
    assert author.dxf_line("en") == "Designed by: Mario Rossi IZ0ABC"


def test_only_callsign_and_ascii_dxf():
    author.save("Nicolò Bàrbaro", "")
    assert author.designed_by() == "Nicolò Bàrbaro"
    assert author.dxf_line("it") == "Progettato da: Nicolo Barbaro"


@pytest.mark.parametrize("c, ok", [("IZ0JNY", True), ("w1ghz", True), ("OE2IGL", True), ("KB2SA", True),
                                   ("9A2AA", True), ("IZ0JNY/P", True), ("HB9/IZ0JNY", True), ("Mario", False),
                                   ("12345", False)])
def test_callsign_check(c, ok):
    assert author.looks_like_callsign(c) is ok


def test_project_designer():
    assert author.project_designer({"designer": {"name": "Ivan", "callsign": "IZ0JNY"}}) == "Ivan IZ0JNY"
    assert author.project_designer({}) == ""
    assert author.project_designer({"designer": None}) == ""


def test_texts_bilingual():
    for k, v in author.TEXTS.items():
        assert v.get("it") and v.get("en"), k


def test_title_block_and_dxf(tmp_path):
    from feedlab_core import cam, drawing, geometry
    author.save("Mario Rossi", "IZ0ABC")
    geo = geometry.build("w2imu", 10.368, fD=0.4)
    pdf = tmp_path / "f.pdf"
    drawing.drawing_pdf(geo, pdf)
    from pypdf import PdfReader
    txt = "".join(p.extract_text() for p in PdfReader(str(pdf)).pages)
    assert "Progettato da" in txt and "Mario Rossi IZ0ABC" in txt
    assert b"Progettato da: Mario Rossi IZ0ABC" in cam.feed_dxf(geo)
