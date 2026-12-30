"""The two public internship lists on GitHub that people keep up to date by hand. Read live; nothing from them is shipped here."""
import sys
import time
from collections import Counter
from datetime import UTC, datetime

from autoapply import paths
from autoapply.boards import _epoch, board, job_id
from autoapply.db import Posting
from autoapply.http import fetch_json

RAW = "https://raw.githubusercontent.com/{}/dev/.github/scripts/listings.json"
REPOS = ("SimplifyJobs/Summer2027-Internships", "vanshb03/Summer2027-Internships")  # GitHub sends an older year's name on to the newest list
HOURS = 2  # less than the shortest time between two rounds of the watch
_STARTS = {"winter": 1, "spring": 1, "summer": 5, "fall": 8}


def fetch_lists(fetch=fetch_json, hours=HOURS):
    """All entries of both lists, from a copy at most so many hours old."""
    out = []
    for repo in REPOS:
        copy = paths.private("cache", repo.replace("/", "_") + ".json")
        if not copy.exists() or time.time() - copy.stat().st_mtime > hours * 3600:
            try:
                paths.save_json(copy, fetch(RAW.format(repo), timeout=120))
            except Exception as e:  # an old copy beats none
                print(f"list {repo} not refreshed: {type(e).__name__}", file=sys.stderr)
        out += paths.load_json(copy, [])
    return out


def _terms(j):
    """The seasons an entry is for. One list gives only "Summer": the next one after its posting date."""
    if j.get("terms"):
        return j["terms"]
    season = (j.get("season") or "").strip().title().replace("Autumn", "Fall")
    if season.lower() not in _STARTS or not j.get("date_posted"):
        return []
    d = datetime.fromtimestamp(j["date_posted"], UTC)
    return [f"{season} {d.year + (d.month >= _STARTS[season.lower()])}"]


def postings(listings, st):
    """The open entries for the wanted seasons that this user's work status allows."""
    out = []
    for j in listings:
        try:
            terms, sponsor = _terms(j), j.get("sponsorship") or ""
            if not j.get("active") or not j.get("is_visible", True) or terms and not set(terms) & set(st["terms"]):
                continue
            if "Citizenship" in sponsor and st["status"] not in ("", "citizen") or "Not Offer" in sponsor and st["status"] == "sponsor":
                continue
            out.append(Posting("list", job_id(j["url"]) or f"list:{j['id']}", j["company_name"].strip(), j["title"].strip(), "; ".join(j.get("locations") or []), j["url"], "", _epoch(j.get("date_posted"))))
        except (KeyError, TypeError, AttributeError):  # an entry with a missing field
            continue
    return out


def companies(listings):
    """[(name, ats, token)]: the boards of every company on the lists, the ones with most entries first."""
    seen, names = Counter(), {}
    for j in listings:
        b = board(j.get("url") or "")
        if b:
            seen[b] += 1
            names.setdefault(b, j.get("company_name") or b[1])
    return [(names[b], *b) for b, _ in seen.most_common()]
