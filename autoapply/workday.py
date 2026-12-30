"""Workday applications: account, the experience page, and moving from page to page up to Review."""
import re
from pathlib import Path
from urllib.parse import urlparse

from autoapply import answers, forms, keys

HOSTS = (".myworkdayjobs.com", ".myworkdaysite.com")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def is_workday(url):
    u = urlparse(url)
    return u.scheme == "https" and (u.hostname or "").endswith(HOSTS)


def is_activation(link, posting_url):
    """The account confirmation link Workday mails out, on the same employer's own Workday address."""
    return is_workday(link) and urlparse(link).hostname == urlparse(posting_url).hostname and "/activate/" in urlparse(link).path


def _at(page, name):
    return page.locator(f'[data-automation-id="{name}"]:visible')


def _text(page):
    return page.evaluate("document.body.innerText")


def step(page):
    """Name of the current page of the application, e.g. "My Experience", or "" outside one."""
    return page.evaluate("""() => { const e = document.querySelector('[data-automation-id=progressBarActiveStep]');
                             return e ? e.innerText.trim().split('\\n').pop().trim() : ''; }""")


def dropped(page):
    """The filled form is gone and Workday offers to start over. Not true on any page that follows a submit."""
    return "/apply" in page.url and is_workday(page.url) and not step(page) and "Start Your Application" in _text(page)


def is_guest(page):
    return _at(page, "utilityButtonSignIn").count() > 0


def _visit(page, form):
    page.goto(form, wait_until="domcontentloaded")
    page.wait_for_timeout(8000)
    if _at(page, "legalNoticeAcceptButton").count():
        forms.press(page, _at(page, "legalNoticeAcceptButton").first)
        page.wait_for_timeout(1000)


def open_form(page, url, username, sign_in=True, make=True):
    """Open the application behind a Workday posting and sign in. Returns ok, guest, verify, exists, none, closed or stuck.
    guest: the form is open without an account, and the saved password did not work. none: no password saved, and make is off.
    sign_in=False: the saved password is known not to work, so it is not tried. make=False: open no new account."""
    if not is_workday(url):
        raise ValueError(f"not a Workday address: {url}")
    form = re.sub(r"/apply(/.*)?$", "", url.split("?")[0].rstrip("/")) + "/apply/applyManually"
    _visit(page, form)
    got = None
    if step(page) and is_guest(page) and sign_in and not _at(page, "password").count():  # sign in all the same: a guest's form is gone after some idle time
        forms.press(page, _at(page, "utilityButtonSignIn").first)
        page.wait_for_timeout(4000)
        _with_email(page)
        if _at(page, "password").count():
            got = _sign_in(page, username, make)
        if got == "verify":
            return "verify"
        _visit(page, form)
    if step(page) and not _at(page, "password").count() and step(page).casefold() not in ("create account/sign in", "sign in"):
        return "guest" if is_guest(page) and got != "none" else "ok"
    _with_email(page)
    if not _at(page, "password").count():
        return "closed" if re.search(r"no longer available|doesn't exist|page you are looking for", _text(page), re.I) else "stuck"
    return _sign_in(page, username, make) if sign_in else "exists"


def _with_email(page):
    if not _at(page, "password").count() and _at(page, "SignInWithEmailButton").count():
        forms.press(page, _at(page, "SignInWithEmailButton").first)
        page.wait_for_timeout(2500)


def _submit_account(page, name):
    covered = _at(page, "click_filter")  # an invisible cover over the real button
    forms.press(page, covered.first if covered.count() else _at(page, name).first)
    page.wait_for_timeout(9000)


def site(url):
    """The name this employer's password is saved under."""
    return f"Workday - {_tenant(url)}"


def _tenant(url):
    """The employer's name in a Workday address: its own subdomain, or a part of the path on the shared one."""
    u = urlparse(url)
    if (u.hostname or "").endswith("myworkdaysite.com"):
        m = re.search(r"/recruiting/([^/]+)/", u.path + "/")
        if not m:
            raise ValueError("no employer in this Workday address")
        return m.group(1)
    return u.hostname.split(".")[0]


def _log_in(page, username, secret):
    if _at(page, "verifyPassword").count():
        forms.press(page, _at(page, "signInLink").first)
        page.wait_for_timeout(2500)
    _at(page, "email").first.fill(username)
    _at(page, "password").first.fill(secret)
    _submit_account(page, "signInSubmitButton")
    if re.search(r"verify your (email|account)|verification (code|email)", _text(page), re.I):
        return "verify"
    return "exists" if _at(page, "password").count() or _at(page, "SignInWithEmailButton").count() else "ok"


def _create(page, username, secret):
    _with_email(page)
    if not _at(page, "verifyPassword").count() and not _at(page, "createAccountLink").count():
        return "exists"
    if not _at(page, "verifyPassword").count():
        forms.press(page, _at(page, "createAccountLink").first)
        page.wait_for_timeout(2500)
    _at(page, "email").first.fill(username)
    _at(page, "password").first.fill(secret)
    _at(page, "verifyPassword").first.fill(secret)
    box = page.locator('[data-automation-id="createAccountCheckbox"]')
    if box.count():
        forms._tick(box.first)
    _submit_account(page, "createAccountSubmitButton")
    if re.search(r"already (exists|in use|registered)|account with this email", _text(page), re.I):
        return "exists"
    if _at(page, "verifyPassword").count():
        return "stuck"
    if _at(page, "password").count():
        return _log_in(page, username, secret)
    return "verify" if re.search(r"verify your (email|account)|verification (code|email)", _text(page), re.I) else "ok"


def _sign_in(page, username, make):
    if not is_workday(page.url):  # never type a password anywhere else
        return "stuck"
    secret, new = keys.password(site(page.url), f"https://{urlparse(page.url).hostname}", username, make)
    if secret is None:
        return "none"
    try:
        got = "exists" if new else _log_in(page, username, secret)
        # a saved password that does not work may come from a sign-up that failed halfway: finish it once
        return _create(page, username, secret) if got == "exists" and make else got
    except forms.Refused:
        raise
    except Exception as e:  # Playwright puts typed values in its messages
        raise RuntimeError(f"Workday sign-in failed: {type(e).__name__}") from None


def _close(page):
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    if _at(page, "jobTitleHeading").count():
        _at(page, "jobTitleHeading").first.click()  # an open list swallows the next click
    page.wait_for_timeout(400)


def _panel(page, section, n):
    """The nth entry of a section, added if it is not there. None when this form has no such section."""
    pane = page.locator(f'[aria-labelledby="{section}-{n}-panel"]')
    if not pane.count():
        add = page.locator(f'[aria-labelledby="{section}-section"] [data-automation-id="add-button"]')
        if not add.count():
            return None
        _close(page)
        forms.press(page, add.last)
        page.wait_for_timeout(1500)
    return pane if pane.count() else None


def _date(pane, name, text):
    month, _, year = text.rpartition(" ")
    for part, value in (("Month", f"{MONTHS.index(month[:3]) + 1:02d}" if month else ""), ("Year", year)):
        box = pane.locator(f'input[id$="{name}-dateSection{part}-input"]')
        if value and box.count():
            box.first.focus()
            pane.page.keyboard.type(value)


def _set(pane, field, value):
    box = pane.locator(f'[data-automation-id="formField-{field}"] input')
    if box.count():
        box.first.fill(value)


def _pick(page, button, wanted):
    button.click()
    page.wait_for_timeout(900)
    options = forms.visible_options(page)
    i = next((i for i in (forms.match(options, w) for w in wanted) if i is not None), None)
    if i is None:
        page.keyboard.press("Escape")
        return None
    page.locator(forms.OPTION).nth(i).click()
    page.wait_for_timeout(500)
    return options[i]


def has_experience(page, resume):
    """True when every job is already entered, so a second fill does not type it all again."""
    if not resume["experience"]:
        return _at(page, "formField-schoolName").count() > 0 or _at(page, "formField-school").count() > 0
    last = page.locator(f'[aria-labelledby="Work-Experience-{len(resume["experience"])}-panel"] [data-automation-id="formField-jobTitle"] input')
    return last.count() > 0 and last.first.input_value() == resume["experience"][-1]["title"]


def fill_experience(page, resume, pdf, chose, max_skills=8):
    """Work history, education, links, skills and the resume file. Returns what did not go in; chose gets the education picks."""
    left = []
    with forms._no_submit(page):
        upload = page.locator('input[data-automation-id="file-upload-input-ref"]')
        if upload.count() and Path(pdf).name not in _text(page):
            upload.first.set_input_files(pdf)
            page.wait_for_timeout(5000)
        for n, x in enumerate(resume["experience"], 1):
            pane = _panel(page, "Work-Experience", n)
            if pane is None:
                left.append(f"work experience: {x['org']}")
                continue
            start, _, end = x["dates"].partition(" – ")
            if not re.match(r"[A-Z][a-z]{2} \d{4}", start):
                left.append(f"start month of {x['org']}: profile.md has only {start!r}")
            for field, value in (("jobTitle", x["title"]), ("companyName", x["org"].split(" (")[0]), ("location", x["place"])):
                _set(pane, field, value)
            now = pane.locator('[data-automation-id="formField-currentlyWorkHere"] input')
            if end == "Present" and now.count():
                forms._tick(now.first)
            _date(pane, "startDate", start)
            if end != "Present":
                _date(pane, "endDate", end or start)
            if pane.locator("textarea").count():
                pane.locator("textarea").first.fill("\n".join("- " + b for b in x["bullets"]))
        for n, x in enumerate(resume["education"], 1):
            pane = _panel(page, "Education", n)
            if pane is None:
                left.append(f"education: {x['school']}")
                continue
            _set(pane, "schoolName", x["school"])
            school = pane.locator('[data-automation-id="formField-school"] input')
            if school.count() and not forms.picked(school.first):
                if forms._prompt(page, school.first, x["school"]):
                    _close(page)
                    if forms._prompt(page, school.first, "Other", forms.exactly):
                        left.append(f"school: {x['school']}")
                    else:
                        chose[f"school: {x['school']}"] = "Other"
                    _close(page)
            degree = pane.locator('[data-automation-id="formField-degree"] button')
            if degree.count():
                name, _, _ = x["degree"].partition(" in ")
                got = _pick(page, degree.first, (name, *answers.LEVELS.get(answers.level_of(name), ())))
                if got:
                    chose[f"degree: {x['degree']}"] = got
                else:
                    left.append(f"degree: {x['degree']}")
            field = pane.locator('[data-automation-id="formField-fieldOfStudy"] input')
            if " in " in x["degree"] and field.count() and not forms.picked(field.first):
                why = forms._prompt(page, field.first, x["degree"].split(" in ")[-1])
                if why:
                    left.append(f"field of study: {x['degree']}: {why}")
                else:
                    chose[f"field of study: {x['degree']}"] = "; ".join(forms.picked(field.first) or [])
        links = [c for c in resume["contact"] if "/" in c or re.fullmatch(r"[\w-]+(\.[\w-]+)+", c)]
        for n, link in enumerate(links, 1):
            pane = _panel(page, "Websites", n)
            if pane is not None:
                pane.locator("input").first.fill(link if link.startswith("http") else "https://" + link)
        _close(page)
        box = _at(page, "formField-skills")
        if box.count() and not forms.picked(box.first.locator("input").first):
            names = [s.strip() for g in resume["skills"] for s in re.sub(r"\([^)]*\)", "", g["items"]).split(",")]
            for name in [n for n in names if n][:max_skills]:
                # exact names only, or "React" would claim React Native; an unlisted skill is no loss, the resume has it
                forms._prompt(page, box.first.locator("input").first, name, forms.exactly)
        _close(page)
    return left


def _next(page, before):
    forms.press(page, _at(page, "pageFooterNextButton").first)
    for _ in range(10):
        page.wait_for_timeout(1500)
        if step(page) not in (before, ""):
            page.wait_for_timeout(4000)  # the new page's fields come in after its title
            return


def advance(page):
    """Save this page and go to the next. On Review the only button is Submit, so this raises Refused there."""
    before = step(page)
    _next(page, before)
    if step(page) == before and "duplicate website" in _text(page):  # a saved draft already holds the links
        rows = page.locator('[aria-labelledby^="Websites-"][aria-labelledby$="-panel"]')
        for _ in range(rows.count()):
            rows.last.locator("button", has_text="Delete").first.click()
            page.wait_for_timeout(1000)
        _next(page, before)
    errors = page.evaluate("""() => [...document.querySelectorAll('[data-automation-id=errorMessage], [data-automation-id=inputAlert], [role=alert]')]
                              .map(e => e.innerText.trim()).filter(t => t && !/success/i.test(t)).slice(0, 10)""")
    if not step(page):
        raise RuntimeError("Workday dropped this form, after too long a wait; run form open and fill it again")
    return {"step": step(page), "moved": step(page) != before, "errors": errors}
