"""A visible CAPTCHA, solved with 2Captcha when a key is saved. Any failure leaves the page for the user."""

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
    "recaptcha": "g-recaptcha-response",
    "hcaptcha": "h-captcha-response",
    "turnstile": "cf-turnstile-response",
    "arkose": "rc-widget-resp",
}


def find(page):
    return page.evaluate(FIND)


def put(page, kind, token):
    loc = page.locator(f"input[name='{FIELD[kind]}']")
    if not loc.count():
        return False
    loc.first.fill(token)
    loc.first.dispatch_event("change")
    return True
