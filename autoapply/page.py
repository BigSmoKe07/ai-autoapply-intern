"""The today page: what is ready, what needs the user, the messages waiting for a yes, and every application so far."""
import csv
import io
from datetime import date, datetime, timedelta
from html import escape

from autoapply import apply, connections, deadlines, learn, outreach, paths

OUTCOMES = ("interview", "offer", "rejected")
NAMES = {"": "Waiting", "interview": "Interview", "offer": "Offer", "rejected": "Rejected"}
HOW = {"email": "Email to", "linkedin_invite": "LinkedIn invite, no note, to", "linkedin_msg": "LinkedIn message to"}
STYLE = """:root{color-scheme:light;--ink:#1d2329;--pen:#1c3faa;--rule:#59646e;--hair:#b9c1c7}*{box-sizing:border-box}
body{margin:0;background:#cfd7da;color:var(--ink);font:16px/1.45 "Avenir Next","Segoe UI",Roboto,"Noto Sans",sans-serif}
main{max-width:980px;margin:0 auto;padding:40px 24px 80px}h1{font-size:40px;line-height:1.05;letter-spacing:-.02em;margin:0 0 8px}main>p{margin:0 0 26px;max-width:66ch}
section{border:2px solid var(--ink);background:#fff;margin-bottom:26px}.yellow{background:#fdf1a9}.pink{background:#fbdce2}
h2{font-size:22px;line-height:1.15;margin:0;padding:14px 16px;border-bottom:2px solid var(--ink)}h2 span{font-weight:400;color:var(--rule)}
.row{padding:12px 16px;border-bottom:1px solid var(--rule)}.row:last-child{border:0}.row p{margin:3px 0 0;max-width:80ch}.row small{font-size:14px;color:#46515a}
a{color:var(--pen)}pre{white-space:pre-wrap;font:inherit;color:var(--pen);margin:8px 0 0;max-width:72ch}.none{padding:12px 16px;margin:0;color:#46515a}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:8px 16px;border-bottom:1px solid var(--hair);vertical-align:top}th{font-size:15px}td:last-child{color:var(--pen);font-weight:600}
@media(max-width:700px){main{padding:24px 14px}h1{font-size:32px}.wide{overflow-x:auto}}"""


def _job(r, note):
    link = f' <a href="{escape(r["url"], quote=True)}" target="_blank" rel="noreferrer">Posting</a>' if (r["url"] or "").startswith("https://") else ""
    warn = f"<p><small>The posting tries to talk to an AI: {escape(r['warnings'])}</small></p>" if r["warnings"] else ""
    fit = f", fit {r['fit']}" if r["fit"] is not None else ""
    return f"<div class=row><b>{escape(r['company'])}</b>, {escape(r['title'])}<br><small>{escape((r['location'] or '')[:80])}{fit}</small>{link}<p>{escape(note or '')}</p>{warn}</div>"


def _message(m):
    text = f"<pre>{escape((m['subject'] + chr(10) * 2 if m['subject'] else '') + m['body'])}</pre>" if m["body"] else ""
    stuck = "<p><b>Started but not confirmed. Check whether it went out.</b></p>" if m["status"] == "sending" else ""
    if m["kind"] == "referral":  # the user may send it themself, so it needs the way there
        text += f'<p><a href="{escape(m["linkedin_url"], quote=True)}" target="_blank" rel="noreferrer">Their profile</a></p>'
    return (f"<div class=row><b>{'Ask before you apply:' if m['kind'] == 'referral' else escape(HOW[m['channel']])} {escape(m['name'])}</b>, {escape(m['role'] or '')} at {escape(m['company'])}"
            f"<br><small>{escape(m['why'] or '')}. For {escape(m['title'] or '')}</small>{stuck}{text}</div>")


def _deadline(d, now):
    """Words only: a link from a mail must not look checked because it stands on this page."""
    said = " ".join(f"{label} {escape(d[k])}." for label, k in (("In the mail:", "said"), ("From", "sender")) if d[k])
    return (f"<div class=row><b>{escape(d['company'])}</b>, {deadlines.KINDS[d['kind']].lower()} {escape(deadlines.when(d['due'], now))}"
            f"<br><small>{escape(d['title'] or '')}</small><p>{escape(d['what'])}</p><p><small>{said}</small></p></div>")


def _applied(conn):
    return conn.execute("SELECT id, company, title, location, url, role, source, applied_at, COALESCE(outcome, '') outcome FROM postings WHERE status='applied' ORDER BY applied_at DESC, id").fetchall()


def render(conn, mode="me", today=None):
    today = today or date.today()
    jobs = lambda s: conn.execute("SELECT company, title, location, url, fit, fit_reason, note, warnings FROM postings WHERE status=? ORDER BY fit DESC", (s,)).fetchall()
    ready = {"me": "Read each form in its tab, then press Submit there.", "ask": "Run /send in Claude Code to read the answers and approve them.", "auto": "These go out on the next run."}[mode]
    ready += f" The forms wait {apply.TAB_DAYS} days in the tool's browser window. Closing it loses them."
    now = datetime.combine(today, datetime.min.time())
    fresh = conn.execute("SELECT p.company, p.title, p.location, p.url, p.fit, p.warnings, a.why FROM alerts a JOIN postings p ON p.id=a.id WHERE a.why IS NOT NULL AND p.status='new' AND a.at>=? ORDER BY a.at DESC",
                         ((today - timedelta(days=1)).isoformat(),)).fetchall()
    def know(r):
        who = [p["name"] for p in connections.known(conn, r["company"])]
        return f" You know {', '.join(who[:3])}{f' and {len(who) - 3} more' if len(who) > 3 else ''} there: a referral counts most before you apply." if who else ""
    parts = [("yellow", "Deadlines", "Open the mail itself to begin. Tell Claude which are done.", [_deadline(d, now) for d in deadlines.waiting(conn, now)]),
             ("white", "Ready to submit", ready, [_job(r, (r["note"] or r["fit_reason"] or "") + know(r)) for r in jobs("filled")]),
             ("yellow", "Needs you", "Something on the form is yours to answer.", [_job(r, (r["note"] or "") + know(r)) for r in jobs("needs_you")]),
             ("yellow", "Check by hand", "It is not certain these were sent.", [_job(r, r["note"]) for r in jobs("check_first")]),
             ("white", "New and close to your profile", "Found since yesterday. /apply with the link prepares one now.", [_job(r, r["why"]) for r in fresh]),
             ("white", "Too late", "", [_job(r, r["note"]) for r in conn.execute("SELECT company, title, location, url, fit, note, warnings FROM postings WHERE status='expired' AND filled_at>=? ORDER BY filled_at DESC",
                                                                        ((today - timedelta(days=21)).isoformat(),))]),
             ("pink", "Messages", f"None is sent before you approve it with /send. After {outreach.WAIT_DAYS} days a draft is dropped.", [_message(m) for m in outreach.waiting(conn)]),
             ("yellow", "You changed these answers", "Run /send to say which ones to use next time.", [f"<div class=row><b>{escape(e['question'])}</b><p>{escape(e['was'] or 'empty')} became {escape(e['now'])}, for {escape(e['company'])}</p></div>" for e in learn.waiting(conn)]),
             ("yellow", "Questions for you", "", [f"<div class=row>{escape(r['text'])}</div>" for r in conn.execute("SELECT text FROM questions WHERE later=0 ORDER BY asked")])]
    body = "".join(f"<section class={c}><h2>{t} <span>{len(rows)}</span></h2>" + (f"<p class=none>{hint}</p>" if hint else "") + "".join(rows) + "</section>" for c, t, hint, rows in parts if rows)
    done = _applied(conn)
    week = sum((r["applied_at"] or "") >= (today - timedelta(days=6)).isoformat() for r in done)
    heard = {k: sum(r["outcome"] == k for r in done) for k in OUTCOMES}
    said = f"{len(done)} application{'s' if len(done) != 1 else ''}, {week} in the last 7 days. " + ", ".join(f"{n} {k}{'s' if n != 1 and k != 'rejected' else ''}" for k, n in heard.items() if n) if done else "No applications yet."
    rows = "".join(f"<tr><td>{(r['applied_at'] or '')[:10]}<td>{escape(r['company'])}<td>{escape(r['title'])}<td>{NAMES[r['outcome']]}" for r in done[:200])
    table = f"<section><h2>Applied <span>{len(done)}</span></h2><div class=wide><table><tr><th>Date<th>Company<th>Role<th>Answer{rows}</table></div></section>" if done else ""
    empty = "" if body else "<section><p class=none>Nothing is waiting. Run /daily in Claude Code to find jobs and fill their forms.</p></section>"
    return (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Today, AI AutoApply Intern</title><style>{STYLE}</style>"
            f"<main><h1>{today:%A}, {today:%B} {today.day}</h1><p>{escape(said)}</p>{empty}{body}{table}</main></html>")


def save(conn, mode="me"):
    path = paths.private("today.html")
    paths.write(path, render(conn, mode))
    return path


def show(path, ctx):
    page = next((p for p in ctx.pages if p.url.endswith("/today.html")), None) or next((p for p in ctx.pages if p.url in ("about:blank", "chrome://newtab/")), None) or ctx.new_page()
    page.goto(path.as_uri())
    page.bring_to_front()


def track(conn):
    """Applications and answers so far, by role and by where the job was found, to see what works."""
    done = _applied(conn)
    count = lambda rows: {"applied": len(rows), **{k: n for k in OUTCOMES if (n := sum(r["outcome"] == k for r in rows))}}
    by = lambda key: {v: count([r for r in done if r[key] == v]) for v in dict.fromkeys(r[key] for r in done)}
    return {**count(done), "by_role": by("role"), "by_source": by("source"), "jobs": [{k: r[k] for k in ("id", "company", "title", "applied_at", "outcome")} for r in done]}


def export(conn, path):
    """Every application as CSV, for a spreadsheet."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["applied", "company", "role", "location", "link", "answer"])
    # a leading apostrophe: a title that starts with "=" must not run as a formula
    w.writerows([[f"'{v}" if str(v)[:1] in "=+-@" and v else v for v in ((r["applied_at"] or "")[:10], r["company"], r["title"], r["location"], r["url"], NAMES[r["outcome"]])] for r in _applied(conn)])
    paths.write(path, out.getvalue())
    return {"file": str(path), "applications": len(_applied(conn))}
