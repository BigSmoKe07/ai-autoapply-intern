import json
from pathlib import Path

import pytest

from autoapply import score, skills, tailor

ROOT = Path(__file__).resolve().parent.parent

WEAK = (ROOT / "examples" / "weak_resume.txt").read_text(encoding="utf-8")


def points(r):
    return {c["id"]: c["points"] for c in r["checks"]}


def says(r):
    return {c["id"]: c["say"] for c in r["checks"]}


@pytest.fixture(scope="module")
def good():
    """The example student's resume as plain text, the way a PDF reader gives it."""
    c = json.loads((ROOT / "examples" / "choice.json").read_text(encoding="utf-8"))
    from autoapply import profile
    d = tailor.merge(c, profile.parse((ROOT / "examples" / "profile.md").read_text(encoding="utf-8")))
    out = [d["name"], " | ".join(d["contact"]), "Education"] + [f"{e['school']} {e['dates']}\n{e['degree']}, GPA {e['gpa']} {e['place']}" for e in d["education"]]
    out += ["Skills"] + [f"{s['label']}: {s['items']}" for s in d["skills"]]
    for title, kind, key in (("Experience", "experience", "org"), ("Projects", "projects", "name"), ("Volunteering", "volunteering", "org")):
        out += [title] + [x for e in d[kind] for x in (f"{e[key]} {e['dates']}", *("• " + b for b in e["bullets"]))]
    return "\n".join(out + ["Awards"] + [a["text"] for a in d["awards"]])


def test_a_good_resume_scores_high_and_a_weak_one_low(good):
    r, w = score.grade(good, 1, "Jordan_Rivera_Resume.pdf"), score.grade(WEAK, 1, "resume final v2.pdf")
    assert r["score"] >= 93 and r["band"] == "ready to send"
    assert w["score"] <= 45 and len(w["fix_first"]) == 3


def test_every_loss_names_the_fix_and_the_line():
    r = score.grade(WEAK, 1, "resume final v2.pdf")
    said, lines = says(r), {c["id"]: c["lines"] for c in r["checks"]}
    assert "6 of 6 bullets have no number" in said["numbers"] and len(lines["numbers"]) == 6
    assert "Worked on the website of the shop with our team" in lines["pronouns"]
    assert lines["passive"] == ["The stock list was updated by me every week."]
    assert "cutting-edge" in said["filler"] and "communication" in said["skills"].lower()
    assert "helped (3 times)" in said["repeats"].lower() or points(r)["verbs"] == 0
    assert "phone" in said["contact"] and "LinkedIn" in said["contact"] and "summary" in said["sections"].lower()
    assert "First_Last_Resume.pdf" in said["file name"] and "with a period: 1. Without: 5." in said["periods"]
    assert all(c["points"] <= c["max"] and (c["say"] == "") == (c["points"] == c["max"]) for c in r["checks"])


def test_the_points_add_up_to_100(good):
    assert sum(c["max"] for c in score.grade(good)["checks"]) == 100


def test_each_change_for_the_worse_costs_points(good):
    base = score.grade(good)["score"]
    first = "Rebuilt the lab booking tool"
    assert first in good
    worse = {
        "a pronoun": good.replace(first, "Rebuilt our lab booking tool"),
        "a passive": good.replace("Traced a slow start page", "A slow start page was traced"),
        "two date styles": good.replace("Feb 2026 – May 2026", "02/2026 – 05/2026"),
        "wrong order": good.replace("Oct 2025 – Dec 2025", "Oct 2025 – Present"),
        "a period in one place": good.replace("in a team of 5\n", "in a team of 5.\n"),
        "no contact": good.replace("(555) 010-0142", ""),
        "a summary": good.replace("Education\n", "Summary\nStudent who likes robots\nEducation\n", 1)}
    for what, text in worse.items():
        assert score.grade(text)["score"] < base, what
    assert score.grade(good, 2)["score"] < base


@pytest.mark.parametrize("bullet, how", [
    ("Built a parser", "past"), ("Co-led a team", "past"), ("Quickly shipped a fix", "past"), ("Fine-tuned a model", "past"), ("Wrote the guide", "past"),
    ("Build a parser", "present"), ("Leads the team", "present"), ("Helped with tests", "weak"), ("Responsible for tests", "weak"), ("The parser", None)])
def test_the_opening_verb(bullet, how):
    assert score._opening(bullet)[1] == how


@pytest.mark.parametrize("text, newest", [("Sep 2025 – Present", (9999, 0)), ("Feb 2026 - May 2026", (2026, 5)), ("Summer 2025", (2025, 7)), ("06/2024 to 08/2025", (2025, 8)), ("Expected May 2029", (2029, 5)), ("", None)])
def test_dates_sort_by_their_end(text, newest):
    assert score._when(text) == newest


def test_a_bullet_that_runs_over_two_lines_is_one_bullet():
    doc = score.parse("Jo\nProjects\nThing Jan 2026\n• Built a very long tool that does a lot of things for many\npeople on the campus and saves time\n• Cut the cost by 20%\nOther Feb 2025\n• Wrote docs")
    [sec] = doc["sections"]
    assert [len(e["bullets"]) for e in sec["entries"]] == [2, 1] and sec["entries"][0]["bullets"][0].endswith("saves time")


def test_dots_that_a_pdf_only_draws(good):
    bullets = lambda text: [(e["dates"], e["bullets"]) for s in score.parse(text)["sections"] for e in s["entries"]]
    assert bullets(good.replace("• ", "")) == bullets(good) and "•" in good


def test_keywords_come_from_the_role_or_from_one_posting(good):
    r = score.grade(good, posting="We use Kotlin, Python and Kafka.")
    assert set(r["keywords"]["have"]) == {"Python"} and set(r["keywords"]["missing"]) == {"Kafka", "Kotlin"}
    assert "Python" in score.grade(good, role="data")["keywords"]["have"]
    with pytest.raises(ValueError, match="no keyword list"):
        score.grade(good, role="chef")
    assert score.grade(good, posting="We like curious people.")["keywords"] == score.grade(good)["keywords"]  # it names no tool


@pytest.mark.parametrize("text, found", [
    ("Go, Rust and C", {"Go", "Rust", "C"}), ("We go fast and react to news", set()), ("Vitamin C is good", set()), ("C++ and C#", {"C++", "C#"}), ("R&D team", set()),
    ("JavaScript", {"JavaScript"}), ("Excel in a fast team", set()), ("Microsoft Excel", {"Excel"}), ("built REST services", {"REST APIs"}), ("the rest of us", set()),
    ("Languages: Python, C\nTools: Git", {"Python", "C", "Git"}), ("Vitamin C", set())])
def test_a_skill_is_not_an_everyday_word(text, found):
    assert skills.find(text, practices=False) == found


def test_only_a_pdf_or_plain_text_is_read(tmp_path):
    (tmp_path / "cv.docx").write_bytes(b"PK\x03\x04\xff")
    with pytest.raises(ValueError, match="use a PDF"):
        score.read(tmp_path / "cv.docx")
    for code in ("utf-8", "utf-8-sig", "utf-16"):
        (tmp_path / "cv.txt").write_text("José\nBuilt it", encoding=code)
        assert score.read(tmp_path / "cv.txt") == ("José\nBuilt it", 1)


def test_a_scan_is_named_as_one(tmp_path):
    from pypdf import PdfWriter
    pdf = PdfWriter()
    pdf.add_blank_page(612, 792)
    pdf.write(tmp_path / "scan.pdf")
    with pytest.raises(ValueError, match="scan or an image"):
        score.read(tmp_path / "scan.pdf")
