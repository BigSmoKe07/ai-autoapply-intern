"""Has this employer had H-1B petitions approved, and does the posting say it uses E-Verify? For students on a visa.

The counts come from the yearly files USCIS publishes, read live into the cache; nothing of them is shipped here. E-Verify has no such file, only a search page."""
import csv
import io
import re
import sys
import time
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.error import HTTPError

from autoapply import filters, http, paths

FOR = ("student", "sponsor")  # the work statuses it matters to
PAGE = "https://www.uscis.gov/archive/h-1b-employer-data-hub-files"
URL = "https://www.uscis.gov/sites/default/files/document/data/h1b_datahubexport-{}.csv"
E_VERIFY = "https://www.e-verify.gov/e-verify-employer-search"
YEARS, KEEP_DAYS, NEAR = 3, 90, 3
_E_VERIFY = re.compile(r"\be-?verify\b", re.I)
_NOT = re.compile(r"\b(?:not|no|don't|doesn't)\b[^.]{0,40}\be-?verify\b", re.I)


def _text(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": http.AGENT}), timeout=60) as r:
        return r.read().decode("utf-8-sig", "replace")


def _add_up(texts):
    """The files' approvals by employer, into the cache. texts: what each file holds."""
    years, count = set(), Counter()
    for text in texts:
        for r in csv.DictReader(io.StringIO(text)):
            count[" ".join(r["Employer"].split())] += int(r["Initial Approval"] or 0) + int(r["Continuing Approval"] or 0)
            years.add(int(r["Fiscal Year"]))
    if not years:
        raise ValueError("these are not the H-1B files")
    t = {"years": sorted(years), "names": [[filters.company(n), n, c] for n, c in count.items() if n and c]}
    paths.save_json(paths.private("cache", "h1b.json"), t)
    return t


def from_files(files):
    """The CSV files the user saved from the USCIS page, for when it refuses the tool."""
    return _add_up([Path(f).expanduser().read_text(encoding="utf-8-sig", errors="replace") for f in files])


def _age(path):
    return (time.time() - path.stat().st_mtime) / 86400 if path.exists() else float("inf")


def table(fetch=_text):
    """{"years", "names": [[key, name, approvals]]} of the newest files, from a copy at most KEEP_DAYS old. None when there is nothing to read. Asks at most once a day."""
    copy, tried = paths.private("cache", "h1b.json"), paths.private("cache", "h1b.tried")
    if _age(copy) < KEEP_DAYS or _age(tried) < 1:
        return paths.load_json(copy)
    tried.touch()
    texts = []
    try:
        for year in range(date.today().year, 2008, -1):
            try:
                texts.append(fetch(URL.format(year)))
            except HTTPError as e:
                if e.code != 404:  # 404: not published as a file yet
                    raise
            if len(texts) == YEARS:
                break
        return _add_up(texts)
    except Exception as e:  # an old copy beats none
        print(f"H-1B files not read: {getattr(e, 'code', None) or type(e).__name__}", file=sys.stderr)
        return paths.load_json(copy)


def h1b(company, t):
    """One line. A name that is not in the files says nothing about the employer: it may have filed under another one."""
    if t is None:
        return f"not known: USCIS did not give the tool its files. Save the newest three from {PAGE} and run: uv run autoapply sponsor --csv <files>"
    key, span = filters.company(company), f"{t['years'][0]} to {t['years'][-1]}"
    same = [(c, n) for k, n, c in t["names"] if k == key]
    total = sum(c for c, _ in same)
    near = [f"{n} ({c})" for c, n in sorted(((c, n) for k, n, c in t["names"] if k.startswith(f"{key} ")), reverse=True)[:NEAR] if c > total]
    return (f"H-1B approvals {span}: " + (f"{total} ({', '.join(n for _, n in same)})" if same else "none under this name")
            + (f"; names that begin the same: {', '.join(near)}" if near else ""))


def says_e_verify(text):
    return any(_E_VERIFY.search(s) and not _NOT.search(s) for s in re.split(r"(?<=[.!?])\s+|\n", text))


def about(company, text="", t=None):
    return {"h1b": h1b(company, t), "e_verify": "the posting says the company uses it" if says_e_verify(text) else f"the posting does not say so; look it up: {E_VERIFY}"}
