import pytest

from autoapply import captcha, keys


@pytest.mark.parametrize("html, found", [
    ('<div class="g-recaptcha" data-sitekey="6LxTestKey12345678">'
     '<iframe title="reCAPTCHA" src="https://www.google.test/recaptcha/api2/anchor?k=6LxTestKey12345678" width=304 height=78></iframe></div>',
     {"kind": "recaptcha", "key": "6LxTestKey12345678"}),
    ('<div data-hcaptcha data-sitekey="100TestKey87654321">'
     '<iframe title="hCaptcha widget" src="https://newassets.test/100TestKey87654321/hcaptcha.html" width=300 height=76></iframe></div>',
     {"kind": "hcaptcha", "key": "100TestKey87654321"}),
    ('<div class="cf-turnstile" data-sitekey="1xTcTestKey1234567">'
     '<iframe title="cf-chl-widget" src="https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/s/1xTcTestKey1234567/normal/1" width=300 height=65></iframe></div>',
     {"kind": "turnstile", "key": "1xTcTestKey1234567"}),
    ('<div data-arkose data-pubkey="arkTestPub12345678">'
     '<iframe title="ARKOSE challenge" src="https://client-api.arkoselabs.com/v2/frame" width=300 height=400></iframe></div>',
     {"kind": "arkose", "key": "arkTestPub12345678"}),
])
def test_find_reads_the_kind_and_site_key(page, html, found):
    page.set_content(html)
    assert captcha.find(page) == found


@pytest.mark.parametrize("frame", [
    '<iframe title="reCAPTCHA" src="https://www.google.test/recaptcha/api2/anchor?size=invisible" width=256 height=60></iframe>',
    '<div style="position:absolute;top:-10000px"><iframe title="recaptcha challenge" src="https://www.google.test/recaptcha/bframe" width=400 height=580></iframe></div>',
    '<iframe title="Video" src="https://video.test/embed" width=300 height=200></iframe>',
    "",
])
def test_find_misses_widgets_the_user_cannot_solve(page, frame):
    page.set_content(frame)
    assert captcha.find(page) is None


@pytest.mark.parametrize("kind, name", [
    ("recaptcha", "g-recaptcha-response"),
    ("hcaptcha", "h-captcha-response"),
    ("turnstile", "cf-turnstile-response"),
])
def test_put_writes_the_token_and_fires_change(page, kind, name):
    page.set_content(f"<form><input name='{name}'></form>")
    page.evaluate(
        "(n) => document.querySelector(`input[name='${n}']`).addEventListener('change', () => window.fired = (window.fired || 0) + 1)",
        name,
    )
    assert captcha.put(page, kind, "tok-123") is True
    assert page.input_value(f"input[name='{name}']") == "tok-123"
    assert page.evaluate("() => window.fired") == 1


def test_put_does_nothing_when_the_field_is_not_there(page):
    page.set_content("<form><input name='other'></form>")
    assert captcha.put(page, "recaptcha", "tok-123") is False
    assert page.evaluate("() => window.fired") is None


def test_put_fills_arkose_in_whatever_name_the_site_uses(page):
    page.set_content("<input name='puzzleResponse'>")
    assert captcha.put(page, "arkose", "tok-123") is True
    assert page.input_value("input[name='puzzleResponse']") == "tok-123"


def test_put_clicks_the_verify_button_when_the_site_has_one(page):
    page.set_content("<input name='g-recaptcha-response'><button onclick='window.verified=1'>Verify</button>")
    assert captcha.put(page, "recaptcha", "tok-123") is True
    assert page.evaluate("() => window.verified") == 1


def test_put_ignores_buttons_that_only_start_with_verify(page):
    page.set_content("<input name='g-recaptcha-response'><button onclick='window.wrong=1'>Verify email</button>")
    assert captcha.put(page, "recaptcha", "tok-123") is True
    assert page.evaluate("() => window.wrong") is None


WIDGET = ('<div class="g-recaptcha" data-sitekey="6LxTestKey12345678">'
          '<iframe title="reCAPTCHA" src="https://www.google.test/recaptcha/api2/anchor" width=304 height=78></iframe>'
          '<input name="g-recaptcha-response"></div>')


def test_token_asks_for_the_right_kind_and_polls_for_the_token(monkeypatch):
    calls = []
    replies = iter([{"status": "ok", "taskId": 7}, {"status": "processing"},
                    {"status": "ready", "solution": {"token": "tok-9"}}])

    def poll(url, body=None, timeout=30):
        calls.append((url, body))
        return next(replies)

    monkeypatch.setattr(keys, "get", lambda name: "k-test")
    out = captcha.token("recaptcha", "6LxTestKey12345678", "https://x.test/apply", poll=poll, sleep=lambda s: None, seconds=30)
    assert out == "tok-9"
    assert calls[0] == ("https://api.2captcha.com/createTask",
                        {"clientKey": "k-test", "task": {"type": "RecaptchaTaskProxyless",
                                                         "websiteURL": "https://x.test/apply",
                                                         "siteKey": "6LxTestKey12345678"}})
    assert calls[1][1] == {"clientKey": "k-test", "taskId": 7}


def test_token_asks_for_an_arkose_puzzle(monkeypatch):
    calls = []
    replies = iter([{"status": "ok", "taskId": 7}, {"status": "ready", "solution": {"token": "tok-9"}}])

    def poll(url, body=None, timeout=30):
        calls.append((url, body))
        return next(replies)

    monkeypatch.setattr(keys, "get", lambda name: "k-test")
    captcha.token("arkose", "arkTestPub12345678", "https://x.test/apply", poll=poll, sleep=lambda s: None, seconds=30)
    assert calls[0][1] == {"clientKey": "k-test", "task": {"type": "FunCaptchaTaskProxyless",
                                                           "domain": "x.test",
                                                           "publicKey": "arkTestPub12345678"}}


def test_token_returns_none_on_a_service_error(monkeypatch):
    monkeypatch.setattr(keys, "get", lambda name: "k-test")
    assert captcha.token("recaptcha", "6LxTestKey12345678", "https://x.test/apply",
                         poll=lambda url, body=None, timeout=30: {"errorId": 1, "errorCode": "BAD_KEY"},
                         sleep=lambda s: None, seconds=30) is None


def test_token_returns_none_with_no_key_and_makes_no_call(monkeypatch):
    def poll(url, body=None, timeout=30):
        raise AssertionError("the service must not be called")
    monkeypatch.setattr(keys, "get", lambda name: None)
    assert captcha.token("recaptcha", "6LxTestKey12345678", "https://x.test/apply", poll=poll, sleep=lambda s: None, seconds=1) is None


def test_token_returns_none_when_the_service_never_finishes(monkeypatch):
    monkeypatch.setattr(keys, "get", lambda name: "k-test")
    assert captcha.token("recaptcha", "6LxTestKey12345678", "https://x.test/apply",
                         poll=lambda url, body=None, timeout=30: {"status": "ok", "taskId": 7} if "create" in url else {"status": "processing"},
                         sleep=lambda s: None, seconds=1) is None


def test_solve_fills_the_form_when_the_service_answers(page, monkeypatch):
    page.set_content(WIDGET)
    monkeypatch.setattr(keys, "get", lambda name: "k-test")
    monkeypatch.setattr(captcha.http, "fetch_json",
                        lambda url, body=None, timeout=30: {"status": "ok", "taskId": 1} if "create" in url
                        else {"status": "ready", "solution": {"token": "tok-9"}})
    assert captcha.solve(page) is True
    assert page.input_value("input[name='g-recaptcha-response']") == "tok-9"


def test_solve_leaves_the_page_when_the_service_fails(page, monkeypatch):
    page.set_content(WIDGET)
    monkeypatch.setattr(keys, "get", lambda name: "k-test")
    monkeypatch.setattr(captcha.http, "fetch_json",
                        lambda url, body=None, timeout=30: {"errorId": 1, "errorCode": "BAD_KEY"})
    assert captcha.solve(page) is False
    assert page.input_value("input[name='g-recaptcha-response']") == ""


def test_solve_leaves_the_page_when_there_is_no_widget(page, monkeypatch):
    page.set_content("<form><input name='g-recaptcha-response'></form>")
    monkeypatch.setattr(keys, "get", lambda name: "k-test")
    assert captcha.solve(page) is False
