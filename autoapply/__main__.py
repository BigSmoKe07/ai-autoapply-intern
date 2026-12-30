"""Finds internships, scores and tailors your resume, fills application forms and drafts outreach.

Commands print JSON. An error prints {"error": ...} and exits with 1. In Claude Code, start with /setup."""
import argparse
import getpass
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from autoapply import (
    apply,
    connections,
    db,
    deadlines,
    doctor,
    ghosts,
    jobs,
    keys,
    learn,
    linkedin,
    lists,
    onepassword,
    outreach,
    page,
    paths,
    prep,
    profile,
    schedule,
    score,
    settings,
    setup_page,
    sponsors,
    tailor,
    watch,
    web,
    window,
)

MARKS = ("tailored", "needs_you", "check_first", "applied", "closed", "dropped", "expired", *page.OUTCOMES)
NEEDS_USER = ("setup", "add", "connections", "learn", "approve", "message", "linkedin", "key", "schedule", "daily", "export")  # never in the unattended run
BY_HAND = {"submit", "linkedin_send", "terms_boxes", "signature", "accounts"}  # what the tool may do in the user's name: changed only on the setup page
GENERAL = "general"  # in place of a job's id: the resume for no job in particular
MAX_TEXT = 5000


def _json(path, kind):
    """A file the AI wrote. Only from the private folder, so a command cannot be made to read something else."""
    if not path:
        raise ValueError("--file is needed")
    real = Path(path).resolve()
    if not real.is_relative_to(paths.home().resolve()):
        raise ValueError(f"the file must be in {paths.home()}")
    d = paths.load_json(real)
    if d is None:
        raise ValueError(f"no such file: {path}")
    if not isinstance(d, kind):
        raise ValueError(f"{path} must hold a JSON {'list' if kind is list else 'object'}")
    return d


def _setup(a):
    return setup_page.run(open_browser=not a.no_browser)


def _doctor(a):
    found = doctor.checks()
    return doctor.report(found) if sys.stdout.isatty() else found


def _settings(a):
    if a.change:
        if any("=" not in c for c in a.change):
            raise ValueError("write it like per_day=5")
        new = dict(c.split("=", 1) for c in a.change)
        if new.keys() & BY_HAND:
            raise ValueError(f"{', '.join(sorted(new.keys() & BY_HAND))}: the user changes this on the setup page: uv run autoapply setup")
        settings.save(new)
    return settings.load()


def _profile(a):
    p = profile.load()
    return {"file": str(paths.home() / profile.FILE), "problems": profile.problems(p), **{k: [x[key] for x in p[k]] for k, key in profile.KINDS.items()}, "skills": [s["label"] for s in p["skills"]]}


def _score(a):
    posting = a.posting or ""
    if posting and Path(posting).is_file():
        posting = Path(posting).read_text(encoding="utf-8")
    elif posting:
        posting = db.row(db.connect(), posting)["description"]
        if not posting:
            raise ValueError("this job has no description yet; run read first")
    r = score.score(a.file, a.role or settings.load()["roles"][0], posting)
    return score.report(r) if sys.stdout.isatty() and not a.json else r


def _search(a):
    return jobs.search(db.connect(), settings.load(), use_web=not a.no_web, use_boards=a.boards)


def _add(a):
    conn, st = db.connect(), settings.load()
    out = jobs.add(conn, st, _json(a.file, list) if a.file else [{"url": u} for u in a.url])
    past = ghosts.history(lists.fetch_lists(hours=24), st["terms"])
    return [{**r, **({"signs": s} if "id" in r and (s := ghosts.signs(conn, db.row(conn, r["id"]), past)) else {})} for r in out]


def _shortlist(a):
    conn, st = db.connect(), settings.load()
    out, visa = [], st["status"] in sponsors.FOR
    h1b, past = sponsors.table() if visa else None, ghosts.history(lists.fetch_lists(hours=24), st["terms"])
    for r in jobs.refresh(conn, jobs.shortlist(conn, st, 2 * a.limit), st):
        d = db.row(conn, r["id"])
        out.append({k: d[k] for k in ("id", "company", "title", "location", "url", "role", "visa", "season", "posted", "warnings")} | {"description": (d["description"] or "").strip()[:MAX_TEXT]}
                   | ({"signs": s} if (s := ghosts.signs(conn, d, past)) else {}) | ({"you_know": who} if (who := connections.known(conn, d["company"])) else {}) | ({"h1b": sponsors.h1b(d["company"], h1b)} if h1b else {}) | ({"e_verify": True} if visa and sponsors.says_e_verify(d["description"] or "") else {}))
    out = sorted(out, key=lambda r: not r["description"])[:a.limit]  # what can be read now comes first
    file = paths.private("tmp", "shortlist.json")
    paths.save_json(file, out)
    return {"count": len(out), "file": str(file), "no_description": [r["id"] for r in out if not r["description"]], **({"h1b": sponsors.h1b("", None)} if visa and not h1b else {})}


def _read(a):
    with window.attached() as ctx:
        return jobs.read(db.connect(), ctx, settings.load(), a.id)


def _fit(a):
    items = _json(a.file, list)
    stale = jobs.save_fit(db.connect(), items)
    return {"scored": len(items) - len(stale), "not_new": stale}


def _pick(a):
    conn = db.connect()
    return jobs.choose(conn, a.id) if a.id else jobs.pick(conn, settings.load(), a.n, a.min_fit)


def _show(a):
    conn = db.connect()
    r = db.row(conn, a.id)
    return {**dict(r), "files": tailor.files(a.id), "you_know": connections.known(conn, r["company"])}


def _prep(a):
    paths.private("prep", "x")  # where the page goes
    return prep.pack(db.connect(), a.id)


def _sponsor(a):
    if a.csv:
        t = sponsors.from_files(a.csv)
        return {"years": t["years"], "employers": len(t["names"])}
    if not a.name:
        raise ValueError("which one? the job's id, or a company")
    r = db.connect().execute("SELECT company, description FROM postings WHERE id=?", (a.name,)).fetchone()
    company = r["company"] if r else a.name
    return {"company": company, **sponsors.about(company, r["description"] or "" if r else "", sponsors.table())}


def _connections(a):
    return connections.load(db.connect(), a.file)


def _resume(a):
    if a.id == GENERAL:
        return tailor.build(GENERAL, _json(a.file, dict), settings.load()["roles"][0])
    conn = db.connect()
    r = _picked(conn, a.id)
    return _new_file(conn, r, tailor.build(a.id, _json(a.file, dict), r["role"] or settings.load()["roles"][0], r["description"] or ""))


def _cover(a):
    conn = db.connect()
    r = _picked(conn, a.id)
    return _new_file(conn, r, tailor.cover(a.id, _json(a.file, dict)["text"], f"{r['company']} {r['title']}"))


def _picked(conn, id):
    r = db.row(conn, id)
    if r["status"] not in ("picked", "tailored", "filled", "needs_you"):
        raise ValueError(f"{id} is {r['status']}; only a picked job gets a resume or a letter")
    return r


def _new_file(conn, r, out):
    """A form that is filled holds the old file, so it is opened again and approved again."""
    if out["pdf"]:
        old = apply.stale(r["id"])
        ready = old or r["status"] == "picked" and "Resume" in tailor.files(r["id"])
        conn.execute("UPDATE postings SET status=?, approved=NULL WHERE id=?", ("tailored" if ready else r["status"], r["id"]))
        conn.commit()
        if old:
            out["note"] = "the form in the tab holds the old file; run form open again"
    return out


def _form(a):
    conn = db.connect()
    with window.attached() as ctx:
        if a.action == "verify":
            return apply.verify(conn, ctx, a.id, a.url or "", a.code or "")
        if a.action == "fill":
            return apply.fill(conn, ctx, a.id, _json(a.file, dict) if a.file else {})
        return {"open": apply.open_, "fields": apply.fields, "next": apply.next_, "done": apply.done}[a.action](conn, ctx, a.id)


def _review(a):
    with window.attached() as ctx:
        return apply.review(db.connect(), ctx, a.id)


def _approve(a):
    with window.attached() as ctx:
        return apply.approve(db.connect(), ctx, a.id, a.code)


def _submit(a):
    with window.attached() as ctx:
        return apply.submit(db.connect(), ctx, a.id)


def _mark(a):
    conn = db.connect()
    return apply.outcome(conn, a.id, a.status) if a.status in page.OUTCOMES else apply.mark(conn, a.id, a.status, a.note)


def _sync(a):
    with window.attached() as ctx:
        return apply.sync(db.connect(), ctx)


def _today(a):
    path = page.save(db.connect(), settings.load()["submit"])
    try:
        with window.attached() as ctx:
            page.show(path, ctx)
    except Exception as e:  # the page is worth having without the window too
        return {"page": str(path), "note": f"open it yourself; the window did not start: {(str(e).splitlines() or [type(e).__name__])[0]}"}
    return {"page": str(path)}


def _track(a):
    return page.track(db.connect())


def _export(a):
    f = Path(a.file or paths.private("applications.csv"))
    if f.suffix != ".csv" or f.exists() and not f.read_text(encoding="utf-8", errors="replace").startswith("applied,company,"):
        raise ValueError("export writes a new .csv file, or one it wrote before")
    return page.export(db.connect(), f)


def _ask(a):
    conn = db.connect()
    if a.action != "list" and not (a.text or "").strip():
        raise ValueError("the question is needed")
    if a.action == "add":
        conn.execute("INSERT OR IGNORE INTO questions (text, asked) VALUES (?, ?)", (a.text, db.today()))
    elif a.action == "done":
        conn.execute("DELETE FROM questions WHERE text=?", (a.text,))
    elif a.action == "later":  # not asked again, and still known to be open
        conn.execute("UPDATE questions SET later=1 WHERE text=?", (a.text,))
    conn.commit()
    return [r["text"] for r in conn.execute("SELECT text FROM questions WHERE later=0 ORDER BY asked")]


def _learn(a):
    conn = db.connect()
    if a.action == "list":
        return learn.waiting(conn)
    if not a.n:
        raise ValueError("which change? give its number")
    return learn.decide(conn, a.n, a.action == "keep")


def _people(a):
    return web.people(db.row(db.connect(), a.id)["company"], " ".join(a.words))


def _contact(a):
    conn = db.connect()
    if a.action == "replied":
        outreach.replied(conn, a.id)
        return {"replied": a.id}
    if a.action == "open":  # written to and no answer yet, for the inbox check
        return [dict(r) for r in conn.execute("SELECT DISTINCT c.id, c.name, c.company, c.email FROM contacts c JOIN messages m"
                                              " ON m.contact_id=c.id WHERE m.status='sent' AND c.replied=0 AND c.email IS NOT NULL")]
    keep = ("company", "name", "role", "why", "email", "email_source", "linkedin_url")
    return _each(_json(a.file, list), lambda d: {"id": outreach.add_contact(conn, **{k: d.get(k) or None for k in keep}), "name": d["name"]})


def _each(items, fn):
    """One refused item must not lose the rest."""
    out = []
    for d in items:
        try:
            out.append(fn(d))
        except (ValueError, KeyError, AttributeError, TypeError) as e:
            out.append({"item": d, "error": f"missing {e}" if isinstance(e, KeyError) else str(e)})
    return out


def _draft(a):
    conn, today = db.connect(), db.today()
    if a.action == "followups":
        return outreach.due_followups(conn, today)
    keep = ("contact_id", "posting_id", "channel", "subject", "kind")
    return _each(_json(a.file, list), lambda d: {"id": outreach.queue(conn, today=today, body=d.get("body") or "", **{k: d[k] for k in keep if k in d})})


def _message(a):
    conn, today = db.connect(), db.today()
    if a.action == "ready":
        outreach.restart(conn)
        ready = outreach.ready(conn, today)
        mine = outreach.by_hand(conn)
        return {"ready": ready, "by_hand": mine, "later": [{k: r[k] for k in ("id", "name", "company", "title", "status", "posting_status")} for r in outreach.waiting(conn) if r not in ready + mine]}
    if not a.ids:
        raise ValueError("which message? give its id")
    if a.action == "approve":
        outreach.approve(conn, a.ids, today)
    elif a.action == "drop":
        outreach.drop(conn, a.ids)
    elif a.action == "claim":
        return outreach.claim(conn, a.ids[0], today)
    elif not (a.action == "sent" and outreach.sent_by_hand(conn, a.ids[0], today)):
        outreach.finish(conn, a.ids[0], a.action == "sent", today)
    return {a.action: a.ids}


def _linkedin(a):
    if not settings.load()["linkedin_send"]:
        raise ValueError("LinkedIn is turned off in the settings; read the warning in the README before you turn it on")
    if a.action == "login":
        with window.attached() as ctx:
            linkedin.login(ctx)
        return {"signed_in": True}
    conn = db.connect()
    if a.action == "check":
        linkedin.signed_in()
        return linkedin.accepted(conn)
    m = conn.execute("SELECT channel FROM messages WHERE id=?", (a.id,)).fetchone()
    if m is None or m["channel"] == "email":
        raise ValueError(f"no LinkedIn message with the id {a.id}")
    linkedin.signed_in()  # before the claim, which can be made only once
    last = paths.private("tmp", "linkedin_sent")
    if last.exists():  # at most one a minute
        time.sleep(max(0, min(60, 60 - (time.time() - last.stat().st_mtime))))
    m = outreach.claim(conn, a.id, db.today())
    last.touch()
    why = linkedin.invite(m["linkedin_url"], m["name"]) if m["channel"] == "linkedin_invite" else linkedin.message(m["linkedin_url"], m["name"], m["body"])
    status = "sent" if why is None else "queued" if re.match("LinkedIn (answered (429|999)|restricts|did not)|not signed in", why) else "dropped"
    outreach.finish(conn, a.id, why is None, db.today(), status)
    return {"id": a.id, "sent": why is None, "why": why, "status": status}


def _key(a):
    if a.action == "list":
        return keys.names()
    if not a.name:
        raise ValueError("which one? See: uv run autoapply key list")
    if a.action == "delete":
        keys.delete(a.name)
        return {"deleted": a.name}
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("run this in your own terminal, so the secret stays out of the chat")
    if a.action == "show":
        return keys.get(a.name) or "not saved"
    secret = getpass.getpass(f"{a.name} (not shown as you type): ").strip()
    if not secret:
        raise ValueError("nothing typed, nothing saved")
    if a.name == onepassword.TOKEN:
        onepassword.check(secret)
    keys.save(a.name, secret)
    conn = db.connect()
    conn.execute("DELETE FROM questions WHERE text LIKE ?", (f'%key set "{a.name}"',))  # it asked for this one, and may try again now
    conn.commit()
    return {"saved": a.name}


def _daily(a):
    return schedule.run()


def _schedule(a):
    return schedule.set_(a.action == "on", a.at, a.what, a.every)


def _watch(a):
    return watch.run(db.connect(), settings.load(), search=not a.remind)


def _deadline(a):
    conn = db.connect()
    if a.action == "add":
        return _each(_json(a.file, list), lambda d: deadlines.add(conn, d))
    if a.action == "done":
        deadlines.done(conn, a.id)
    return [{**{k: r[k] for k in ("id", "posting_id", "company", "title", "kind", "due", "what", "said")}, "when": deadlines.when(r["due"], datetime.now())} for r in deadlines.waiting(conn)]


def parser():
    p = argparse.ArgumentParser(prog="autoapply", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True, metavar="command")

    def cmd(name, fn, help, *args):
        s = sub.add_parser(name, help=help, description=help)
        s.set_defaults(fn=fn)
        for flags, kw in args:
            s.add_argument(*flags, **kw)
    arg = lambda *flags, **kw: (flags, kw)
    id_, file = arg("id", help="the job's id"), arg("--file", help="a JSON file in the private folder")
    cmd("setup", _setup, "open the setup page", arg("--no-browser", action="store_true", help="print the link and do not open it"))
    cmd("doctor", _doctor, "check what is installed and what is missing")
    cmd("settings", _settings, "show the settings, or change some: settings per_day=5", arg("change", nargs="*"))
    cmd("profile", _profile, "check private/profile.md")
    cmd("score", _score, "score a resume from 0 to 100 and say what to fix", arg("file", help="PDF, text or Markdown"), arg("--role", choices=tuple(paths.data("roles.json")), help="the kind of job it is for"),
        arg("--posting", help="score the keywords against one job: its id, or a text file"), arg("--json", action="store_true"))
    cmd("search", _search, "find new jobs", arg("--no-web", action="store_true", help="skip the web search"), arg("--boards", action="store_true", help="also read the companies' own boards; takes some minutes"))
    cmd("add", _add, "add jobs by link", arg("url", nargs="*"), file)
    cmd("shortlist", _shortlist, "write the best new jobs to private/tmp/shortlist.json", arg("--limit", type=int, default=40))
    cmd("read", _read, "read a posting from its page, when the shortlist has no description", id_)
    cmd("fit", _fit, "save how well each job fits", file)
    cmd("pick", _pick, "pick today's jobs, best fit first, or the ones you name", arg("id", nargs="*"), arg("--n", type=int), arg("--min-fit", type=int, default=60))
    cmd("show", _show, "everything known about a job", id_)
    cmd("prep", _prep, "what went out for a job, next to its posting, to get ready for the interview", id_)
    cmd("sponsor", _sponsor, "an employer's H-1B record, and whether the posting names E-Verify", arg("name", nargs="?", help="the job's id, or a company"),
        arg("--csv", nargs="+", help="read the H-1B files you saved from USCIS"))
    cmd("connections", _connections, "read the people you know from LinkedIn's export", arg("file", help="Connections.csv, or the zip from LinkedIn"))
    cmd("resume", _resume, "build the resume for a job, or with the id \"general\" one for no job in particular", id_, file)
    cmd("cover", _cover, "build the cover letter for a job", id_, file)
    cmd("form", _form, "work on a job's form in the browser window", arg("action", choices=("open", "fields", "fill", "next", "done", "verify")), id_, file, arg("--url", help="for verify: the link from the email"), arg("--code", help="for verify: the code from the email"))
    cmd("review", _review, "show what a filled form would send", id_)
    cmd("approve", _approve, "say yes to exactly the answers that review showed", id_, arg("code"))
    cmd("submit", _submit, "send an application, when the settings allow it", id_)
    cmd("mark", _mark, "set a job's status, or the answer you got", id_, arg("status", choices=MARKS), arg("--note"))
    cmd("sync", _sync, "read the open tabs: which applications went out")
    cmd("today", _today, "write and open the today page")
    cmd("track", _track, "applications and answers so far")
    cmd("export", _export, "every application as CSV", arg("file", nargs="?"))
    cmd("ask", _ask, "questions for the user", arg("action", choices=("add", "done", "later", "list")), arg("text", nargs="?"))
    cmd("learn", _learn, "what you changed in filled forms: keep it as the answer for next time, or not", arg("action", choices=("list", "keep", "drop")), arg("n", type=int, nargs="*"))
    cmd("people", _people, "find people at a job's company: people ID software engineer", id_, arg("words", nargs="*"))
    cmd("contact", _contact, "people at a company", arg("action", choices=("add", "open", "replied")), arg("id", type=int, nargs="?"), file)
    # drafting and sending are separate commands, so the daily run can be allowed one and not the other
    cmd("draft", _draft, "save message drafts, or list due follow-ups", arg("action", choices=("add", "followups")), file)
    cmd("message", _message, "approve and record messages", arg("action", choices=("ready", "approve", "drop", "claim", "sent", "failed")), arg("ids", type=int, nargs="*"))
    cmd("linkedin", _linkedin, "sign in, find accepted invites, send one approved message", arg("action", choices=("login", "check", "send")), arg("id", type=int, nargs="?"))
    cmd("key", _key, "keys and site passwords in the system's password store", arg("action", choices=("set", "show", "list", "delete")), arg("name", nargs="?"))
    cmd("daily", _daily, "one daily run, now")
    cmd("watch", _watch, "look for strong new jobs without AI, and show one notification about them and about close deadlines", arg("--remind", action="store_true", help="deadlines only, no search"))
    cmd("deadline", _deadline, "online tests, interviews and answers with a date", arg("action", choices=("add", "list", "done")), arg("id", type=int, nargs="?"), file)
    cmd("schedule", _schedule, "turn the daily run, or the watch between the runs, on or off", arg("action", choices=("on", "off")), arg("what", nargs="?", choices=("daily", "watch"), default="daily"),
        arg("--at", default="08:30", help="for the daily run, such as 08:30"), arg("--every", type=int, default=schedule.EVERY[0], help="for the watch: hours between two rounds, 3 to 12"))
    return p


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # a Windows console may not know every letter
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    a = parser().parse_args(argv)
    try:
        if os.environ.get(schedule.ALONE) and (a.cmd in NEEDS_USER or a.cmd == "settings" and a.change or a.cmd == "submit" and settings.load()["submit"] != "auto"):
            raise ValueError("the daily run may not do this; it needs the user")
        out = a.fn(a)
    except Exception as e:  # the AI reads this: one line, no traceback
        text = f"missing {e}" if isinstance(e, KeyError) else (str(e).splitlines() or [type(e).__name__])[0]
        print(json.dumps({"error": text}, ensure_ascii=False))
        sys.exit(1)
    print(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
