import http.client
import json
import queue
import sys
import threading
import types
from pathlib import Path

import pytest

from autoapply import answers, paths, settings, setup_page

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def server(tmp_path, monkeypatch):
    """The page as a new user gets it. call(method, path, body, **headers) -> (status, answer)"""
    monkeypatch.setenv("AUTOAPPLY_HOME", str(tmp_path / "new"))
    printed = queue.Queue()  # capsys can lose what another thread prints while it is read
    monkeypatch.setattr(sys, "stderr", types.SimpleNamespace(write=printed.put, flush=lambda: None))
    out = {}
    t = threading.Thread(target=lambda: out.update(setup_page.run(open_browser=False, idle=20)))
    t.start()
    url = ""
    while "k=" not in url:
        url += printed.get(timeout=20)
    port, key = url.split("127.0.0.1:")[1].split("/?k=")
    key = key.strip()

    def call(method, path, body=None, key=key, host=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", int(port), timeout=10)
        c.request(method, path, body if isinstance(body, bytes | None) else json.dumps(body), {"X-Key": key, **({"Host": host} if host else {}), **headers})
        r = c.getresponse()
        text = r.read()
        return r.status, json.loads(text) if "json" in r.headers["Content-Type"] else text.decode()
    call.out, call.thread, call.key, call.url = out, t, key, f"http://127.0.0.1:{port}/?k={key}"
    yield call
    if t.is_alive():
        call("POST", "/finish", {"answers": NEEDED, "settings": {"level": "bachelor", "accounts": "No"}})
        t.join(10)


NEEDED = {"first_name": "Jordan", "last_name": "Rivera", "email": "jordan.rivera@example.edu", "phone": "(555) 010-0142", "city": "Lakeside", "state": "Ohio", "country": "United States",
          "school": "Lakeside University", "degree": "Bachelor of Science", "major": "Computer Science", "grad": "2029-05"}


def test_only_the_page_with_the_key_on_this_computer_gets_in(server):
    assert server("GET", "/state", key="")[0] == 403 and server("GET", "/state", key="wrong")[0] == 403
    assert server("POST", "/save", {"answers": {"city": "X"}}, key="wrong")[0] == 403 and server("POST", "/resume", b"x" * 5_000_000, key="wrong")[0] == 403
    assert server("GET", "/state", host="evil.test")[0] == 403  # a name that an attacker points at 127.0.0.1
    code, page = server("GET", "/?k=" + server.key, key="")
    assert code == 200 and "Fill this in once" in page and server("GET", "/nope")[0] == 404
    assert not (paths.home() / "answers.json").exists()


def test_answers_are_checked_saved_and_finish_waits_for_the_needed_ones(server):
    code, got = server("POST", "/save", {"answers": {"city": "Lakeside", "email": "nonsense", "grad": "May", "github": "github.com/jordan-rivera-example", "hack": "1"}, "settings": {"per_day": "500", "roles": ["ai"]}})
    assert code == 200 and set(got["wrong"]) == {"email", "grad", "hack", "per_day"}
    assert answers.load() == {"city": "Lakeside", "github": "https://github.com/jordan-rivera-example"} and settings.load()["roles"] == ["ai"]
    code, got = server("POST", "/finish", {})
    assert "First name" in [ask for _, ask in got["open"]] and server.thread.is_alive()
    code, got = server("POST", "/finish", {"answers": NEEDED, "settings": {"level": "bachelor"}})
    assert [id for id, _ in got["open"]] == ["accounts"]  # a No must be given, not assumed
    code, got = server("POST", "/finish", {"answers": NEEDED, "settings": {"level": "bachelor", "accounts": "No"}})
    assert got == {"wrong": {}, "open": []}
    server.thread.join(10)
    assert server.out["finished"] and server.out["still_open"] == [] and server.out["profile"] is False
    kept = answers.load()
    assert kept["race"] == "Decline to answer" and "work_now" not in kept  # what the page showed is kept; a legal question nobody answered is not


def test_finish_waits_for_an_answer_that_was_not_saved(server, page):
    page.goto(server.url)
    page.fill("#q-email", "nonsense")
    page.click("#finish")  # before the page has saved it by itself
    page.get_by_text("The marked answers are not saved yet").wait_for(timeout=5000)
    page.fill("#q-email", "jordan.rivera@example.edu")
    page.click("#finish")
    page.get_by_text("Still needed: First name").wait_for(timeout=5000)
    assert answers.load()["email"] == "jordan.rivera@example.edu" and server.thread.is_alive()


def test_a_resume_is_scored_and_fills_the_boxes(server):
    text = (ROOT / "examples" / "profile.md").read_text(encoding="utf-8")
    resume = "Jordan Rivera\nLakeside, OH | (555) 010-0142 | jordan.rivera@example.edu | linkedin.com/in/jordan-rivera-example\nEducation\nLakeside University Expected May 2029\nBachelor of Science in Computer Science, GPA 3.7/4.0\n" + text
    code, got = server("POST", "/resume", resume.encode(), **{"X-Name": "my.txt"})
    assert code == 200 and 0 < got["resume"]["score"] <= 100 and len(got["resume"]["fix"]) == 3
    assert {k: got["found"][k] for k in ("first_name", "last_name", "email", "city", "state", "school", "degree", "major", "gpa", "grad")} == {
        "first_name": "Jordan", "last_name": "Rivera", "email": "jordan.rivera@example.edu", "city": "Lakeside", "state": "Ohio", "school": "Lakeside University", "degree": "Bachelor of Science", "major": "Computer Science", "gpa": "3.7", "grad": "2029-05"}
    assert server("GET", "/state")[1]["resume"]["name"] == "my.txt"
    code, got = server("POST", "/resume", b"x", **{"X-Name": "photo.png"})
    assert code == 400 and "use a PDF" in got["error"]


@pytest.mark.parametrize("line, city, state", [
    ("Brooklyn, New York | jordan@example.edu", "Brooklyn", "New York"), ("jordan@example.edu | St. Paul, MN 55101", "St. Paul", "Minnesota"), ("12 Oak Street, Austin, TX", "Austin", "Texas"),
    ("Toronto, ON | jordan@example.edu", None, None), ("jordan@example.edu", None, None)])
def test_the_place_on_a_resume(line, city, state):
    got = setup_page.prefill(f"Jordan Rivera\n{line}\nEducation\nLakeside University")
    assert (got.get("city"), got.get("state")) == (city, state)


def test_every_question_is_well_formed():
    groups = setup_page.bank()
    asked = [q for g in groups for q in g["questions"]]
    ids = [q["id"] for q in asked]
    assert len(ids) == len(set(ids)) > 80
    for q in asked:
        assert q["ask"] and all(len(o) == 2 for o in q.get("options", []))
        if q.get("to") == "settings":
            assert q["id"] in settings.defaults(), q["id"]
    # rules that build their answer from several questions, the profile or the job
    built = {"", "address", "city_state", "completed_level", "current_company", "current_title", "degree_major", "full_name", "hear", "lgbtq", "phone_type", "place_time", "start_end", "worked_here"}
    assert {i for i, _, _ in answers.RULES} - set(ids) == built


def test_what_a_user_never_answered_is_never_assumed(tmp_path, monkeypatch):
    """No default may speak for the user on a legal question."""
    legal = {"work_now", "sponsor", "sponsor_named", "work_without", "work_any", "us_person", "citizenship", "citizen_of", "sanctioned", "clearance", "adult", "background_check", "drug_test", "noncompete", "relatives"}
    assert legal <= answers.questions().keys() and not any("default" in answers.questions()[i] for i in legal)


def test_making_accounts_waits_for_the_users_own_yes_or_no(home):
    waits = lambda: "accounts" in dict(setup_page.open_questions())
    assert waits() and "accounts" not in setup_page.state()["settings"] and settings.load()["accounts"] is False
    settings.save({"accounts": "No"})
    assert not waits() and setup_page.state()["settings"]["accounts"] == "No"
