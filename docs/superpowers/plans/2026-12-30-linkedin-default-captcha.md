# LinkedIn on by Default, CAPTCHA Auto-Solve

Implement `docs/design-defaults-and-captcha.md`: flip `linkedin_send` on by default, and auto-solve visible CAPTCHAs (reCAPTCHA, hCaptcha, Turnstile, Arkose) with a 2Captcha key, falling back to the user on any failure.

**Goal:** the four existing "solve it yourself" stops try `captcha.solve(page)` first; `linkedin_send` defaults to on; docs follow.

**Architecture:** one new module `autoapply/captcha.py` (~80 lines) using the existing `http.fetch_json` and `keys.get("twocaptcha")`. No new setting, no new key code, no provider layer.

**Files:**
- `autoapply/settings.py` — default flip (line 38)
- `autoapply/data/questions.json` — `linkedin_send` default `"No"` → `"Yes"`
- `autoapply/captcha.py` — new: `FIND` JS, `find(page)`, `put(page, kind, token)`, `token(kind, site_key, url)`, `solve(page)`
- `autoapply/apply.py` — two CAPTCHA stops (~line 350, ~line 367)
- `autoapply/accounts.py` — two CAPTCHA stops (`_sign_up` left list ~line 176, `_send` ~line 220)
- `autoapply/doctor.py` — one new check line
- `tests/test_captcha.py` — new
- `tests/test_profile.py:52` — flip one expectation
- `AGENTS.md` rule 6, `rules/forms.md:42`, `README.md:77,92` — wording

**Conventions:** `uv run pytest` + `uv run ruff check` green; invented people only; commits one-line conventional-prefix, no trailers; `private/` never in commits; never print the key.

---

### Task 1 — LinkedIn on by default

**Files:** `tests/test_profile.py:52`, `autoapply/settings.py:38`, `autoapply/data/questions.json`

1. In `tests/test_profile.py`, change the expectation first (red):
```python
def test_careful_by_default():
    d = settings.defaults()
    assert (d["submit"], d["linkedin_send"], d["terms_boxes"], d["signature"]) == ("me", True, False, False)
```
`uv run pytest tests/test_profile.py -x` → fails on `linkedin_send`.
2. `autoapply/settings.py` line 38: `"linkedin_send": False` → `"linkedin_send": True`.
3. `autoapply/data/questions.json`, question `linkedin_send`: `"default": "No"` → `"default": "Yes"`. Keep the `help` warning untouched.
4. `uv run pytest tests/test_profile.py tests/test_apply.py tests/test_linkedin.py tests/test_outreach.py tests/test_setup_page.py -x` → green. No other test asserts the default; `BY_HAND` keeps the CLI `settings` command from changing it (already covered by `test_how_far_it_may_go_is_changed_only_on_the_setup_page`).
5. Commit: `feat: send LinkedIn outreach by default`

### Task 2 — `captcha.py`: find the widget, write the token

**Files:** `autoapply/captcha.py`, `tests/test_captcha.py`

1. Write `tests/test_captcha.py` (red). Use the `page` fixture from `tests/conftest.py` (real Playwright page, `page.set_content(...)`), same shape as `tests/test_forms.py:419-425`:
   - `find` returns `{"kind": "recaptcha", "key": "6L...test"}` for `<div class="g-recaptcha" data-sitekey="...">` with a visible `iframe` whose src contains `recaptcha`; likewise `hcaptcha` (`data-sitekey`, src `hcaptcha`), `turnstile` (`data-sitekey`, src `challenges.cloudflare.com/cdn-cgi/challenge-platform/hc/<key>/`), `arkose` (`data-pubkey`, src `funcaptcha`).
   - `find` returns `None` for the invisible/off-screen iframe rows in `tests/test_forms.py:421-423` and for a page with no widget.
   - `put` fills `input[name=g-recaptcha-response]` (resp. `h-captcha-response`, `cf-turnstile-response`) with the token and dispatches `change` (assert with an `addEventListener("change", ...)` spy in the page); returns `False` and touches nothing when the input is absent.
2. `autoapply/captcha.py`:
```python
"""A visible CAPTCHA, solved with 2Captcha when a key is saved. Any failure means the page stays for the user."""
import re
import time
import urllib.parse
from autoapply import http, keys

TASK = {"recaptcha": "RecaptchaTaskProxyless", "hcaptcha": "HCaptchaTaskProxyless",
        "turnstile": "TurnstileTaskProxyless", "arkose": "FunCaptchaTaskProxyless"}
FIELD = {"recaptcha": "g-recaptcha-response", "hcaptcha": "h-captcha-response",
         "turnstile": "cf-turnstile-response", "arkose": "rc-widget-resp"}
# the same visible-widget rule as forms.CAPTCHA, returning kind and site key instead of a bool
FIND = r"""() => {
  const f = [...document.querySelectorAll('iframe')].find(f => { const r = f.getBoundingClientRect(), s = getComputedStyle(f);
    return /captcha|turnstile|arkose|funcaptcha/i.test(f.src + ' ' + f.title) && !/invisible/i.test(f.src)
      && s.visibility === 'visible' && +s.opacity > 0 && r.width > 100 && r.height > 50 && r.right > 0 && r.bottom + scrollY > 0; })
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
def find(page):
    return page.evaluate(FIND)
def put(page, kind, token):
    loc = page.locator(f"input[name='{FIELD[kind]}']")
    if not loc.count():
        return False
    loc.first.fill(token)
    loc.first.dispatch_event("change")
    return True
```
3. `uv run pytest tests/test_captcha.py -x` → green (find/put tests). `uv run ruff check autoapply/captcha.py tests/test_captcha.py`.
4. Commit: `feat: find a visible CAPTCHA and write its token into the form`

### Task 3 — `captcha.py`: 2Captcha token + `solve`

**Files:** `autoapply/captcha.py`, `tests/test_captcha.py`

2Captcha v2 API (plain JSON, no auth header): `POST https://api.2captcha.com/createTask` body `{"clientKey": key, "task": {...}}` → `{"status": "ok", "taskId": n}`; `POST /getTaskResult` body `{"clientKey": key, "taskId": n}` → `{"status": "processing"}` or `{"status": "ready", "solution": {"token": "..."}}`; any error reply has `"errorId"`.

1. Tests first (red): monkeypatch `captcha.http.fetch_json` to record bodies and return canned replies; monkeypatch `keys.get` → `"k-test"` or `None`.
   - `token("recaptcha", "6Lx", "https://x.test/apply")` sends `task.type == "RecaptchaTaskProxyless"`, `task.websiteURL`, `task.siteKey`; `token("arkose", ...)` sends `task.type == "FunCaptchaTaskProxyless"`, `task.domain == "x.test"`, `task.publicKey`.
   - reply sequence create→processing→ready → returns the token.
   - create reply with `"errorId"` → `None`; `keys.get` → `None` → `None`, no HTTP call.
   - ready exhausted before deadline → `None`. Give `token` a `seconds` and `sleep` parameter (defaults `120`, `time.sleep`) so the test passes `seconds=1, sleep=lambda s: None` with a `poll` that always says `processing`.
   - `solve(page)`: page with a widget + key saved + mocked `http.fetch_json` → `True`, hidden input filled, `change` fired. No key → `False`, page untouched. Unknown widget (no iframe) → `False`.
2. Implement:
```python
API = "https://api.2captcha.com"
def token(kind, site_key, url, poll=http.fetch_json, sleep=time.sleep, seconds=120):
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
            sleep(5)
    except Exception:
        pass  # the page stays for the user
    return None
def solve(page):
    found = find(page)
    if not found:
        return False
    token_ = token(found["kind"], found["key"], page.url)
    return bool(token_) and put(page, found["kind"], token_)
```
3. `uv run pytest tests/test_captcha.py -x` → green.
4. Commit: `feat: solve CAPTCHAs through 2Captcha when a key is saved`

### Task 4 — wire the four stops, doctor, docs

**Files:** `autoapply/apply.py`, `autoapply/accounts.py`, `autoapply/doctor.py`, `AGENTS.md`, `rules/forms.md`, `README.md`

1. Import `captcha` in both modules (alphabetical in the existing `from autoapply import ...` lists).
2. `autoapply/apply.py` pre-submit stop (~line 350):
```python
    if page.evaluate(forms.CAPTCHA):
        if not captcha.solve(page):
            return mark(conn, id, "needs_you", "the page has a CAPTCHA; solve it and press Submit yourself")
```
Post-Submit stop (~line 367) — when solved, keep polling for the confirmation instead of bailing:
```python
            if page.evaluate(forms.CAPTCHA) and not captcha.solve(page):
                return mark(conn, id, "check_first", "a CAPTCHA came up after Submit; solve it in the tab")
```
3. `autoapply/accounts.py` `_sign_up` (line ~176) — restructure the `left` line so a solved CAPTCHA drops out of the list:
```python
    left = forms.missing(page) + ["the privacy statement"] * page.evaluate(forms.UNREAD)
    if page.evaluate(forms.CAPTCHA) and not captcha.solve(page):
        left.append("the CAPTCHA")
```
`_send` (~line 220):
```python
    if page.evaluate(forms.CAPTCHA) and not captcha.solve(page):
        return "stuck", "a CAPTCHA; solve it and press the button"
```
4. One new test (in `tests/test_apply.py`, next to the existing CAPTCHA stop tests): a page whose content includes the reCAPTCHA iframe from `tests/test_forms.py:419`, `keys.get` → key, `captcha.http.fetch_json` mocked to ready-with-token, and `captcha.put`'s target input present → submit proceeds past the CAPTCHA stop (status not `needs_you` with that message). Mirror the existing fixture style in that file.
5. `autoapply/doctor.py`, after the "Web search" check (~line 40), `keys` is already imported:
```python
    auto = "twocaptcha" in keys.names()
    add("CAPTCHA", True, "auto-solved with 2Captcha" if auto else "solved by hand. A key from 2captcha.com turns on auto-solve: uv run autoapply key set twocaptcha")
```
6. Docs:
   - `AGENTS.md` rule 6: replace `6. Never solve or go around a CAPTCHA. The user does.` with `6. CAPTCHAs are solved automatically when a 2Captcha key is saved (aa key set twocaptcha). Without a key, or when the service fails, the user solves it.`
   - `rules/forms.md:42`: `| a CAPTCHA | auto-solved with 2Captcha when a key is saved, else leave it for the user |`
   - `README.md:77`: `... and so does a CAPTCHA.` → `A CAPTCHA is auto-solved when a 2Captcha key is saved; without a key it stays yours.`
   - `README.md:92`: `A CAPTCHA stays yours` → `A CAPTCHA is auto-solved when a 2Captcha key is saved, and stays yours otherwise`
7. `uv run pytest` + `uv run ruff check` → green.
8. Commit: `feat: try the 2Captcha solver at every CAPTCHA stop`

### Done

All of `uv run pytest` and `uv run ruff check` pass; the four stops auto-solve then fall back verbatim; LinkedIn is on by default with its warning intact; AGENTS.md, `rules/forms.md`, README agree.
