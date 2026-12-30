import json
from pathlib import Path

import pytest

from autoapply import profile, score, tailor

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


@pytest.fixture
def choice():
    return json.loads((EXAMPLES / "choice.json").read_text(encoding="utf-8"))


@pytest.fixture
def check(home):
    facts = profile.text()
    return lambda **c: tailor.problems(c, profile.parse(facts), facts)


def test_the_example_builds_one_full_page_that_reads_back(home, choice):
    out = tailor.build("g:1", choice)
    assert out["problems"] == [] and out["score"] >= 93 and out["page_full_percent"] > 85
    text, pages = score.read(out["pdf"])
    assert pages == 1 and Path(out["pdf"]).name == "Jordan_Rivera_Resume.pdf"
    for part in ("Jordan Rivera", "jordan.rivera@example.edu", "Lakeside University IT", "Student Software Developer", "Configured GitHub Actions", "Expected May 2029"):
        assert part in text  # real text in reading order, with no letters joined into one
    assert text.index("Education") < text.index("Skills") < text.index("Experience") < text.index("Projects") < text.index("Volunteering")
    assert tailor.saved("g:1")["experience"][0]["title"] == "Student Software Developer" and tailor.files("g:1") == {"Resume": out["pdf"]}


def test_numbers_and_tools_must_come_from_their_own_entry(check):
    ok = {"name": "RideBoard", "bullets": ["Built 14 REST endpoints in FastAPI"]}
    assert check(projects=[ok]) == []
    [made_up] = check(projects=[{**ok, "bullets": ["Built 15 REST endpoints in FastAPI"]}])
    [borrowed] = check(projects=[{**ok, "bullets": ["Served 2,400 students"]}])  # true, but at another job
    [tool] = check(projects=[{**ok, "bullets": ["Built 14 endpoints in Django"]}])
    assert "15" in made_up and "2400" in borrowed and "Django" in tool
    assert check(skills=[{"label": "x", "items": "Python, Kubernetes"}]) == ["skill not in the profile: Kubernetes"]


def test_a_skill_is_a_skill_in_the_profile_too(home):
    facts = profile.text() + "\nTold riders where to go.\n"
    said = tailor.problems({"skills": [{"label": "Languages", "items": "python, SQL (PostgreSQL)"}, {"label": "Kubernetes", "items": "Go"}, {"label": "47 tools", "items": "Git"}]}, profile.parse(facts), facts)
    assert said == ["skill label not backed by the profile: Kubernetes", "skill not in the profile: Go", "skill label not backed by the profile: 47 tools"]


def test_a_resume_that_runs_over_leaves_the_last_good_one(home, choice):
    good = Path(tailor.build("g:1", choice)["pdf"])
    before, project = good.read_bytes(), choice["projects"][0]
    out = tailor.build("g:1", {**choice, "projects": [{**project, "bullets": project["bullets"] * 15}]})
    assert out["pdf"] is None and "pages" in out["problems"][0] and good.read_bytes() == before and [f.name for f in good.parent.glob("*.pdf")] == [good.name]


@pytest.mark.parametrize("bullet, why", [
    ("Built fifteen REST endpoints in FastAPI", "15"), ("Built twenty-five endpoints", "25"), ("Halved the load time", "half"), ("Tripled sign-ups", "tripl"), ("Served millions of riders", "million"),
    ("Queued jobs with Celery", "Celery"), ("Moved the data to Prisma", "Prisma"), ("Presented at the Moonshot Summit", "Moonshot, Summit")])
def test_a_number_in_words_and_an_unknown_name_are_claims_too(check, bullet, why):
    [said] = check(projects=[{"name": "RideBoard", "bullets": [bullet]}])
    assert why in said


@pytest.mark.parametrize("bullet", ["Built fourteen REST endpoints in FastAPI", "Tutored one-on-one", "Wrote APIs in python", "Fixed one of the PRs"])
def test_what_the_profile_backs_in_other_words_passes(check, bullet):
    assert check(projects=[{"name": "RideBoard", "bullets": [bullet]}]) == []


def test_wording_that_costs_points_is_sent_back(check):
    said = " ".join(check(projects=[{"name": "RideBoard", "bullets": ["Helped with the API", "Built our API"]}]))
    assert "weak opening" in said and "pronouns" in said


def test_an_entry_that_is_not_in_the_profile_is_refused(check):
    with pytest.raises(ValueError, match="not in profile.md: 'Moon Rover'; use one of"):
        check(projects=[{"name": "Moon Rover", "bullets": []}])


def test_newest_first_and_a_low_gpa_stays_off(home, choice):
    file = home / "profile.md"
    file.write_text(file.read_text(encoding="utf-8").replace("gpa: 3.7/4.0", "gpa: 3.1/4.0"), encoding="utf-8")
    d = tailor.merge({**choice, "projects": choice["projects"][::-1]}, profile.load())
    assert [x["name"] for x in d["projects"]] == ["RideBoard", "Trailcam"] and d["education"][0]["gpa"] == ""


def test_a_cover_letter_keeps_to_the_facts_and_the_limit(home):
    good = "Hello Acme team,\n\nI would like to join as a software intern. I built 14 REST endpoints in FastAPI.\n\nI can start in June.\n\nJordan Rivera"
    out = tailor.cover("g:1", good)
    assert out["problems"] == [] and Path(out["pdf"]).name == "Jordan_Rivera_Cover_Letter.pdf"
    for text, why in (("word " * 151, "limit is 150"), (good + " I know Kubernetes.", "Kubernetes"), (good + " I led 47 people.", "47"), (good.replace("Acme", "[company]"), "placeholder")):
        assert why in " ".join(tailor.cover("g:1", text)["problems"])
    dated = good.replace("software intern", "Software Intern, Summer 2027").replace("in June", "on June 1, 2027")  # the job's own name and the saved start date
    assert tailor.cover("g:1", dated, "Acme Software Intern, Summer 2027")["problems"] == []
    assert "2031" in " ".join(tailor.cover("g:1", dated.replace("1, 2027", "1, 2031"), "Acme")["problems"])


def test_file_names():
    assert tailor.file_name("José Ángel Núñez-Vega") == "Jose_Angel_Nunez-Vega_Resume.pdf"
    assert tailor.out_dir("workday:acme/job/A B").name == "workday_acme_job_A_B"
