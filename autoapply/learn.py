"""What the user corrects in a form the tool has filled, offered as the answer for next time. Nothing is kept without their yes.

The tab remembers it: once a form is done, a listener in the page writes down what the form says whenever the user changes something.
The page itself could write there too, so what it holds is only ever shown to the user."""
import json
import re
from contextlib import suppress

from autoapply import answers, db, filters, forms, paths, tailor
from autoapply.legal import norm

SLOT = "autoapply-form"  # in the tab's own storage, which goes when the tab closes
LISTEN = "slot => { sessionStorage.removeItem(slot); if (window.__aaKeep) return; let t; const read = " + forms.READ + """;
  const keep = () => { const now = read().filter(q => q.kind !== 'file').map(q => [q.key, q.value, q.kind]); if (now.length) sessionStorage.setItem(slot, JSON.stringify(now)); };
  window.__aaKeep = e => { if (e.isTrusted) { clearTimeout(t); t = setTimeout(keep, 300); } };
  for (const on of ['input', 'change', 'click']) document.addEventListener(on, window.__aaKeep, true); }"""


def _base(id):
    return tailor.out_dir(id) / "filled.json"


def start(page, id):
    """The form is as the tool leaves it: from here on a change is the user's."""
    said = paths.load_json(tailor.out_dir(id) / "answers.json", {})
    paths.save_json(_base(id), {k: v for k, v in said.items() if k != "files"})
    with suppress(Exception):  # a page that has no storage: nothing is learned from it
        page.evaluate(LISTEN, SLOT)


def running(id):
    return _base(id).exists()


def stop(id):
    _base(id).unlink(missing_ok=True)


def changed(before, now):
    """[(question, was, is, kind)]. before: the pages of the form as filled, now: the page the user was on, as [question, answer, kind]."""
    here = {k for k, *_ in now}
    same = lambda page: sum(k in here for k, _ in page)
    page = max(before.values(), key=same, default=[])
    if not page or 2 * same(page) < len(page):  # another page, such as a newsletter box after the thank-you
        return []
    was = dict(page)
    return [(k, was.get(k, ""), v, kind) for k, v, kind in now if v and v != was.get(k)]


def _again(question, answer, kind, company):
    """Can another form ask the same and want the same answer? No to free text, a consent, a signature and its date, and what names the company."""
    return (kind != "textarea" and len(answer) <= 200 and not re.search(r" \(\d+\)$", question) and not answers.vouches(f"{question} {answer}") and answers.rule(question) != "signature"
            and norm(question) not in answers.SIGNED and f" {filters.company(company)} " not in f" {filters.company(question)} ")


def collect(conn, page, id):
    """Take down what the user has changed in this tab since the form was done."""
    before, now = paths.load_json(_base(id)), None
    with suppress(Exception):
        now = json.loads(page.evaluate("slot => sessionStorage.getItem(slot)", SLOT) or "null")
    if not before or not isinstance(now, list):
        return
    clean = lambda s: filters.sanitize(str(s))[0].strip()[:300]
    now = [tuple(map(clean, q)) for q in now[:300] if isinstance(q, list) and len(q) == 3]
    before = {p: [tuple(map(clean, q)) for q in rows] for p, rows in before.items()}
    company = db.row(conn, id)["company"]
    conn.executemany("DELETE FROM edits WHERE posting_id=? AND question=? AND now<>? AND decided=0", [(id, k, v) for k, v, _ in now])  # changed back is not changed
    conn.executemany("INSERT OR IGNORE INTO edits (posting_id, question, kind, was, now) VALUES (?,?,?,?,?)",
                     [(id, k, kind, was, v) for k, was, v, kind in changed(before, now) if _again(k, v, kind, company)])
    conn.commit()


def waiting(conn):
    """The changes nobody has decided about, the same one in two forms once. setup: the question on the setup page it belongs to."""
    asked, out = answers.questions(), {}
    for r in conn.execute("SELECT e.id AS n, p.company, e.question, e.was, e.now FROM edits e JOIN postings p ON p.id=e.posting_id WHERE e.decided=0 ORDER BY e.id"):
        i = answers.rule(r["question"])
        out.setdefault((norm(r["question"]), r["now"]), {**dict(r), **({"setup": asked[i]["ask"]} if i in asked else {})})
    return list(out.values())


def decide(conn, numbers, keep):
    """keep: from now on this is the answer to a question with exactly these words. The other changes of that question are settled with it."""
    rows = {r["id"]: r for r in conn.execute("SELECT * FROM edits WHERE decided=0")}
    if set(numbers) - rows.keys():
        raise ValueError(f"no such change: {sorted(set(numbers) - rows.keys())}; see: learn list")
    kept, saved = answers.learned(), answers.load()
    for r in (rows[n] for n in numbers):
        if keep:
            kept[norm(r["question"])] = {"question": r["question"], "answer": r["now"], "saved": answers.rests_on(r["question"], saved)}
        conn.executemany("UPDATE edits SET decided=1 WHERE id=?", [(x["id"],) for x in rows.values() if norm(x["question"]) == norm(r["question"]) and (keep or x["now"] == r["now"])])
    if keep:
        paths.save_json(paths.private("learned.json"), kept)
    conn.commit()
    return waiting(conn)
