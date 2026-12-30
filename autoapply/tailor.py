"""Turn chosen facts and wording into a one-page resume, and refuse any fact the profile does not hold.

The AI picks, orders and words. Names, titles, dates, places, links and the header always come from profile.md."""
import json
import re
import unicodedata

from autoapply import answers, paths, profile, resume, score, skills

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?(?:%|[KMBkmbx](?!\w))?")
ONES = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
SPELLED = re.compile(rf"\b(?:({'|'.join(TENS)})(?:[- ]({'|'.join(ONES[:9])}))?|({'|'.join(ONES[1:])}))\b", re.I)  # "one" alone claims nothing
AMOUNT = re.compile(r"\b(hundred|thousand|million|billion|dozen|hal[fv]|doubl|tripl|quadrupl|twice)\w*", re.I)
NAME = re.compile(r"(?<![\w.])(?<![.:!?] )[A-Z][A-Za-z0-9+#]*(?:\.[a-z]+)?")
COMMON = set("api apis ui ux url urls pdf pdfs csv json html http https cli id ids pr prs qa".split())  # not a claim about anyone
WEAK = re.compile(r"(worked (on|with)|helped|assisted|participated|responsible for|involved in|tasked with)\b", re.I)
PRONOUN = re.compile(r"\b(I|[Mm]y|[Oo]ur|[Tt]heir|[Hh]is|[Hh]er|[Ww]e)\b")
COVER_WORDS = 150


def out_dir(id):
    return paths.private("out", re.sub(r"[^A-Za-z0-9._-]", "_", id), "x").parent


def file_name(name, kind="Resume"):
    """First_Last_Resume.pdf. The plain name scores better than anything with a version or a company in it."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return "_".join(re.findall(r"[A-Za-z0-9'-]+", plain) or ["My"]) + f"_{kind}.pdf"


def _digits(m):
    ten, one, small = (x and x.lower() for x in m.groups())
    return str(ONES.index(small) + 1 if small else 20 + 10 * TENS.index(ten) + (ONES.index(one) + 1 if one else 0))


def _numbers(text):
    """Every number and amount in a text, "fifteen" as 15 and "halved" as half."""
    found = {n.rstrip(",").replace(",", "").lower() for n in NUMBER.findall(SPELLED.sub(_digits, text))}
    return found | {{"halv": "half", "twice": "doubl"}.get(w.lower(), w.lower()) for w in AMOUNT.findall(text)}


def _strangers(bullet, facts):
    """Tools the profile never mentions, and any other name in the bullet that it does not hold."""
    low, have = facts.casefold(), skills.find(facts)

    def known(word):  # as written, as a plural, or as another spelling of a skill
        return word.casefold() in COMMON or re.search(rf"(?<!\w){re.escape(word.casefold().rstrip('s'))}s?(?!\w)", low) or skills.find(word) & have
    return sorted({w for w in NAME.findall(bullet.partition(" ")[2]) if not known(w)} | set(skills.unknown(bullet, facts)))


def _own(entry):
    """Everything the profile says about one entry."""
    return "\n".join(str(v) for k, v in entry.items() if k != "facts") + "\n" + "\n".join(entry["facts"])


def _pick(items, key, value):
    found = next((x for x in items if x[key].casefold() == str(value).casefold()), None)
    if found is None:
        raise ValueError(f"not in profile.md: {value!r}; use one of {[x[key] for x in items]}")
    return found


def contact(p, st=None):
    """Header lines: place, phone, email, links."""
    return [x for x in (p["place"], p["phone"], p["email"], *p["links"]) if x]


def merge(choice, p):
    """The resume's content: chosen entries and bullets, newest entry first, with every other detail from the profile."""
    data = {"name": p["name"], "contact": contact(p), "education": [{**x, "facts": []} for x in sorted(p["education"], key=profile.recent, reverse=True)],
            "skills": [{"label": s["label"], "items": s["items"]} for s in choice.get("skills") or p["skills"]]}
    for x in data["education"]:
        number = re.match(r"\d(?:\.\d+)?", x["gpa"])
        if number and float(number.group()) < 3.5 and "/4" in x["gpa"].replace(" ", ""):
            x["gpa"] = ""  # a lower one does not help on a resume; forms still get it when they ask
    for kind, key in (("experience", "org"), ("projects", "name"), ("volunteering", "org")):
        chosen = [{**{k: v for k, v in _pick(p[kind], key, c[key]).items() if k != "facts"}, "bullets": [str(b).strip() for b in c["bullets"] if str(b).strip()]}
                  for c in choice.get(kind, [])]
        data[kind] = sorted(chosen, key=profile.recent, reverse=True)
    data["awards"] = [_pick(p["awards"], "text", t) for t in choice.get("awards", [])]
    return data


def problems(choice, p, facts):
    """What the profile does not back, and wording that costs points. A number must come from the same entry."""
    out = []
    for kind, key in (("experience", "org"), ("projects", "name"), ("volunteering", "org")):
        for c in choice.get(kind, []):
            own = _own(_pick(p[kind], key, c[key]))
            for b in c["bullets"]:
                extra = sorted(_numbers(b) - _numbers(own))
                if extra:
                    out.append(f"{c[key]}: {', '.join(extra)} is not in its facts: {b}")
                if _strangers(b, facts):
                    out.append(f"{c[key]}: not in the profile: {', '.join(_strangers(b, facts))}: {b}")
                if WEAK.match(b.strip()):
                    out.append(f"{c[key]}: weak opening, start with what was done: {b}")
                if PRONOUN.search(b):
                    out.append(f"{c[key]}: a resume leaves pronouns out: {b}")
    have, whole = skills.find(facts), lambda item: rf"(?<![\w+#]){re.escape(item)}(?![\w+#])"
    for s in choice.get("skills", []):
        if _numbers(s["label"]) - _numbers(facts) or skills.unknown(s["label"], facts):
            out.append(f"skill label not backed by the profile: {s['label']}")
        for item in filter(None, map(str.strip, re.split(r"[,()]", s["items"]))):
            named = skills.find(f", {item},")  # as in a list, where "Go" is a language
            if not (named and named <= have or re.search(whole(item), facts) or not named and re.search(whole(item), facts, re.I)):
                out.append(f"skill not in the profile: {item}")
    return out


def build(id, choice, role="software", posting=""):
    """Write the resume for a job. Nothing is written while a problem is open."""
    facts = profile.text()
    p = profile.parse(facts)
    bad = profile.problems(p) + problems(choice, p, facts)
    if bad:
        return {"pdf": None, "problems": bad}
    data, d = merge(choice, p), out_dir(id)
    pdf = d / file_name(p["name"])
    n, full = resume.save(data, d / "draft.pdf")
    if n != 1:
        (d / "draft.pdf").unlink()  # the last good one stays
        return {"pdf": None, "problems": [f"{n} pages; cut the least relevant bullets"]}
    (d / "draft.pdf").replace(pdf)
    paths.save_json(d / "resume.json", data)
    paths.save_json(d / "choice.json", choice)
    r = score.score(pdf, role, posting)
    return {"pdf": str(pdf), "page_full_percent": full, "score": r["score"], "problems": [],
            "fix": [{"check": c["id"], "lost": round(c["max"] - c["points"], 1), "say": c["say"], "lines": c["lines"]} for c in r["checks"] if c["say"]],
            "missing_keywords": r["keywords"]["missing"][:12]}


def cover(id, text, job=""):
    """Write the cover letter as PDF and text, within the word limit and with no number or tool the profile lacks. job: its company and title."""
    facts, text = profile.text(), text.strip()
    p, words = profile.parse(facts), len(text.split())
    bad = [f"{words} words; the limit is {COVER_WORDS}"] if words > COVER_WORDS else []
    dates = " ".join(str(int(n)) for k, v in answers.load().items() if k in ("start", "end", "grad") for n in re.findall(r"\d+", v))
    extra = sorted(_numbers(text) - _numbers(f"{facts} {job} {dates}")) + skills.unknown(text, facts)
    if extra:
        bad.append(f"not in the profile: {', '.join(extra)}")
    if re.search(r"\[[^\]]+\]|\{[^}]+\}|<[^>]+>", text):
        bad.append("a placeholder is still in the text")
    if bad:
        return {"pdf": None, "problems": bad}
    d = out_dir(id)
    pdf = d / file_name(p["name"], "Cover_Letter")
    resume.save_letter(p["name"], contact(p), text, pdf)
    paths.write(d / "cover.txt", text + "\n")
    return {"pdf": str(pdf), "words": words, "problems": []}


def files(id):
    """The PDFs made for a job, under the names the forms use."""
    try:
        name = profile.load()["name"]
    except ValueError:
        return {}
    found = {"Resume": out_dir(id) / file_name(name), "Cover Letter": out_dir(id) / file_name(name, "Cover_Letter")}
    return {k: str(v) for k, v in found.items() if v.exists()}


def saved(id):
    return json.loads((out_dir(id) / "resume.json").read_text(encoding="utf-8"))
