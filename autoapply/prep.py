"""What an interviewer has in front of them: the exact resume, letter and answers that went out for a job, next to the posting."""
from datetime import datetime

from autoapply import db, deadlines, paths, skills, tailor

LONG = 60  # characters; a shorter answer in a form is no topic for an interview


def pack(conn, id):
    """Everything to prepare from. missing: what is not on this computer any more."""
    r, d = db.row(conn, id), tailor.out_dir(id)
    resume, letter = paths.load_json(d / "resume.json"), d / "cover.txt"
    if resume is None:
        raise ValueError(f"no resume was made here for {id}; prepare from private/profile.md and the posting")
    said = [[q, a] for page, rows in (paths.load_json(d / "answers.json") or {}).items() if page != "files" for q, a in rows if len(a) >= LONG]
    entries = [{"name": x.get("org") or x["name"], "title": x.get("title") or x.get("stack"), "bullets": x["bullets"]} for kind in ("experience", "projects", "volunteering") for x in resume.get(kind, [])]
    page = " ".join([*(b for e in entries for b in e["bullets"]), *(str(e["title"]) for e in entries), *(s["items"] for s in resume.get("skills", []))])
    named, shown, now = skills.find(r["description"] or ""), skills.find(page), datetime.now()
    return {**{k: r[k] for k in ("id", "company", "title", "location", "url", "description", "status", "outcome")},
            "resume": entries, "letter": letter.read_text(encoding="utf-8").strip() if letter.exists() else None, "answers": said,
            "asked_and_shown": sorted(named & shown), "asked_not_shown": sorted(named - shown),
            "dates": [{**{k: x[k] for k in ("kind", "due", "what", "said")}, "when": deadlines.when(x["due"], now)} for x in deadlines.waiting(conn) if x["posting_id"] == id],
            "wrote_to": [dict(x) for x in conn.execute("SELECT DISTINCT c.name, c.role, c.replied FROM messages m JOIN contacts c ON c.id=m.contact_id WHERE m.posting_id=? AND m.status='sent'", (id,))],
            **({} if r["submitted_at"] else {"note": "the user pressed Submit themself; what they changed right before it may not show here"}),
            "missing": [k for k, v in (("the posting's text", r["description"]), ("the letter", letter.exists()), ("the answers", said)) if not v]}
