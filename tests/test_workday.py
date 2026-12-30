from pathlib import Path

import pytest

from autoapply import forms, keys, workday


@pytest.fixture
def page(page):
    page.goto((Path(__file__).parent / "pages" / "workday.html").as_uri())
    return page


def test_reads_and_fills_workday_fields(page):
    got = {q["key"]: q for q in forms.read(page)}
    assert {k: q["kind"] for k, q in got.items()} == {"How did you hear?": "prompt", "Country code": "prompt",
                                                      "Start date": "date", "State": "listbox"}
    assert got["Country code"]["value"] == "United States of America (+1)" and got["Start date"]["options"] == ["Month", "Year"]
    out = forms.fill(page, {"How did you hear?": "Career Websites > Corporate Website", "Start date": "05/2027", "State": "Ohio"})
    assert out == {"filled": ["How did you hear?", "Start date", "State"], "failed": {}, "chose": {}, "missing": []}
    vals = {q["key"]: q["value"] for q in forms.read(page)}
    assert vals["How did you hear?"] == "Corporate Website" and vals["Start date"] == "05/2027" and vals["State"] == "Ohio"


def test_advance_stops_at_review(page):
    assert workday.step(page) == "My Experience"
    assert workday.advance(page) == {"step": "Review", "moved": True, "errors": []}
    with pytest.raises(forms.Refused):
        workday.advance(page)
    assert page.evaluate("window.sent || 0") == 0


def test_only_real_workday_hosts():
    assert workday.is_workday("https://acme.wd1.myworkdayjobs.com/en-US/Site/job/X_R1")
    for bad in ("http://acme.wd1.myworkdayjobs.com/x", "https://myworkdayjobs.com.evil.io/x", "https://evil.io/acme.myworkdayjobs.com"):
        assert not workday.is_workday(bad)


def test_password_is_not_asked_for_on_another_site(page, monkeypatch):
    monkeypatch.setattr(keys, "password", lambda *a: pytest.fail("asked for a password"))
    assert workday._sign_in(page, "jordan.rivera@example.edu", True) == "stuck"


def test_picking_a_heading_is_not_an_answer(page):
    got = forms.fill(page, {"How did you hear?": "Career Websites"})
    assert "Corporate Website" in got["failed"]["How did you hear?"] and got["filled"] == []


@pytest.mark.parametrize("link", ["https://evil.io/gh/activate/x", "https://other.wd1.myworkdayjobs.com/gh/activate/x",
                                  "https://gh.wd1.myworkdayjobs.com/gh/job/x", "http://gh.wd1.myworkdayjobs.com/gh/activate/x"])
def test_only_the_same_employers_activation_link_is_opened(link):
    assert not workday.is_activation(link, "https://gh.wd1.myworkdayjobs.com/gh/job/Lakeside/X_R1")


def test_activation_link():
    assert workday.is_activation("https://gh.wd1.myworkdayjobs.com/gh/activate/abc/?redirect=x", "https://gh.wd1.myworkdayjobs.com/en-US/gh/job/X_R1")


def test_a_search_the_page_answers_itself_is_kept_only_when_it_fits(page):
    page.set_content("""<div data-automation-id=multiSelectContainer><ul id=u></ul>
      <input onkeydown="if(event.key=='Enter')u.innerHTML='<li><div data-automation-id=selectedItem>'+hit+'<i data-automation-id=DELETE_charm style=display:inline-block;width:9px;height:9px onclick=u.replaceChildren()></i></div></li>'"></div>""")
    box = page.locator("input")
    page.evaluate("hit = 'React Native'")
    assert "only gave" in forms._prompt(page, box, "React", forms.exactly) and forms.picked(box) == []
    page.evaluate("hit = 'Computer and Information Science'")
    assert forms._prompt(page, box, "Computer Science") is None and forms.picked(box)
    assert forms.exactly(["React Native", "C++ (Programming Language)"], "c++") == 1


@pytest.mark.parametrize("url, name", [
    ("https://gh.wd1.myworkdayjobs.com/gh/login", "gh"), ("https://wd5.myworkdaysite.com/en-US/recruiting/acme/Careers/login", "acme"),
    ("https://wd5.myworkdaysite.com/recruiting/other/Careers", "other")])
def test_each_employer_has_its_own_password(url, name):
    assert workday._tenant(url) == name


def test_a_sign_up_that_failed_halfway_is_finished_with_the_saved_password(page, monkeypatch):
    page.set_content("""<div id=d></div><script>made=0
      const f=(id,t='text')=>`<input data-automation-id=${id} type=${t}>`, b=(id,t,c)=>`<button data-automation-id=${id} onclick="${c}">${t}</button>`;
      function signin(){d.innerHTML=f('email')+f('password','password')+b('signInSubmitButton','Sign In','')+b('createAccountLink','Create Account','create()')}
      function create(){d.innerHTML=f('email')+f('password','password')+f('verifyPassword','password')+b('createAccountSubmitButton','Create Account','made=1;d.innerHTML=1')}
      signin()</script>""")
    monkeypatch.setattr(workday, "is_workday", lambda u: True)
    monkeypatch.setattr(workday, "_tenant", lambda u: "acme")
    monkeypatch.setattr(keys, "password", lambda *a: ("pw", False))
    page_after = page.content()
    assert workday._sign_in(page, "jordan.rivera@example.edu", False) == "exists" and page.evaluate("made") == 0  # the user makes the accounts
    page.set_content(page_after)
    assert workday._sign_in(page, "jordan.rivera@example.edu", True) == "ok" and page.evaluate("made") == 1


def test_an_employer_that_demands_an_account_gets_one_sign_in(page, monkeypatch):
    page.set_content("""<button data-automation-id=utilityButtonSignIn onclick="window.popup = 1">Sign In</button>
      <div data-automation-id=progressBarActiveStep>current step 1 of 7
Create Account/Sign In</div><input type=password data-automation-id=password>""")
    monkeypatch.setattr(workday, "_visit", lambda page, form: None)
    monkeypatch.setattr(workday, "_sign_in", lambda page, user, make: "ok")
    assert workday.open_form(page, "https://acme.wd1.myworkdayjobs.com/x/job/A/B_R1", "jordan.rivera@example.edu") == "ok"
    assert not page.evaluate("window.popup")
