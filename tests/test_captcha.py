import pytest

from autoapply import captcha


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
