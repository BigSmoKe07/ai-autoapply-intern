"""What to look for and how far the tool may go. Saved by the setup page in private/settings.json."""
from datetime import date

from autoapply import paths

SUBMIT = ("me", "ask", "auto")
STATUSES = ("", "citizen", "resident", "student", "sponsor")
SEASONS = ("Winter", "Spring", "Summer", "Fall")
# name: (lowest, highest). The highest ones keep a LinkedIn or mail account out of trouble.
LIMITS = {"per_day": (1, 50), "max_age_hours": (24, 720), "submit_per_day": (1, 50), "emails_per_day": (0, 25), "linkedin_per_day": (0, 15),
          "email_words": (30, 150), "linkedin_chars": (100, 600), "followups": (0, 2), "followup_days": (5, 30)}
TONES = ("direct", "warm", "formal")
WHO = ("alumni", "engineers", "recruiters", "managers")


def terms(today=None):
    """The next six seasons, as "Summer 2027"."""
    d = today or date.today()
    i, year, out = (d.month - 1) // 3 + 1, d.year, []
    while len(out) < 6:
        if i > 3:
            i, year = 0, year + 1
        out.append(f"{SEASONS[i]} {year}")
        i += 1
    return out


def next_summer(today=None):
    return next(t for t in terms(today) if t.startswith("Summer"))


def defaults():
    return {
        "terms": [next_summer()], "roles": ["software"], "where": "United States", "places": [], "status": "", "level": "",
        "dream": [], "skip": [], "schools": [], "per_day": 10, "max_age_hours": 72,
        "submit": "me", "submit_per_day": 20, "terms_boxes": False, "signature": False, "accounts": False,
        "emails": True, "who": ["alumni", "engineers", "recruiters"], "tone": "direct", "email_words": 80, "sample": "",
        "followups": 1, "followup_days": 7, "emails_per_day": 10, "linkedin_send": False, "linkedin_chars": 300, "linkedin_per_day": 10,
    }


def load():
    return {**defaults(), **(paths.load_json(paths.home() / "settings.json") or {})}


def clean(new):
    """The known settings in new, checked. Raises ValueError with a sentence a person can act on."""
    base, out = defaults(), {}
    for k, v in new.items():
        if k not in base:
            raise ValueError(f"unknown setting: {k}")
        want = type(base[k])
        if want is list:
            v = [str(x).strip() for x in (v.split(",") if isinstance(v, str) else v) if str(x).strip()]
        elif want is bool:
            v = v if isinstance(v, bool) else str(v).strip().lower() in ("yes", "true", "1", "on")
        elif want is int:
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise ValueError(f"{k} must be a whole number") from None
            low, high = LIMITS[k]
            if not low <= v <= high:
                raise ValueError(f"{k} must be from {low} to {high}")
        else:
            v = str(v).strip()
        out[k] = v
    if out.get("submit", "me") not in SUBMIT:
        raise ValueError(f"submit must be one of {', '.join(SUBMIT)}")
    if out.get("status", "") not in STATUSES:
        raise ValueError("unknown work status")
    if out.get("tone", "direct") not in TONES or set(out.get("who", [])) - set(WHO):
        raise ValueError(f"tone is one of {', '.join(TONES)}; who holds {', '.join(WHO)}")
    if "roles" in out:
        known = paths.data("roles.json")
        bad = [r for r in out["roles"] if r not in known]
        if bad or not out["roles"]:
            raise ValueError(f"unknown role: {', '.join(bad)}" if bad else "pick at least one role")
    if "terms" in out:
        if not out["terms"]:
            raise ValueError("pick at least one season")
        for t in out["terms"]:
            season, _, year = t.partition(" ")
            if season not in SEASONS or not (year.isdigit() and len(year) == 4):
                raise ValueError(f"a season looks like 'Summer 2027', not {t!r}")
    return out


def save(new):
    kept = paths.load_json(paths.home() / "settings.json") or {}
    paths.save_json(paths.private("settings.json"), {**kept, **clean(new)})
    return load()
