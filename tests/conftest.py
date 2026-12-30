import json
import os
from pathlib import Path

import pytest

from autoapply import db, keys, window

ROOT = Path(__file__).resolve().parent.parent
os.environ["AUTOAPPLY_HOME"] = str(ROOT / "tests" / "no-home")  # no test may ever touch the real private folder

ANSWERS = {
    "first_name": "Jordan", "last_name": "Rivera", "email": "jordan.rivera@example.edu", "phone": "(555) 010-0142",
    "street": "12 Lake Road", "city": "Lakeside", "state": "Ohio", "zip": "43440", "country": "United States",
    "linkedin": "https://www.linkedin.com/in/jordan-rivera-example", "github": "https://github.com/jordan-rivera-example",
    "school": "Lakeside University", "degree": "Bachelor of Science", "major": "Computer Science", "school_start": "2025-08", "grad": "2029-05",
    "gpa": "3.7", "gpa_scale": "4.0", "standing": "Junior", "enrolled": "Yes", "returning": "Yes",
    "work_now": "Yes", "sponsor": "No", "sponsor_named": "No", "work_without": "Yes", "us_person": "Yes", "adult": "Yes",
    "start": "2027-06-01", "end": "2027-08-27", "full_term": "Yes", "hours": "40", "relocate": "Yes", "onsite": "Yes",
    "relatives": "none", "gender": "Decline to answer", "race": "White", "hispanic": "No", "veteran": "No", "disability": "Decline to answer",
    "sms": "No", "marketing": "No"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A private folder with the fictional student from examples/ in it."""
    monkeypatch.setenv("AUTOAPPLY_HOME", str(tmp_path))
    (tmp_path / "profile.md").write_text((ROOT / "examples" / "profile.md").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "answers.json").write_text(json.dumps(ANSWERS), encoding="utf-8")
    (tmp_path / "settings.json").write_text(json.dumps({"level": "bachelor", "status": "citizen", "terms": ["Summer 2027"], "roles": ["software", "ai"]}), encoding="utf-8")
    return tmp_path


@pytest.fixture
def conn(home):
    c = db.connect()
    yield c
    c.close()  # Windows cannot delete an open file


@pytest.fixture
def ring(home, monkeypatch):
    """The system's password store, kept in a dict."""
    kept = {}

    class Ring:
        get_password = staticmethod(lambda service, name: kept.get(name))
        set_password = staticmethod(lambda service, name, value: kept.__setitem__(name, value))
        delete_password = staticmethod(lambda service, name: kept.pop(name))
    monkeypatch.setattr(keys, "_ring", lambda: Ring)
    return kept


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    exe = window.executable()
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe)
        yield b
        b.close()


@pytest.fixture
def ctx(browser):
    c = browser.new_context()
    yield c
    c.close()


@pytest.fixture
def page(ctx):
    return ctx.new_page()
