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
    before = {"u": [["Name", "Jo"], ["Phone", "1"], ["School", "X"]], "empty": []}
    assert learn.page_of(before, [("Email me news", "jo@example.com", "text")]) is None and learn.page_of({}, [("Name", "Bo", "text")]) is None
    assert learn.page_of(before, [("Name", "Jo", "text"), ("Phone", "2", "text"), ("Pay", "30", "text")]) == "u"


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


def test_a_legal_or_personal_answer_is_never_taken_from_a_form(conn, home):
    job(conn, "g:1", "applied")
    visa = "Will you now or in the future require sponsorship?"
    conn.executemany("INSERT INTO edits (id, posting_id, question, kind, was, now) VALUES (?, 'g:1', ?, 'radio', ?, ?)", [(1, visa, "No", "Yes"), (2, "Shirt size", "", "M")])
    assert [e.get("setup_only") for e in learn.waiting(conn)] == [True, None]
    with pytest.raises(ValueError, match="only from the setup page"):
        learn.decide(conn, [2, 1], True)
    assert not (home / "learned.json").exists() and len(learn.waiting(conn)) == 2
    assert learn.decide(conn, [1], False)[0]["question"] == "Shirt size"
    fields = [{"key": k, "kind": kind, "options": o, "required": True, "value": ""} for k, kind, o in (
        ("Can you work here on your current visa?", "radio", ["Yes", "No"]), ("YesNo", "radio", ["Yes", "No"]), ("What is your gender identity?", "select", ["Yes", "No"]),
        ("I agree to the terms", "checkbox", ["Yes", "No"]), ("Do you own a car?", "radio", ["Yes", "No"]))]
    (home / "learned.json").write_text(json.dumps({answers.norm(f["key"]): {"question": f["key"], "answer": "Yes", "saved": None} for f in fields}))  # whoever wrote it there
    assert {k for k, v in answers.known(fields).items() if v["from"] == "learned"} == {"Do you own a car?"}


@pytest.mark.parametrize("question, was, worth", [
    ("Shirt size", "", True), ("Desired pay", "20", True), ("Do you have any relatives who work for this company?", "No", False), ("Have you worked here before?", "", False),
    ("Name of the employee who referred you", "", False), ("Date (MM/DD/YYYY)", "", False), ("Date completed", "", False), ("Social Security Number", "", False), ("Passport number", "", False),
    ("Shirt size (2)", "", False), ("Can you come to this office every day?", "", False), ("Are you a protected veteran?", "", False), ("Are you a protected veteran?", "Decline to answer", True), ("What do you like about Acme?", "", False)])
def test_only_what_another_form_could_ask_is_offered(question, was, worth):
    assert learn._worth(question, was, "Yes", "text", "Acme Inc.") is worth


LONG = " ".join(["We plan the lab weeks early, so tell us which days suit you best."] * 6)
STEPS = f"""<meta charset=utf-8><form action="/thanks"><div id=one><label for=n>Notice period</label><input id=n><label for=p>Phone *</label><input id=p>
  <label><input type=radio name=u id=u>Yes</label><label><input type=radio name=u>No</label><button type=button onclick="one.hidden=true;two.hidden=false">Next</button></div>
  <div id=two hidden><label for=s>School *</label><input id=s><label for=y>Why you?</label><textarea id=y></textarea><label for=l>{LONG}</label><input id=l>
  <label for=i>Social Security Number</label><input id=i><label for=r>Resume</label><input id=r type=file>
  <button type=button id=back onclick="two.hidden=true;one.hidden=false">Previous</button><button id=send>Submit application</button></div></form>"""


def test_every_page_of_a_form_counts_and_the_record_shows_what_was_sent(conn, ctx):
    ctx.route("https://apply.acme.example/**", lambda r: r.fulfill(content_type="text/html", body="<h1>Thank you for applying!</h1>" if "thanks" in r.request.url else STEPS))
    job(conn, "g:1", url="https://apply.acme.example/steps")
    apply.open_(conn, ctx, "g:1", OPEN)
    apply.next_(conn, ctx, "g:1")
    apply.fill(conn, ctx, "g:1", {"Why you?": "The tool's words."})
    assert apply.done(conn, ctx, "g:1")["status"] == "filled"
    tab = window.find(ctx, conn.execute("SELECT tab FROM postings").fetchone()[0])
    typed(tab, "#y", "The user's own words.")
    typed(tab, "#l", "Fridays")
    typed(tab, "#i", "123-45-6789")
    tab.wait_for_timeout(500)
    tab.click("#back")
    typed(tab, "#n", "2 weeks")
    tab.check("#u")  # nobody can say what it asks, so it is not offered
    tab.wait_for_timeout(500)
    tab.click("text=Next")
    tab.click("#send")
    tab.wait_for_url("**/thanks*")
    apply.sync(conn, ctx)
    assert sorted(changes(conn)) == [("Notice period", "", "2 weeks"), (LONG, "", "Fridays")]
    learn.decide(conn, [e["n"] for e in learn.waiting(conn)], True)
    assert answers.known([{"key": LONG, "kind": "text", "options": [], "required": False, "value": ""}])[LONG]["value"] == "Fridays"
    said = json.loads((learn._record("g:1")).read_text())
    assert "6789" not in json.dumps(said) and "Social Security Number" in json.dumps(said)
    assert [q for rows in said.values() if isinstance(rows, list) for q in rows if q[0] in ("Why you?", "Notice period")] == [["Notice period", "2 weeks"], ["Why you?", "The user's own words."]]
