"""What the user corrects in a form the tool has filled, offered as the answer for next time. Nothing is kept without their yes.

The tab remembers it: once a form is done, a listener in the page writes down what the form says whenever the user changes something.
The page itself could write there too, so what it holds is only shown: to the user as their change, and in the record of what this form said. It is no answer for another form before their yes."""
import json
import re
from contextlib import suppress
from pathlib import Path

from autoapply import answers, db, filters, forms, paths, tailor
from autoapply.legal import norm

SLOT = "autoapply-form"  # in the tab's own storage, which goes when the tab closes
# {the questions of a page of the form: what it said last}, the page changed last at the end
LISTEN = "slot => { sessionStorage.removeItem(slot); if (window.__aaKeep) return; let t; const read = " + forms.READ + """;
  const keep = () => {
    const nameless = q => /radio|buttons/.test(q.kind) && q.key.replace(/ \\(\\d+\\)$/, '') === q.options.join(' / ');  // no kind: nothing to learn from it
    const now = read().filter(q => q.kind !== 'file').map(q => [q.key, q.value, nameless(q) ? '' : q.kind]), page = now.map(q => q[0]).join('|'), all = JSON.parse(sessionStorage.getItem(slot) || '{}');
    if (now.length) { delete all[page]; all[page] = now; sessionStorage.setItem(slot, JSON.stringify(all)); }
  };
  window.__aaKeep = e => { if (e.isTrusted) { clearTimeout(t); t = setTimeout(keep, 300); } };
  for (const on of ['input', 'change', 'click']) document.addEventListener(on, window.__aaKeep, true); }"""
DAY = re.compile(r"\W*\b(?:MM?|DD?|YYYY)\b.*$", re.I)  # "Date (MM/DD/YYYY)"
ONCE = re.compile(r"\bhere\b|\bthis (?:office|location|site|city|area)\b|\brefer(?:red|rer|ral)?\b")  # true of one employer only


def _base(id):
    return tailor.out_dir(id) / "filled.json"


def _record(id):
    return tailor.out_dir(id) / "answers.json"


def start(page, id):
    """The form is as the tool leaves it: from here on a change is the user's."""
    names = {Path(f).name for f in tailor.files(id).values()}
    paths.save_json(_base(id), {at: [q for q in rows if q[1] not in names] for at, rows in paths.load_json(_record(id), {}).items() if at != "files"})
    with suppress(Exception):  # a page that has no storage: nothing is learned from it
        page.evaluate(LISTEN, SLOT)


def running(id):
    return _base(id).exists()


def stop(id):
    _base(id).unlink(missing_ok=True)


def page_of(before, now):
    """Which page of the form as it was filled this is. None for another form, such as a newsletter box after the thank-you."""
    here = {k for k, *_ in now}
    same = lambda at: sum(k in here for k, _ in before[at])
    at = max(before, key=same, default=None)
    return at if at is not None and before[at] and 2 * same(at) >= len(before[at]) else None


def _setup_only(question, kind, answer, company):
    """A legal or personal question: its answer comes from the setup page, never from a form."""
    return answers.protected({"key": question, "kind": kind, "options": [] if kind == "text" else [answer]}, {"terms_boxes": False}, company)


def _worth(question, was, answer, kind, company):
    """Can another form ask the same and want the same answer? Not free text, a consent, a signature and its day, and what is true of one employer.
    A legal or personal answer is worth a word only when it corrects the tool's own."""
    q = norm(question)
    if (kind == "textarea" or len(answer) > 200 or re.search(r" \(\d+\)$", question) or answers.vouches(f"{question} {answer}") or answers.rule(question) == "signature"
            or norm(DAY.sub("", question)) in (*answers.SIGNED, "date completed") or answers._HERE.search(q) or ONCE.search(q) or answers.secret(question)
            or f" {filters.company(company)} " in f" {filters.company(question)} "):
        return False
    return bool(was) or not _setup_only(question, kind, answer, company)


def collect(conn, page, id):
    """Take down what the user has changed in this tab since the form was done."""
    before, seen = paths.load_json(_base(id)), None
    with suppress(Exception):
        seen = json.loads(page.evaluate("slot => sessionStorage.getItem(slot)", SLOT) or "null")
    for now in list(seen.values())[:20] if before and isinstance(seen, dict) else []:
        if isinstance(now, list):
            _take(conn, id, before, now)
    conn.commit()


def _take(conn, id, before, now):
    clean = lambda s: filters.sanitize(str(s))[0].strip()[:2000]
    now = [tuple(map(clean, q)) for q in now[:300] if isinstance(q, list) and len(q) == 3]
    before = {at: [tuple(map(clean, q)) for q in rows] for at, rows in before.items()}
    at, said, company = page_of(before, now), paths.load_json(_record(id), {}), db.row(conn, id)["company"]
    if at is None:
        return
    if at in said:  # the record of what was sent
        said[at] = [[k, v] for k, v in {**dict(said[at]), **{k: answers.shown(k, kind, v) for k, v, kind in now}}.items() if v]
        paths.save_json(_record(id), said)
    was = dict(before[at])
    conn.executemany("DELETE FROM edits WHERE posting_id=? AND question=? AND now<>? AND decided=0", [(id, k, v) for k, v, _ in now])  # changed back is not changed
    conn.executemany("INSERT OR IGNORE INTO edits (posting_id, question, kind, was, now) VALUES (?,?,?,?,?)",
                     [(id, k, kind, was.get(k, ""), v) for k, v, kind in now if kind and v and v != was.get(k) and _worth(k, was.get(k), v, kind, company)])


def _open(conn):
    return conn.execute("SELECT e.*, p.company FROM edits e JOIN postings p ON p.id=e.posting_id WHERE e.decided=0 ORDER BY e.id").fetchall()


def waiting(conn):
    """The changes nobody has decided about, the same one in two forms once. setup: the question on the setup page it belongs to. setup_only: it cannot be kept, only answered there."""
    asked, out = answers.questions(), {}
    for r in _open(conn):
        i, only = answers.rule(r["question"]), _setup_only(r["question"], r["kind"], r["now"], r["company"])
        out.setdefault((norm(r["question"]), r["now"]), {"n": r["id"], **{k: r[k] for k in ("company", "question", "was", "now")}, **({"setup": asked[i]["ask"]} if i in asked else {}), **({"setup_only": True} if only else {})})
    return list(out.values())


def decide(conn, numbers, keep):
    """keep: from now on this is the answer to a question with exactly these words. The other changes of that question are settled with it."""
    rows = {r["id"]: r for r in _open(conn)}
    if set(numbers) - rows.keys():
        raise ValueError(f"no such change: {sorted(set(numbers) - rows.keys())}; see: learn list")
    picked, kept, saved = [rows[n] for n in numbers], answers.learned(), answers.load()
    for r in picked if keep else []:
        if _setup_only(r["question"], r["kind"], r["now"], r["company"]):
            raise ValueError(f"{r['question']!r} is a legal or personal question, so its answer comes only from the setup page: uv run autoapply setup. Then drop this change")
        kept[norm(r["question"])] = {"question": r["question"], "answer": r["now"], "saved": saved.get(answers.rule(r["question"]))}
    for r in picked:
        conn.executemany("UPDATE edits SET decided=1 WHERE id=?", [(x["id"],) for x in rows.values() if norm(x["question"]) == norm(r["question"]) and (keep or x["now"] == r["now"])])
    if keep:
        paths.save_json(paths.private("learned.json"), kept)
    conn.commit()
    return waiting(conn)
