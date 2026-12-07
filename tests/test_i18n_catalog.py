from feedlab_core.i18n_catalog import ENTRIES


def test_catalog_has_no_duplicates():
    """mm-FeedLab's test failed when «Offerta libera» was added twice (2026-12-07)."""
    srcs = [e[0] for e in ENTRIES]
    dup = sorted({s for s in srcs if srcs.count(s) > 1})
    assert not dup, dup
