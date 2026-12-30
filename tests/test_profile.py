from datetime import date

import pytest

from autoapply import profile, settings


def test_the_example_is_complete(home):
    p = profile.load()
    assert profile.problems(p) == []
    assert p["name"] == "Jordan Rivera" and p["experience"][0]["title"] == "Student Software Developer" and len(p["experience"][0]["facts"]) == 5
    assert p["awards"][0]["text"].startswith("Dean's List") and p["links"][0].startswith("linkedin.com")


@pytest.mark.parametrize("raw, tidy", [
    ("September 2025 - present", "Sep 2025 – Present"), ("sept. 2025 to Current", "Sep 2025 – Present"), ("2023-2025", "2023 – 2025"),
    ("expected: May 2029", "Expected May 2029"), ("Feb 2026 – May 2026", "Feb 2026 – May 2026")])
def test_dates_get_one_style(raw, tidy):
    assert profile.tidy_dates(raw) == tidy


def test_what_is_missing_is_said_plainly():
    p = profile.parse("# Jo\n## Experience\n### Shop\ntitle: Clerk\ndates: last year\n### Shop\ntitle: Clerk\ndates: 2024\n- Sold 5 bikes")
    said = "\n".join(profile.problems(p))
    for part in ("email is missing", "no school", "no skills", "Shop: write the dates like", "Shop: no facts yet", "Shop: listed twice"):
        assert part in said


def test_no_profile_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOAPPLY_HOME", str(tmp_path))
    with pytest.raises(ValueError, match="run /setup"):
        profile.load()


def test_seasons_move_with_the_calendar():
    assert settings.terms(date(2026, 12, 29))[:3] == ["Winter 2027", "Spring 2027", "Summer 2027"] and settings.next_summer(date(2027, 9, 1)) == "Summer 2028"
    assert settings.terms(date(2027, 5, 1))[0] == "Summer 2027"


@pytest.mark.parametrize("bad, why", [
    ({"submit": "always"}, "submit must be"), ({"emails_per_day": 500}, "from 0 to 25"), ({"per_day": "many"}, "whole number"), ({"terms": ["next summer"]}, "looks like"),
    ({"roles": ["chef"]}, "unknown role"), ({"roles": []}, "at least one"), ({"colour": "red"}, "unknown setting"), ({"status": "x"}, "work status")])
def test_a_bad_setting_is_refused_and_nothing_changes(home, bad, why):
    before = settings.load()
    with pytest.raises(ValueError, match=why):
        settings.save(bad)
    assert settings.load() == before


def test_careful_by_default():
    d = settings.defaults()
    assert (d["submit"], d["linkedin_send"], d["terms_boxes"], d["signature"]) == ("me", False, False, False)
