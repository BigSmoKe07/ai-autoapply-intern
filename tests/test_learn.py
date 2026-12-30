import json

import pytest

from autoapply import answers, apply, learn, page, window
from tests.conftest import ANSWERS
from tests.test_apply import OPEN, job

URL = "https://apply.acme.example/form"
FORM = """<meta charset=utf-8><form action="/thanks"><label for=p>Phone *</label><input id=p>
  <label for=s>Desired start date</label><input id=s><label for=w>Which team interests you?</label><select id=w><option>Select...<option>Web<option>Data</select>
  <label for=y>Why Acme? *</label><textarea id=y></textarea><label for=n>Notice period</label><input id=n><label for=a>How did Acme find you?</label><input id=a>
  <label><input type=checkbox id=c> I agree to the terms</label><label for=r>Resume</label><input id=r type=file><button>Submit application</button></form>"""


@pytest.fixture
def tab(conn, ctx):
    """A form the tool has filled and left to the user."""
    ctx.route("https://apply.acme.example/**", lambda r: r.fulfill(content_type="text/html", body="<h1>Thank you for applying!</h1>" if "thanks" in r.request.url else FORM))
    job(conn, "g:1", url=URL)
    apply.open_(conn, ctx, "g:1", OPEN)
    apply.fill(conn, ctx, "g:1", {"Why Acme?": "The robots.", "Which team interests you?": "Web"})
    assert apply.done(conn, ctx, "g:1")["status"] == "filled"
    return window.find(ctx, conn.execute("SELECT tab FROM postings").fetchone()[0])


def typed(tab, box, text):
    tab.click(box)
    tab.keyboard.press("ControlOrMeta+A")
    tab.keyboard.type(text)


def changes(conn):
    return [(e["question"], e["was"], e["now"]) for e in learn.waiting(conn)]


def test_what_the_user_changes_is_offered_after_they_submit(conn, ctx, tab, home):
    tab.select_option("#w", "Data")
    typed(tab, "#p", "555 010 9999")
    typed(tab, "#n", "2 weeks")  # the tool had left this one open
    typed(tab, "#y", "Something else about this one job.")
    typed(tab, "#a", "At a fair")
    tab.check("#c")
    tab.wait_for_timeout(500)
    tab.click("button")
    tab.wait_for_url("**/thanks*")
    assert [r["id"] for r in apply.sync(conn, ctx)["applied"]] == ["g:1"]
    assert changes(conn) == [("Phone", ANSWERS["phone"], "555 010 9999"), ("Which team interests you?", "Web", "Data"), ("Notice period", "", "2 weeks")]  # not the free text, not the consent, not what names Acme
    assert learn.waiting(conn)[0]["setup"] == "Phone" and "setup" not in learn.waiting(conn)[2] and "555 010 9999" in page.render(conn)
    f = lambda key, **k: {"key": key, "kind": "text", "options": [], "required": False, "value": "", **k}
    assert "Notice period" not in answers.known([f("Notice period")])  # nothing is used before the yes
    phone, _, notice = (e["n"] for e in learn.waiting(conn))
    left = learn.decide(conn, [phone, notice], True)
    assert [e["question"] for e in left] == ["Which team interests you?"] and learn.decide(conn, [left[0]["n"]], False) == []
    got = answers.known([f("Notice period *"), f("Phone"), f("Phone number"), f("Which team interests you?", kind="select", options=["Web", "Data"])])
    assert {k: v["value"] for k, v in got.items()} == {"Notice period *": "2 weeks", "Phone": "555 010 9999", "Phone number": ANSWERS["phone"]}  # only the same words
    apply.sync(conn, ctx)
    assert not changes(conn)
    (home / "answers.json").write_text(json.dumps({**ANSWERS, "phone": "555 010 1111"}))
    assert answers.known([f("Phone")])["Phone"]["value"] == "555 010 1111"  # the setup page was changed later, so it counts


def test_what_the_tool_puts_in_is_not_the_users_change(conn, ctx, tab):
    apply.fill(conn, ctx, "g:1", {"Notice period": "none", "Which team interests you?": "Data"})
    tab.click("#s")  # any real click in the page
    tab.wait_for_timeout(500)
    apply.sync(conn, ctx)
    assert not changes(conn)
    typed(tab, "#n", "1 week")
    tab.wait_for_timeout(500)
    apply.done(conn, ctx, "g:1")
    assert changes(conn) == [("Notice period", "none", "1 week")]


def test_changed_back_is_not_changed(conn, ctx, tab):
    for text, want in (("2 weeks", [("Notice period", "", "2 weeks")]), ("3 weeks", [("Notice period", "", "3 weeks")]), ("", [])):
        typed(tab, "#n", text) if text else (tab.click("#n"), tab.keyboard.press("ControlOrMeta+A"), tab.keyboard.press("Backspace"))
        tab.wait_for_timeout(500)
        apply.sync(conn, ctx)
        assert changes(conn) == want


def test_a_page_can_only_ask_never_teach(conn, ctx, tab, home):
    """The page can write into the tab's storage too: strange content is dropped, the rest is a question to the user."""
    for junk in ("x", "{}", "[1, [2]]", '[["a", "b"]]'):
        tab.evaluate("([slot, junk]) => sessionStorage.setItem(slot, junk)", [learn.SLOT, junk])
        apply.sync(conn, ctx)
        assert not changes(conn)
    assert not (home / "learned.json").exists()


def test_another_form_in_the_tab_is_not_this_one():
    before = {"u": [["Name", "Jo"], ["Phone", "1"], ["School", "X"]]}
    assert learn.changed(before, [("Email me news", "jo@example.com", "text")]) == [] and learn.changed({}, [("Name", "Bo", "text")]) == []
    assert learn.changed(before, [("Name", "Jo", "text"), ("Phone", "2", "text"), ("Pay", "30", "text")]) == [("Phone", "1", "2", "text"), ("Pay", "", "30", "text")]


@pytest.mark.parametrize("answer, field, want", [
    ("05/17/2027", {"kind": "text", "options": ["MM/DD/YYYY"]}, "05/17/2027"), ("05/17/2027", {"kind": "text", "options": ["YYYY-MM-DD"]}, None),
    ("Web; Data", {"kind": "checkbox", "options": ["Data", "Web", "Mobile"]}, ["Web", "Data"]), ("Web; Data", {"kind": "checkbox", "options": ["Web", "Mobile"]}, None),
    ("Yes", {"kind": "checkbox", "options": ["Yes"]}, None), ("Yes", {"kind": "radio", "options": ["Yes", "No"]}, "Yes"), ("Maybe", {"kind": "select", "options": ["Yes", "No"]}, None)])
def test_a_kept_answer_goes_in_only_where_it_fits(answer, field, want):
    assert answers._kept(answer, field) == want


def test_an_earlier_change_is_kept_when_the_tool_fills_in_between(conn, ctx, tab):
    typed(tab, "#n", "2 weeks")
    tab.wait_for_timeout(500)
    apply.fill(conn, ctx, "g:1", {"Which team interests you?": "Data"})
    typed(tab, "#s", "05/20/2027")
    tab.wait_for_timeout(500)
    apply.review(conn, ctx, "g:1")
    assert {q for q, _, _ in changes(conn)} == {"Notice period", "Desired start date"}


def test_a_kept_legal_answer_ends_when_the_setup_answers_change(conn, home):
    q = {"key": "Can you work here all summer on your current visa?", "kind": "radio", "options": ["Yes", "No"], "required": True, "value": ""}
    assert answers.known([q]) == {}
    job(conn, "g:1", "applied")
    conn.execute("INSERT INTO edits (id, posting_id, question, kind, was, now) VALUES (1, 'g:1', ?, 'radio', '', 'Yes')", (q["key"],))
    learn.decide(conn, [1], True)
    assert answers.known([q])[q["key"]] == {"value": "Yes", "from": "learned"}
    (home / "answers.json").write_text(json.dumps({**ANSWERS, "work_any": "No"}))
    assert answers.known([q]) == {}
