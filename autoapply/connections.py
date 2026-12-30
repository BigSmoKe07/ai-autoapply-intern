"""People the user already knows, from LinkedIn's own export of their connections. They stay in the private folder, and LinkedIn is not asked."""
import csv
import io
import zipfile
from pathlib import Path

from autoapply import filters, outreach

HELP = "LinkedIn: Settings, Data privacy, Get a copy of your data, Connections"


def load(conn, path):
    """Read Connections.csv, or the zip it comes in. An older export is replaced."""
    path = Path(path).expanduser()
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            inner = next((n for n in z.namelist() if n.rsplit("/", 1)[-1] == "Connections.csv"), None)
            if inner is None:
                raise ValueError(f"no Connections.csv in this export. {HELP}")
            raw = z.read(inner)
    else:
        raw = path.read_bytes()
    lines = raw.decode("utf-8-sig", "replace").splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("First Name,")), None)  # some lines of notes come first
    if start is None:
        raise ValueError(f"this is not LinkedIn's Connections.csv. {HELP}")
    people = {}
    for r in csv.DictReader(io.StringIO("\n".join(lines[start:]))):
        url, name, company = (r.get("URL") or "").strip().rstrip("/"), f"{r['First Name'] or ''} {r['Last Name'] or ''}".strip(), (r.get("Company") or "").strip()
        if name and company and outreach.PROFILE.fullmatch(url):
            people[url] = (url, name, company, filters.company(company), (r.get("Position") or "").strip(), (r.get("Connected On") or "").strip())
    with conn:
        conn.execute("DELETE FROM connections")
        conn.executemany("INSERT INTO connections (linkedin_url, name, company, key, position, since) VALUES (?,?,?,?,?,?)", people.values())
    open_ = {r["company"] for r in conn.execute("SELECT DISTINCT company FROM postings WHERE status IN ('new', 'picked', 'tailored', 'filled', 'needs_you')")}
    return {"people": len(people), "with_open_jobs": sorted(c for c in open_ if known(conn, c))}


def known(conn, company):
    """The user's connections who say they work there."""
    return [dict(r) for r in conn.execute("SELECT name, position, since, linkedin_url FROM connections WHERE key=? ORDER BY name", (filters.company(company),))]


def keys(conn):
    return {r["key"] for r in conn.execute("SELECT DISTINCT key FROM connections")}
