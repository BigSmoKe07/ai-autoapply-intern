"""Companies' own job boards: Greenhouse, Lever, Ashby, SmartRecruiters and Workday publish their openings as plain data."""
import re
import sys
from datetime import UTC, date, datetime, timedelta
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, unquote, urlparse

from autoapply.db import Posting, stamp
from autoapply.http import fetch_json, location

_HOSTS = {"boards.greenhouse.io": "greenhouse", "job-boards.greenhouse.io": "greenhouse", "jobs.lever.co": "lever", "jobs.ashbyhq.com": "ashby", "jobs.smartrecruiters.com": "smartrecruiters"}
SEARCHED = (*_HOSTS, "myworkdayjobs.com")
JOB_SITES = re.compile(r"^https?://([\w-]+\.)*(linkedin|indeed|glassdoor|wellfound|ycombinator|workatastartup|simplify|ziprecruiter|handshake|joinhandshake)\.(com|jobs)/", re.I)  # no form there to fill
HANDSHAKE = re.compile(r"^https?://([^/?#@]*@)?([\w-]+\.)*joinhandshake\.[a-z.]{2,6}(?=[/?#:]|$)", re.I)  # its terms forbid scripts that read jobs, so no page of it is ever opened
NOT_HANDSHAKE = "Handshake forbids programs on its pages. Open the job there yourself and press Apply Externally: that link of the employer is the one to give. A job without that button is yours to apply to on Handshake"
SHORT = "https://go.vansh.nyc/"  # one of the lists hides every employer's link behind its own


def real(url, ask=location):
    """The employer's link behind a short one. The same link when there is nothing to look up or the lookup fails."""
    if not url.startswith(SHORT):
        return url
    try:
        found = ask(url) or ""
    except Exception:
        return url
    found = re.sub("^http://", "https://", found)
    return found if found.startswith("https://") else url


def board(url):
    """(ats, token) of the board a job link belongs to, or None. A Workday token is "host|tenant|site"."""
    u = urlparse(url)
    host = (u.hostname or "").lower()
    parts = [unquote(p).strip() for p in u.path.split("/") if p]
    if host in _HOSTS and parts:
        token = parts[0]
        if token == "embed":  # old Greenhouse embed links carry the board in ?for=
            token = (parse_qs(u.query).get("for") or [""])[0].strip()
        return (_HOSTS[host], token.lower() if _HOSTS[host] == "greenhouse" else token) if token else None
    if host.endswith(".myworkdayjobs.com") and parts:
        if re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):
            parts = parts[1:]
        if parts:
            return "workday", f"{host}|{host.split('.')[0]}|{parts[0]}"
    return None


def _parts(url):
    """(ats, token, job id) of a job link, or None."""
    found, u = board(url), urlparse(url)
    query = parse_qs(u.query)
    if found is None:
        return None
    ats, token = found
    path = re.sub(r"/(apply|application)(/.*)?$", "", u.path.rstrip("/"))
    if ats == "workday":
        rest = path.partition(f"/{token.split('|')[2]}/")[2]
        return (ats, token, rest) if rest.startswith(("job/", "details/")) else None
    last = (query.get("gh_jid") or query.get("token") or [path.rsplit("/", 1)[-1]])[0]
    m = re.match(r"\d+" if ats == "greenhouse" else r"\d+|[0-9a-f-]{36}" if ats == "smartrecruiters" else r"[0-9a-f-]{36}", last)
    return (ats, token, m.group()) if m else None


def job_id(url):
    """One id for a job, whatever source found it: "greenhouse:123", "workday:acme/job/...". None for other sites."""
    p = _parts(url)
    if p:
        return f"workday:{p[1].split('|')[1]}/{p[2]}" if p[0] == "workday" else f"{p[0]}:{p[2]}"
    own = re.fullmatch(r"\d+", (parse_qs(urlparse(url).query).get("gh_jid") or [""])[0])  # a Greenhouse job on the company's own site
    return f"greenhouse:{own.group()}" if own else None


def _epoch(seconds):
    return stamp(datetime.fromtimestamp(seconds, UTC).isoformat()) if seconds else None


def _days_ago(text):
    """Workday says "Posted Today", "Posted Yesterday", "Posted 5 Days Ago" or "Posted 30+ Days Ago"."""
    m = re.search(r"today|yesterday|(\d+)\+? days? ago", text or "", re.I)
    if not m:
        return None
    return (date.today() - timedelta(days=int(m.group(1)) if m.group(1) else 0 if m.group().lower() == "today" else 1)).isoformat()


def _greenhouse(name, token, fetch):
    for j in fetch(f"https://boards-api.greenhouse.io/v1/boards/{quote(token)}/jobs?content=true")["jobs"]:
        yield f"greenhouse:{j['id']}", j["title"], (j.get("location") or {}).get("name"), j["absolute_url"], j.get("content"), stamp(j.get("first_published"))


def _lever(name, token, fetch):
    for j in fetch(f"https://api.lever.co/v0/postings/{quote(token)}?mode=json"):
        yield f"lever:{j['id']}", j["text"], (j.get("categories") or {}).get("location"), j["hostedUrl"], j.get("descriptionPlain"), _epoch((j.get("createdAt") or 0) / 1000)


def _ashby(name, token, fetch):
    for j in fetch(f"https://api.ashbyhq.com/posting-api/job-board/{quote(token)}")["jobs"]:
        yield f"ashby:{j['id']}", j["title"], j.get("location"), j["jobUrl"], j.get("descriptionPlain"), stamp(j.get("publishedAt"))


def _smartrecruiters(name, token, fetch):
    for j in fetch(f"https://api.smartrecruiters.com/v1/companies/{quote(token)}/postings?q=intern")["content"]:
        yield f"smartrecruiters:{j['id']}", j["name"], (j.get("location") or {}).get("fullLocation") or (j.get("location") or {}).get("city"), f"https://jobs.smartrecruiters.com/{quote(token)}/{j['id']}", "", stamp(j.get("releasedDate"))


def _workday(name, token, fetch):
    host, tenant, site = token.split("|")
    total = 1
    for offset in range(0, 200, 20):  # at most 10 pages; the total comes with the first one only
        if offset >= total:
            break
        page = fetch(f"https://{host}/wday/cxs/{tenant}/{site}/jobs", {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": "intern"})
        total = total if offset else page.get("total") or 0
        for j in page["jobPostings"]:
            yield f"workday:{tenant}{j['externalPath']}", j["title"], j.get("locationsText"), f"https://{host}/en-US/{site}{j['externalPath']}", "", _days_ago(j.get("postedOn"))


_FEEDS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby, "smartrecruiters": _smartrecruiters, "workday": _workday}


def feed(name, ats, token, fetch=fetch_json):
    """Every opening on one company's board. A board that fails is reported and skipped."""
    out = []
    try:
        for id, title, place, url, text, posted in _FEEDS[ats](name, token, fetch):
            out.append(Posting("board", id, name, (title or "").strip(), place or "", url, text or "", posted))
    except Exception as e:  # one bad board must never end the run
        print(f"skipped {name} ({ats}): {type(e).__name__}", file=sys.stderr)
    return out


def details(url, fetch=fetch_json):
    """What the company's own board says about one job: {"open", "title", "company", "place", "text"}.
    open is False when the job is gone and None when the board cannot be asked."""
    p, none = _parts(url), {"open": None, "title": "", "company": "", "place": "", "text": ""}
    if p is None:
        return none
    ats, token, job = p
    try:
        if ats == "greenhouse":
            j = fetch(f"https://boards-api.greenhouse.io/v1/boards/{quote(token)}/jobs/{quote(job)}")
            got = True, j.get("title"), j.get("company_name") or token, (j.get("location") or {}).get("name"), j.get("content")
        elif ats == "lever":
            j = fetch(f"https://api.lever.co/v0/postings/{quote(token)}/{quote(job)}")
            lists = "\n".join(f"{x.get('text')}\n{x.get('content')}" for x in j.get("lists") or [])
            got = True, j.get("text"), token, (j.get("categories") or {}).get("location"), f"{j.get('descriptionPlain') or ''}\n{lists}\n{j.get('additionalPlain') or ''}".strip()
        elif ats == "ashby":
            j = next((j for j in fetch(f"https://api.ashbyhq.com/posting-api/job-board/{quote(token)}")["jobs"] if j["id"] == job), {})
            got = bool(j), j.get("title"), token, j.get("location"), j.get("descriptionPlain")
        elif ats == "smartrecruiters":
            j = fetch(f"https://api.smartrecruiters.com/v1/companies/{quote(token)}/postings/{job}")
            text = "\n".join((s or {}).get("text") or "" for s in ((j.get("jobAd") or {}).get("sections") or {}).values())
            got = j.get("active", True), j.get("name"), (j.get("company") or {}).get("name") or token, (j.get("location") or {}).get("fullLocation") or (j.get("location") or {}).get("city"), text
        else:
            host, tenant, site = token.split("|")
            j = fetch(f"https://{host}/wday/cxs/{tenant}/{site}/{job}")
            info = j.get("jobPostingInfo") or {}
            got = bool(info.get("canApply", True)) if info else None, info.get("title"), (j.get("hiringOrganization") or {}).get("name") or tenant, info.get("location"), info.get("jobDescription")
    except HTTPError as e:
        return {**none, "open": False if e.code in (404, 410) else None}
    except Exception:  # an odd answer says nothing about the job
        return none
    company = got[2] or ""  # some boards give only the name in the link, such as "acme-robotics"
    return {"open": got[0], "title": (got[1] or "").strip(), "company": re.sub(r"[-_]+", " ", company).title() if company == token.split("|")[-2 if ats == "workday" else 0] and company.islower() else company, "place": got[3] or "", "text": got[4] or ""}
