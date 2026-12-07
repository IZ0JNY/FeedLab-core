"""The one donation box shared by FeedLab, mm-FeedLab and cm-FeedLab."""
from urllib.parse import parse_qs, urlparse

from feedlab_core import donate

ACC = "sponsor@example.com"


def test_tiers_and_url():
    assert [(it, en, a) for it, en, _c, a in donate.TIERS] == [
        ("Alluminio", "Aluminium", 5), ("Ottone", "Brass", 10), ("Rame", "Copper", 20),
        ("Argento", "Silver", 50), ("Oro", "Gold", 100), ("Platino", "Platinum", None)]
    assert donate.account() == "https://paypal.me/IZ0JNY"
    assert donate.url(20) == "https://paypal.me/IZ0JNY/20EUR" and donate.url(None) == "https://paypal.me/IZ0JNY"
    assert donate.url(5, ACC) == "https://paypal.me/IZ0JNY/5EUR"      # an old e-mail account is ignored


def test_texts_follow_program_name():
    for name in ("FeedLab", "mm-FeedLab", "cm-FeedLab"):
        assert donate.title("it", name) == f"Sostieni {name}" and donate.title("en", name) == f"Support {name}"
        it, en = donate.text("it", name), donate.text("en", name)
        assert it.startswith(f"{name} è il frutto di centinaia di ore") and it.endswith(f"{name} te ne sarà grato!")
        assert en.startswith(f"{name} is the result of hundreds") and en.endswith(f"{name} will be grateful!")
        assert "sponsor" not in (it + en).lower()        # no donors, no SPONSORS.md (Ivan, 1.1)


def test_levels_and_buttons():
    assert [l[2] for l in donate.levels("it")] == ["5 €", "10 €", "20 €", "50 €", "100 €", "offerta libera"]
    assert [l[2] for l in donate.levels("en")] == ["€5", "€10", "€20", "€50", "€100", "any amount"]
    assert donate.button_label("Oro", "100 €") == "💳 Dona con PayPal (Oro, 100 €)"
    assert donate.button_label("Gold", "€100", "en") == "💳 Donate with PayPal (Gold, €100)"
    assert donate.buttons_html("en", ACC).count("<a ") == 6 and donate.buttons_html("it", ACC, free=False).count("<a ") == 5
    for metal in donate.METAL:
        svg = donate.feed_svg(metal, True)
        assert svg.startswith("<svg") and "Gradient" not in svg


def test_english_box_has_no_italian_metals():
    """cm-FeedLab showed «Oro», «Platino» and «(Platino, any amount)» in English (Ivan, 2026-12-07)."""
    from feedlab_core import i18n
    names = [l[1] for l in donate.levels("en")]
    assert names == ["Aluminium", "Brass", "Copper", "Silver", "Gold", "Platinum"]
    assert donate.button_label(names[-1], donate.levels("en")[-1][2], "en") == "💳 Donate with PayPal (Platinum, any amount)"
    for it, en, _c, _a in donate.TIERS:               # also when a program translates the Italian labels
        assert i18n.tr(it, "en") == en
    assert i18n.tr("offerta libera", "en") == "any amount"
