"""The today page: what is ready, what needs the user, the messages waiting for a yes, and every application so far."""
import csv
import io
from datetime import date, datetime, timedelta
from html import escape

from autoapply import apply, connections, deadlines, learn, outreach, paths, tailor

OUTCOMES = ("interview", "offer", "rejected")
RIPE, ENOUGH = 14, 10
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
    ready = f"<p>/prep {escape(d['company'])} in Claude Code gets you ready.</p>" if d["kind"] == "interview" else ""
    said = " ".join(f"{label} {escape(d[k])}." for label, k in (("In the mail:", "said"), ("From", "sender")) if d[k])
    return (f"<div class=row><b>{escape(d['company'])}</b>, {deadlines.KINDS[d['kind']].lower()} {escape(deadlines.when(d['due'], now))}"
            f"<br><small>{escape(d['title'] or '')}</small><p>{escape(d['what'])}</p>{ready}<p><small>{said}</small></p></div>")


def _applied(conn):
    return conn.execute("SELECT id, company, title, location, url, role, source, fit, posted, applied_at, COALESCE(outcome, '') outcome FROM postings WHERE status='applied' ORDER BY applied_at DESC, id").fetchall()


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
    # one value alone compares nothing
    shares = [(trait, v, n) for trait, values in works(conn, today).items() if sum("share" in n for n in values.values()) > 1 for v, n in values.items() if "share" in n]
    if any(n["interviews"] for *_, n in shares):
        rows = "".join(f"<tr><td>{escape(trait.capitalize())}<td>{escape(v)}<td>{n['applied']}<td>{n['interviews']}<td>{n['share']}" for trait, v, n in shares)
        table += f"<section><h2>What works</h2><p class=none>Applications that have an answer or are {RIPE} days old. A difference between small numbers is often chance.</p><div class=wide><table><tr><th>What<th><th>Applied<th>Interviews<th>Share{rows}</table></div></section>"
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


def _traits(conn, r):
    """What may have made a difference for one application: {question: [answers]}."""
    d, fit = tailor.out_dir(r["id"]), r["fit"]
    kinds = {m["kind"] for m in conn.execute("SELECT kind FROM messages WHERE posting_id=? AND status='sent'", (r["id"],))}
    days = (date.fromisoformat(r["applied_at"][:10]) - date.fromisoformat(r["posted"][:10])).days if r["posted"] and r["applied_at"] else None
    return {"role": [r["role"]], "source": [r["source"]],
            "fit": [] if fit is None else ["80 and up" if fit >= 80 else "70 to 79" if fit >= 70 else "under 70"],
            "days after posting": [] if days is None else ["0 to 1" if days < 2 else "2 to 3" if days < 4 else "4 to 7" if days < 8 else "over 7"],
            "letter": ["with" if (d / "cover.txt").exists() else "without"],
            "people": ["asked for a referral"] * ("referral" in kinds) + ["wrote to someone"] * ("initial" in kinds) or ["nobody"],
            "project on the resume": [p["name"] for p in (paths.load_json(d / "resume.json") or {}).get("projects", [])]}


def works(conn, today=None):
    """{trait: {value: {"applied", "interviews", "share"}}}, to see what works. An application counts once it has an answer or is RIPE days old; a share needs ENOUGH of them."""
    old, out = ((today or date.today()) - timedelta(days=RIPE)).isoformat(), {}
    for r in _applied(conn):
        if r["outcome"] or (r["applied_at"] or "9") < old:
            for trait, values in _traits(conn, r).items():
                for v in filter(None, values):
                    n = out.setdefault(trait, {}).setdefault(v, {"applied": 0, "interviews": 0})
                    n["applied"] += 1
                    n["interviews"] += r["outcome"] in ("interview", "offer")
    for values in out.values():
        for n in values.values():
            if n["applied"] >= ENOUGH:
                n["share"] = f"{100 * n['interviews'] / n['applied']:.0f}%"
    return out


def track(conn):
    """Applications and answers so far, and what the ones that led to an interview had in common."""
    done = _applied(conn)
    return {"applied": len(done), **{k: n for k in OUTCOMES if (n := sum(r["outcome"] == k for r in done))}, "what_works": works(conn),
            "note": f"counted once answered or {RIPE} days old; under {ENOUGH} applications a number says little, so it has no share",
            "jobs": [{k: r[k] for k in ("id", "company", "title", "applied_at", "outcome")} for r in done]}


def export(conn, path):
    """Every application as CSV, for a spreadsheet."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["applied", "company", "role", "location", "link", "answer"])
    # a leading apostrophe: a title that starts with "=" must not run as a formula
    w.writerows([[f"'{v}" if str(v)[:1] in "=+-@" and v else v for v in ((r["applied_at"] or "")[:10], r["company"], r["title"], r["location"], r["url"], NAMES[r["outcome"]])] for r in _applied(conn)])
    paths.write(path, out.getvalue())
    return {"file": str(path), "applications": len(_applied(conn))}
