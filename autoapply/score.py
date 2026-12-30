"""Score an internship resume from 0 to 100. Offline and the same every time: no AI, and each lost point names the line and the fix.

The rules are explained in rules/resume.md. This is its own rubric; it does not copy or predict the score of any other service."""
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

from autoapply import paths, skills

BANDS = ((90, "ready to send"), (80, "good, a few fixes left"), (65, "needs work"), (0, "start with the first fixes below"))
MARKS = "•●○◦▪■□∙·⁃‣►▸➢➤❖✓\uf0b7\uf0a7"
_BULLET = re.compile(rf"^(?:[{MARKS}*]|[-–—](?=\s)|o(?=\s+[A-Z]))\s*")
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_POINT = rf"(?:(?:{_MONTH},? ?|\d{{1,2}}/|(?:spring|summer|fall|autumn|winter) )(?:'?\d{{2}}(?!\d)|\d{{4}})|(?<![\d$,.])(?:19|20)\d\d(?![\d,%]))"
_DATE = re.compile(rf"(?:(?:expected|anticipated|graduating)[: ]+)?{_POINT}(?:\s*(?:-|–|—|to)\s*(?:{_POINT}|present|current|now|ongoing))?", re.I)
_NUMBER = re.compile(r"\d|\b(?:two|three|four|five|six|seven|eight|nine|ten|dozens?|hundreds?|thousands?|millions?|half|halv\w+|doubl\w+|tripl\w+|twice|zero)\b", re.I)
_PRONOUN = re.compile(r"\b(?:I|[Mm]y|[Mm]e|[Ww]e|[Oo]ur|[Uu]s(?! citizen)|[Tt]heir|[Hh]is|[Hh]er|[Yy]our)\b")
_PASSIVE = re.compile(r"\b(?:was|were|been|(?<!without )being|is|are|be) (?:\w+ly )?(?:\w{3,}ed|built|made|given|done|led|run|written|taken|chosen|shown)\b", re.I)
_SECTIONS = (
    ("education", r"education|academic (?:background|history)"),
    ("experience", r"(?:(?:work|professional|relevant|industry|research|teaching|internship|technical|other) )*(?:experience|employment|internships?)|employment history|work history"),
    ("projects", r"(?:(?:personal|academic|selected|technical|key|relevant|notable|side|software) )*projects?(?: experience)?"),
    ("skills", r"(?:(?:technical|core|key|programming|relevant) )*(?:skills|technologies|competencies|proficiencies|toolkit)(?: (?:and|&) \w+)?"),
    ("summary", r"(?:professional |career |personal )?(?:summary|objective|profile|statement)|about me"),
    ("other", r"(?:honors|awards|certifications?|certificates?|publications?|leadership|volunteer(?:ing)?|activities|extracurriculars?(?: activities)?|coursework|relevant coursework"
              r"|interests|languages|achievements|involvement|affiliations|presentations|patents|references|hobbies|community(?: service)?|clubs)(?: (?:experience|work))?"
              r"(?:(?:,| and| &|,? and) \w+(?: \w+)?)*"))
_HEADING = [(k, re.compile(p, re.I)) for k, p in _SECTIONS]


@lru_cache
def _words():
    d = paths.data("words.json")
    bases = set()
    for v in d["verbs"]:
        base = d["irregular"].get(v)
        if base:
            bases.add(base)
        elif v.endswith("ied"):
            bases.add(v[:-3] + "y")
        elif v.endswith("ed"):
            bases |= {v[:-1], v[:-2]} | ({v[:-3]} if len(v) > 5 and v[-3] == v[-4] else set())
    past = set(d["verbs"]) | set(d["irregular"])
    phrase = lambda items: re.compile(r"(?<![\w-])(?:" + "|".join(items) + r")(?![\w-])", re.I)
    return {"past": past, "present": bases | {b + "s" for b in bases} | {b + "es" for b in bases}, "weak": set(d["weak"]),
            "filler": phrase(d["filler"]), "buzz": phrase(d["buzz"]), "soft": phrase(d["soft"]), "results": phrase(d["results"]),
            "traits": {k: phrase(v) for k, v in d["traits"].items()}, "spelling": d["spelling"]}


def _clean(text):
    """One kind of quote, dash and space. Ligatures from PDF fonts become letters again."""
    text = "".join(c if c in MARKS else unicodedata.normalize("NFKC", c) for c in text)
    return re.sub(r"[\u200b-\u200f\u2060\ufeff\u00ad]", "", text).replace("\u2019", "'").replace("\u2011", "-")


def _heading(line):
    words = line.strip(" :•|-–—_")
    return next((k for k, p in _HEADING if p.fullmatch(words)), None) if len(words) < 50 else None


def parse(text):
    """{"head": lines above the first section, "sections": [{"kind", "title", "lines", "entries": [{"head", "dates", "bullets"}]}]}"""
    lines = [x for x in (re.sub(r"\s+", " ", x).strip() for x in _clean(text).splitlines()) if x]
    wide = max((len(x) for x in lines), default=0)
    doc, sec, entry, held, open_, last = {"head": [], "sections": []}, None, None, [], False, ""
    drawn = not any(map(_BULLET.match, lines))  # a PDF made by a browser draws the dots, and its text has none
    for line in lines:
        kind = _heading(line)
        mark = _BULLET.match(line) or drawn and entry and sec["kind"] != "education" and _opening(line)[1] in ("past", "weak") and not _DATE.search(line) and re.match("", line)
        if kind:
            sec, entry, held, open_ = {"kind": kind, "title": line, "lines": [], "entries": []}, None, [], False
            doc["sections"].append(sec)
        elif sec is None:
            doc["head"].append(line)
        elif mark:
            body = line[mark.end():]
            if sec["kind"] in ("skills", "education") or entry is None and sec["kind"] == "other":
                sec["lines"].append(body)
            else:
                if entry is None or held:  # an entry whose header has no date
                    entry = {"head": " ".join(held), "dates": "", "bullets": []}
                    sec["entries"].append(entry)
                    held = []
                entry["bullets"].append(body)
                open_ = True
        elif open_ and entry and (not entry["bullets"][-1] or line[0].islower() or len(last) > 0.7 * wide and not re.search(_DATE.pattern + r"$", line, re.I)):
            b = entry["bullets"][-1]  # the bullet goes on over the next line
            entry["bullets"][-1] = b[:-1] + line if re.search(r"[a-z]-$", b) and line[0].islower() else f"{b} {line}".strip()
        elif sec["kind"] in ("skills", "summary"):
            sec["lines"].append(line)
        else:
            open_ = False
            found = _DATE.search(line)
            if found:
                entry = {"head": " ".join([*held, line]), "dates": found.group(), "bullets": []}
                sec["entries"].append(entry)
                held = []
            elif entry and not entry["bullets"] and not held:
                entry["head"] += " " + line  # the second header line of the same entry
            else:
                held.append(line)
                sec["lines"].append(line)
        last = line
    return doc


def _when(dates):
    """A sort key for the end of a date range, newest highest. None when there is no year."""
    if re.search(r"present|current|now|ongoing", dates, re.I):
        return 9999, 0
    years = re.findall(r"(?:19|20)\d\d|(?<=['/ ])\d\d(?!\d)", dates)
    if not years:
        return None
    end = re.split(r"\s*(?:-|–|—|\bto\b)\s*", dates)[-1].lower()
    months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    m = next((i for i, x in enumerate(months, 1) if x in end), 0) or next((n for s, n in (("winter", 1), ("spring", 4), ("summer", 7), ("fall", 10), ("autumn", 10)) if s in end), 0)
    slash = re.match(r"(\d{1,2})/", end)
    return int(years[-1]) + (2000 if len(years[-1]) == 2 else 0), m or (int(slash.group(1)) if slash else 0)


def _later(a, b):
    """b ends after a. A bare year does not say when in the year, so it is never out of order inside it."""
    a, b = _when(a), _when(b)
    return bool(a and b) and (b[0] > a[0] or b[0] == a[0] and a[1] and b[1] > a[1])


def _style(dates):
    """How a date is written, so two styles on one page show."""
    first = re.sub(r"^(expected|anticipated|graduating)[: ]+", "", dates.strip(), flags=re.I)
    m = re.match(r"([A-Za-z]+)(\.?)", first)
    if not m:
        return "05/2027" if "/" in first else "2027"
    word = m.group(1).lower()
    if word in ("spring", "summer", "fall", "autumn", "winter"):
        return "Summer 2027"
    return "May 2027" if word == "may" else "Jun. 2027" if m.group(2) else "Jun 2027" if len(word) < 5 else "June 2027"


def _short(text, n=110):
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def _opening(bullet):
    """(the first verb, "past" | "present" | "weak" | None)"""
    w = _words()
    tokens = re.findall(r"[A-Za-z][A-Za-z-]*", bullet)[:3]
    for t in tokens[:2]:  # "Quickly built", "Co-led"
        v = t.lower().rstrip("-").rsplit("-", 1)[-1]  # Co-led, Fine-tuned
        if v in w["weak"]:
            return v, "weak"
        if v in w["past"] or re.fullmatch(r"[a-z]{3,}ed", v) and v not in ("need", "speed", "seed", "feed", "embed"):
            return v, "past"
        if v in w["present"]:
            return v, "present"
        if not v.endswith("ly"):
            break
    return (tokens[0].lower() if tokens else ""), None


def keywords(role):
    """[(skill, share of postings that name it)] for a role, most wanted first."""
    known = paths.data("keywords.json")["roles"]
    if role not in known:
        raise ValueError(f"no keyword list for {role!r}; use one of {', '.join(known)}")
    return list(known[role]["skills"].items())


def match(text, wanted):
    """Which wanted skills the resume names. wanted: [(skill, weight)]"""
    have = skills.find(text)
    total = sum(n for _, n in wanted) or 1
    return {"share": sum(n for s, n in wanted if s in have) / total, "have": [s for s, _ in wanted if s in have], "missing": [s for s, _ in wanted if s not in have]}


def grade(text, pages=1, name="", role="software", posting=""):
    """The score of a resume's text. pages, name: of its file. posting: score the keywords against this job instead of the role."""
    w, doc, out = _words(), parse(text), []
    clean = _clean(text)
    entries = [(s, e) for s in doc["sections"] for e in s["entries"]]
    jobs = [(s, e) for s, e in entries if s["kind"] != "education"]
    bullets = [(b, e) for _, e in jobs for b in e["bullets"] if len(b.split()) > 2]
    lines, n = [b for b, _ in bullets], max(len(bullets), 1)
    kinds = {s["kind"] for s in doc["sections"]}

    def add(id, group, top, points, say, where=()):
        points = round(max(0.0, min(top, points)), 1)
        out.append({"id": id, "group": group, "points": points, "max": top, "say": say if points < top else "", "lines": [_short(x) for x in where] if points < top else []})

    # What the bullets say
    bare = [b for b in lines if not _NUMBER.search(b)]
    add("numbers", "content", 12, 12 * (1 - len(bare) / n) / 0.9 if lines else 0,
        f"{len(bare)} of {len(lines)} bullets have no number. Say how many, how much, how often or how fast." if lines else "No bullets found. Describe each job and project in bullets.", bare)
    opened = [(b, *_opening(b), e) for b, e in bullets]
    poor = [b for b, _, how, e in opened if how in (None, "weak") or how == "present" and _when(e["dates"]) != (9999, 0)]
    add("verbs", "content", 10, 10 * (1 - len(poor) / n) if lines else 0, "Start each bullet with what you did, in the past tense: Built, Cut, Led. Weak starts are Helped, Worked on, Responsible for.", poor)
    seen = Counter(v for _, v, how, _ in opened if how in ("past", "present"))
    again = {v: c for v, c in seen.items() if c > 2}
    add("repeats", "content", 5, 5 - sum(c - 2 for c in again.values()) * 1.5, "Same first word too often: " + ", ".join(f"{v} ({c} times)" for v, c in again.items()) + ". Use each at most twice.")
    told = [b for b in lines if w["results"].search(b)]
    add("results", "content", 8, 8 * len(told) / n / 0.5 if lines else 0, f"{len(told)} of {len(lines)} bullets say what changed. Give the before and after, or who uses it.", [b for b in lines if b not in told][:5])
    proof = {t: [b for b in lines if p.search(b)] for t, p in w["traits"].items()}
    thin = [t for t, found in proof.items() if len(found) < 2]
    add("traits", "content", 15, sum(min(len(found), 2) * 1.5 for found in proof.values()), "Show each of these in two bullets, by what you did: " + ", ".join(f"{t} ({len(proof[t])} now)" for t in thin) + ".")
    who = [b for b in lines if _PRONOUN.search(b)]
    add("pronouns", "content", 3, 3 - len(who), "Leave out I, my, we, our and their.", who)
    passive = [b for b in lines if _PASSIVE.search(b)]
    add("passive", "content", 3, 3 - len(passive), "Say who did it: \"Cut load time\", not \"Load time was cut\".", passive)
    empty = sorted({m.lower() for b in lines + [x for s in doc["sections"] if s["kind"] == "summary" for x in s["lines"]] for p in (w["filler"], w["buzz"]) for m in p.findall(b)})
    mixed = [us for us, uk in w["spelling"] if uk in clean.lower()] and [uk for us, uk in w["spelling"] if us in clean.lower()]
    add("filler", "content", 4, 4 - len(empty) - bool(mixed), "; ".join(filter(None, ["Cut words that say nothing: " + ", ".join(empty) if empty else "", "US and UK spelling are mixed; use one" if mixed else ""])) + ".")

    # How well it fits the job
    named = sorted(skills.find(posting))  # some postings name no tool at all
    got = match(clean, [(s, 1) for s in named] or keywords(role))
    add("keywords", "fit", 10, 10 * got["share"] / 0.6, f"Often asked for {'in this posting' if named else 'in this role'} and not on the page: {', '.join(got['missing'][:8])}. Add only the ones you have used.")
    listed = " ".join(x for s in doc["sections"] if s["kind"] == "skills" for x in s["lines"])
    hard, soft = skills.find(listed), sorted({m.lower() for m in w["soft"].findall(listed)})
    shown = hard & skills.find(" ".join(lines + [e["head"] for _, e in jobs]))
    why = ["Add a skills section with the tools you know"] if not hard else [
        "List more of the tools you know" if len(hard) < 8 else "", f"Take out {', '.join(soft)}; show them in bullets" if soft else "",
        "Few listed skills appear in a bullet; use their names where you used them" if len(shown) < len(hard) / 4 else ""]
    add("skills", "fit", 5, 5 * min(len(hard) / 8, 1) - 1.5 * bool(soft) - 1.5 * (len(shown) < len(hard) / 4), "; ".join(filter(None, why)) + ".")

    # Whether people and parsers can read it
    count = len(clean.split())
    add("length", "format", 6, 6 - 4 * (pages - 1) - (2 if count > 750 else 1 if count > 650 or count < 350 else 0) - 2 * (count < 200),
        f"{pages} page{'s' if pages != 1 else ''}, {count} words. One page with 400 to 650 words is right for an internship, but only with real facts: never fill it up.")
    off = [b for b in lines if not 8 <= len(b.split()) <= 34]
    fat = [e["head"] for _, e in jobs if len(e["bullets"]) > 6]
    add("bullets", "format", 5, 5 - 0.5 * len(off) - len(fat) - (2 if len(lines) > 24 or len(lines) < 8 else 1 if len(lines) > 20 or len(lines) < 12 else 0),
        f"{len(lines)} bullets. Aim for 12 to 20 in all, when there are that many facts, at most 6 for one job, one or two lines each.", off + fat)
    need = [x for x, ok in (("Education", "education" in kinds), ("Experience or Projects", kinds & {"experience", "projects"}), ("Skills", "skills" in kinds)) if not ok]
    add("sections", "format", 4, 4 - 1.5 * len(need) - ("summary" in kinds), "; ".join(filter(None, ["No section named " + ", ".join(need) if need else "", "Drop the summary; a student's page needs the room" if "summary" in kinds else ""])) + ".")
    top = "\n".join(doc["head"])
    has = {"email": re.search(r"[^@\s]+@[^@\s]+\.\w{2,}", top), "phone": re.search(r"(?:\d[\s().-]*){10,}", top), "LinkedIn": re.search(r"linkedin", top, re.I),
           "GitHub or website": re.search(r"github|gitlab|portfolio|website|\b[\w-]+\.(?:dev|io|me|com|net|org|tech|app)\b", re.sub(r"\S+@\S+|\S*linkedin\S*", "", top, flags=re.I), re.I)}
    add("contact", "format", 4, sum(map(bool, has.values())), "Add to the header: " + ", ".join(k for k, v in has.items() if not v) + ".")
    dated = [(s, e) for s, e in entries if e["dates"] and (s["kind"] != "other" or e["bullets"])]  # not "Hackathon 2025" among the awards
    styles = Counter(_style(e["dates"]) for _, e in dated)
    styles.pop("May 2027", None)  # May is its own short form
    late = [e["head"] for s in doc["sections"] for a, e in zip(s["entries"], s["entries"][1:], strict=False) if _later(a["dates"], e["dates"])]
    undated = [e["head"] for _, e in entries if not e["dates"] and e["bullets"]]
    add("dates", "format", 3, 3 - (len(styles) > 1) - bool(late) - bool(undated) if dated else 0, "; ".join(filter(None, [
        f"Two date styles: {', '.join(styles)}" if len(styles) > 1 else "", "Put the newest first in each section" if late else "", "Some entries have no dates" if undated else "", "" if dated else "No dates found"])) + ".", late + undated)
    ends = Counter(b.rstrip()[-1:] == "." for b in lines)
    add("periods", "format", 2, 2 if len(ends) < 2 else 0, f"Bullets that end with a period: {ends[True]}. Without: {ends[False]}. Pick one way.")
    good = not name or re.fullmatch(r"[A-Z][\w'-]*(?:[_ -][A-Z][\w'-]*)+[_ -](?:Resume|CV)\.pdf", name) and not re.search(r"final|draft|copy|v\d|\d{3}", name, re.I)
    add("file name", "format", 1, bool(good), "Name the file First_Last_Resume.pdf.")

    total = round(sum(c["points"] for c in out))
    lost = sorted((c for c in out if c["points"] < c["max"]), key=lambda c: c["points"] - c["max"])
    return {"score": total, "band": next(b for low, b in BANDS if total >= low), "fix_first": [c["id"] for c in lost[:3]], "words": count, "pages": pages, "bullets": len(lines),
            "keywords": {"have": got["have"], "missing": got["missing"]}, "checks": out}


def read(path):
    """(text, pages) of a PDF, or of a text or Markdown file."""
    path = Path(path)
    if path.suffix.lower() in (".txt", ".md"):
        utf16 = path.read_bytes()[:2] in (b"\xff\xfe", b"\xfe\xff")  # some Windows programs still save text this way
        return path.read_text(encoding="utf-16" if utf16 else "utf-8-sig", errors="replace"), 1
    if path.suffix.lower() != ".pdf":
        raise ValueError("use a PDF; from Word or Google Docs, export one first")
    from pypdf import PdfReader
    pdf = PdfReader(path)
    text = "\n".join(p.extract_text() or "" for p in pdf.pages)
    if len(text.split()) < 40:
        raise ValueError("almost no text can be read from this PDF; it may be a scan or an image. Export it again from the program that made it")
    return text, len(pdf.pages)


def score(path, role="software", posting=""):
    text, pages = read(path)
    return grade(text, pages, Path(path).name, role, posting)


def report(r):
    """The result for a person in a terminal."""
    out = [f"{r['score']} / 100, {r['band']}", ""]
    for c in sorted((c for c in r["checks"] if c["say"]), key=lambda c: c["points"] - c["max"]):
        out.append(f"-{c['max'] - c['points']:g}  {c['id']}: {c['say']}")
        out += [f"      {x}" for x in c["lines"][:4]]
    fine = [c["id"] for c in r["checks"] if not c["say"]]
    return "\n".join(out + ["", f"Full points: {', '.join(fine)}"])
