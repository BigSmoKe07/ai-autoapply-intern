"""What is installed and set up, and what to do about the rest."""
import os
import shutil
from pathlib import Path

from autoapply import keys, onepassword, paths, profile, settings, setup_page, window


def checks():
    out = []

    def add(name, ok, say):
        out.append({"check": name, "ok": ok, "say": say})
    try:
        add("Browser", True, Path(window.executable()).stem)
    except Exception as e:
        add("Browser", False, str(e).splitlines()[0])
    claude = shutil.which("claude")
    add("Claude Code", bool(claude), claude or "not found. The score and the search work without it; writing resumes and filling forms need it: https://claude.com/claude-code")
    try:
        keys._ring()
        add("Password store", True, "ready")
        token = keys.get(onepassword.TOKEN)
        if token:
            onepassword.check(token)
        add("Site passwords", True, f"in 1Password, in the vault {onepassword.VAULT!r}" if token else "in the password store. To keep them in 1Password: uv run autoapply key set 1password")
    except Exception as e:
        add("Site passwords" if isinstance(e, onepassword.Failed) else "Password store", False, str(e).splitlines()[0])
    left = setup_page.open_questions()
    add("Setup page", not left, "answered" if not left else "run /setup in Claude Code. Still open: " + ", ".join(ask for _, ask in left))
    try:
        bad = profile.problems(profile.load())
        add("Profile", not bad, "; ".join(bad) or str(paths.home() / profile.FILE))
    except ValueError as e:
        add("Profile", False, str(e))
    key = os.environ.get("FIRECRAWL_API_KEY") or "firecrawl" in keys.names()
    add("Web search", True, "Firecrawl with your key" if key else "Firecrawl without a key. A free one from firecrawl.dev raises the limits: uv run autoapply key set firecrawl")
    auto = "twocaptcha" in keys.names()
    add("CAPTCHA", True, "auto-solved with 2Captcha" if auto else "solved by hand. A key from 2captcha.com turns on auto-solve: uv run autoapply key set twocaptcha")
    if settings.load()["linkedin_send"]:
        on = "linkedin" in keys.names()
        add("LinkedIn", on, "signed in" if on else "turned on, not signed in: uv run autoapply linkedin login")
    return out


def report(found):
    return "\n".join(f"{'ok ' if c['ok'] else '-> '} {c['check']}: {c['say']}" for c in found)
