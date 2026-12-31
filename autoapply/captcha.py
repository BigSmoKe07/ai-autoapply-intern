"""A visible CAPTCHA, solved with 2Captcha when a key is saved. Any failure leaves the page for the user."""
import re
import time
import urllib.parse

from autoapply import http, keys

# the same visible-widget rule as forms.CAPTCHA, returning kind and site key instead of a bool
FIND = r"""() => {
  const f = [...document.querySelectorAll('iframe')].find(f => {
    const r = f.getBoundingClientRect(), s = getComputedStyle(f);
    return /captcha|turnstile|arkose|funcaptcha|cloudflare/i.test(f.src + ' ' + f.title)
      && !/invisible/i.test(f.src) && s.visibility === 'visible' && +s.opacity > 0
      && r.width > 100 && r.height > 50 && r.right > 0 && r.bottom + scrollY > 0;
  })
  if (!f) return null
  const kind = /turnstile|cloudflare/i.test(f.src) ? 'turnstile'
    : /hcaptcha/i.test(f.src) ? 'hcaptcha'
    : /funcaptcha|arkose/i.test(f.src) ? 'arkose' : 'recaptcha'
  const host = document.querySelector('[data-sitekey],[data-pubkey]')
  const from_host = host ? (host.getAttribute('data-sitekey') || host.getAttribute('data-pubkey')) : null
  const from_src = (f.src.match(/[?&](?:k|s|sitekey)=([a-zA-Z0-9]{8,})/) || f.src.match(/hc\/([a-zA-Z0-9]{8,})\//) || [])[1]
  const key = from_host || from_src
  return key ? {kind, key} : null
}"""

FIELD = {
    "recaptcha": ("g-recaptcha-response",),
    "hcaptcha": ("h-captcha-response",),
    "turnstile": ("cf-turnstile-response",),
    "arkose": ("rc-widget-resp", "puzzleResponse", "sessionResponse"),  # sites differ; the design doc lists the latter two
}

TASK = {
    "recaptcha": "RecaptchaTaskProxyless",
    "hcaptcha": "HCaptchaTaskProxyless",
    "turnstile": "TurnstileTaskProxyless",
    "arkose": "FunCaptchaTaskProxyless",
}

API = "https://api.2captcha.com"


def find(page):
    return page.evaluate(FIND)


def put(page, kind, token):
    filled = False
    for name in FIELD[kind]:
        loc = page.locator(f"input[name='{name}']")
        if loc.count():
            loc.first.fill(token)
            loc.first.dispatch_event("change")
            filled = True
    if filled:
        _verify(page)
    return filled


def _verify(page):
    b = page.locator("button:visible").filter(has_text=re.compile(r"^\s*verify\s*$", re.I))
    if b.count():
        try:
            b.first.click()
        except Exception:  # a stuck button leaves the page for the user
            pass


def token(kind, site_key, url, poll=None, sleep=time.sleep, seconds=120):
    poll = poll or http.fetch_json  # read at call time so tests can swap it
    key = keys.get("twocaptcha")
    if not key:
        return None
    task = {"type": TASK[kind]}
    if kind == "arkose":
        task.update(domain=urllib.parse.urlparse(url).netloc, publicKey=site_key)
    else:
        task.update(websiteURL=url, siteKey=site_key)
    try:
        made = poll(f"{API}/createTask", body={"clientKey": key, "task": task})
        for _ in range(seconds // 5):
            out = poll(f"{API}/getTaskResult", body={"clientKey": key, "taskId": made.get("taskId")})
            if out.get("status") == "ready" and (out.get("solution") or {}).get("token"):
                return out["solution"]["token"]
            if out.get("errorId") or out.get("status") not in ("processing", "ready"):
                return None  # a service error is final; retrying would only burn the wait
            sleep(5)
    except Exception:  # any failure leaves the page for the user
        pass
    return None


def solve(page):
    found = find(page)
    if not found:
        return False
    got = token(found["kind"], found["key"], page.url)
    return bool(got) and put(page, found["kind"], got)
