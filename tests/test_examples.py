"""«Apri esempio»: list and download of the example projects from the public repository (raw.githubusercontent)."""
import json

import pytest

from feedlab_core import examples, product

IDX = {"examples": [
    {"file": "6cm.feedlab.json", "f_mhz": 5760, "band": "6 cm", "title": {"it": "Feed sei", "en": "Feed six"},
     "callsign": "IZ0JNY"},
    {"file": "23cm.feedlab.json", "f_mhz": 1296, "band": "23 cm", "title": {"it": "Feed ventitré", "en": "Feed 23"},
     "callsign": "IZ0JNY", "name": "Ivan"},
    {"file": "README.md"}]}


@pytest.fixture
def cm(monkeypatch):
    monkeypatch.setattr(product, "REPO", "IZ0JNY/FeedLab-cm")
    monkeypatch.setattr(product, "F_MIN_GHZ", 1.2)          # cm-FeedLab: MHz


def test_list_sorted_by_frequency(cm):
    urls = []

    def fetch(url, timeout):
        urls.append(url)
        return json.dumps(IDX).encode()
    ex = examples.list_examples(fetch=fetch)
    assert urls == ["https://raw.githubusercontent.com/IZ0JNY/FeedLab-cm/main/esempi/index.json"]
    assert [e["f_mhz"] for e in ex] == [1296, 5760]
    assert ex[0]["path"] == "esempi/23cm.feedlab.json"
    assert examples.label(ex[0], "it") == "23 cm · 1296 MHz — Feed ventitré (IZ0JNY)"
    assert examples.label(ex[1], "en") == "6 cm · 5760 MHz — Feed six (IZ0JNY)"


def test_download_url(cm):
    got = []
    examples.download({"path": "esempi/a b.json"}, fetch=lambda u, t: got.append(u) or b"{}")
    assert got == ["https://raw.githubusercontent.com/IZ0JNY/FeedLab-cm/main/esempi/a%20b.json"]


def test_offline_raises(cm):
    def fetch(url, timeout):
        raise OSError("no network")
    with pytest.raises(OSError):
        examples.list_examples(fetch=fetch)
    assert examples.page_url() == "https://github.com/IZ0JNY/FeedLab-cm/tree/main/esempi"


def test_texts_bilingual():
    for k, v in examples.TEXTS.items():
        assert v.get("it") and v.get("en"), k


def test_label_in_ghz_for_mm_feedlab(monkeypatch):
    from feedlab_core import examples, product
    e = {"band": "1.2 mm", "f_mhz": 241920.0, "title": {"it": "W2IMU", "en": "W2IMU"}, "callsign": "IZ0JNY"}
    monkeypatch.setattr(product, "F_MIN_GHZ", 8.0)
    assert examples.label(e) == "1.2 mm · 241.92 GHz — W2IMU (IZ0JNY)"
    monkeypatch.setattr(product, "F_MIN_GHZ", 1.2)
    assert examples.label({**e, "band": "23 cm", "f_mhz": 1296.0}) == "23 cm · 1296 MHz — W2IMU (IZ0JNY)"
