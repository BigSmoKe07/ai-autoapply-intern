"""private/profile.md: the one file with the user's facts. People read and edit it; the code parses it.

# Full Name
email: ...            phone, place, links: linkedin.com/in/x, github.com/x
## Education          ### School          degree, dates, place, gpa
## Experience         ### Company         title, dates, place, url
## Projects           ### Project         stack, dates, url
## Volunteering       ### Organisation    title, dates, place, url
Under an entry, every "- " line is a fact. Resume bullets may use only the facts of their own entry.
## Skills             - Label: a, b, c
## Awards             - text | https://link
Other sections are notes: read by the AI, never printed on a resume.
"""
import re

from autoapply import paths

FILE = "profile.md"
KINDS = {"education": "school", "experience": "org", "projects": "name", "volunteering": "org"}
FIELDS = {"education": ("degree", "dates", "place", "gpa"), "experience": ("title", "dates", "place", "url"),
          "projects": ("stack", "dates", "url"), "volunteering": ("title", "dates", "place", "url")}
NEEDED = {"education": ("degree", "dates"), "experience": ("title", "dates"), "projects": ("dates",), "volunteering": ("title", "dates")}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_MON = "|".join(MONTHS)
_ONE = rf"(?:(?:{_MON}) \d{{4}}|\d{{4}})"
_DATES = re.compile(rf"(?:Expected )?{_ONE}|{_ONE} – (?:{_ONE}|Present)")
_KEY = re.compile(r"([a-z][a-z ]{1,20}):\s*(.*)", re.I)


def tidy_dates(text):
    """One style everywhere: "Sep 2025 – Present"."""
    t = re.sub(r"\b(" + _MON + r")[a-z]*\.?,? (?=\d{4})", lambda m: m.group(1).title() + " ", text.strip(), flags=re.I)
    t = re.sub(r"\s*(?:-|–|—|\bto\b)\s*", " – ", t)
    t = re.sub(r"\b(present|current|now|ongoing)\b", "Present", t, flags=re.I)
    return re.sub(r"^(expected|anticipated)\b:?\s*", "Expected ", t, flags=re.I)


def parse(text):
    p = {"name": "", "email": "", "phone": "", "place": "", "links": [], "education": [], "experience": [], "projects": [],
         "volunteering": [], "skills": [], "awards": [], "notes": ""}
    section, entry = None, None
    for raw in text.splitlines():
        line = raw.strip()
        if raw.startswith("# "):
            p["name"] = raw[2:].strip()
        elif raw.startswith("## "):
            section, entry = raw[3:].strip().lower(), None
            if section not in KINDS and section not in ("skills", "awards"):
                p["notes"] += raw + "\n"
        elif raw.startswith("### ") and section in KINDS:
            entry = {KINDS[section]: raw[4:].strip(), **{k: "" for k in FIELDS[section]}, "facts": []}
            p[section].append(entry)
        elif not line or line.startswith("<!--"):
            continue
        elif section is None:
            m = _KEY.fullmatch(line)
            if m and m.group(1).lower() == "links":
                p["links"] = [x.strip() for x in m.group(2).split(",") if x.strip()]
            elif m and m.group(1).lower() in ("email", "phone", "place"):
                p[m.group(1).lower()] = m.group(2).strip()
        elif section == "skills":
            label, _, items = line.lstrip("-* ").partition(":")
            if items.strip():
                p["skills"].append({"label": label.strip(), "items": items.strip()})
        elif section == "awards":
            words, _, url = line.lstrip("-* ").partition(" | ")
            p["awards"].append({"text": words.strip(), "url": url.strip()})
        elif section in KINDS and entry is not None:
            m = None if line.startswith("-") else _KEY.fullmatch(line)
            if m and m.group(1).lower() in FIELDS[section]:
                k = m.group(1).lower()
                entry[k] = tidy_dates(m.group(2)) if k == "dates" else m.group(2).strip()
            else:
                entry["facts"].append(re.sub(r"^[-*]\s+", "", line))
        else:
            p["notes"] += raw + "\n"
    return p


def problems(p):
    """What stops this profile from making a good resume, in words the user understands."""
    out = [f"{k} is missing at the top" for k in ("name", "email") if not p[k]]
    if not p["education"]:
        out.append("no school under ## Education")
    if not p["experience"] and not p["projects"]:
        out.append("no job or project yet")
    if not p["skills"]:
        out.append("no skills")
    for section, key in KINDS.items():
        seen = set()
        for x in p[section]:
            name = x[key]
            out += [f"{name}: {k} is missing" for k in NEEDED[section] if not x[k]]
            if x["dates"] and not _DATES.fullmatch(x["dates"]):
                out.append(f"{name}: write the dates like \"Sep 2025 – Present\" or \"Expected May 2029\", not {x['dates']!r}")
            if section != "education" and not x["facts"]:
                out.append(f"{name}: no facts yet; add what you did, how, and the result with its number")
            if name.casefold() in seen:
                out.append(f"{name}: listed twice under {section}; give each entry its own name")
            seen.add(name.casefold())
    return out


def recent(entry):
    """Sort key: the end date, then the start. "Present" is the newest end."""
    when = []
    for part in re.split(r"\s*–\s*", entry["dates"].removeprefix("Expected ")):
        m = re.fullmatch(rf"(?:({_MON}) )?(\d{{4}})", part)
        when.append((9999, 0) if part == "Present" else (int(m.group(2)), MONTHS.index(m.group(1)) + 1 if m.group(1) else 0) if m else (0, 0))
    return when[-1], when[0]


def text():
    try:
        return (paths.home() / FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ValueError("there is no profile yet; run /setup in Claude Code first") from None


def load():
    return parse(text())
