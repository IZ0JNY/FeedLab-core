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


def _pdf_text(path_or_bytes) -> str:
    import io
    from pathlib import Path

    from pypdf import PdfReader
    data = Path(path_or_bytes).read_bytes() if not isinstance(path_or_bytes, bytes) else path_or_bytes
    return "".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)


@pytest.mark.parametrize("lang,word", [("it", "Progettato da"), ("en", "Designed by")])
def test_plate_drawing_carries_designer(tmp_path, lang, word):
    pytest.importorskip("pypdf")
    from feedlab_core import i18n, plate
    author.save("Mario Rossi", "IZ0ABC")
    p = plate.design_plate(24.048, "WR-42", 9.0)
    i18n.set_lang(lang)
    try:
        plate.drawing_pdf(p, tmp_path / "p.pdf")
    finally:
        i18n.set_lang("it")
    t = " ".join(_pdf_text(tmp_path / "p.pdf").split())
    assert f"{word}: Mario Rossi IZ0ABC" in t


def test_plate_drawing_without_designer(tmp_path):
    pytest.importorskip("pypdf")
    from feedlab_core import plate
    plate.drawing_pdf(plate.design_plate(24.048, "WR-42", 9.0), tmp_path / "p.pdf")
    assert "Progettato da" not in _pdf_text(tmp_path / "p.pdf")


def test_report_pages_carry_the_project_designer():
    """Report PDFs: the designer saved in the project (an example by IZ0JNY stays IZ0JNY's)."""
    pytest.importorskip("pypdf")
    from feedlab_core import report
    author.save("Mario Rossi", "IZ0ABC")
    proj = {"inputs": {"f_ghz": 24.048, "feed_name": "W2IMU", "material": "Alluminio",
                       "dish": {"kind": "prime", "D_mm": 600.0, "fD": 0.5}},
            "results": {}, "designer": {"name": "Ivan", "callsign": "IZ0JNY"}}
    t = " ".join(_pdf_text(report.data_pdf(proj)).split())
    assert "Progettato da: Ivan IZ0JNY" in t
    proj.pop("designer")
    assert "Progettato da: Mario Rossi IZ0ABC" in " ".join(_pdf_text(report.data_pdf(proj)).split())
