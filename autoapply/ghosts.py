"""Signs that a posting may lead to no hire: the same job was closed and is up again, it has been open for months, or it collects names for later.
Hints for the reader. Nothing is dropped for them: companies also repost because nobody fitting came."""
import re
from datetime import UTC, date, datetime, timedelta

from autoapply import boards, filters, lists

AGAIN_DAYS, OLD_DAYS = 14, 60
_POOL = re.compile(r"\btalent (?:pool|pipeline|community|network)\b|\bpipeline (?:requisition|posting|role)\b|\bevergreen\b|\bgeneral (?:application|interest|consideration)\b|\bfuture (?:opportunit|opening|role|consideration)", re.I)
# in the text only where it speaks of this posting: many end with "join our talent community"
_POOL_TEXT = re.compile(r"\bevergreen (?:posting|requisition|role|position)|\bpipeline (?:requisition|posting)|\bnot (?:an? )?(?:active|current|open|specific) (?:opening|position|role|vacancy)"
                        r"|\bthis (?:is a |job |posting |requisition |position |role )?(?:is )?(?:posted |used |intended )?(?:for|to build|to create|to collect)\b[^.]{0,40}\b(?:pipeline|pool|future (?:opening|opportunit|role|need|hiring))", re.I)


def _day(seconds):
    return datetime.fromtimestamp(seconds, UTC).date() if seconds else None


def history(listings, terms):
    """What the public lists remember: {job: [(title, first day, last day, seasons)]} of closed entries for these seasons, and {job id: (first day, seasons)} of open ones."""
    closed, since = {}, {}
    for j in listings:
        try:
            start, season = _day(j.get("date_posted")), set(lists._terms(j))
            if j.get("active"):
                since[boards.job_id(j["url"]) or f"list:{j['id']}"] = start, season
            elif start and season & set(terms):
                key = filters.dedup_key(j["company_name"].strip(), j["title"].strip(), "; ".join(j.get("locations") or []))
                closed.setdefault(key, []).append((j["title"], start, _day(j.get("date_updated")) or start, season))
        except (KeyError, TypeError, AttributeError):  # an entry with a missing field
            continue
    return closed, since


def signs(conn, r, past, today=None):
    """Sentences about one stored job; none for most."""
    today, (closed, since), out = today or date.today(), past, []
    key = filters.dedup_key(r["company"], r["title"], r["location"] or "")
    listed, season = since.get(r["id"], (None, None))
    start = min([date.fromisoformat(d[:10]) for d in (r["posted"], r["first_seen"]) if d] + [listed] * bool(listed), default=today)
    before = [(title, a, b) for title, a, b, s in closed.get(key, []) if not season or season & s]  # last summer's twin of a fall job is another job
    before += [(x["title"], date.fromisoformat(x["first_seen"]), None) for x in conn.execute("SELECT title, first_seen FROM postings WHERE status='closed' AND id<>? AND dedup_key LIKE ? ESCAPE '!'", (r["id"], re.sub("([!%_])", r"!\1", key) + " closed %"))]
    before = [(a, b) for title, a, b in before if a <= start - timedelta(days=AGAIN_DAYS) and not filters.other_term(title, r["title"])]
    if before:
        a, b = max(before, key=lambda x: x[0])
        out.append(f"the same job was up from {a}{f' to {b}' if b and b > a else ''}, closed, and is posted again" + (f" ({len(before)} times before)" if len(before) > 1 else ""))
    if (n := (today - start).days) >= OLD_DAYS:
        out.append(f"open for {n} days")
    if _POOL.search(r["title"]) or _POOL_TEXT.search(r["description"] or ""):
        out.append("it seems to collect names for later openings")
    return out
