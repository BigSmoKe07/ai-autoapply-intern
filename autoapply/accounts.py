"""Accounts on careers sites other than Workday: sign in with the saved password, or sign up with a new one, and type the code a site mails."""
import re
from contextlib import contextmanager, suppress
from urllib.parse import urlparse

from autoapply import answers, captcha, forms, keys, profile, settings

PASSWORD = "input[type=password]:visible"
BUTTON = "button:visible, input[type=submit]:visible, input[type=button]:visible, [role=button]:visible"
WAIT = 15  # seconds a site gets to answer
SIGN_IN = ("sign in", "please sign in", "log in", "login")
SIGN_UP = (*forms.ACCOUNT, "create account", "create an account")
ON = ("continue", "next")
USER = re.compile(r"^\W*(?:(?:choose|create|enter) )?(?:an? |your )?(?:user ?(?:name|id)|login(?: (?:name|id))?)\b", re.I)
EMAIL = re.compile(r"\be-?mail", re.I)
ONLY = re.compile(r"\b(?:only|exclusively)\b.*\bappl(?:y|ied|ying)\b", re.I)  # "Only recruiters managing jobs I apply to"
TAKEN = re.compile(r"already (?:exists?|registered|taken|in use|been (?:used|taken|registered))", re.I)
MAILED = re.compile(r"(?:verify|confirm|activate|validate) your (?:new )?(?:e-?mail|account)|(?:verification|confirmation|activation) (?:e-?mail|link)|check your (?:e-?mail|inbox)", re.I)
TROUBLE = re.compile(r"invalid|incorrect|wrong|not (?:match|valid|found|recogni)|fail|error|required|already|must |unable|try again|locked|could ?n.t|cannot", re.I)
# the button that belongs to a box comes behind it on the page; a "Sign in" in the header does not. A box inside a web component stands where the component does
BEHIND = """(e, css) => { const deep = (sel, root = document) => [...root.querySelectorAll('*')].flatMap(e => [...(e.matches(sel) ? [e] : []), ...(e.shadowRoot ? deep(sel, e.shadowRoot) : [])]);
  const top = x => { while (x.getRootNode().host) x = x.getRootNode().host; return x; };
  return deep(css).filter(b => b.getClientRects().length).every(b => (top(b) === top(e) ? b.compareDocumentPosition(e) : top(b).compareDocumentPosition(top(e))) & 4); }"""
# marks the user name: the last text box before the password
NAME_BOX = """p => { const all = [...document.querySelectorAll('input')].filter(e => ['text', 'email', 'tel'].includes(e.type) && e.getClientRects().length && !e.readOnly && !e.disabled && e.compareDocumentPosition(p) & 4);
  document.querySelectorAll('[data-aa-user]').forEach(e => e.removeAttribute('data-aa-user'));
  const e = all.pop(); if (e) e.setAttribute('data-aa-user', ''); return !!e; }"""


def site(page):
    """The name a password is saved under: the employer on SuccessFactors, where many share one address, else the address."""
    company = page.locator("input[name=career_company]")
    if forms._at(page, forms.SF_HOSTS) and company.count():
        return f"SuccessFactors - {company.first.input_value()}"
    return urlparse(page.url).hostname


def _may(page):
    """May it make an account here? When the user allows that, and only in the job systems this tool knows: never a second LinkedIn or Google account."""
    return settings.load()["accounts"] and forms._at(page, (*forms.APPLY_OPENS, *forms.SIGNED_OUT))


def _password(page, make):
    """(email, password, True when it was made now). The password is None when there is none and make is off."""
    email = answers.load().get("email") or profile.load()["email"]
    return email, *keys.password(site(page), f"https://{urlparse(page.url).hostname}", email, make)


@contextmanager
def _quiet():
    """Playwright puts typed values in its messages."""
    try:
        yield
    except (forms.Refused, ValueError):
        raise
    except Exception as e:
        raise RuntimeError(f"the sign-in stopped: {type(e).__name__}") from None


def asks_email(page):
    """The box of a sign-in that asks for the email alone, and for a password, a code or a profile on its next page. Else None. Elsewhere a page like it is a form's first page."""
    asked = forms.read(page) if forms._at(page, forms.SIGNED_OUT) and not page.locator(PASSWORD).count() else []
    return asked[0] if len(asked) == 1 and asked[0]["kind"] == "text" and EMAIL.search(asked[0]["key"]) else None


def _give_email(page, box, email):
    """Get past that page. Returns None when a password is wanted next, else as enter() does."""
    css = f'[data-aa="{box["n"]}"]'
    button = _find(page, (*ON, *SIGN_IN), css, BUTTON)
    if button is None:
        return "stuck", "the sign-in page has no button this tool knows"
    page.locator(css).fill(email)
    got, say = _send(page, button, f"{css}:visible")
    if page.locator(PASSWORD).count():
        return None
    if got == "ok" and not forms.has_form(page):
        return "stuck", "after the email it shows something this tool does not know"
    return {"ok": "form", "again": "stuck"}.get(got, got), say


def enter(page, r, bad):
    """Get past the part of a page that asks for a password, or for the email that comes before it. Returns what came of it, a word about it, and the name of the password.
    ok: signed in. form: the form is open and makes the account when it is sent. code, mail: the site has mailed one, or a link.
    none: no password saved, and none may be made. exists: there is an account, and the saved password does not open it.
    stuck: the word says what is left or what the page says. bad(name): that password is known to be wrong; more tries could lock the account."""
    if not page.url.startswith("https://"):
        return "stuck", "it is not https, so no password goes into it", None
    name, may = site(page), _may(page)
    if box := asks_email(page):
        email, secret, _ = _password(page, False)
        if secret is None and not may:
            return "none", None, name
        with _quiet():
            got = _give_email(page, box, email)
        if got:
            return *got, name
    form = not forms.wants_account(page)
    email, secret, new = _password(page, may and not form)
    if form and (secret is None or bad(name)):
        return "form", None, name
    if secret is None or bad(name):
        return "none" if secret is None else "exists", None, name
    with _quiet():
        got, say = ("again", None) if new else _sign_in(page, email, secret)
        if form:  # it did not sign in: nothing was sent the first time, so there is no account yet. The caller opens the form afresh
            return "ok", None, name
        if got == "again" and may:  # also after a saved password that fails: the first sign-up may have stopped halfway
            got, say = _sign_up(page, r, email, secret)
            if got == "again" and not _fresh(page):  # some want the new account signed in
                got, say = _sign_in(page, email, secret)
        elif got == "again":
            got = "exists"
    return "stuck" if got == "again" else got, say, name


def fill_password(page):
    """For a form that makes the account itself when it is sent."""
    if page.locator(PASSWORD).count() and page.url.startswith("https://") and _may(page):
        secret = _password(page, True)[1]
        with _quiet():
            _type(page, secret)


def _type(page, secret):
    for box in page.locator(PASSWORD).all():
        box.fill(secret)


def _find(page, labels, behind=None, css=f"{BUTTON}, a:visible, [role=link]:visible"):
    """The first button or link in view with one of these labels, behind the boxes given as CSS."""
    for b in page.locator(css).all():
        if forms.bare(forms.label_of(b)) in labels and (not behind or b.evaluate(BEHIND, behind)):
            return b
    return None


def _fresh(page):
    """The page asks for a new password, not for the one of an account."""
    boxes = page.locator(PASSWORD)
    return boxes.count() > 1 or boxes.count() == 1 and boxes.first.get_attribute("autocomplete") == "new-password" and not _find(page, SIGN_IN, "input[type=password]", BUTTON)


def _sign_in(page, email, secret):
    if _fresh(page):
        link = _find(page, SIGN_IN)
        if link is None:
            return "again", None
        forms.press(page, link)
        page.wait_for_timeout(3000)
    box = page.locator(PASSWORD).last
    if box.evaluate(NAME_BOX):
        page.locator("[data-aa-user]").fill(email)
    box.fill(secret)
    button = _find(page, (*SIGN_IN, *ON), "input[type=password]")
    return _send(page, button) if button else ("stuck", "the sign-in page has no button this tool knows")


def _sign_up(page, r, email, secret):
    if not _fresh(page):
        link = _find(page, SIGN_UP)
        if link is None:
            return "stuck", "no link to sign up on the page"
        forms.press(page, link)
        page.wait_for_timeout(4000)
    if not forms.wants_account(page):
        return "stuck", "the sign-up page asks for something else first"
    _fill(page, r, email)
    _type(page, secret)
    if page.evaluate(forms.UNREAD):
        forms.press(page, page.locator("#dataPrivacyId"))
        page.wait_for_timeout(2500)
        yes = next((b for b in page.locator("[role=dialog] button:visible").all() if b.evaluate(forms.PRIVACY)), None)
        if yes:
            forms.press(page, yes)
            page.wait_for_timeout(1000)
    left = forms.missing(page) + ["the privacy statement"] * page.evaluate(forms.UNREAD)
    if page.evaluate(forms.CAPTCHA) and not captcha.solve(page):
        left.append("the CAPTCHA")
    button = _find(page, (*SIGN_UP, *ON), "input[type=password]")
    if left or button is None:
        return "stuck", "the sign-up page is filled in but for: " + ", ".join(left or ["its button"])
    return _send(page, button)


def _fill(page, r, email):
    """The saved answers. Whoever lets the tool make accounts also accepts the site's terms for them; what is ticked beforehand and not needed is unticked.
    Who may see the profile: the fewest the site offers."""
    saved, st = answers.load(), {**settings.load(), "terms_boxes": True}
    for _ in range(2):  # a country can bring up a list of states
        asked = forms.read(page, options=True)
        put = {k: v["value"] for k, v in answers.known(asked, {k: r[k] for k in ("company", "source", "location")}, saved, st, profile.load()).items()}
        put |= {q["key"]: email for q in asked if q["kind"] == "text" and not q["value"] and (USER.search(q["key"]) or q["required"] and EMAIL.search(q["key"]))}
        put |= {q["key"]: o for q in asked if q["kind"] == "radio" and q["required"] and not q["value"] for o in q["options"] if ONLY.search(o)}
        if saved.get("marketing") != "Yes":
            put |= {q["key"]: [] for q in asked if q["kind"] == "checkbox" and q["value"] and not q["required"]}
        if put:
            forms.fill(page, put)


def _lines(page):
    return [x.strip() for x in page.evaluate("document.body ? document.body.innerText : ''").splitlines() if x.strip()]


def _send(page, button, css=PASSWORD):
    """Press the button behind these boxes. Returns ok, code, mail, exists, stuck or again (the page still shows them), and what it says."""
    before, new = set(_lines(page)), []
    there = lambda: page.locator(css).count() > 0 and (css == PASSWORD or not page.locator(PASSWORD).count())  # a password box beside the email is the next step
    forms.press(page, button)
    for _ in range(WAIT):
        page.wait_for_timeout(1000)
        with suppress(Exception):  # the next page may just be coming in
            new = [x for x in _lines(page) if x not in before]
            if new and (not there() or any(map(TROUBLE.search, new))):
                break
    with suppress(Exception):
        page.wait_for_load_state("networkidle", timeout=8000)
    page.wait_for_timeout(1000)
    new, still = [x for x in _lines(page) if x not in before], there()
    said = next((x[:150] for x in new if TROUBLE.search(x)), None)
    if css != "[data-aa-code]" and page.evaluate(forms.CODE):
        return "code", None
    if page.evaluate(forms.CAPTCHA) and not captcha.solve(page):
        return "stuck", "a CAPTCHA; solve it and press the button"
    if any(map(TAKEN.search, new)) and (still or not forms.has_form(page)):
        return "exists", None
    if still:
        return "again", said
    return ("mail", None) if any(map(MAILED.search, new)) and not forms.has_form(page) else ("ok", None)


def type_code(page, code):
    """Put the code a site has mailed into its box, or one letter into each of its boxes, and go on."""
    boxes, css = page.evaluate(forms.CODE), "[data-aa-code]"
    if not re.fullmatch(r"[A-Za-z0-9-]{4,12}", code) or boxes not in (1, len(code)):
        raise ValueError(f"the page has no box for the code {code!r}")
    for i, part in enumerate(code if boxes > 1 else [code]):
        page.locator(css).nth(i).fill("")
        page.locator(css).nth(i).press_sequentially(part)
    page.wait_for_timeout(1500)
    if page.evaluate(forms.CODE):  # some go on by themselves
        button = _find(page, (*forms.CONFIRM, *ON), css)
        if button is None:
            raise ValueError("the code is in; press the button yourself")
        got, say = _send(page, button, css)
        if got == "again" or page.evaluate(forms.CODE):
            raise ValueError(f"the site did not take the code: {say or 'it says nothing more'}")
