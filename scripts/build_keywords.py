"""Count which skills live internship postings ask for, and write autoapply/data/keywords.json.

Reads the public boards of every company on the internship lists. Only the counts are kept, no posting text is shipped.
    uv run python scripts/build_keywords.py"""
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from autoapply import boards, filters, http, jobs, lists, paths, skills

EARLY = re.compile(r"\b(new grad\w*|early[ -]career|entry[ -]level|university grad\w*|campus|junior|graduate program|associate)\b", re.I)
PER_COMPANY = 4  # one big employer must not decide what a role needs
ENOUGH, TOP, FLOOR = 60, 30, 5  # postings a role needs before other levels are added; skills kept; lowest share in percent
# words that nearly every posting holds in its headings or legal text, so they say nothing about the job
NOISE = {"Requirements gathering", "Documentation", "Security", "Automation", "Monitoring", "Excel"}
KEEP = {"security": {"Security", "Monitoring"}, "cloud": {"Security", "Monitoring", "Automation"}, "qa": {"Automation", "Documentation"}, "data": {"Excel"}, "product": {"Documentation", "Excel"}}


def gather():
    """[[company, title, text]] of every opening, from a copy when there is one from today."""
    copy = paths.private("cache", f"openings-{date.today()}.json")
    if copy.exists():
        return paths.load_json(copy)
    known = [c for c in lists.companies(lists.fetch_lists()) if c[1] in ("greenhouse", "lever", "ashby")]
    fetch = http.throttled(per_host=4)
    with ThreadPoolExecutor(24) as ex:
        found = [[p.company, p.title, filters.sanitize(p.description)[0]] for got in ex.map(lambda c: boards.feed(*c, fetch), known) for p in got if p.description]
    paths.save_json(copy, found)
    return found


def count(openings, role):
    """{"postings": n, "skills": {name: percent}} for one role: internships first, then early-career jobs, then all."""
    title_fits, used, texts = jobs._role_patterns()[role], Counter(), []
    levels = (lambda t: filters._INTERN.search(t), lambda t: EARLY.search(t), lambda t: True)
    for fits in levels:
        seen = set()
        for company, title, text in openings:
            key = (company, title.casefold())
            if title_fits.search(title) and fits(title) and key not in seen and used[company] < PER_COMPANY and text not in texts:
                seen.add(key)
                used[company] += 1
                texts.append(text)
        if len(texts) >= ENOUGH:
            break
    named = Counter(s for t in texts for s in skills.find(t))
    share = {s: round(100 * n / len(texts)) for s, n in named.most_common() if s not in NOISE - KEEP.get(role, set())}
    return {"postings": len(texts), "skills": {s: n for s, n in list(share.items())[:TOP] if n >= FLOOR}}


def main():
    openings = gather()
    print(f"{len(openings)} openings", file=sys.stderr)
    out = defaultdict(dict)
    for role in paths.data("roles.json"):
        out[role] = count(openings, role)
        print(role, out[role]["postings"], ", ".join(f"{s} {n}" for s, n in list(out[role]["skills"].items())[:14]), file=sys.stderr)
    paths.save_json(paths.DATA / "keywords.json", {"made": str(date.today()), "roles": out})


if __name__ == "__main__":
    main()
