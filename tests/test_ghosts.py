from datetime import UTC, date, datetime

import pytest

from autoapply import ghosts, jobs, settings
from autoapply.db import Posting, row

TODAY = date(2026, 12, 24)
S27 = ["Summer 2027"]


def entry(day, active=False, **k):
    at = datetime.fromisoformat(f"{day}T12:00").replace(tzinfo=UTC).timestamp()
    return {"id": day, "company_name": "Acme", "title": "Software Engineer Intern", "locations": ["Lakeside, OH"], "url": f"https://jobs.example.com/{day}", "active": active,
            "date_posted": at, "date_updated": at + 20 * 86400, "terms": S27, **k}


def post(conn, id="a:1", title="Software Engineer Intern", text="", posted="2026-12-20", day="2026-12-20"):
    settings.save({"max_age_hours": 720, "where": ""})
    jobs.ingest(conn, [Posting("list", id, "Acme", title, "Lakeside, OH", f"https://jobs.example.com/{id}", text, posted)], settings.load(), day)
    return row(conn, id)


def test_closed_and_posted_again_is_a_sign(conn):
    r = post(conn)
    past = ghosts.history([entry("2026-09-01"), entry("2026-10-10"), entry("2026-12-20", True)], S27)
    assert ghosts.signs(conn, r, past, TODAY) == ["the same job was up from 2026-10-10 to 2026-10-30, closed, and is posted again (2 times before)"]


@pytest.mark.parametrize("other", [{"active": True}, {"terms": ["Summer 2026"]}, {"company_name": "Beta"}, {"title": "Data Intern"}, {"locations": ["Rome, NY"]}, {"title": "Software Engineer Intern, Fall"}, {"terms": None, "season": None}, {"company_name": None}])
def test_another_job_and_last_years_are_no_sign(conn, other):
    r = post(conn, title="Software Engineer Intern, Summer" if "Fall" in str(other) else "Software Engineer Intern")
    assert ghosts.signs(conn, r, ghosts.history([entry("2026-09-01", **other)], S27), TODAY) == []


def test_the_same_title_for_another_season_is_another_job(conn):
    r = post(conn)
    conn.execute("UPDATE postings SET id='list:2026-12-20', url='https://jobs.example.com/2026-12-20'")
    r = row(conn, "list:2026-12-20")
    both = ["Summer 2027", "Fall 2027"]
    for season, n in (("Fall 2027", 0), ("Summer 2027", 1)):
        assert len(ghosts.signs(conn, r, ghosts.history([entry("2026-09-01"), entry("2026-12-20", True, terms=[season])], both), TODAY)) == n


def test_a_correction_of_the_list_some_days_later_is_no_repost(conn):
    assert ghosts.signs(conn, post(conn), ghosts.history([entry("2026-12-15")], S27), TODAY) == []


def test_a_job_that_was_closed_here_comes_back_as_a_new_chance_with_a_sign(conn):
    post(conn, "a:1", day="2026-10-01", posted="2026-10-01")
    jobs.ingest(conn, [Posting("list", "a:2", "Acme", "Software Engineer Intern", "Lakeside, OH", "https://jobs.example.com/2", "", "2026-12-20")], settings.load(), "2026-12-20")
    assert not conn.execute("SELECT 1 FROM postings WHERE id='a:2'").fetchone()  # still open: one job on two lists
    conn.execute("UPDATE postings SET status='closed'")
    r = post(conn, "a:2", posted="2026-10-03")
    assert not ghosts.signs(conn, r, ({}, {}), date(2026, 10, 20))  # the same job on another list, not a repost
    conn.execute("UPDATE postings SET posted='2026-12-20' WHERE id='a:2'")
    r = row(conn, "a:2")
    assert r["status"] == "new" and row(conn, "a:1")["status"] == "closed"
    assert ghosts.signs(conn, r, ({}, {}), TODAY) == ["the same job was up from 2026-10-01, closed, and is posted again"]
    post(conn, "a:1")  # the same number again is the same posting
    assert row(conn, "a:1")["status"] == "closed"


def test_an_old_posting_says_its_age(conn):
    r = post(conn, day="2026-12-24", posted=None)
    past = ghosts.history([entry("2026-08-26", True, url=None), {**entry("2026-08-26", True), "id": "x", "url": "https://boards.greenhouse.io/acme/jobs/5"}], S27)
    assert ghosts.signs(conn, r, past, TODAY) == []
    conn.execute("UPDATE postings SET id='greenhouse:5' WHERE id='a:1'")
    assert ghosts.signs(conn, row(conn, "greenhouse:5"), past, TODAY) == ["open for 120 days"]


@pytest.mark.parametrize("title, text, sign", [
    ("Software Intern - Talent Pool", "", True), ("Intern, General Application", "", True), ("Software Intern", "This is an evergreen requisition.", True),
    ("Software Intern", "This posting is used to build a pipeline for next year.", True), ("Software Intern", "Please note this is not an active opening.", True),
    ("Software Intern", "Join our talent community to hear about future opportunities.", False), ("Data Pipeline Intern", "You build a data pipeline for this team.", False)])
def test_a_pool_for_later_is_a_sign_only_when_it_speaks_of_this_job(conn, title, text, sign):
    assert bool(ghosts.signs(conn, post(conn, title=title, text=text), ({}, {}), TODAY)) is sign
