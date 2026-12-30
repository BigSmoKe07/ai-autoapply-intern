"""Plain JSON requests. They carry no name, address or other detail about the user."""
import json
import threading
import time
import urllib.request
from urllib.error import HTTPError
from urllib.parse import urlparse

TRIES, MAX_WAIT = 3, 30
AGENT = "Mozilla/5.0 (compatible; job-search)"


def fetch_json(url, body=None, timeout=30, headers=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data, {"User-Agent": AGENT, "Accept": "application/json",
                                             **({} if body is None else {"Content-Type": "application/json"}), **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def location(url, timeout=20):
    """Where a link leads, without going there."""
    try:
        urllib.request.build_opener(NoRedirect).open(urllib.request.Request(url, method="HEAD", headers={"User-Agent": AGENT}), timeout=timeout).close()
    except HTTPError as e:
        if 300 <= e.code < 400:
            return e.headers["Location"]
        raise
    return url


def throttled(fetch=fetch_json, sleep=time.sleep, per_host=2):
    """fetch with at most per_host requests at once to one host, and a wait and retry when a board says 429."""
    locks, guard = {}, threading.Lock()

    def wrapped(url, *a, **k):
        with guard:
            lock = locks.setdefault(urlparse(url).netloc, threading.Semaphore(per_host))
        with lock:
            for n in range(TRIES):
                try:
                    return fetch(url, *a, **k)
                except HTTPError as e:
                    if e.code != 429 or n == TRIES - 1:
                        raise
                    try:
                        wait = float(e.headers.get("Retry-After"))
                    except (TypeError, ValueError, AttributeError):
                        wait = 2 ** (n + 1)
                    sleep(min(wait, MAX_WAIT))
    return wrapped
