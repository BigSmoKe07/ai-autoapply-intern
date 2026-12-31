"""One application at a time: open its tab, fill it, move on, and send it only when the user's setting allows that."""
import contextlib
import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from autoapply import accounts, answers, boards, captcha, db, forms, learn, paths, profile, settings, tailor, window, workday

TAB_DAYS, GONE_DAYS = 7, 14
OPEN = ("filled", "needs_you", "check_first")  # these jobs have a tab
NEXT = ("next", "continue", "save and continue", "save & continue")
VERIFY, MAIL, CODE = "Workday wants the account confirmed by email", "the site has mailed a link to confirm the account", "the site has mailed a code"
WHY = {"verify": VERIFY, "mail": MAIL, "code": CODE, "exists": "an account exists and the saved password does not open it", "stuck": "the sign-in page did not look as expected",
       "none": "the site wants an account; sign in there yourself. The tool makes one only when you allow that on the setup page, and only in job systems it knows",
       "no form": "no form found on the page; it may need a sign-in, or you to press Apply"}
OWN = "a legal or personal question, a consent or a signature that no saved answer settles; the user answers it in the tab, or on the setup page when it has that question"
UNCLEAR = "Submit was pressed but no confirmation showed; look at the tab before you do anything else"
DONE = re.compile(r"application (?:has been |was )(?:successfully )?(?:submitted|received)|(?:^|\n)\W*application (?:submitted|received)\W*(?:\n|$)|thank(?:s| you) for (?:applying|your application|submitting)"
                  r"|we(?:'ve| have) received your application|successfully (?:submitted|applied)", re.I)


def mark(conn, id, status, note=None):
    db.row(conn, id)
    conn.execute("UPDATE postings SET status=?, note=? WHERE id=?", (status, note, id))
    if status in OPEN:  # starts the clock that expires it
        conn.execute("UPDATE postings SET filled_at=COALESCE(filled_at, ?) WHERE id=?", (db.now(), id))
    if status == "applied":
        conn.execute("UPDATE postings SET applied_at=COALESCE(applied_at, ?) WHERE id=?", (db.now(), id))
    conn.commit()
    return {"id": id, "status": status, "note": note}


def outcome(conn, id, what):
    """What the company answered: interview, offer or rejected."""
    if db.row(conn, id)["status"] != "applied":
        raise ValueError("only a job you applied to has an answer")
    conn.execute("UPDATE postings SET outcome=?, outcome_at=? WHERE id=?", (what, db.today(), id))
    conn.commit()
    return {"id": id, "outcome": what}


def _tab(conn, ctx, id):
    page = window.find(ctx, db.row(conn, id)["tab"])
    if page is None:
        raise ValueError(f"no open tab for {id}; run form open first")
    if stale(id):
        raise ValueError("the resume or the letter changed after this form was opened, so it holds the old one; run form open again")
    return page


def _sums(id):
    return {k: hashlib.sha256(Path(f).read_bytes()).hexdigest()[:16] for k, f in tailor.files(id).items()}


def stale(id):
    """The open form got a resume or a letter that is not the one on disk any more."""
    now = _sums(id)
    return any(now.get(k) != v for k, v in paths.load_json(_record(id), {}).get("files", {}).items())


def _record(id):
    return tailor.out_dir(id) / "answers.json"


def _note_answers(page, id):
    """Keep what each page of the form says now, and which files it holds: the user reviews it, and it stays as the record of what was sent."""
    kept, step = paths.load_json(_record(id), {}), workday.step(page)
    at = step or page.url.split("?")[0]
    if step == "Review":  # read-only: Workday shows everything as text there
        lines = [x for x in page.evaluate("(document.querySelector('[data-automation-id=applyFlowPage]') || document.body).innerText").splitlines() if x.strip()]
        now = [["page", answers.shown(before, "text", line)] for before, line in zip(["", *lines], lines, strict=False)]  # an answer stands under its question
    else:
        fields = forms.read(page)
        now, here = [[q["key"], answers.shown(q["key"], q["kind"], q["value"])] for q in fields if q["value"]], {q["key"] for q in fields}
        for k, f in tailor.files(id).items():  # Greenhouse takes the box away once it has the file and shows the name
            if Path(f).name not in json.dumps(now) and page.get_by_text(Path(f).name).count():
                now.append([k, Path(f).name])
                here.add(k)
        if not step:  # some forms show one page after the other at the same address
            names = {Path(f).name for f in tailor.files(id).values()}
            asks = lambda k: [key for key, v in kept[k] if v not in names] or [key for key, _ in kept[k]]  # a hidden box for the resume can be on every page
            seen = [k for k in kept if k == at or k.startswith(f"{at} #")]
            at = next((k for k in seen if 2 * sum(key in here for key in asks(k)) >= len(asks(k))), f"{at} #{len(seen) + 1}" if seen else at)
    kept[at] = now
    kept["files"] = {**_sums(id), **kept.get("files", {})}
    paths.save_json(_record(id), kept)
    return kept


def _mine(r, asked):
    """What the user saved for these questions."""
    return answers.known(asked, {k: r[k] for k in ("company", "source", "location")}, answers.load(), settings.load(), profile.load())


def _letter(r, asked):
    """This job's own letter for a text box that asks for one. "In lieu of a cover letter, why us?" does not."""
    text = tailor.out_dir(r["id"]) / "cover.txt"
    boxes = [q["key"] for q in asked if q["kind"] == "textarea" and not q["value"] and re.match(r"\W*(?:(?:please )?(?:paste|enter|type|write|add|include) )?(?:your |an? )?(?:optional )?cover letter\b[^?]*$", q["key"], re.I)]
    return {k: {"value": text.read_text(encoding="utf-8").strip()} for k in boxes if text.exists()}


def _auto(page, r):
    """Fill every question that a saved answer settles, and the files. Returns what is done and what is left to answer."""
    up, filled, failed, asked = tailor.files(r["id"]), {}, {}, None
    for _ in range(3):  # an answer can bring up another question
        asked = forms.read(page, options=True)
        known = {k: v for k, v in {**_mine(r, asked), **_letter(r, asked)}.items() if k not in filled and k not in failed}
        if not known and filled:
            break
        got = forms.fill(page, {k: v["value"] for k, v in known.items()}, up)
        failed |= {k: why for k, why in got["failed"].items() if k in known}
        filled |= {k: got["chose"].get(k, v["value"]) for k, v in known.items() if k in got["filled"]}
        if not known:
            break
    seen = {q["key"]: q for q in asked}
    now = forms.read(page)
    left = [{k: v for k, v in {**q, "options": q["options"] or seen.get(q["key"], q)["options"], "tried": failed.get(q["key"])}.items() if v not in (None, [], "") and k not in ("n", "value")}
            for q in now if not q["value"] and (q["kind"] != "file" or "Cover Letter" not in up and re.search("cover", q["key"], re.I))]
    left += [{"key": k, "tried": failed[k]} for k in failed.keys() - {q["key"] for q in now}]
    _note_answers(page, r["id"])
    return {"filled": filled, "left": left, "missing": forms.missing(page, {} if workday.step(page) else up)}


def open_(conn, ctx, id, details=boards.details):
    """Open the form in its own tab and fill what the saved answers settle."""
    r = db.row(conn, id)
    if r["status"] not in ("picked", "tailored", *OPEN):
        raise ValueError(f"{id} is {r['status']}; only a picked job is opened")
    if boards.HANDSHAKE.search(r["url"]):
        raise ValueError(boards.NOT_HANDSHAKE)
    if "Resume" not in tailor.files(id):
        raise ValueError(f"no resume for {id} yet; make it first")
    if details(r["url"])["open"] is False:
        return mark(conn, id, "closed")
    page = window.find(ctx, r["tab"]) or ctx.new_page()
    learn.collect(conn, page, id)
    learn.stop(id)
    # back to tailored until form done, so a run cut off here never shows an empty form as ready
    conn.execute("UPDATE postings SET tab=?, status='tailored', note=NULL, filled_at=NULL, approved=NULL WHERE id=?", (window.tab_id(page), id))
    conn.commit()
    _record(id).unlink(missing_ok=True)
    ask = lambda name: f"{r['company']}: you already have an account there. Save its password with: uv run autoapply key set \"{name}\""
    # while that question is open the saved password is known to be wrong: more tries could lock the account
    bad = lambda name: conn.execute("SELECT 1 FROM questions WHERE text=?", (ask(name),)).fetchone() is not None
    if workday.is_workday(r["url"]):
        name = workday.site(r["url"])
        got, say = workday.open_form(page, r["url"], answers.load().get("email") or profile.load()["email"], sign_in=not bad(name), make=settings.load()["accounts"]), None
    else:
        got, say, name = _enter(page, r, bad)
    if got in ("guest", "exists"):
        conn.execute("INSERT OR IGNORE INTO questions (text, asked) VALUES (?, ?)", (ask(name), db.today()))
        conn.commit()
    if got == "closed":
        page.close()
        return mark(conn, id, "closed")
    if got not in ("ok", "guest"):
        return mark(conn, id, "needs_you", ": ".join(filter(None, (WHY[got], say))))
    return {"id": id, "status": "open", "url": page.url, **_page(page, r)}


def _enter(page, r, bad):
    """Open the form anywhere but on Workday, through the site's account page if there is one. Returns as accounts.enter() does, or "no form"."""
    found = forms.open_form(page, r["url"])
    if page.locator(accounts.PASSWORD).count() or accounts.asks_email(page):
        got, say, name = accounts.enter(page, r, bad)
        if got == "form":
            return "ok", None, name
        if got != "ok":
            return got, say, name
        if page.locator(accounts.PASSWORD).count() or not page.locator(forms.FILES).count():  # signed in, but not at the form
            found = forms.open_form(page, r["url"])
            if forms.wants_account(page):
                return "stuck", "it asks to sign in again", name
    return "ok" if found else "no form", None, None


def _page(page, r):
    """Fill the page that shows: on Workday's experience page from the resume, elsewhere from the saved answers."""
    left, chose, step = [], {}, workday.step(page)
    if not step:
        accounts.fill_password(page)
    if step == "My Experience":
        data, pdf = tailor.saved(r["id"]), tailor.files(r["id"])["Resume"]
        if not workday.has_experience(page, data) or forms.missing(page):  # or a first try stopped halfway
            left = workday.fill_experience(page, data, pdf, chose)
    return {**({"step": step} if step else {}), **({"waits_for": CODE} if not step and page.evaluate(forms.CODE) else {}), **_auto(page, r), **({"check": chose} if chose else {}), **({"not_entered": left} if left else {})}


def verify(conn, ctx, id, link="", code=""):
    """Do what the site's mail asks for, open its link or type its code, then go on with the form."""
    r, page = db.row(conn, id), _tab(conn, ctx, id)
    if code:
        accounts.type_code(page, code)
        if forms.has_form(page) and not forms.wants_account(page):
            conn.execute("UPDATE postings SET status='tailored', note=NULL WHERE id=?", (id,))
            conn.commit()
            return {"id": id, "status": "open", "url": page.url, **_page(page, r)}
        return open_(conn, ctx, id)
    if r["note"] not in (VERIFY, MAIL):
        raise ValueError(f"{id} is not waiting for an account confirmation")
    if not (workday.is_activation(link, r["url"]) if r["note"] == VERIFY else urlparse(link)[:2] == ("https", urlparse(page.url).netloc)):
        raise ValueError("this link does not go to the site that wants the account confirmed")
    page.goto(link, wait_until="domcontentloaded")
    page.wait_for_timeout(6000)
    return open_(conn, ctx, id)


def fields(conn, ctx, id):
    page = _tab(conn, ctx, id)
    return {"id": id, "step": workday.step(page), "fields": [{**{k: v for k, v in q.items() if k != "n"}, "value": answers.shown(q["key"], q["kind"], q["value"])} for q in forms.read(page, options=True)]}


def fill(conn, ctx, id, given):
    """Put in answers: {the question exactly as listed: text, or a list for several boxes, or true for one box}.
    A legal or personal question, a consent and a signature take only what the user saved, whatever is given here."""
    page, r, st = _tab(conn, ctx, id), db.row(conn, id), settings.load()
    learn.collect(conn, page, id)
    conn.execute("UPDATE postings SET approved=NULL WHERE id=?", (id,))
    conn.commit()
    asked = [{**q, "value": ""} for q in forms.read(page, options=given) if q["key"] in given]
    asked += [{"key": k, "kind": "text", "options": [], "required": False, "value": ""} for k in given if k not in {q["key"] for q in asked}]  # one that another answer brings up
    mine, guarded = _mine(r, asked), {q["key"] for q in asked if answers.protected(q, st, r["company"])}
    own = {k: mine[k]["value"] for k in guarded if k in mine}
    out = forms.fill(page, {k: own.get(k, v) for k, v in given.items() if k in own or k not in guarded}, {} if workday.step(page) else tailor.files(id))
    out["chose"] = {**{k: v for k, v in own.items() if v != given[k]}, **out["chose"]}
    out["failed"] = {**out["failed"], **dict.fromkeys(guarded - own.keys(), OWN)}
    _note_answers(page, id)
    if learn.running(id):  # what was put in now is not the user's change
        learn.start(page, id)
    return {"id": id, **out}


def _next_button(page):
    return next((b for b in page.get_by_role("button").all() if b.is_visible() and forms.label_of(b) in NEXT), None)


def next_(conn, ctx, id):
    """Go to the form's next page and fill what the saved answers settle there."""
    r, page, got = db.row(conn, id), _tab(conn, ctx, id), {}
    learn.collect(conn, page, id)
    _note_answers(page, id)
    if workday.step(page):
        got = workday.advance(page)
        if not got["moved"]:
            return {"id": id, **got}
    else:
        b = _next_button(page)
        if b is None:
            raise ValueError("no Next button on this page")
        if why := forms.trouble(page):
            raise ValueError(f"the page says: {why}")
        forms.press(page, b)
        page.wait_for_timeout(4000)
    out = {"id": id, **got, **({"step": "Review"} if workday.step(page) == "Review" else _page(page, r))}
    if learn.running(id):
        learn.start(page, id)
    return out


def _open_ends(page, id):
    """Everything that keeps this form from being sent."""
    step = workday.step(page)
    out = forms.missing(page, {} if step else tailor.files(id))
    if step and step != "Review":
        out.append(f"stopped at the page {step!r}")
    if not step and not forms.has_form(page):
        out.append("the form is not on the page")
    if not step and page.evaluate(forms.CODE):
        out.append(CODE)
    if not step and page.evaluate(forms.UNREAD):
        out.append("the data privacy statement; read and accept it")
    if not step and Path(tailor.files(id)["Resume"]).name not in json.dumps(paths.load_json(_record(id), {})):
        out.append("the resume went in nowhere; look if this is the application form at all")
    if not step and _next_button(page):
        out.append("another page follows; run form next")
    if not step and forms.greyed(page):
        out.append("the button that sends the form is greyed out, so something is still missing")
    if why := forms.trouble(page):
        out.append(f"the page says: {why}")
    return out


def _picture(page, id, name):
    """For the user's records. The browser refuses one of a very long page, and that must stop nothing."""
    for whole in (True, False):
        with contextlib.suppress(Exception):
            return page.screenshot(path=str(tailor.out_dir(id) / name), full_page=whole, mask=[forms._el(page, q) for q in forms.read(page) if answers.secret(q["key"])])


def done(conn, ctx, id):
    """Mark the job filled, or needs_you when something required is open. Keeps a picture and the answers next to the resume."""
    page = _tab(conn, ctx, id)
    learn.collect(conn, page, id)
    _note_answers(page, id)
    learn.start(page, id)
    missing = _open_ends(page, id)
    guest = "submit this one first: you are not signed in there, so Workday drops the form after some idle time" if workday.step(page) and workday.is_guest(page) else None
    _picture(page, id, "form.png")
    return mark(conn, id, "needs_you" if missing else "filled", "; ".join(missing + [guest] * bool(guest)) or None)


def _digest(answers_, url):
    return hashlib.sha256(json.dumps([url, answers_], sort_keys=True).encode()).hexdigest()[:12]


def review(conn, ctx, id):
    """What would be sent, read from the page as it is now, with a code that stands for exactly these answers and files."""
    r, page = db.row(conn, id), _tab(conn, ctx, id)
    if r["status"] != "filled":
        raise ValueError(f"{id} is {r['status']}; only a filled form is ready to review")
    learn.collect(conn, page, id)
    said = _note_answers(page, id)
    shown = {k: v for k, v in said.items() if k != "files"}
    held = {k: f for k, f in tailor.files(id).items() if Path(f).name in json.dumps(shown)}
    return {"id": id, "company": r["company"], "title": r["title"], "url": r["url"], "files": held, "answers": shown, "code": _digest(said, r["url"])}


def approve(conn, ctx, id, code):
    """The user has read the review and said yes to it."""
    if review(conn, ctx, id)["code"] != code:
        raise ValueError("the answers on the page are not the ones that were reviewed; review them again")
    conn.execute("UPDATE postings SET approved=? WHERE id=?", (code, id))
    conn.commit()
    return {"id": id, "approved": True}


def submit(conn, ctx, id, wait=25):
    """Send one application. Refuses unless the user's setting, the form and the day's limit all allow it. Never presses twice."""
    st, r = settings.load(), db.row(conn, id)
    if st["submit"] == "me":
        raise ValueError("your setting is that you press Submit yourself; the user changes that on the setup page: uv run autoapply setup")
    if r["status"] != "filled":
        raise ValueError(f"{id} is {r['status']}; only a filled form can be submitted")
    if r["submitted_at"]:
        raise ValueError(f"Submit was already pressed for this job at {r['submitted_at']}; a second time is yours to press")
    page = _tab(conn, ctx, id)
    if st["submit"] == "ask" and (not r["approved"] or review(conn, ctx, id)["code"] != r["approved"]):
        raise ValueError("not approved, or the answers changed since; review it with the user and approve it first")
    sent = conn.execute("SELECT count(*) FROM postings WHERE submitted_at LIKE ?", (db.today() + "%",)).fetchone()[0]
    if sent >= st["submit_per_day"]:
        raise ValueError(f"today's limit of {st['submit_per_day']} applications is reached")
    learn.collect(conn, page, id)
    _note_answers(page, id)
    missing = _open_ends(page, id)
    if missing:
        return mark(conn, id, "needs_you", "; ".join(missing))
    if page.evaluate(forms.CAPTCHA) and not captcha.solve(page):
        return mark(conn, id, "needs_you", "the page has a CAPTCHA; solve it and press Submit yourself")
    button = forms.submit_button(page)
    if button is None:
        return mark(conn, id, "needs_you", "it is not clear which button sends this form; press it yourself")
    _picture(page, id, "form.png")
    # written before the click: if anything stops after it, this job is never pressed again
    if not conn.execute("UPDATE postings SET status='submitting', submitted_at=? WHERE id=? AND status='filled'", (db.now(), id)).rowcount:
        raise ValueError(f"{id} is being submitted already")
    conn.commit()
    try:
        forms.submit(page, button)
        for _ in range(wait):
            page.wait_for_timeout(1000)
            if _confirmed(page):
                _picture(page, id, "confirmation.png")
                return mark(conn, id, "applied")
            if page.evaluate(forms.CAPTCHA) and not captcha.solve(page):
                return mark(conn, id, "check_first", "a CAPTCHA came up after Submit; solve it in the tab")
        errors = page.evaluate(forms.ERRORS)
    except Exception as e:  # the page may have closed or moved in the middle of it
        return mark(conn, id, "check_first", f"{UNCLEAR} ({type(e).__name__})")
    return mark(conn, id, "check_first", "; ".join([UNCLEAR, *errors]))


def _confirmed(page):
    return bool(DONE.search(page.evaluate("document.body ? document.body.innerText : ''"))) and not forms.has_form(page)


def sync(conn, ctx, now=None):
    """Read each application's tab. applied: it shows the confirmation. gone: the tab was closed, so it was either submitted or
    dropped, and only the user knows which. unfinished: a run stopped before the form was done, or Workday dropped it."""
    now = now or datetime.now()
    out = {"applied": [], "expired": [], "gone": [], "open": [], "unfinished": []}
    for r in conn.execute(f"SELECT id, company, title, url, tab, filled_at, status, note FROM postings WHERE status IN {(*OPEN, 'picked', 'tailored', 'submitting')}").fetchall():
        page = window.find(ctx, r["tab"])
        info = {k: r[k] for k in ("id", "company", "title", "url", "status", "note")}
        days = TAB_DAYS if page else GONE_DAYS  # a closed tab may mean "submitted", so it waits longer for an answer
        if page and r["status"] in OPEN:
            learn.collect(conn, page, r["id"])
        old = r["filled_at"] and datetime.fromisoformat(r["filled_at"]) < now - timedelta(days=days)
        if page and _confirmed(page):
            mark(conn, r["id"], "applied")
            out["applied"].append(info)
        elif r["status"] == "submitting":  # the run died between the click and its answer
            mark(conn, r["id"], "check_first", UNCLEAR)
            out["open" if page else "gone"].append(info)
        elif r["status"] in ("picked", "tailored") or page and r["status"] != "check_first" and workday.dropped(page):
            out["unfinished"].append(info)
        elif old:
            mark(conn, r["id"], "expired", f"Not known to be submitted after {days} days. To fill it again: /apply with its link.")
            if page:
                page.close()
            out["expired"].append(info)
        else:
            out["open" if page else "gone"].append(info)
    return out
