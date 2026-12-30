"""private/agent.db: jobs, people, messages, open questions."""
import sqlite3
from dataclasses import dataclass
from datetime import UTC, date, datetime

from autoapply import paths

# postings.status: new, dropped, picked, tailored, filled, needs_you, submitting, check_first, applied, closed, expired
# postings.outcome, after applied: interview, offer, rejected
# messages.status: queued, approved, sending, sent, dropped
SCHEMA = """
CREATE TABLE IF NOT EXISTS postings (
    id TEXT PRIMARY KEY, dedup_key TEXT UNIQUE, source TEXT,
    company TEXT, title TEXT, location TEXT, url TEXT, description TEXT,
    season TEXT, visa TEXT, score REAL, warnings TEXT, first_seen TEXT, posted TEXT,
    status TEXT DEFAULT 'new', role TEXT, fit INTEGER, fit_reason TEXT,
    tab TEXT, note TEXT, filled_at TEXT, approved TEXT, submitted_at TEXT, applied_at TEXT, outcome TEXT, outcome_at TEXT
);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY, company TEXT, name TEXT, role TEXT, email TEXT, email_source TEXT, linkedin_url TEXT, why TEXT,
    invite_status TEXT DEFAULT 'none', replied INTEGER DEFAULT 0, UNIQUE(company, name)
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, contact_id INTEGER, posting_id TEXT, channel TEXT, kind TEXT, subject TEXT, body TEXT,
    status TEXT DEFAULT 'queued', created TEXT, sent_at TEXT
);
CREATE TABLE IF NOT EXISTS questions (text TEXT PRIMARY KEY, later INTEGER DEFAULT 0, asked TEXT);
CREATE TABLE IF NOT EXISTS connections (linkedin_url TEXT PRIMARY KEY, name TEXT, company TEXT, key TEXT, position TEXT, since TEXT);  -- key: see filters.company
CREATE TABLE IF NOT EXISTS edits (  -- what the user changed in a filled form; decided: they said whether to keep it
    id INTEGER PRIMARY KEY, posting_id TEXT, question TEXT, kind TEXT, was TEXT, now TEXT, decided INTEGER DEFAULT 0, UNIQUE(posting_id, question, now)
);
CREATE TABLE IF NOT EXISTS alerts (id TEXT PRIMARY KEY, why TEXT, at TEXT);  -- jobs the watch has looked at; why is empty when there was nothing to tell
CREATE TABLE IF NOT EXISTS deadlines (
    id INTEGER PRIMARY KEY, posting_id TEXT, company TEXT, kind TEXT, due TEXT, what TEXT, said TEXT, sender TEXT,
    done INTEGER DEFAULT 0, told INTEGER, UNIQUE(posting_id, company, kind, due)
);
"""


@dataclass
class Posting:
    source: str  # where it was found: list, board, web or link
    id: str  # "greenhouse:123", the same from every source
    company: str
    title: str
    location: str
    url: str
    description: str
    posted: str | None  # see stamp()


def connect(path=None):
    conn = sqlite3.connect(path or paths.private("agent.db"), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def row(conn, id):
    r = conn.execute("SELECT * FROM postings WHERE id=?", (id,)).fetchone()
    if r is None:
        raise ValueError(f"unknown job id: {id}")
    return r


def today():
    return date.today().isoformat()


def now():
    return datetime.now().isoformat(timespec="minutes")


def check_day(s):
    try:  # fromisoformat also takes 20261101
        ok = date.fromisoformat(s).isoformat() == s
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise ValueError(f"a date looks like 2027-06-01, not {s!r}")
    return s


def stamp(s):
    """A posting date as stored: UTC "YYYY-MM-DDTHH:MM", or "YYYY-MM-DD" when only the day is known. Unusable: None."""
    try:
        if len(s) == 10:
            return check_day(s)
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC).strftime("%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        return None
