"""Web search through Firecrawl, for openings that no list has yet and for people at a company. It works without an account; a free key raises the limits."""
import os
import re
import sys
from urllib.error import HTTPError

from autoapply import boards, filters, keys, paths
from autoapply.db import Posting
from autoapply.http import fetch_json

URL = "https://api.firecrawl.dev/v2/search"
MAX_QUERIES, RESULTS = 6, 10  # one query costs 2 credits


def queries(st):
    """At most MAX_QUERIES searches: each wanted role in each wanted season, with the first place added for the main role."""
    names = paths.data("roles.json")
    out = [f'{names[r]["label"]} intern {t}' for t in st["terms"] for r in st["roles"]]
    if st["places"]:
        out.insert(0, f'{names[st["roles"][0]]["label"]} intern {st["terms"][0]} {st["places"][0]}')
    return out[:MAX_QUERIES]


def _ask(query, fetch, **more):
    """(hits, credits used). When Firecrawl gives none, a ValueError says why."""
    key = os.environ.get("FIRECRAWL_API_KEY") or keys.get("firecrawl")
    try:
        r = fetch(URL, {"query": query, "limit": RESULTS, **more}, headers={"Authorization": f"Bearer {key}"} if key else {})
    except HTTPError as e:
        note = {401: "the Firecrawl key was refused", 402: "no Firecrawl credits left", 429: "Firecrawl's limit is reached"}.get(e.code, f"Firecrawl answered {e.code}")
        if not key and e.code in (401, 402, 429):
            note += "; a free key from firecrawl.dev raises it: uv run autoapply key set firecrawl"
        raise ValueError(note) from None
    except Exception as e:
        raise ValueError(f"Firecrawl did not answer ({type(e).__name__})") from None
    return (r.get("data") or {}).get("web") or [], r.get("creditsUsed") or 2


def people(company, words, fetch=fetch_json):
    """Public LinkedIn profiles that name a company, as the search engine shows them. LinkedIn itself is not asked."""
    found = []
    for hit in _ask(f'site:linkedin.com/in "{company}" {words}'.strip(), fetch)[0]:
        if m := re.match(r"https://(?:[\w-]+\.)?linkedin\.com/in/([\w%-]+)", hit.get("url") or ""):
            found.append({"linkedin_url": f"https://www.linkedin.com/in/{m[1]}", **{k: filters.sanitize(hit.get(k) or "")[0][:500] for k in ("title", "description")}})
    return found


def search(st, fetch=fetch_json, details=boards.details):
    """(postings, credits used, note). Only job boards the tool can read are searched, so each hit is checked at its source."""
    links, used, note = {}, 0, ""
    for q in queries(st):
        try:
            hits, cost = _ask(q, fetch, sources=[{"type": "web", "tbs": "qdr:w"}], includeDomains=list(boards.SEARCHED))
        except ValueError as e:
            note = str(e)
            break
        used += cost
        for hit in hits:
            id = boards.job_id(hit.get("url") or "")
            if id:
                links.setdefault(id, hit["url"].split("?")[0] if "gh_jid" not in hit["url"] else hit["url"])
    out = []
    for id, url in links.items():
        d = details(url)
        if d["open"] and d["title"]:
            out.append(Posting("web", id, d["company"], d["title"], d["place"], url, d["text"], None))
    print(f"web search: {len(links)} job links, {len(out)} open", file=sys.stderr)
    return out, used, note
