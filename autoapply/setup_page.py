"""The setup form: a page on this computer that asks everything once. Answers are saved as they are typed."""
import json
import re
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from autoapply import answers, filters, paths, score, settings

MAX_BODY = 15_000_000
IDLE = 3600  # seconds without a request before the page gives up
_DAY = {"date": r"\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", "month": r"\d{4}-(0[1-9]|1[0-2])"}


def bank():
    """The questions with every option written out as [value, label]."""
    groups = paths.data("questions.json")
    for g in groups:
        for q in g["questions"]:
            if q.get("options") == "roles":
                q["options"] = [[k, r["label"]] for k, r in paths.data("roles.json").items()]
            elif q.get("options") == "terms":
                q["options"] = [[t, t] for t in settings.terms()]
            elif q.get("options"):
                q["options"] = [o if isinstance(o, list) else [o, o] for o in q["options"]]
    return groups


_ONE = threading.Lock()


def _first():
    """The answers the page shows before the user touches it."""
    return {id: q["default"] for id, q in answers.questions().items() if q.get("default") and q.get("to") != "settings"}


def state():
    show = {k: ("Yes" if v else "No") if isinstance(v, bool) else v for k, v in settings.load().items()}
    if "accounts" not in _saved():  # the one Yes or No that shows no answer until the user gives one
        del show["accounts"]
    return {"groups": bank(), "answers": {**_first(), **answers.load()}, "settings": show, "resume": paths.load_json(paths.home() / "tmp" / "resume.json")}


def save(new):
    """Check and keep changed answers and settings. Returns {id: what is wrong} for the ones that were not kept."""
    known, wrong, kept = answers.questions(), {}, answers.load()
    for id, v in (new.get("answers") or {}).items():
        q, v = known.get(id), str(v).strip()
        if q is None or q.get("to") == "settings":
            wrong[id] = "not a known question"
        elif v and q.get("type") in _DAY and not re.fullmatch(_DAY[q["type"]], v):
            wrong[id] = f"write it like {'2027-06-01' if q['type'] == 'date' else '2029-05'}"
        elif v and q.get("type") == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.\w{2,}", v):
            wrong[id] = "this does not look like an email address"
        elif v and q.get("type") == "url" and not re.fullmatch(r"(https?://)?[\w-]+(\.[\w-]+)+(/\S*)?", v):
            wrong[id] = "this does not look like a link"
        else:
            kept[id] = "https://" + v if v and q.get("type") == "url" and not v.startswith("http") else v
    paths.save_json(paths.private("answers.json"), kept)
    for id, v in (new.get("settings") or {}).items():
        try:
            settings.save({id: v})
        except ValueError as e:
            wrong[id] = str(e)
    return wrong


def _saved():
    return paths.load_json(paths.home() / "settings.json") or {}


def open_questions():
    """Questions setup cannot do without that have no answer yet, as [(id, question)]."""
    a, st = answers.load(), _saved()
    fixed = {"submit", "roles", "terms"}  # these start with a sensible value
    return [(id, q["ask"]) for id, q in answers.questions().items() if q.get("need") and id not in fixed
            and not (st.get(id) or st.get(id) is False if q.get("to") == "settings" else a.get(id) or q.get("default"))]


def prefill(text):
    """What a resume says about its owner, for the empty boxes. The user checks it on the page."""
    doc = score.parse(text)
    head, first = "\n".join(doc["head"]), (doc["head"] or [""])[0]
    school = "\n".join(e["head"] for s in doc["sections"] if s["kind"] == "education" for e in s["entries"][:1]) or "\n".join(x for s in doc["sections"] if s["kind"] == "education" for x in s["lines"])
    out = {}

    def take(id, pattern, where, group=0):
        m = re.search(pattern, where, re.I)
        if m:
            out[id] = m.group(group).strip(" .,|")
    name = re.sub(r"[^\w\s'.-].*", "", first).split()
    if 2 <= len(name) <= 4 and not re.search(r"[\d@]|resume|curriculum", first, re.I):
        out["first_name"], out["last_name"] = name[0].title() if name[0].isupper() else name[0], " ".join(n.title() if n.isupper() else n for n in name[1:])
    take("email", r"[^\s|,;:]+@[^\s|,;]+\.\w{2,}", head)
    take("phone", r"(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}", head)
    take("linkedin", r"(?:https?://)?(?:www\.)?linkedin\.com/in/[\w%-]+", head)
    place = re.search(rf"([A-Z][A-Za-z.' -]*), ?({'|'.join(filters.STATE.values())}|(?i:{'|'.join(filters.STATE)}))\b", head)
    if place:
        out["city"], out["state"] = place[1].strip(), {v: k for k, v in filters.STATE.items()}.get(place[2], place[2]).title()
    take("github", r"(?:https?://)?(?:www\.)?github\.com/[\w-]+", head)
    take("school", r"[A-Z][\w.&'-]*(?: (?:of|at|the|and|[A-Z][\w.&'-]*))* (?:University|College|Institute)(?: of(?: [A-Z][\w&-]*)+)?|(?:University|College|Institute) of(?: [A-Z][\w&-]*)+", school)
    take("degree", r"(?:Bachelor|Master|Doctor|Associate)(?:'?s)?(?: of (?:Science|Arts|Engineering|Technology|Business Administration|Applied Science|Philosophy))?", school)
    take("major", r"\b(?:in|,) ((?:Computer|Software|Electrical|Data|Information|Mechanical|Applied|Cyber|Artificial)[\w &-]*?)(?=\s*(?:,|\||\(|;|GPA|Expected|\d|$))", school, 1)
    take("gpa", r"GPA:?\s*(\d\.\d{1,2})|(\d\.\d{1,2})\s*/\s*4", school)
    if out.get("gpa"):
        out["gpa"] = re.search(r"\d\.\d+", out["gpa"]).group()
    end = score._when(doc["sections"] and next((e["dates"] for s in doc["sections"] if s["kind"] == "education" for e in s["entries"][:1]), "") or "")
    if end and end[1] and end[0] < 9999:
        out["grad"] = f"{end[0]}-{end[1]:02d}"
    return out


def take_resume(data, name):
    """Keep the uploaded resume, read its text for the AI, score it, and offer what it says about its owner."""
    ending = name.rsplit(".", 1)[-1].lower()
    if ending not in ("pdf", "txt", "md"):
        raise ValueError("use a PDF; from Word or Google Docs, export one first")
    file = paths.private("tmp", f"my_resume.{ending}")
    file.write_bytes(data)
    text, pages = score.read(file)
    paths.write(paths.private("tmp", "my_resume.txt"), text)
    r = score.grade(text, pages, name, settings.load()["roles"][0])
    seen = {"name": name, "score": r["score"], "band": r["band"], "fix": [c["say"] for c in r["checks"] if c["id"] in r["fix_first"]]}
    paths.save_json(paths.private("tmp", "resume.json"), seen)
    return {"resume": seen, "found": prefill(text)}


def run(open_browser=True, idle=IDLE):
    """Serve the page until the user presses Finish. Returns what the next step needs to know."""
    key, over, poked = secrets.token_urlsafe(24), threading.Event(), threading.Event()
    finished = []

    class Page(BaseHTTPRequestHandler):
        def _allowed(self):
            poked.set()
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            given = self.headers.get("X-Key") or (parse_qs(urlparse(self.path).query).get("k") or [""])[0]
            return host in ("127.0.0.1", "localhost") and secrets.compare_digest(given.encode(), key.encode())  # another site in the browser has no key

        def _send(self, code, body, kind="application/json"):
            body = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            for k, v in (("Content-Type", kind + "; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                         ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; form-action 'none'; frame-ancestors 'none'")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if not self._allowed():
                return self._send(403, {"error": "open the link from the terminal"})
            if path == "/":
                return self._send(200, (paths.DATA / "setup.html").read_bytes(), "text/html")
            self._send(200, state()) if path == "/state" else self._send(404, {"error": "no such page"})

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            body, path = self.rfile.read(min(size, MAX_BODY)), urlparse(self.path).path  # also when refused: with data left unread the browser may lose the answer
            if not self._allowed() or size > MAX_BODY:
                return self._send(403, {"error": "refused"})
            _ONE.acquire()  # two tabs may save at once, and both read the file before they write it
            try:
                if path == "/resume":
                    out = take_resume(body, (self.headers.get("X-Name") or "resume.pdf").replace("/", "_"))
                elif path == "/save":
                    out = {"wrong": save(json.loads(body))}
                elif path == "/finish":
                    out = {"wrong": save(json.loads(body)), "open": open_questions()}
                    if not out["wrong"] and not out["open"]:
                        paths.save_json(paths.private("answers.json"), {**_first(), **answers.load()})  # what the page showed is what the user agreed to
                        finished.append(True)
                else:
                    return self._send(404, {"error": "no such page"})
            except Exception as e:
                return self._send(400, {"error": str(e).splitlines()[0] if isinstance(e, ValueError) and str(e) else f"that did not work ({type(e).__name__})"})
            finally:
                _ONE.release()
            self._send(200, out)
            if finished:
                over.set()

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/?k={key}"
    print(f"Setup page: {url}", file=sys.stderr, flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        while not over.wait(idle):
            if not poked.is_set():
                break
            poked.clear()
    except KeyboardInterrupt:
        pass
    server.shutdown()
    text = paths.home() / "tmp" / "my_resume.txt"
    return {"finished": bool(finished), "still_open": [ask for _, ask in open_questions()], "resume_text": str(text) if text.exists() else None, "profile": (paths.home() / "profile.md").exists()}
