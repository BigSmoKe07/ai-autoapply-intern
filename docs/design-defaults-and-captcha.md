# Design: LinkedIn on by default, CAPTCHA auto-solve

## What changes

1. LinkedIn outreach (`linkedin_send`) is on by default. The setup page shows "Yes" until the user says No. Existing warning stays: LinkedIn's terms forbid it, the account can be restricted.
2. When a page shows a CAPTCHA (reCAPTCHA, hCaptcha, Cloudflare Turnstile or Arkose) and the user saved a 2Captcha key, the tool tries to solve it. Any failure — no key, unknown captcha, service error, timeout — leaves the page as it is now: the tool stops and the user solves it.

## Details

### LinkedIn default
- `autoapply/settings.py` `defaults()`: `linkedin_send` `False` → `True`.
- `autoapply/data/questions.json` question `linkedin_send`: `default` `"No"` → `"Yes"`.
- Nothing else: `BY_HAND` still protects the setting (only the setup page changes it), `doctor.py`, `outreach.py`, `__main__.py` all already read the setting.

### CAPTCHA solver
- New module `autoapply/captcha.py`:
  - `solve(page) -> bool` — one attempt, no new windows, no new pages.
  - `find(page) -> dict | None` — from the same visible-iframe rule as `forms.CAPTCHA`: which kind (`recaptcha` | `hcaptcha` | `turnstile` | `arkose`) and the site key. Site key sources, in order: `data-sitekey` / `data-hcaptcha-sitekey` / `data-sitekey` attributes, then the `sitekey=` / `sitekey` argument in the iframe or widget script's URL. Arkose: `data-pubkey` / `puzzlePubKey` / `data-arkose-pubkey`; Arkose needs `domain`, `style` (`embed` / `popup`) and a `sessiontoken` URL when the site gives one — without those, return `None` and stop.
  - `token(kind, site_key, url, **extra) -> str | None` — 2Captcha `createTask` (tasktypes `RecaptchaTaskProxyless`, `HCaptchaTaskProxyless`, `TurnstileTaskProxyless`, `FunCaptchaTaskProxyless`, `websiteURL` = the page URL, `s3Url` not needed) then poll `getTaskResult` every 5 s up to 120 s. Token from `solution.token`. Errors return `None`, never raise.
  - `put(page, kind, token)` — fill the hidden field the form checks: `g-recaptcha-response`, `h-captcha-response`, `cf-turnstile-response`, Arkose's `puzzleResponse` / `sessionResponse`; then dispatch `change` and click the widget's "Verify" button if present. Return whether the field was filled.
  - Key: `keys.get("twocaptcha")`. Nothing printed.
- Uses the existing `autoapply/http.py` `fetch_json` for the 2Captcha calls.
- Call sites, each becomes "try `captcha.solve(page)` first, then the existing stop":
  - `apply.py` submit, before the "solve it and press Submit yourself" stop (~line 350).
  - `apply.py` submit, the post-Submit CAPTCHA (~line 367).
  - `accounts.py` sign-up, the `left` list check (~line 176).
  - `accounts.py` `_send`, the "a CAPTCHA; solve it and press the button" (~line 220).
- On a solved CAPTCHA the existing flow continues exactly as it does after the user solved one by hand.

### Key
- `uv run autoapply key set twocaptcha` — no new key code; `keys.py` already does this (same as `firecrawl`).
- `doctor.py`: when `twocaptcha` is in `keys.names()`, say "CAPTCHA: auto-solve on (2Captcha key saved)"; else "CAPTCHA: you solve it by hand".

### Docs and rules
- AGENTS.md rule 6: "CAPTCHAs are solved automatically when a 2Captcha key is saved (`aa key set twocaptcha`); without a key, or when the service fails, the user solves it."
- `rules/forms.md` CAPTCHA line: same wording.
- README lines 77 and 92: "A CAPTCHA stays yours" → "A CAPTCHA is auto-solved when a 2Captcha key is saved; otherwise it stays yours."

### Tests
- `tests/test_captcha.py` with `http.fetch_json` mocked:
  - `find` returns kind + site key for each of the four widget shapes (reuse the iframe fixtures in `tests/test_forms.py` 419–422).
  - kind → tasktype mapping is right; `url` and `siteKey` go in the task body.
  - `solve` fills the right hidden field per kind and dispatches `change`.
  - no key, unknown widget, service error, timeout → `False`, no exception, page untouched.
- Existing `linkedin_send` tests (tests/test_apply.py:407, tests/test_linkedin.py:166, tests/test_outreach.py:38) already pass an explicit setting, so the default flip breaks none; add one test that `settings.defaults()` has `linkedin_send True`.

## What stays
- Every "the user does it" stop message, unchanged, is the fallback.
- `private/` stays out of commits; the key lives in the system password store.
- Arkose "puzzle" mode: solved as Arkose Labs FunCaptcha via 2Captcha; when the site uses the drag-image "puzzle" style, 2Captcha's FunCaptcha task covers it, but a wrong `style` means `None` and the fallback — acceptable.
