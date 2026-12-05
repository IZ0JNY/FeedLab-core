import re

from feedlab_core import openems_logo, openems_why


def test_both_languages_for_every_part():
    for part, t in openems_why.TEXTS.items():
        assert set(t) == {"it", "en"}, part
        assert t["it"].strip() and t["en"].strip()


def test_optional_but_recommended_and_mesh_rule():
    assert "facoltativo, ma consigliato" in openems_why.text("body", "it")
    assert "optional, but recommended" in openems_why.text("body", "en")
    assert "100 celle" in openems_why.text("body", "it") and "100 cells" in openems_why.text("body", "en")


def test_english_has_no_italian_leftovers():
    en = " ".join(openems_why.text(p, "en") for p in openems_why.TEXTS)
    for w in ("piastrina", "guida", " della ", " con ", " il ", " e ", "celle", " a 24", " è "):
        assert w not in en, w
    assert not re.search(r"\d,\d", en)            # decimal point in English


def test_logo_is_svg():
    assert openems_logo.SVG.lstrip().startswith("<?xml") and "</svg>" in openems_logo.SVG
    assert openems_logo.data_uri().startswith("data:image/svg+xml;base64,")
