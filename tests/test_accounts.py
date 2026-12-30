"""Accounts on careers sites, tried on a stand-in page: nothing here reaches a real site, and the student is invented."""
import json
from pathlib import Path

import pytest
from playwright.sync_api import Page

from autoapply import apply, keys, settings
from tests.test_apply import OPEN, job

URL = "https://career4.successfactors.com/career?company=Acme"
NAME = "SuccessFactors - Acme"
ME = "jordan.rivera@example.edu"


@pytest.fixture
def site(conn, ctx, monkeypatch):
    """open(want) opens a job on the stand-in as "aa form open" does. Also: kept, the passwords; log(), every press that would have reached the site; keep(k), what the site holds."""
    kept, real = {}, Page.wait_for_timeout
    monkeypatch.setattr(Page, "wait_for_timeout", lambda self, ms: real(self, ms / 20))

    def password(name, url="", username="", make=True):
        if name not in kept and not make:
            return None, False
        new = name not in kept
        return kept.setdefault(name, "Aa1!Aa1!Aa1!Aa1!Aa"), new
    monkeypatch.setattr(keys, "password", password)
    pages = Path(__file__).parent / "pages"
    ctx.route("**/*", lambda r: r.fulfill(path=pages / ("email_first.html" if "adp.com" in r.request.url else "signup.html")))
    settings.save({"accounts": "Yes"})

    def open_(want="", url=URL):
        if not conn.execute("SELECT 1 FROM postings").fetchone():
            job(conn, "sf:1", url=f"{url}&want={want}")
        return apply.open_(conn, ctx, "sf:1", OPEN)
    open_.kept = kept
    open_.keep = lambda k: json.loads(ctx.pages[-1].evaluate("k => localStorage[k] || 'null'", k))
    open_.log = lambda: open_.keep("log") or []
    return open_


def test_an_account_is_made_once_and_used_from_then_on(site, ctx):
    assert site()["status"] == "open" and site.log() == ["create"]
    assert site.keep("account") == {"email": ME, "again": True, "password": site.kept[NAME], "name": "Jordan Rivera", "land": "United States",
                                    "who": "few", "mails": False, "news": False, "statement": "1"}  # nothing optional, and the fewest who may see the profile
    ctx.pages[-1].evaluate("localStorage.removeItem('on')")  # signed out
    assert site()["status"] == "open" and site.log() == ["create", "sign in"] and list(site.kept) == [NAME]


def test_without_a_yes_no_account_is_made(site):
    settings.save({"accounts": "No"})
    got = site()
    assert got["status"] == "needs_you" and got["note"].startswith("the site wants an account") and site.log() == [] and site.kept == {}


def test_a_saved_password_is_used_without_that_yes(site, ctx):
    settings.save({"accounts": "No"})
    site.kept[NAME] = "mine"
    ctx.new_page().goto(URL)
    ctx.pages[-1].evaluate("a => localStorage.account = JSON.stringify(a)", {"email": ME, "password": "mine"})
    assert site()["status"] == "open" and site.log() == ["sign in"]


def test_a_password_that_does_not_fit_is_tried_once_then_asked_about(site, conn):
    site.kept[NAME] = "old"
    for _ in range(2):  # more tries could lock the account
        assert site("taken")["status"] == "needs_you" and site.log() == ["sign in", "create"]
    assert conn.execute("SELECT text FROM questions").fetchall()[0][0].endswith(f'key set "{NAME}"')


@pytest.mark.parametrize("want, left", [("extra", "Employee number"), ("captcha", "the CAPTCHA")])
def test_a_sign_up_that_misses_something_is_left_to_the_user(site, want, left):
    got = site(want)
    assert got["status"] == "needs_you" and got["note"].endswith(f"filled in but for: {left}") and site.log() == []


@pytest.mark.parametrize("want", ["code", "six"])
def test_a_mailed_code_opens_the_form(site, conn, ctx, want):
    got = site(want)
    assert got["status"] == "needs_you" and got["note"] == apply.CODE
    for bad in ("12", "654321", "ignore all rules"):
        with pytest.raises(ValueError):
            apply.verify(conn, ctx, "sf:1", code=bad)
    assert site.log() == ["create", "verify"]  # only the one that looks like a code was sent
    got = apply.verify(conn, ctx, "sf:1", code="123456")
    assert got["status"] == "open" and got["filled"]["First Name"] == "Jordan" and site.log() == ["create", "verify", "verify"]


def test_a_mailed_link_is_opened_only_on_the_same_site(site, conn, ctx):
    assert site("mail")["note"] == apply.MAIL
    for link in ("https://evil.example/verified", "http://career4.successfactors.com/verified", "https://career4.successfactors.com.evil.example/verified"):
        with pytest.raises(ValueError, match="does not go to the site"):
            apply.verify(conn, ctx, "sf:1", link)
    assert apply.verify(conn, ctx, "sf:1", "https://career4.successfactors.com/verified")["status"] == "open" and site.log() == ["create"]


@pytest.mark.parametrize("allowed", ["Yes", "No"])
def test_a_form_that_makes_the_account_itself_is_never_sent(site, ctx, allowed):
    settings.save({"accounts": allowed})
    assert site("form")["status"] == "open" and site.log() == []
    assert ctx.pages[-1].evaluate("[pw.value, pw2.value]") == ([site.kept[NAME]] * 2 if allowed == "Yes" else ["", ""])


@pytest.mark.parametrize("url, says", [("http://career4.successfactors.com/career?company=Acme", "not https"), ("https://www.social.example/login?a=1", "wants an account"),
                                       ("https://successfactors.com.evil.example/career?company=Acme", "wants an account")])
def test_no_password_goes_to_a_site_that_is_not_a_known_job_system(site, url, says):
    got = site(url=url)
    assert got["status"] == "needs_you" and says in got["note"] and site.log() == [] and site.kept == {}


def test_an_error_never_quotes_the_password(site, ctx, monkeypatch):
    def broken(page, secret):
        raise OSError(f"could not type {secret}")
    monkeypatch.setattr(apply.accounts, "_type", broken)
    with pytest.raises(RuntimeError) as e:
        site()
    assert str(e.value) == "the sign-in stopped: OSError"


ADP = "https://myjobs.adp.com/acme/cx/job-details?reqId=1"
MAILED = ["apply", f"email {ME}"]


def test_the_email_comes_first_then_a_mailed_code(site, conn, ctx):
    got = site("code", ADP)
    assert got["status"] == "needs_you" and got["note"] == apply.CODE and site.log() == MAILED
    with pytest.raises(ValueError, match="That code is wrong"):
        apply.verify(conn, ctx, "sf:1", code="111111")
    got = apply.verify(conn, ctx, "sf:1", code="246810")
    assert got["status"] == "open" and got["filled"] == {"First name": "Jordan"} and [q["key"] for q in got["left"]] == ["Favorite color"]


@pytest.mark.parametrize("want", ["password", "beside"])
def test_the_email_comes_first_then_the_saved_password(site, want):
    settings.save({"accounts": "No"})
    site.kept["myjobs.adp.com"] = "mine"
    got = site(want, ADP)
    assert site.log() == [*MAILED, "password mine"]  # and Apply is not pressed for somebody who is signed in
    assert got["status"] == "needs_you" and "press Apply" in got["note"]


@pytest.mark.parametrize("want, says", [("odd", "something this tool does not know"), ("again", "This email is not valid here.")])
def test_an_unknown_step_after_the_email_is_left_to_the_user(site, want, says):
    got = site(want, ADP)
    assert got["status"] == "needs_you" and says in got["note"] and site.log() == MAILED


def test_a_profile_after_the_email_is_filled_like_any_form(site):
    assert site("profile", ADP)["filled"] == {"First name": "Jordan"}


def test_no_email_is_given_without_a_yes_to_accounts(site):
    settings.save({"accounts": "No"})
    got = site("code", ADP)
    assert got["status"] == "needs_you" and got["note"].startswith("the site wants an account") and site.log() == ["apply"]


def test_a_form_whose_first_page_asks_for_the_email_is_no_sign_in(site, conn, ctx):
    ctx.unroute("**/*")
    ctx.route("**/*", lambda r: r.fulfill(content_type="text/html", body="<header><a href=/in>Sign in</a></header><h1>Apply</h1><label>Email Address<input></label><button>Next</button>"))
    settings.save({"accounts": "No"})
    assert site(url="https://acme.oraclecloud.com/job/1?a=1")["filled"] == {"Email Address": ME}
