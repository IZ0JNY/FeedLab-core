"""New-version notice shared by mm-FeedLab and cm-FeedLab: own repository from product, the other program too."""
import re

import pytest

from feedlab_core import product, updates

NOTES = "# x\n## Novità\n- uno\n- due\n## What's new\n- one\n- two\n## Requisiti\nfoo\n"


@pytest.fixture
def mm(monkeypatch, tmp_path):
    monkeypatch.setenv("FEEDLAB_CONFIG", str(tmp_path))
    monkeypatch.delenv("FEEDLAB_NO_UPDATE_CHECK", raising=False)
    monkeypatch.setattr(product, "NAME", "mm-FeedLab")
    monkeypatch.setattr(product, "REPO", "IZ0JNY/FeedLab-mm")
    monkeypatch.setattr(product, "VERSION", "0.4")
    asked = []
    rels = {"IZ0JNY/FeedLab-mm": "v0.5", "IZ0JNY/FeedLab-cm": "v0.6"}

    def fake(repo=None, timeout=6.0):
        repo = repo or product.REPO
        asked.append(repo)
        v = rels.get(repo)
        return {"version": v, "url": f"https://github.com/{repo}/releases/tag/{v}", "body": NOTES} if v else None
    monkeypatch.setattr(updates, "latest_release", fake)
    return rels, asked


def test_version_compare():
    assert updates.is_newer("v0.4.16", "0.4.15")
    assert updates.is_newer("v0.5", "0.4")
    assert updates.is_newer("v0.4.10", "0.4.9")
    assert not updates.is_newer("v0.4", "0.4")
    assert not updates.is_newer("", "0.4")


def test_notes_per_language():
    assert updates.notes_for(NOTES, "it") == "- uno\n- due"
    assert updates.notes_for(NOTES, "en") == "- one\n- two"


def test_own_repo_and_version_come_from_product(mm):
    rels, asked = mm
    info = updates.check(lang="en")
    assert asked == ["IZ0JNY/FeedLab-mm"] and info["version"] == "0.5" and info["notes"] == "- one\n- two"
    rels["IZ0JNY/FeedLab-mm"] = "v0.4"
    assert updates.check() is None


def test_each_program_announces_the_other(mm, monkeypatch):
    assert updates.siblings() == ["cm-FeedLab"]
    monkeypatch.setattr(product, "NAME", "cm-FeedLab")
    monkeypatch.setattr(product, "REPO", "IZ0JNY/FeedLab-cm")
    assert updates.siblings() == ["mm-FeedLab"]


def test_sibling_release_shown_once_per_version(mm):
    rels, _ = mm
    s = updates.sibling_releases("it")
    assert [(x["name"], x["version"]) for x in s] == [("cm-FeedLab", "0.6")]
    assert "centimetriche" in s[0]["about"]
    updates.mark_seen(s)
    assert updates.sibling_releases("it") == []
    assert len(updates.sibling_releases("it", only_new=False)) == 1      # the manual check always tells
    rels["IZ0JNY/FeedLab-cm"] = "v0.7"
    assert [x["version"] for x in updates.sibling_releases("it")] == ["0.7"]


def test_sibling_without_release_is_silent(mm):
    rels, _ = mm
    del rels["IZ0JNY/FeedLab-cm"]
    assert updates.sibling_releases("it") == []


def test_offline_or_disabled_is_silent(monkeypatch):
    monkeypatch.setenv("FEEDLAB_NO_UPDATE_CHECK", "1")
    assert updates.latest_release() is None
    assert updates.check("0.0.1") is None


def test_texts_both_languages_and_english_clean():
    for k, t in updates.TEXTS.items():
        assert set(t) == {"it", "en"} and t["it"].strip() and t["en"].strip(), k
    for n, f in updates.FAMILY.items():
        assert f["it"] and f["en"] and f["repo"].startswith("IZ0JNY/FeedLab-"), n
    en = " ".join(t["en"] for t in updates.TEXTS.values()) + " ".join(f["en"] for f in updates.FAMILY.values())
    for w in (" della ", " con ", " il ", " è ", "Scarica", "versione", "bande", " da "):
        assert w not in en, w
    assert not re.search(r"\d,\d", en)
