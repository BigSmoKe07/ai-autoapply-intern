"""Online tests, interviews and answers with a date, found in the user's mail. The tool reminds; it opens no link from a mail and takes no test."""
from datetime import date, datetime, timedelta

from autoapply import db

KINDS = {"test": "Online test", "interview": "Interview", "answer": "Answer"}
KEEP_DAYS = 7  # one that has passed stays on the page this long: the company may still say yes to more time
REMIND = (0, 2)  # days left at which the user is told, once each


def add(conn, d):
    """d: {"id" of the job, or "company", "kind", "due", "what", "said": the mail's own words for the time, "from"}. The same one twice is one."""
    if d.get("kind") not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}")
    due = str(d.get("due") or "")
    db.check_day(due[:10])
    if len(due) != 10:
        try:
            due = datetime.strptime(due, "%Y-%m-%dT%H:%M").isoformat(timespec="minutes")
        except ValueError:
            raise ValueError(f"due looks like 2027-01-14 or 2027-01-14T17:00, in the user's own time, not {due!r}") from None
    company = db.row(conn, d["id"])["company"] if d.get("id") else " ".join(str(d.get("company") or "").split())
    if not company:
        raise ValueError("the job's id is needed, or the company")
    text = {k: " ".join(str(d.get(k) or "").split())[:300] for k in ("what", "said", "from")}
    conn.execute("INSERT OR IGNORE INTO deadlines (posting_id, company, kind, due, what, said, sender) VALUES (?,?,?,?,?,?,?)",
                 (d.get("id") or "", company, d["kind"], due, text["what"], text["said"], text["from"]))
    conn.commit()
    r = conn.execute("SELECT * FROM deadlines WHERE posting_id=? AND company=? AND kind=? AND due=?", (d.get("id") or "", company, d["kind"], due)).fetchone()
    return {k: r[k] for k in ("id", "company", "kind", "due", "done")}


def waiting(conn, now=None):
    """What is still to do, the closest first. Nothing for a company that has said no."""
    since = ((now or datetime.now()) - timedelta(days=KEEP_DAYS)).date().isoformat()
    return [dict(r) for r in conn.execute("SELECT d.*, p.title FROM deadlines d LEFT JOIN postings p ON p.id=d.posting_id"
                                          " WHERE d.done=0 AND d.due>=? AND COALESCE(p.outcome, '')<>'rejected' ORDER BY d.due", (since,))]


def done(conn, id):
    if not conn.execute("UPDATE deadlines SET done=1 WHERE id=?", (id,)).rowcount:
        raise ValueError(f"unknown deadline: {id}")
    conn.commit()


def days(due, now):
    return (date.fromisoformat(due[:10]) - now.date()).days


def when(due, now):
    """tomorrow at 17:00, in 3 days (Thursday, January 14)"""
    n, day, at = days(due, now), date.fromisoformat(due[:10]), f" at {due[11:]}" if len(due) > 10 else ""
    if n in (-1, 0, 1):
        return ("yesterday", "today", "tomorrow")[n + 1] + at
    return f"{f'in {n} days' if n > 0 else f'{-n} days ago'} ({day:%A}, {day:%B} {day.day}{at})"


def remind(conn, now):
    """[(id, days left, sentence)] for the ones that came close since the last reminder."""
    out = []
    for r in waiting(conn, now):
        n = days(r["due"], now)
        level = next((x for x in REMIND if n <= x), None)
        if level is not None and n >= 0 and (r["told"] is None or r["told"] > level):
            out.append((r["id"], level, f"{r['company']}: {KINDS[r['kind']].lower()} {when(r['due'], now)}"))
    return out


def told(conn, reminders):
    conn.executemany("UPDATE deadlines SET told=? WHERE id=?", [(level, id) for id, level, _ in reminders])
    conn.commit()
