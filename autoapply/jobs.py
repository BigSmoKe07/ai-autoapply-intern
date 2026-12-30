"""Find jobs, keep the ones that can be this user's, and pick what to apply to today."""
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from autoapply import boards, connections, filters, http, lists, paths, profile, skills, web
from autoapply.db import Posting, row, stamp, today

THREADS = 24
COLS = "id, source, company, title, location, url, season, visa, score, role, warnings, posted, first_seen, status"
FAST = ("greenhouse", "lever", "ashby", "smartrecruiters")  # one request a board; Workday needs up to ten


def _named(company, names):
    """Whole names only: "Meta" must not hit "Metalenz"."""
    return filters.company(company) in {filters.company(n) for n in names}


@lru_cache
def _role_patterns():
    # lookarounds instead of \b, so "c++" would match too
    return {k: re.compile("|".join(rf"(?<!\w){re.escape(w)}(?!\w)" for w in r["keywords"]), re.I) for k, r in paths.data("roles.json").items()}


def role_of(title, roles):
    """The first wanted role with a keyword in the title."""
    return next((r for r in roles if _role_patterns()[r].search(title)), None)


def rank(p, st, mine=frozenset(), friends=frozenset()):
    """A cheap first order: role, place, dream company, someone the user knows there, shared skills. The fit score given after reading decides."""
    role = role_of(p.title, st["roles"])
    place = p.location.casefold()
    return (3 * (role == st["roles"][0]) + 2 * (role is not None) + (1 if any(x.casefold() in place for x in st["places"]) else 0)
            + 3 * _named(p.company, st["dream"]) + 2 * (filters.company(p.company) in friends) + min(0.1 * len(skills.find(f"{p.title} {p.description}") & mine), 2.0))


def fresh(posted, company, st, now=None):
    """Inside the age limit; a dream company gets twice the time. A date without an hour passes if any part of that day is inside."""
    hours = st["max_age_hours"] * (2 if _named(company, st["dream"]) else 1)
    return posted >= ((now or datetime.now(UTC)) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")[:len(posted)]


def _mine():
    try:
        return skills.find(profile.text())
    except ValueError:
        return frozenset()


def _key(conn, p):
    """One job on two lists has one key, also when only one list writes the season. Two seasons are two jobs."""
    key = filters.dedup_key(p.company, p.title, p.location)
    old = conn.execute("SELECT title FROM postings WHERE dedup_key=?", (key,)).fetchone()
    return " ".join([key, *sorted(set().union(*filters.term(p.title)))]) if old and filters.other_term(old["title"], p.title) else key


def ingest(conn, posts, st, day=None):
    """Store the postings this user can use. Returns the ids that are new."""
    out, mine, friends = [], _mine(), connections.keys(conn)
    for p in posts:
        try:
            season = filters.season(p.title, "", st["terms"])
            if season == "no" or _named(p.company, st["skip"]) or filters.wrong_level(p.title, st["level"]) or filters.elsewhere(p.location, st["where"]) or not p.url.startswith("https://") or boards.HANDSHAKE.search(p.url):
                continue
            text, warnings = filters.sanitize(p.description)
            v = filters.visa(text, st["status"]) if text.strip() else "flag"  # no text yet: not known
            if v == "blocked":
                continue
            p.description = text
            key = _key(conn, p)
            # a job that was closed and is up again under a new number is a new chance; the old one keeps its place under another key
            conn.execute("UPDATE postings SET dedup_key=dedup_key || ' closed ' || id WHERE dedup_key=? AND status='closed' AND id<>?", (key, p.id))
            cur = conn.execute(f"INSERT OR IGNORE INTO postings ({COLS.replace(', status', '')}, dedup_key, description) VALUES ({','.join('?' * 15)})",
                               (p.id, p.source, p.company, p.title, p.location, p.url, filters.season(p.title, text, st["terms"]), v, rank(p, st, mine, friends),
                                role_of(p.title, st["roles"]), "\n".join(warnings), p.posted, day or today(), key, text))
            if cur.rowcount:
                out.append(p.id)
                continue
            old = conn.execute("SELECT id, url FROM postings WHERE dedup_key=? AND status='new'", (key,)).fetchone()
            if old and boards.JOB_SITES.search(old["url"]) and not boards.JOB_SITES.search(p.url):  # the employer's own page beats a job site
                conn.execute("UPDATE postings SET url=?, description=?, visa=? WHERE id=?", (p.url, text, v, old["id"]))
            conn.execute("UPDATE postings SET posted=? WHERE id=? AND posted IS NULL", (p.posted, p.id))
        except Exception as e:  # one bad posting must not lose the rest
            print(f"skipped {p.id}: {e!r}", file=sys.stderr)
    conn.commit()
    return out


def search(conn, st, use_web=True, use_boards=False):
    """Read the public lists, then the web, then with use_boards every company board on the lists (some minutes)."""
    listings = lists.fetch_lists()
    found = {"lists": lists.postings(listings, st)}
    note = ""
    if use_web:
        found["web"], credits, note = web.search(st)
    all_boards = lists.companies(listings)
    wanted = [c for c in all_boards if c[1] in FAST or _named(c[0], st["dream"])] if use_boards else [c for c in all_boards if _named(c[0], st["dream"])]
    fetch = http.throttled(per_host=4)
    with ThreadPoolExecutor(THREADS) as ex:
        found["boards"] = [p for got in ex.map(lambda c: boards.feed(*c, fetch), wanted) for p in got]
    out = {k: {"found": len(v), "new": len(ingest(conn, v, st))} for k, v in found.items()}
    if use_web:
        out["web"]["credits_used"] = credits
    return {**out, **({"note": note} if note else {})}


def add(conn, st, items):
    """Jobs found by hand or by the AI: [{"url", and "company", "title", "location", "description" when the board cannot tell}]."""
    out = []
    for d in items:
        url = boards.real(str(d.get("url") or ""))
        if not url.startswith("https://"):
            out.append({"url": url, "error": "a job needs a link that starts with https://"})
            continue
        if boards.HANDSHAKE.search(url):
            out.append({"url": url, "error": boards.NOT_HANDSHAKE})
            continue
        got = boards.details(url)
        if got["open"] is False:
            out.append({"url": url, "error": "this job is closed"})
            continue
        f = {k: str(d.get(k) or got[g] or "").strip() for k, g in (("company", "company"), ("title", "title"), ("location", "place"), ("description", "text"))}
        if not f["company"] or not f["title"]:
            out.append({"url": url, "error": "company and title are needed; read the page and give them"})
            continue
        number = boards.job_id(url)
        id = number or "link:" + re.sub(r"\W+", "-", f"{f['company']} {f['title']} {f['location']}".casefold()).strip("-")[:120]
        text, warnings = filters.sanitize(f["description"])
        p = Posting("link", id, f["company"], f["title"], f["location"], url, text, stamp(str(d.get("posted") or "")))
        # asked for by name, so no filter drops it; what a filter would say comes along as a note
        v, key = filters.visa(text, st["status"]) if text.strip() else "flag", _key(conn, p)
        twin = conn.execute("SELECT url FROM postings WHERE dedup_key=?", (key,)).fetchone()
        if twin and number and boards.job_id(twin["url"]) not in (None, number):
            key = id  # two openings with one title in one city
        conn.execute(f"INSERT OR IGNORE INTO postings ({COLS.replace(', status', '')}, dedup_key, description) VALUES ({','.join('?' * 15)})",
                     (id, p.source, p.company, p.title, p.location, url, filters.season(p.title, text, st["terms"]), v, rank(p, st, _mine(), connections.keys(conn)), role_of(p.title, st["roles"]) or st["roles"][0],
                      "\n".join(warnings), p.posted, today(), key, text))
        row = conn.execute("SELECT id, company, title, location, url, visa, season, status, warnings FROM postings WHERE id=? OR dedup_key=? ORDER BY id=? DESC",
                           (id, key, id)).fetchone()
        out.append({**dict(row), "has_description": bool(text.strip())})
    conn.commit()
    return out


def _new(conn, st, now=None):
    """New jobs inside the age limit, best first. first_seen must pass too: Workday resets its date on a repost."""
    rows = conn.execute(f"SELECT {COLS} FROM postings WHERE status='new' ORDER BY score DESC, posted DESC, id")
    return [dict(r) for r in rows if all(fresh(d, r["company"], st, now) for d in (r["first_seen"], r["posted"]) if d)]


def _once(conn, rows):
    """One row for each job title and season at a company: the same internship in five cities is one application, and never a second one."""
    taken, out = {}, []
    titles = lambda r: taken.setdefault(filters.dedup_key(r["company"], r["title"], ""), [])
    for r in conn.execute("SELECT company, title FROM postings WHERE status NOT IN ('new', 'dropped', 'closed')"):
        titles(r).append(r["title"])
    for r in rows:
        if all(filters.other_term(t, r["title"]) for t in titles(r)):
            titles(r).append(r["title"])
            out.append(r)
    return out


def shortlist(conn, st, limit=40, now=None):
    """Unread jobs in a wanted role. The first role gets at least half, so it is not crowded out and does not crowd out."""
    read = {r["id"] for r in conn.execute("SELECT id FROM postings WHERE fit IS NOT NULL")}
    rows = [r for r in _once(conn, _new(conn, st, now)) if r["role"] and r["id"] not in read]
    main = [r for r in rows if r["role"] == st["roles"][0]]
    other = [r for r in rows if r["role"] != st["roles"][0]]
    n = min(len(main), max((limit + 1) // 2, limit - len(other)))
    return main[:n] + other[:limit - n]


def refresh(conn, rows, st, details=None):
    """Ask each company's board: drop closed jobs, fill in missing descriptions. Returns the rows still worth reading."""
    ask = http.throttled(http.location)
    if details is None:
        fetch = http.throttled()
        details = lambda url: boards.details(url, fetch)
    with ThreadPoolExecutor(THREADS) as ex:
        urls = list(ex.map(lambda r: boards.real(r["url"], ask), rows))
        found = list(ex.map(details, urls))
    keep = []
    for r, url, d in zip(rows, urls, found, strict=True):
        if conn.execute("SELECT 1 FROM postings WHERE id<>? AND (id=? OR url=?) AND status<>'dropped'", (r["id"], boards.job_id(url), url)).fetchone():
            conn.execute("UPDATE postings SET status='dropped' WHERE id=? AND status='new'", (r["id"],))  # the same job, listed twice under two titles
            continue
        conn.execute("UPDATE postings SET url=? WHERE id=?", (url, r["id"]))
        have = conn.execute("SELECT description FROM postings WHERE id=?", (r["id"],)).fetchone()[0]
        if d["open"] is False:
            conn.execute("UPDATE postings SET status='closed' WHERE id=? AND status='new'", (r["id"],))  # the user may have picked it in the meantime
            continue
        if d["text"] and not (have or "").strip():
            text, warnings = filters.sanitize(d["text"])
            v = filters.visa(text, st["status"])
            conn.execute("UPDATE postings SET description=?, visa=?, season=?, warnings=?, status=CASE WHEN status='new' AND ?='blocked' THEN 'dropped' ELSE status END WHERE id=?",
                         (text, v, filters.season(r["title"], text, st["terms"]), "\n".join(warnings), v, r["id"]))
            if v == "blocked":
                continue
        keep.append(r)
    conn.commit()
    return keep


def read(conn, ctx, st, id):
    """The text of a job's own page, for a board that gives none. Opens only the link that is stored for the job."""
    r = row(conn, id)
    if boards.HANDSHAKE.search(r["url"]):
        raise ValueError(boards.NOT_HANDSHAKE)
    page, codes = ctx.new_page(), []
    page.on("response", lambda x: codes.append(x.status) if x.request.is_navigation_request() and x.frame == page.main_frame else None)
    try:
        try:
            page.goto(r["url"], wait_until="domcontentloaded", timeout=45_000)
        except Exception as e:
            raise ValueError(f"the site does not answer, so there is no posting to read; leave the job for another day ({str(e).splitlines()[0][:120]})") from None
        page.wait_for_timeout(4000)
        if codes and codes[-1] >= 400:  # the last one, because a browser check answers 403 first and then lets the page through
            raise ValueError(f"the page answers {codes[-1]}, so there is no posting to read; leave the job for another day")
        shown = [page.main_frame, *(f for f in page.frames if f != page.main_frame and boards.board(f.url))]  # many companies show the job in their board's frame
        text, warnings = filters.sanitize("\n".join(f.evaluate("document.body.innerText") for f in shown))
    finally:
        page.close()
    v = filters.visa(text, st["status"])
    conn.execute("UPDATE postings SET description=?, visa=?, season=?, warnings=?, status=CASE WHEN status='new' AND ?='blocked' THEN 'dropped' ELSE status END WHERE id=?",
                 (text, v, filters.season(r["title"], text, st["terms"]), "\n".join(warnings), v, id))
    conn.commit()
    return {"id": id, "status": row(conn, id)["status"], "visa": v, "warnings": warnings, "text": text[:8000]}


def choose(conn, ids):
    """Jobs the user named: picked whatever their fit. One that cannot be picked does not stop the rest."""
    out = []
    for id in ids:
        try:
            r = row(conn, id)
            if r["status"] not in ("new", "dropped", "closed", "expired", "picked", "tailored", "needs_you"):
                raise ValueError(f"{id} is {r['status']} already")
        except ValueError as e:
            out.append({"id": id, "error": str(e)})
            continue
        conn.execute("UPDATE postings SET status='picked', filled_at=NULL WHERE id=?", (id,))
        out.append({k: r[k] for k in ("id", "company", "title", "location", "url", "role")})
    conn.commit()
    return out


def save_fit(conn, items):
    """items: [{"id", "fit": 0-100, "reason", "drop": true to leave it out}]. Returns the ids that are not new any more."""
    stale = []
    for d in items:
        if not isinstance(d["fit"], int) or not 0 <= d["fit"] <= 100:
            raise ValueError(f"fit must be a whole number from 0 to 100: {d['id']}")
        if not str(d.get("reason") or "").strip():
            raise ValueError(f"a reason is needed: {d['id']}")
        cur = conn.execute("UPDATE postings SET fit=?, fit_reason=?, status=? WHERE id=? AND status='new'", (d["fit"], d["reason"].strip(), "dropped" if d.get("drop") else "new", d["id"]))
        if not cur.rowcount:
            stale.append(d["id"])
    conn.commit()
    return stale


def pick(conn, st, n=None, min_fit=60, now=None):
    """Mark up to n read jobs as picked, best fit first, with a third of the places kept for the other roles when enough of them fit."""
    n = n or st["per_day"]
    ok = {r["id"] for r in _new(conn, st, now)}
    rows = [dict(r) for r in conn.execute("SELECT id, company, title, location, url, role, fit, fit_reason FROM postings WHERE status='new' AND fit>=? ORDER BY fit DESC, score DESC", (min_fit,))
            if r["id"] in ok and not boards.JOB_SITES.search(r["url"])]  # those pages hold no form
    rows = _once(conn, rows)
    kept = [r for r in rows if r["role"] != st["roles"][0]][:n // 3]
    kept += [r for r in rows if r not in kept][:n - len(kept)]
    kept.sort(key=lambda r: -r["fit"])
    conn.executemany("UPDATE postings SET status='picked' WHERE id=?", [(r["id"],) for r in kept])
    conn.commit()
    return kept
