"""People, messages and the limits on them. Nothing goes out unless the user approved it, and nothing goes out twice."""
import re
from datetime import date, timedelta

from autoapply import settings
from autoapply.db import check_day

PER_COMPANY, COMPANY_DAYS = 2, 30  # more than two people in a month reads as a mass mailing
WAIT_DAYS = 7  # a draft nobody approved is dropped after this
FOLLOWUP_WORDS = 50
CHANNELS = ("email", "linkedin_invite", "linkedin_msg")
_PROFILE = re.compile(r"https://(?:www\.)?linkedin\.com/in/[\w%-]+/?")
_EMAIL = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[a-zA-Z]{2,}")


def _group(channel):
    return "email" if channel == "email" else "linkedin"


def _ago(today, days):
    return (date.fromisoformat(today) - timedelta(days=days)).isoformat()


def add_contact(conn, company, name, role, why, email=None, email_source=None, linkedin_url=None):
    company, name = " ".join(company.split()), " ".join(name.split())
    if not company or not name:
        raise ValueError("company and name are required")
    if email and not _EMAIL.fullmatch(email):
        raise ValueError(f"not an email address: {email!r}")
    if email and email_source not in ("published", "verified"):
        raise ValueError("an email needs email_source 'published' (seen on a public page) or 'verified' (by the lookup); never a guess")
    if linkedin_url and not _PROFILE.fullmatch(linkedin_url):
        raise ValueError("linkedin_url must be https://www.linkedin.com/in/<name>")
    if not email and not linkedin_url:
        raise ValueError("an email or a linkedin_url is required")
    row = conn.execute("SELECT id, email, linkedin_url FROM contacts WHERE (lower(company)=lower(?) AND lower(name)=lower(?))"
                       " OR lower(email)=lower(?) OR lower(linkedin_url)=lower(?)", (company, name, email, linkedin_url)).fetchone()
    if row:
        conn.execute("UPDATE contacts SET role=?, why=?, email=COALESCE(?, email), email_source=COALESCE(?, email_source),"
                     " linkedin_url=COALESCE(?, linkedin_url) WHERE id=?", (role, why, email, email_source, linkedin_url, row["id"]))
        if email and email != row["email"] or linkedin_url and linkedin_url != row["linkedin_url"]:  # the yes was for the old address
            conn.execute("UPDATE messages SET status='queued' WHERE contact_id=? AND status='approved'", (row["id"],))
        conn.commit()
        return row["id"]
    cur = conn.execute("INSERT INTO contacts (company, name, role, why, email, email_source, linkedin_url) VALUES (?,?,?,?,?,?,?)",
                       (company, name, role, why, email, email_source, linkedin_url))
    conn.commit()
    return cur.lastrowid


def _sent(conn, contact_id, kind):
    return conn.execute("SELECT count(*), max(sent_at) FROM messages WHERE contact_id=? AND kind=? AND channel='email'"
                        " AND status='sent'", (contact_id, kind)).fetchone()


def queue(conn, contact_id, posting_id, channel, today, body="", subject=None, kind="initial"):
    check_day(today)
    c = conn.execute("SELECT * FROM contacts WHERE id=?", (contact_id,)).fetchone()
    if c is None:
        raise ValueError(f"unknown contact id: {contact_id}")
    if channel not in CHANNELS or kind not in ("initial", "followup"):
        raise ValueError(f"unknown channel or kind: {channel}, {kind}")
    if not conn.execute("SELECT 1 FROM postings WHERE id=?", (posting_id,)).fetchone():
        raise ValueError(f"unknown posting id: {posting_id}")
    if c["replied"]:
        raise ValueError("this person already replied; the user answers now")
    body, st = body.strip(), settings.load()
    if not st["emails" if channel == "email" else "linkedin_send"]:
        raise ValueError(f"{'emails' if channel == 'email' else 'LinkedIn messages'} are turned off in the settings")
    if re.search(r"\[[^\]]+\]|\{[^}]+\}|<[^>]+>", f"{subject or ''} {body}"):
        raise ValueError("a placeholder is still in the text")
    if channel == "email":
        if not c["email"]:
            raise ValueError("this contact has no email")
        if not body or not (subject or "").strip():
            raise ValueError("an email needs a subject and a body")
        most = min(FOLLOWUP_WORDS, st["email_words"]) if kind == "followup" else st["email_words"]
        if len(body.split()) > most:
            raise ValueError(f"{len(body.split())} words; the limit is {most}")
    else:
        if not c["linkedin_url"]:
            raise ValueError("this contact has no linkedin_url")
        if channel == "linkedin_invite" and c["invite_status"] != "none":
            raise ValueError("already invited")
        if channel == "linkedin_msg":
            if c["invite_status"] != "accepted":
                raise ValueError("a LinkedIn message needs an accepted invite")
            if not body or len(body) > st["linkedin_chars"]:
                raise ValueError(f"{len(body)} characters; a LinkedIn message needs 1 to {st['linkedin_chars']}")
        else:
            body = ""  # no note without Premium
    if kind == "followup":
        n, last = _sent(conn, contact_id, "initial")
        done, last_f = _sent(conn, contact_id, "followup")
        if channel != "email" or not n:
            raise ValueError("a follow-up needs a sent email")
        if done >= st["followups"]:
            raise ValueError(f"already followed up {done} times, which is the limit in the settings")
        if max(last, last_f or "") > _ago(today, st["followup_days"]):
            raise ValueError(f"last email was {max(last, last_f or '')}; wait {st['followup_days']} days")
    elif conn.execute("SELECT 1 FROM messages WHERE contact_id=? AND channel=? AND kind='initial' AND status!='dropped'",
                      (contact_id, channel)).fetchone():
        raise ValueError(f"this person already has a {channel}")
    if conn.execute("SELECT 1 FROM messages WHERE contact_id=? AND kind='followup' AND status IN ('queued','approved','sending')",
                    (contact_id,)).fetchone():
        raise ValueError("a follow-up is already waiting")
    others = conn.execute(
        "SELECT count(DISTINCT c.id) FROM contacts c JOIN messages m ON m.contact_id=c.id WHERE lower(c.company)=lower(?)"
        " AND c.id!=? AND m.status!='dropped' AND COALESCE(m.sent_at, m.created) > ?",
        (c["company"], contact_id, _ago(today, COMPANY_DAYS))).fetchone()[0]
    if others >= PER_COMPANY:
        raise ValueError(f"already {others} people at {c['company']} in {COMPANY_DAYS} days")
    cur = conn.execute("INSERT INTO messages (contact_id, posting_id, channel, kind, subject, body, created) VALUES (?,?,?,?,?,?,?)",
                       (contact_id, posting_id, channel, kind, subject, body, today))
    conn.commit()
    return cur.lastrowid


_ROWS = """SELECT m.id, m.channel, m.kind, m.subject, m.body, m.status, m.created, c.id AS contact_id, c.name, c.role, c.company,
                  c.why, c.email, c.linkedin_url, p.id AS posting_id, p.title, p.status AS posting_status, p.fit
           FROM messages m JOIN contacts c ON c.id=m.contact_id LEFT JOIN postings p ON p.id=m.posting_id """


def _left(conn, today):
    st = settings.load()
    left = {"email": st["emails_per_day"] * st["emails"], "linkedin": st["linkedin_per_day"] * st["linkedin_send"]}  # invites and messages share one cap
    for r in conn.execute("SELECT channel, count(*) n FROM messages WHERE status='sending' OR (status='sent' AND sent_at=?)"
                          " GROUP BY channel", (today,)):
        left[_group(r["channel"])] -= r["n"]
    return left


def waiting(conn):
    """Every unsent message, for the page."""
    return [dict(r) for r in conn.execute(_ROWS + "WHERE m.status IN ('queued','approved','sending') ORDER BY p.fit DESC, m.id")]


def ready(conn, today):
    """What the user can approve now: messages for jobs already applied to, best fit first, within today's caps."""
    check_day(today)
    conn.execute("UPDATE messages SET status='dropped' WHERE status='queued' AND created < ?", (_ago(today, WAIT_DAYS),))
    conn.commit()
    left, out = _left(conn, today), []
    for r in conn.execute(_ROWS + "WHERE m.status='queued' AND c.replied=0 AND p.status='applied' ORDER BY p.fit DESC, m.id"):
        if left[_group(r["channel"])] > 0:
            left[_group(r["channel"])] -= 1
            out.append(dict(r))
    return out


def restart(conn):
    """A new /send asks again: a yes from a run that stopped halfway does not carry over."""
    conn.execute("UPDATE messages SET status='queued' WHERE status='approved'")
    conn.commit()


def approve(conn, ids, today):
    can = {r["id"] for r in ready(conn, today)}
    if set(ids) - can:
        raise ValueError(f"not ready to approve: {sorted(set(ids) - can)}")
    conn.executemany("UPDATE messages SET status='approved' WHERE id=?", [(i,) for i in ids])
    conn.commit()


def claim(conn, message_id, today):
    """Take one approved message for sending. Once claimed it can never be claimed again, even if the run stops halfway."""
    check_day(today)
    conn.execute("BEGIN IMMEDIATE")
    try:
        m = conn.execute(_ROWS + "WHERE m.id=?", (message_id,)).fetchone()
        if m is None or m["status"] != "approved":
            raise ValueError(f"message {message_id} is {m['status'] if m else 'unknown'}, not approved")
        if conn.execute("SELECT replied FROM contacts WHERE id=?", (m["contact_id"],)).fetchone()[0]:
            raise ValueError("this person replied; do not send")
        if _left(conn, today)[_group(m["channel"])] <= 0:
            raise ValueError(f"today's {_group(m['channel'])} cap is reached")
        conn.execute("UPDATE messages SET status='sending' WHERE id=?", (message_id,))
        conn.commit()
        return dict(m)
    except BaseException:
        conn.rollback()
        raise


def finish(conn, message_id, ok, today, otherwise="dropped"):
    """After a claim: sent, or dropped when it certainly did not go out. Queued again when nothing was wrong with the message itself."""
    check_day(today)
    m = conn.execute("SELECT * FROM messages WHERE id=? AND status='sending'", (message_id,)).fetchone()
    if m is None:
        raise ValueError(f"message {message_id} was not claimed")
    conn.execute("UPDATE messages SET status=?, sent_at=? WHERE id=?", ("sent" if ok else otherwise, today if ok else None, message_id))
    if ok and m["channel"] == "linkedin_invite":
        conn.execute("UPDATE contacts SET invite_status='sent' WHERE id=?", (m["contact_id"],))
    conn.commit()


def drop(conn, ids):
    conn.executemany("UPDATE messages SET status='dropped' WHERE id=? AND status IN ('queued','approved')", [(i,) for i in ids])
    conn.commit()


def replied(conn, contact_id):
    if not conn.execute("UPDATE contacts SET replied=1 WHERE id=?", (contact_id,)).rowcount:
        raise ValueError(f"unknown contact id: {contact_id}")
    conn.execute("UPDATE messages SET status='dropped' WHERE contact_id=? AND status IN ('queued','approved')", (contact_id,))
    conn.commit()


def due_followups(conn, today):
    """People emailed long enough ago with no reply, with a follow-up left and none waiting."""
    check_day(today)
    st = settings.load()
    return [dict(r) for r in conn.execute(
        """SELECT c.id AS contact_id, c.name, c.company, max(m.sent_at) AS last, m.posting_id,
                  (SELECT subject FROM messages WHERE contact_id=c.id AND kind='initial' AND channel='email' AND status='sent') AS first_subject,
                  (SELECT body FROM messages WHERE contact_id=c.id AND kind='initial' AND channel='email' AND status='sent') AS first_email
           FROM contacts c JOIN messages m ON m.contact_id=c.id AND m.channel='email' AND m.status='sent'
           WHERE c.replied=0 AND c.email IS NOT NULL AND m.posting_id IN (SELECT id FROM postings)
             AND NOT EXISTS (SELECT 1 FROM messages WHERE contact_id=c.id AND status IN ('queued','approved','sending'))
           GROUP BY c.id HAVING max(m.sent_at) <= ? AND sum(m.kind='followup') < ?""",
        (_ago(today, st["followup_days"]), st["followups"]))]
