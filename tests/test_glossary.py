# SPDX-License-Identifier: GPL-3.0-or-later
"""The glossary of the simulation page: complete in both languages, English without Italian leftovers,
valid SVG figures, the same text available as a manual chapter."""
import re
import xml.etree.ElementTree as ET

from feedlab_core import glossary, glossary_figures

ITALIAN = re.compile(r"\b(il|della|delle|che|sono|questo|questa|perché|più|guida|potenza|anche|non è)\b", re.I)


def _texts():
    for _, title, intro, items in glossary.GROUPS:
        yield title
        yield intro
        for term, body, _fig in items:
            yield term
            yield body


def test_every_text_in_both_languages():
    for t in _texts():
        assert set(t) == {"it", "en"} and t["it"].strip() and t["en"].strip()


def test_english_has_no_italian_leftovers():
    for t in _texts():
        assert not ITALIAN.search(t["en"]), t["en"][:120]
        assert not re.search(r"\d,\d", t["en"]), t["en"][:120]        # decimal point in English


def test_terms_used_on_the_page_are_explained():
    it = " ".join(glossary.terms("it"))
    for word in ("S11", "ROS", "f/D", "Taper", "Efficienza", "Centro di fase", "HPBW",
                 "G/T", "Tsys", "NF", "Ruze", "Cross-pol", "Bilancio di potenza", "Contenuto modale", "openEMS"):
        assert word.lower() in it.lower(), word


def test_figures_are_valid_svg_in_both_languages():
    for key in glossary_figures.FIGURES:
        for lang in ("it", "en"):
            root = ET.fromstring(glossary.figure_svg(key, lang))
            assert root.tag.endswith("svg")


def test_every_figure_is_used_by_an_entry():
    used = {fig for _, _, _, items in glossary.GROUPS for _, _, fig in items if fig}
    assert used == set(glossary_figures.FIGURES)


def test_efficiency_curve_peaks_near_ten_db():
    best = max((glossary_figures._cosq_effs(q, 0.4) for q in (1, 1.5, 2, 2.5, 3, 4)), key=lambda r: r[0] * r[1])
    assert 8 <= -best[2] <= 14


def test_markdown_chapter_and_figure_files(tmp_path):
    for lang in ("it", "en"):
        md = glossary.markdown(lang, img_dir="img")
        assert md.startswith("## " + glossary.CHAPTER[lang])
        for term in glossary.terms(lang):
            assert term in md
        paths = glossary.write_figures(tmp_path / lang, lang)
        assert len(paths) == len(glossary_figures.FIGURES)
        for p in paths:
            assert f"img/{p.name}" in md or p.stem.split("_", 1)[1] not in md


def test_program_groups_are_added_after_the_common_ones():
    extra = [("own", {"it": "Mio", "en": "Mine"}, {"it": "Intro", "en": "Intro"},
              [({"it": "Costola", "en": "Rib"}, {"it": "Testo", "en": "Text"}, None)])]
    assert glossary.terms("en", extra=extra)[-1] == "Rib"
    assert glossary.terms("it") == glossary.terms("it", extra=None)
    md = glossary.markdown("it", extra=extra)
    assert "### Mio" in md and "**Costola**" in md and md.index("### Mio") > md.index("### Le basi")
