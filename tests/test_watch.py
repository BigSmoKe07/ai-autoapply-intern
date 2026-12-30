import os
import subprocess
import sys
from datetime import date, datetime, timedelta

import pytest

from autoapply import db, deadlines, jobs, page, settings, watch

NOW = datetime(2027, 1, 12, 9, 0)
EVIL = 'Intern "x" $(touch /tmp/x) & (do shell script "id") <b>'


def put(conn, id, text="", company="Acme", title="Software Engineer Intern"):
    conn.execute("INSERT INTO postings (id, dedup_key, source, company, title, location, url, description, visa, score, role, warnings, first_seen, posted) VALUES (?,?,'list',?,?,'Remote',?,?,'ok',5,'software','',?,?)",
                 (id, id, company, title, f"https://jobs.example.com/{id}", text, db.today(), db.today()))
    conn.commit()


@pytest.fixture
def quiet(monkeypatch):
    """No network, and the notifications in a list."""
    shown = []
    monkeypatch.setattr(jobs, "refresh", lambda conn, rows, st: rows)
    monkeypatch.setattr(jobs, "search", lambda conn, st, **k: {"asked": k})
    monkeypatch.setattr(watch, "notify", lambda title, text: shown.append((title, text)))
    return shown


def test_a_strong_job_is_told_once_and_without_credits(conn, quiet):
    put(conn, "a:1", "We use Python, PostgreSQL and Docker, and some Rust.")
    put(conn, "a:2", "Rust, Go, C++ and Kafka, a little Python.", company="Beta")
    put(conn, "a:3", company="Gamma")  # nothing to read
    got = watch.run(conn, settings.load())
    assert got["searched"] == {"asked": {"use_web": False}}  # a web search would use up the user's credits
    assert [r["id"] for r in got["strong"]] == ["a:1"] and "Docker, PostgreSQL, Python" in got["strong"][0]["why"]
    assert quiet == [("1 new job for you", "Acme: Software Engineer Intern")]
    assert not watch.run(conn, settings.load())["strong"] and len(quiet) == 1
    html = page.render(conn)
    assert "New and close to your profile" in html and "Gamma" not in html


def test_a_company_the_user_wants_most_needs_no_text(conn, quiet):
    settings.save({"dream": ["Gamma"]})
    put(conn, "a:3", company="Gamma")
    assert [r["id"] for r in watch.run(conn, settings.load())["strong"]] == ["a:3"]


def test_many_jobs_are_one_notification(conn, quiet):
    for i in range(5):
        put(conn, f"a:{i}", "Python, SQL, React, Docker", company=f"Acme {i}")
    deadlines.add(conn, {"id": "a:1", "kind": "test", "due": "2027-01-13T17:00"})
    watch.run(conn, settings.load(), now=NOW)
    (title, text), = quiet
    assert title == "Due soon and 5 new jobs for you" and text.splitlines()[0] == "Acme 1: online test tomorrow at 17:00" and text.splitlines()[-1] == "and 2 more"


@pytest.mark.parametrize("system", ["darwin", "win32", "linux"])
def test_a_job_title_never_becomes_part_of_a_script(monkeypatch, system):
    ran = []

    class Done:
        returncode = 0
    monkeypatch.setattr(watch.sys, "platform", system)
    monkeypatch.setattr(watch.subprocess, "run", lambda cmd, **k: ran.append((cmd, k)) or Done)
    assert watch.notify("New", EVIL) is None
    (cmd, k), = ran
    assert isinstance(cmd, list) and not k.get("shell")
    if system == "win32":
        assert not any("touch" in x for x in cmd) and k["env"]["AA_TEXT"] == EVIL
    else:
        assert cmd[-1].startswith("Intern") and cmd[cmd.index("--") + 1] == "New" and not any("touch" in x for x in cmd[:-1])
        assert ("<b>" in cmd[-1]) == (system == "darwin")


def test_a_notification_that_fails_is_a_note_and_a_deadline_is_told_again(conn, quiet, monkeypatch):
    def broken(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(watch, "notify", lambda title, text: "notify-send: FileNotFoundError")
    deadlines.add(conn, {"company": "Acme", "kind": "interview", "due": "2027-01-13"})
    assert "notify-send" in watch.run(conn, settings.load(), search=False, now=NOW)["note"]
    monkeypatch.setattr(watch, "notify", lambda title, text: quiet.append(text))
    assert watch.run(conn, settings.load(), search=False, now=NOW)["due"] == ["Acme: interview tomorrow"] and len(quiet) == 1
    monkeypatch.undo()
    monkeypatch.setattr(watch.subprocess, "run", broken)
    assert "FileNotFoundError" in watch.notify("a", "b")


@pytest.mark.skipif(not os.environ.get("CI") or sys.platform != "win32", reason="needs Windows, and shows a notification")
def test_windows_understands_the_script():
    script = f"[void][scriptblock]::Create($env:AA_SCRIPT); {watch.TOAST.partition('; $n=')[0]}; $x.GetXml()"
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "AA_SCRIPT": watch.TOAST, "AA_TITLE": "New", "AA_TEXT": EVIL}, capture_output=True, text=True)
    assert r.returncode == 0 and "touch /tmp/x" in r.stdout and "&lt;b&gt;" in r.stdout, r.stderr


def test_a_deadline_is_told_two_days_before_and_on_the_day(conn, quiet):
    put(conn, "a:1")
    deadlines.add(conn, {"id": "a:1", "kind": "test", "due": "2027-01-15", "what": "CodeSignal"})
    said = lambda day: watch.run(conn, settings.load(), search=False, now=datetime(2027, 1, day, 9))["due"]
    assert [said(d) for d in (12, 13, 13, 14, 15, 15, 16)] == [[], ["Acme: online test in 2 days (Friday, January 15)"], [], [], ["Acme: online test today"], [], []]


def test_deadlines(conn):
    put(conn, "a:1")
    one = deadlines.add(conn, {"id": "a:1", "kind": "test", "due": "2027-01-14T17:00", "what": "a  test", "said": "within 5 days", "from": "Acme <jobs@acme.example>"})
    assert deadlines.add(conn, {"id": "a:1", "kind": "test", "due": "2027-01-14T17:00"})["id"] == one["id"]  # the same mail, read again the next day
    deadlines.add(conn, {"company": "Not in the list", "kind": "answer", "due": "2027-01-13"})
    assert [r["company"] for r in deadlines.waiting(conn, NOW)] == ["Not in the list", "Acme"]
    for bad in ({"id": "a:1", "kind": "party", "due": "2027-01-14"}, {"id": "a:1", "kind": "test", "due": "Thursday"}, {"id": "a:1", "kind": "test", "due": "2027-01-14T5pm"}, {"id": "x", "kind": "test", "due": "2027-01-14"}, {"kind": "test", "due": "2027-01-14"}):
        with pytest.raises(ValueError):
            deadlines.add(conn, bad)
    assert deadlines.waiting(conn, NOW + timedelta(days=5)) and not deadlines.waiting(conn, NOW + timedelta(days=20))
    deadlines.done(conn, one["id"])
    assert len(deadlines.waiting(conn, NOW)) == 1 and deadlines.add(conn, {"id": "a:1", "kind": "test", "due": "2027-01-14T17:00"})["done"] == 1


def test_two_roles_at_one_company_have_their_own_deadlines(conn):
    for id in ("a:1", "a:2"):
        put(conn, id)
        deadlines.add(conn, {"id": id, "kind": "test", "due": "2027-01-14"})
    conn.execute("UPDATE postings SET status='applied', outcome='rejected' WHERE id='a:1'")
    assert [r["posting_id"] for r in deadlines.waiting(conn, NOW)] == ["a:2"]


def test_a_refusal_ends_its_deadlines(conn):
    put(conn, "a:1")
    deadlines.add(conn, {"id": "a:1", "kind": "interview", "due": "2027-01-14"})
    conn.execute("UPDATE postings SET status='applied', outcome='rejected'")
    assert not deadlines.waiting(conn, NOW)


def test_the_page_shows_a_deadline_first_and_makes_no_link_of_a_mail(conn):
    put(conn, "a:1")
    deadlines.add(conn, {"id": "a:1", "kind": "test", "due": "2027-01-14T17:00", "what": "Test at https://evil.example/start <img src=x>", "said": "in 48 hours", "from": "x@acme.example"})
    html = page.render(conn, today=date(2027, 1, 12))
    assert html.index("Deadlines") < html.index("evil.example") and 'href="https://evil' not in html and "<img" not in html
    assert "online test in 2 days (Thursday, January 14 at 17:00)" in html and "In the mail: in 48 hours." in html
