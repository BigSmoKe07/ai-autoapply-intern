"""Web search through Firecrawl, for openings that no list has yet. It works without an account; a free key raises the limits."""
import os
import sys
from urllib.error import HTTPError

from autoapply import boards, keys, paths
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


def search(st, fetch=fetch_json, details=boards.details):
    """(postings, credits used, note). Only job boards the tool can read are searched, so each hit is checked at its source."""
    key = os.environ.get("FIRECRAWL_API_KEY") or keys.get("firecrawl")
    head = {"Authorization": f"Bearer {key}"} if key else {}
    links, used, note = {}, 0, ""
    for q in queries(st):
        try:
            r = fetch(URL, {"query": q, "limit": RESULTS, "sources": [{"type": "web", "tbs": "qdr:w"}], "includeDomains": list(boards.SEARCHED)}, headers=head)
        except HTTPError as e:
            note = {401: "the Firecrawl key was refused", 402: "no Firecrawl credits left", 429: "Firecrawl's limit is reached"}.get(e.code, f"Firecrawl answered {e.code}")
            if not key and e.code in (401, 402, 429):
                note += "; a free key from firecrawl.dev raises it: uv run autoapply key set firecrawl"
            break
        except Exception as e:
            note = f"Firecrawl did not answer ({type(e).__name__})"
            break
        used += r.get("creditsUsed") or 2
        for hit in (r.get("data") or {}).get("web") or []:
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
