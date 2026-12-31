import json
from datetime import datetime
from pathlib import Path

import pytest

from autoapply import __main__ as cli
from autoapply import apply, captcha, db, forms, keys, outreach, page, settings, tailor, window

PAGES = (Path(__file__).parent / "pages").as_uri()
NOW = datetime(2026, 12, 24, 9)
OPEN = lambda url: {"open": True}
FORM = """<form onsubmit="window.sent=(window.sent||0)+1;event.preventDefault();AFTER"><label for=a>First name *</label><input id=a>
  <label for=b>Why us? *</label><textarea id=b></textarea><label for=r>Resume</label><input id=r type=file>EXTRA<button>Submit application</button></form>"""
THANKS = "document.body.innerHTML='<h1>Thank you for applying!</h1>'"


def job(conn, id, status="tailored", url=PAGES + "/form.html", tab=None, filled_at=None):
    conn.execute("INSERT INTO postings (id, dedup_key, source, company, title, url, status, tab, filled_at) VALUES (?,?,'list','Acme','ML Intern',?,?,?,?)", (id, id, url, status, tab, filled_at))
    conn.commit()
    (tailor.out_dir(id) / "Jordan_Rivera_Resume.pdf").write_text("x")


def filled(conn, ctx, id="g:1", after=THANKS, extra=""):
    """A job whose form is filled and waits in its tab."""
    page = ctx.new_page()
    page.set_content(FORM.replace("AFTER", after).replace("EXTRA", extra))
    job(conn, id, "filled", tab=window.tab_id(page))
    apply.fill(conn, ctx, id, {"First name": "Jordan", "Why us?": "The robots."})
    return page


def status(conn, id="g:1"):
    return conn.execute("SELECT status FROM postings WHERE id=?", (id,)).fetchone()[0]


def test_open_fill_done(conn, ctx):
    job(conn, "g:1")
    got = apply.open_(conn, ctx, "g:1", OPEN)
    assert got["status"] == "open" and got["filled"]["First Name"] == "Jordan" and got["filled"]["Country"] == "United States"
    assert got["filled"]["Race"] == "White"  # this question showed up only after another answer
    left = {q["key"]: q for q in got["left"]}
    assert "Why us?" in left and "I have read the terms" in left and "Austin" not in left
    out = apply.done(conn, ctx, "g:1")
    assert out["status"] == "needs_you" and "Why us?" in out["note"] and "First Name" not in out["note"]
    page = window.find(ctx, conn.execute("SELECT tab FROM postings").fetchone()[0])
    assert page.evaluate("window.sent || 0") == 0
    out = apply.fill(conn, ctx, "g:1", {"I have read the terms": True, "Why us?": "x", "School": "State University of Lakeside North"})
    assert list(out["failed"]) == ["I have read the terms"] and "I have read the terms" in apply.done(conn, ctx, "g:1")["note"]  # a consent is the user's
    page.check("#t")
    assert apply.done(conn, ctx, "g:1")["status"] == "filled"
    kept = json.loads((tailor.out_dir("g:1") / "answers.json").read_text())
    assert ["Why us?", "x"] in next(iter(kept.values())) and ["School", "State University of Lakeside - North"] in next(iter(kept.values())) and (tailor.out_dir("g:1") / "form.png").exists()


def test_the_ai_cannot_answer_a_legal_question_the_user_left_open(conn, ctx, home):
    saved = json.loads((home / "answers.json").read_text())
    (home / "answers.json").write_text(json.dumps({k: v for k, v in saved.items() if k not in ("work_now", "sponsor", "sponsor_named", "work_without", "us_person", "race")}))
    job(conn, "g:1")
    apply.open_(conn, ctx, "g:1", OPEN)
    tab = ctx.pages[-1]
    tab.evaluate("more.hidden = true")
    out = apply.fill(conn, ctx, "g:1", {"Need a visa?": "No", "Why us?": "x", "Hispanic or Latino?": "Yes", "Race": "Asian"})  # race is not on the page yet
    assert set(out["failed"]) == {"Need a visa?", "Race"} and "the user answers it" in out["failed"]["Race"] and "Need a visa?" in apply.done(conn, ctx, "g:1")["note"]
    assert out["chose"] == {"Hispanic or Latino?": "No"}  # the saved answer, not the one that was sent
    assert tab.evaluate("[document.querySelectorAll('[name=v]:checked').length, r.selectedIndex, document.querySelector('[name=h]').checked]") == [0, 0, True]


def test_a_place_for_a_letter_is_shown_until_there_is_one(conn, ctx):
    page = ctx.new_page()
    page.set_content("<label for=a>Why us?</label><input id=a><label for=c>Cover letter</label><input id=c type=file>")
    job(conn, "g:1", tab=window.tab_id(page))
    r = conn.execute("SELECT * FROM postings").fetchone()
    assert [q["key"] for q in apply._auto(page, r)["left"]] == ["Why us?", "Cover Letter"]
    (tailor.out_dir("g:1") / "Jordan_Rivera_Cover_Letter.pdf").write_text("x")
    apply.fill(conn, ctx, "g:1", {})
    assert [q["key"] for q in apply._auto(page, r)["left"]] == ["Why us?"] and page.evaluate("c.files[0].name") == "Jordan_Rivera_Cover_Letter.pdf"


def test_the_letter_of_this_job_goes_in_a_text_box_that_asks_for_one(conn, ctx):
    page = ctx.new_page()
    page.set_content("<label for=a>Cover letter (paste it here)</label><textarea id=a></textarea><label for=b>In lieu of a cover letter, why us?</label><textarea id=b></textarea>")
    job(conn, "g:1", tab=window.tab_id(page))
    (tailor.out_dir("g:1") / "cover.txt").write_text("Hello Acme team,\n\nI am applying.\n")
    out = apply._auto(page, conn.execute("SELECT * FROM postings").fetchone())
    assert page.evaluate("[a.value, b.value]") == ["Hello Acme team,\n\nI am applying.", ""] and [q["key"] for q in out["left"]] == ["In lieu of a cover letter, why us?"]


def test_a_box_of_the_site_that_reports_a_failure_stops_the_form(conn, ctx):
    page = ctx.new_page()
    page.set_content("""<label for=a>Name</label><input id=a value=Jo><label for=r>Resume</label><input id=r type=file><button type=button onclick="document.title += 'n'">Next</button>
        <div role=dialog>We use cookies. Some cannot be switched off.</div><div role=dialog id=d hidden><p style="position:fixed">Cannot upload resume.<br>Please try again in a while.</p></div>""")
    job(conn, "g:1", tab=window.tab_id(page))
    (tailor.out_dir("g:1") / "Jordan_Rivera_Resume.pdf").write_text("x")
    page.evaluate("d.hidden = false")
    with pytest.raises(ValueError, match="the page says: Cannot upload resume. Please try again in a while."):
        apply.next_(conn, ctx, "g:1")
    assert page.title() == "" and "Cannot upload" in apply.done(conn, ctx, "g:1")["note"]
    page.evaluate("d.hidden = true")
    apply.next_(conn, ctx, "g:1")
    assert page.title() == "n"


def test_open_refuses_a_job_without_a_resume_and_marks_closed_ones(conn, ctx):
    job(conn, "g:1", "picked")
    (tailor.out_dir("g:1") / "Jordan_Rivera_Resume.pdf").unlink()
    job(conn, "g:2")
    job(conn, "g:3", "applied")
    with pytest.raises(ValueError, match="no resume"):
        apply.open_(conn, ctx, "g:1", OPEN)
    with pytest.raises(ValueError, match="applied"):
        apply.open_(conn, ctx, "g:3", OPEN)
    assert apply.open_(conn, ctx, "g:2", lambda u: {"open": False})["status"] == "closed" and ctx.pages == []


def test_by_default_only_the_user_submits(conn, ctx):
    page = filled(conn, ctx)
    with pytest.raises(ValueError, match="you press Submit yourself"):
        apply.submit(conn, ctx, "g:1")
    assert page.evaluate("window.sent || 0") == 0 and status(conn) == "filled"


def test_submit_needs_a_yes_to_exactly_these_answers(conn, ctx):
    settings.save({"submit": "ask"})
    page = filled(conn, ctx)
    with pytest.raises(ValueError, match="not approved"):
        apply.submit(conn, ctx, "g:1")
    with pytest.raises(ValueError, match="not the ones that were reviewed"):
        apply.approve(conn, ctx, "g:1", "wrong")
    seen = apply.review(conn, ctx, "g:1")
    assert ["Why us?", "The robots."] in next(iter(seen["answers"].values()))
    apply.approve(conn, ctx, "g:1", seen["code"])
    page.fill("#b", "Something else.")  # changed after the yes
    with pytest.raises(ValueError, match="not approved, or the answers changed"):
        apply.submit(conn, ctx, "g:1")
    apply.approve(conn, ctx, "g:1", apply.review(conn, ctx, "g:1")["code"])
    apply.fill(conn, ctx, "g:1", {"Why us?": "Third text."})  # a new answer takes the yes back
    with pytest.raises(ValueError, match="not approved"):
        apply.submit(conn, ctx, "g:1")
    assert page.evaluate("window.sent || 0") == 0
    apply.approve(conn, ctx, "g:1", apply.review(conn, ctx, "g:1")["code"])
    assert apply.submit(conn, ctx, "g:1")["status"] == "applied" and page.evaluate("window.sent") == 1
    assert (tailor.out_dir("g:1") / "confirmation.png").exists()


def test_a_new_resume_takes_the_yes_back(conn, ctx):
    settings.save({"submit": "ask"})
    page = filled(conn, ctx, extra="<label for=t>Upload a transcript</label><input id=t type=file>")
    (tailor.out_dir("g:1") / "Jordan_Rivera_Cover_Letter.pdf").write_text("x")  # the form has no place for it
    seen = apply.review(conn, ctx, "g:1")
    assert list(seen["files"]) == ["Resume"] and "files" not in seen["answers"]
    apply.approve(conn, ctx, "g:1", seen["code"])
    new = tailor.out_dir("g:1") / "Jordan_Rivera_Resume.pdf"
    new.write_text("another")
    with pytest.raises(ValueError, match="run form open again"):
        apply.submit(conn, ctx, "g:1")
    assert "open again" in cli._new_file(conn, conn.execute("SELECT * FROM postings").fetchone(), {"pdf": str(new)})["note"]
    assert tuple(conn.execute("SELECT status, approved FROM postings").fetchone()) == ("tailored", None) and page.evaluate("window.sent || 0") == 0
    conn.execute("UPDATE postings SET status='check_first'")
    with pytest.raises(ValueError, match="only a picked job"):
        cli._picked(conn, "g:1")


def test_a_form_that_takes_the_file_box_away_still_has_the_file(conn, ctx):  # Greenhouse shows a bar while it uploads, then the name
    settings.save({"submit": "ask"})
    page = filled(conn, ctx, extra="<script>r.onchange = () => { const b = document.createElement('b'); r.replaceWith(b); setTimeout(() => b.textContent = 'Jordan_Rivera_Resume.pdf', 400) }</script>")
    page.get_by_text("Jordan_Rivera_Resume.pdf").wait_for()
    assert apply.done(conn, ctx, "g:1")["status"] == "filled" and list(apply.review(conn, ctx, "g:1")["files"]) == ["Resume"]


def test_a_greyed_out_send_button_means_something_is_missing(conn, ctx):
    page = filled(conn, ctx)
    assert apply.done(conn, ctx, "g:1")["status"] == "filled"
    page.evaluate("document.querySelector('button').setAttribute('aria-disabled', 'true')")
    out = apply.done(conn, ctx, "g:1")
    assert out["status"] == "needs_you" and "greyed out" in out["note"]


def test_a_page_too_long_for_a_picture_is_marked_all_the_same(conn, ctx, monkeypatch):
    settings.save({"submit": "auto"})
    page = filled(conn, ctx)
    monkeypatch.setattr(type(page), "screenshot", lambda *a, **k: 1 / 0)
    assert apply.done(conn, ctx, "g:1")["status"] == "filled" and apply.submit(conn, ctx, "g:1")["status"] == "applied"


def test_a_newsletter_box_is_not_an_application(conn, ctx):
    page = ctx.new_page()
    page.set_content("<label for=a>Email address</label><input id=a><button>Submit</button>")
    job(conn, "g:1", tab=window.tab_id(page))
    apply.fill(conn, ctx, "g:1", {"Email address": "jordan.rivera@example.edu"})
    out = apply.done(conn, ctx, "g:1")
    assert out["status"] == "needs_you" and "the resume went in nowhere" in out["note"]


def test_every_page_at_one_address_is_kept(conn, ctx):
    page = ctx.new_page()
    first, second = "<label for=a>Why us?</label><input id=a><label for=b>City</label><input id=b>", "<label for=a>Which team?</label><input id=a>"
    page.set_content(first)
    job(conn, "g:1", "filled", tab=window.tab_id(page))
    apply.fill(conn, ctx, "g:1", {"Why us?": "The robots."})
    page.set_content(second)
    apply.fill(conn, ctx, "g:1", {"Which team?": "Arms"})
    page.set_content(first)  # one page back
    apply.fill(conn, ctx, "g:1", {"Why us?": "The arms."})
    assert list(apply.review(conn, ctx, "g:1")["answers"].values()) == [[["Why us?", "The arms."]], [["Which team?", "Arms"]]]


def test_every_page_is_kept_when_each_has_the_box_for_the_resume(conn, ctx):
    page, box = ctx.new_page(), "<label for=r>Resume</label><input id=r type=file>"
    page.set_content(f"<label for=a>Why us?</label><input id=a>{box}")
    job(conn, "g:1", "filled", tab=window.tab_id(page))
    apply.fill(conn, ctx, "g:1", {"Why us?": "The robots."})
    page.set_content(f"<label for=a>Which team?</label><input id=a>{box}")
    apply.fill(conn, ctx, "g:1", {"Which team?": "Arms"})
    pdf = ["Resume", "Jordan_Rivera_Resume.pdf"]
    assert list(apply.review(conn, ctx, "g:1")["answers"].values()) == [[["Why us?", "The robots."], pdf], [["Which team?", "Arms"], pdf]]


def test_an_id_number_stays_on_the_page(conn, ctx, monkeypatch):
    page = ctx.new_page()
    page.set_content("<label for=a>Social Security Number</label><input id=a value=123-45-6789><label for=b>Date of birth</label><input id=b type=date value=2004-05-06><label for=c>City</label><input id=c value=Lakeside>")
    job(conn, "g:1", "filled", tab=window.tab_id(page))
    out = json.dumps([apply.fields(conn, ctx, "g:1"), apply.review(conn, ctx, "g:1")]) + apply._record("g:1").read_text()
    assert "Lakeside" in out and "6789" not in out and "2004" not in out
    seen = set()
    for number in ("123-45-6789", "987-65-4321"):
        page.fill("#a", number)
        apply._picture(page, "g:1", "form.png")
        seen.add((tailor.out_dir("g:1") / "form.png").read_bytes())
    assert len(seen) == 1  # the box is painted over
    monkeypatch.setattr(apply.workday, "step", lambda page: "Review")  # the answers stand there as text, each under its question
    page.set_content("<p>City</p><p>Lakeside</p><p>Social Security Number</p><p>123-45-6789</p>")
    out = json.dumps(apply.review(conn, ctx, "g:1")["answers"]["Review"])
    assert "Lakeside" in out and "6789" not in out


def test_submit_is_pressed_once_and_an_unclear_end_is_the_users(conn, ctx):
    settings.save({"submit": "auto"})
    page = filled(conn, ctx, after="")
    out = apply.submit(conn, ctx, "g:1", wait=1)
    assert out["status"] == "check_first" and "no confirmation" in out["note"] and page.evaluate("window.sent") == 1
    conn.execute("UPDATE postings SET status='filled'")
    with pytest.raises(ValueError, match="already pressed"):
        apply.submit(conn, ctx, "g:1", wait=1)
    assert page.evaluate("window.sent") == 1


@pytest.mark.parametrize("extra, why", [
    ("<label for=c>Phone *</label><input id=c>", "Phone"),
    ('<iframe title="reCAPTCHA" src="https://www.google.test/recaptcha/api2/anchor" width=304 height=78></iframe>', "CAPTCHA"),
    ("<button>Submit application</button>", "not clear which button")])
def test_submit_stops_before_the_click(conn, ctx, extra, why):
    settings.save({"submit": "auto"})
    page = filled(conn, ctx, extra=extra)
    out = apply.submit(conn, ctx, "g:1")
    assert out["status"] == "needs_you" and why in out["note"] and page.evaluate("window.sent || 0") == 0


def test_submit_keeps_going_when_the_captcha_is_solved(conn, ctx, monkeypatch):
    settings.save({"submit": "auto"})
    extra = ('<div class="g-recaptcha" data-sitekey="6LxTestKey12345678">'
             '<iframe title="reCAPTCHA" src="https://www.google.test/recaptcha/api2/anchor" width=304 height=78></iframe>'
             '<input name="g-recaptcha-response" oninput="window.fired=this.value"></div>')
    page = filled(conn, ctx, extra=extra)
    monkeypatch.setattr(keys, "get", lambda name: "k-test")
    monkeypatch.setattr(captcha.http, "fetch_json",
                        lambda url, body=None, timeout=30: {"status": "ok", "taskId": 1} if "create" in url
                        else {"status": "ready", "solution": {"token": "tok-9"}})
    out = apply.submit(conn, ctx, "g:1")
    assert out["status"] == "applied" and page.evaluate("window.fired") == "tok-9"


def test_submit_holds_to_the_daily_limit(conn, ctx):
    settings.save({"submit": "auto", "submit_per_day": 1})
    filled(conn, ctx, "g:1")
    second = filled(conn, ctx, "g:2")
    assert apply.submit(conn, ctx, "g:1")["status"] == "applied"
    with pytest.raises(ValueError, match="limit of 1"):
        apply.submit(conn, ctx, "g:2")
    assert second.evaluate("window.sent || 0") == 0


def test_sync(conn, ctx):
    def tab(html):
        p = ctx.new_page()
        p.set_content(html)
        return window.tab_id(p)
    day = NOW.isoformat()
    job(conn, "sent", "filled", tab=tab("<h1>Thank you for applying!</h1>"), filled_at=day)
    job(conn, "trap", "filled", tab=tab("<p>Thank you for applying. Fill this in:</p><label>Name<input></label>"), filled_at=day)
    job(conn, "gone", "filled", tab="nope", filled_at=day)
    job(conn, "old", "needs_you", tab=tab("<label>Name<input></label>"), filled_at="2026-12-16T09:00")
    job(conn, "shut", "filled", tab="nope", filled_at="2026-12-16T09:00")  # a closed tab waits longer: it may have been submitted
    job(conn, "text", "check_first", tab=tab("<p>Every application received by Jan 5 is reviewed.</p>"), filled_at=day)
    job(conn, "cut", "tailored", tab=tab("<label>Name<input></label>"))
    job(conn, "died", "submitting", tab=tab("<label>Name<input></label>"), filled_at=day)  # the run stopped after the click
    ctx.route("https://acme.wd5.myworkdayjobs.com/**", lambda r: r.fulfill(content_type="text/html", body="<h1>Start Your Application</h1>"))
    for id, was, path in (("lost", "needs_you", "/x/job/A/B_R1/apply"), ("home", "filled", "/x/job/A/B_R1")):
        p = ctx.new_page()
        p.goto("https://acme.wd5.myworkdayjobs.com" + path)
        job(conn, id, was, tab=window.tab_id(p), filled_at=day)
    rows = apply.sync(conn, ctx, NOW)
    got = {k: [r["id"] for r in v] for k, v in rows.items()}
    assert got == {"applied": ["sent"], "expired": ["old"], "gone": ["gone", "shut"], "open": ["trap", "text", "died", "home"], "unfinished": ["cut", "lost"]}
    assert status(conn, "died") == "check_first" and len(ctx.pages) == 7
    assert [r["status"] for r in rows["open"]] == ["filled", "check_first", "submitting", "filled"]
    html = page.render(conn, today=NOW.date())
    assert "Too late" in html and "after 7 days" in html  # said, not dropped in silence


def test_a_wrong_workday_password_is_tried_once_then_asked_about(conn, ctx, monkeypatch):
    job(conn, "w:1", url="https://acme.wd5.myworkdayjobs.com/x/job/A/B_R1")
    tries = []
    monkeypatch.setattr(apply.workday, "open_form", lambda page, url, user, sign_in, make: tries.append((user, sign_in)) or "guest")
    monkeypatch.setattr(apply, "_page", lambda page, r: {})
    for _ in range(2):
        assert apply.open_(conn, ctx, "w:1", OPEN)["status"] == "open"
    assert tries == [("jordan.rivera@example.edu", True), ("jordan.rivera@example.edu", False)]
    assert 'key set "Workday - acme"' in conn.execute("SELECT text FROM questions").fetchone()[0]


def test_a_guest_form_at_review_is_ready_and_a_question_put_off_is_not_shown(conn, ctx, monkeypatch, capsys):
    job(conn, "w:1")
    apply.open_(conn, ctx, "w:1", OPEN)
    monkeypatch.setattr(apply.workday, "step", lambda page: "Review")
    monkeypatch.setattr(apply.workday, "is_guest", lambda page: True)
    monkeypatch.setattr(apply.forms, "missing", lambda page, files: [])
    out = apply.done(conn, ctx, "w:1")
    assert out["status"] == "filled" and "submit this one first" in out["note"] and "submit this one first" in page.render(conn)
    for action, shown in (("add", True), ("later", False), ("add", False)):
        cli.main(["ask", action, "Which GPA?"])
        assert ("Which GPA?" in json.loads(capsys.readouterr().out)) is shown and ("Which GPA?" in page.render(conn)) is shown


def test_an_answer_counts_only_for_a_sent_application(conn):
    job(conn, "g:1", "filled")
    with pytest.raises(ValueError, match="only a job you applied to"):
        apply.outcome(conn, "g:1", "interview")
    apply.mark(conn, "g:1", "applied")
    apply.outcome(conn, "g:1", "interview")
    got = page.track(conn)
    assert got["applied"] == 1 and got["interview"] == 1 and got["what_works"]["source"] == {"list": {"applied": 1, "interviews": 1}}


def test_page_and_export_never_run_what_a_posting_says(conn, tmp_path):
    job(conn, "g:1", "filled")
    job(conn, "g:2", "applied")
    conn.execute("UPDATE postings SET title='<script>x</script>', fit=80, fit_reason='<b>r', url='javascript:alert(1)' WHERE id='g:1'")
    apply.mark(conn, "g:2", "applied")
    conn.execute("UPDATE postings SET company='=HYPERLINK(1)' WHERE id='g:2'")
    conn.execute("INSERT INTO questions VALUES ('GPA?', 0, '2026-12-24')")
    html = page.render(conn, "me")
    assert "<script>" not in html and "<b>r" not in html and "javascript:" not in html
    for part in ("Ready to submit", "press Submit there", "GPA?", "1 application, 1 in the last 7 days"):
        assert part in html
    page.export(conn, tmp_path / "a.csv")
    assert "'=HYPERLINK(1)" in (tmp_path / "a.csv").read_text()


def test_export_writes_over_nothing_but_its_own_file(conn, tmp_path, capsys):
    mine = tmp_path / "grades.csv"
    mine.write_text("course,grade\n")
    for f in (mine, tmp_path / "profile.md", tmp_path / "new.txt"):
        assert "a new .csv file" in run(capsys, "export", str(f))
    assert mine.read_text() == "course,grade\n" and not (tmp_path / "new.txt").exists()
    for _ in range(2):
        cli.main(["export", str(tmp_path / "a.csv")])


def test_the_today_page_is_written_without_a_window_too(conn, capsys, monkeypatch):
    def no_window():
        raise RuntimeError("no display")
    monkeypatch.setattr(cli.window, "attached", no_window)
    cli.main(["today"])
    out = json.loads(capsys.readouterr().out)
    assert "no display" in out["note"] and "Today" in Path(out["page"]).read_text(encoding="utf-8")


def run(capsys, *args):
    with pytest.raises(SystemExit):
        cli.main(list(args))
    return json.loads(capsys.readouterr().out)["error"]


def test_cli_errors_are_one_line_of_json_and_files_stay_private(conn, capsys, tmp_path_factory):
    outside = tmp_path_factory.mktemp("elsewhere") / "x.json"
    outside.write_text("[]")
    assert "unknown job id" in run(capsys, "show", "nope")
    assert "must be in" in run(capsys, "fit", "--file", str(outside))
    assert "unknown, not approved" in run(capsys, "message", "claim", "9")
    settings.save({"linkedin_send": False})
    assert "turned off" in run(capsys, "linkedin", "check")


def test_one_bad_item_does_not_lose_the_rest(conn, home, capsys):
    (home / "messages.json").write_text(json.dumps([{"channel": "email"}, "text", {"contact_id": 1, "posting_id": "g:1", "channel": "email"}]))
    cli.main(["draft", "add", "--file", str(home / "messages.json")])
    assert [bool(r["error"]) for r in json.loads(capsys.readouterr().out)] == [True] * 3


def test_drafts_of_a_job_not_applied_to_are_listed_for_later(conn, capsys):
    c = outreach.add_contact(conn, "Acme", "Ann Lee", "Engineer", "alum", "ann@acme.example", "published")
    ids = []
    for id, status in (("g:1", "applied"), ("g:2", "filled")):
        job(conn, id, status)
        ids.append(outreach.queue(conn, c, id, "email", db.today(), "Short note.", "Hi"))
        c = outreach.add_contact(conn, "Acme", "Bo Ray", "Engineer", "alum", "bo@acme.example", "published")
    cli.main(["message", "ready"])
    out = json.loads(capsys.readouterr().out)
    assert [[r["id"] for r in out[k]] for k in ("ready", "later")] == [[ids[0]], [ids[1]]] and out["later"][0]["posting_status"] == "filled"


def test_the_daily_run_cannot_do_what_needs_the_user(conn, capsys, monkeypatch):
    monkeypatch.setenv("AUTOAPPLY_UNATTENDED", "1")
    for args in (["add", "https://x.test"], ["approve", "g:1", "x"], ["message", "approve", "1"], ["linkedin", "send", "1"], ["key", "list"], ["schedule", "off"], ["settings", "per_day=50"], ["submit", "g:1"], ["setup"], ["export", "x.csv"]):
        assert "needs the user" in run(capsys, *args)
    cli.main(["settings"])
    assert json.loads(capsys.readouterr().out)["submit"] == "me"


def test_how_far_it_may_go_is_changed_only_on_the_setup_page(home, capsys):
    for change in ("submit=auto", "linkedin_send=yes", "terms_boxes=yes", "signature=yes"):
        assert "setup page" in run(capsys, "settings", "per_day=5", change)
    assert settings.load()["submit"] == "me" and settings.load()["per_day"] == 10


def test_forms_module_is_the_only_place_that_clicks_buttons():
    assert forms.ALLOWED.isdisjoint({"submit", "submit application", "send"})
