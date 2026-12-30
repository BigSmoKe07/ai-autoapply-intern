import json

import pytest

from autoapply import answers, paths, profile, settings
from tests.conftest import ANSWERS, ROOT

JOB = {"company": "Acme", "source": "list"}
YN = ["Yes", "No"]


def ask(label, options=(), kind=None, st=None, job=JOB, required=True, **changed):
    field = {"key": label, "kind": kind or ("radio" if options else "text"), "options": list(options), "required": required, "value": ""}
    p = profile.parse((ROOT / "examples" / "profile.md").read_text(encoding="utf-8"))
    got = answers.known([field], job, {**ANSWERS, **changed}, {**settings.defaults(), "level": "bachelor", **(st or {})}, p)
    return got.get(label, {}).get("value")


@pytest.mark.parametrize("label, options, want", [
    ("First Name", (), "Jordan"), ("Legal Last Name", (), "Rivera"), ("Full name", (), "Jordan Rivera"), ("Preferred First Name", (), "Jordan"),
    ("Confirm your email", (), "jordan.rivera@example.edu"), ("Mobile phone number", (), "(555) 010-0142"), ("Phone Device Type", ("Landline", "Mobile"), "Mobile"),
    ("Address Line 1", (), "12 Lake Road"), ("Address Line 2", (), None), ("State", ("Ohio", "Oregon"), "Ohio"), ("Location (City)", (), "Lakeside, Ohio"),
    ("Country", ("United States of America", "Uganda"), "United States of America"), ("LinkedIn Profile", (), ANSWERS["linkedin"]),
    ("How did you hear about us? (LinkedIn, friend, ...)", (), "GitHub"), ("Current company", (), "Lakeside University IT"),
    ("What is your expected graduation date?", (), "May 2029"), ("End date year", (), "2029"), ("End date month", ("April", "May"), "May"),
    ("Graduation date", ("Before 2027", "May 2029", "December 2029"), "May 2029"), ("Will you graduate between May 2029 and August 2029?", YN, None),
    ("What degree are you currently pursuing?", ("Bachelor's", "Master's", "PhD"), "Bachelor's"), ("Degree", ("Associate's Degree", "Bachelor's Degree"), "Bachelor's Degree"),
    ("Highest level of education completed", ("High School Diploma", "Bachelor's Degree"), "High School Diploma"),
    ("What is your major?", (), "Computer Science"), ("Are you pursuing a degree in Computer Science or an equivalent major?", YN, None),
    ("Cumulative GPA", ("3.0 - 3.49", "3.5 - 4.0"), "3.5 - 4.0"), ("Overall GPA", ("Below 3.0", "3.0 or above"), "3.0 or above"), ("GPA", ("3.0 or above", "3.5 or above"), None),
    ("Please specify the GPA scale", (), "4.0"), ("Are you currently enrolled in a college or university?", YN, "Yes"),
    ("Are you currently enrolled in a graduate program (Master's, PhD)?", YN, None), ("What is your earliest start date?", ("May 2027", "June 2027"), "June 2027"),
    ("Are you able to work a full-time, 12-week internship?", YN, "Yes"), ("Have you previously completed at least 1 full-time internship?", YN, None),
    ("Are you willing to work in the office 5 days a week?", YN, "Yes"), ("Are you open to relocation?", YN, "Yes"),
    ("Are you at least 18 years of age?", YN, "Yes"), ("Do you have a relative who works at Acme?", YN, "No"),
    ("Have you ever been employed by Acme?", YN, "No"), ("Have you previously worked with PyTorch?", YN, None), ("Have you worked for a US company before?", YN, None),
    ("What are you most proud of building?", (), None), ("If yes, which visa?", (), None), ("Do you currently reside in the state of New York?", YN, None)])
def test_common_questions(label, options, want):
    assert ask(label, options) == want


@pytest.mark.parametrize("label, saved, want", [
    ("Are you legally authorized to work in the United States?", {}, "Yes"),
    ("Are you legally authorized to work in the U.S.?", {"work_now": ""}, None),
    ("Are you legally authorized to work in Canada?", {}, None),
    ("Are you authorized to work in the US without sponsorship?", {"work_without": "No"}, "No"),
    ("Will you now or in the future require visa sponsorship?", {"sponsor": "Yes"}, "Yes"),
    ("Will you now or in the future require visa sponsorship?", {}, "No"),
    ("Do you now require sponsorship to work in the United States?", {"sponsor": "Yes"}, None),  # needing it later is not needing it now
    ("Do you now require sponsorship to work in the United States?", {}, "No"),
    ("Will you now or in the future require sponsorship (e.g. H-1B, F-1 OPT)?", {"sponsor_named": ""}, None),
    ("Will you be authorized to work in the US for the full duration of the internship?", {"work_without": "No"}, None),
    ("Will you be authorized to work in the US for the full duration of the internship?", {}, "Yes"),
    ("If yes, please describe the visa sponsorship you need", {}, None),
    ("What type of work authorization do you hold?", {}, None),
    ("Are you a U.S. citizen, national, lawful permanent resident, refugee or asylee?", {"us_person": "No"}, "No"),
    ("Are you a citizen or resident of Cuba, Iran, North Korea or Syria?", {}, None),
    ("Do you hold an active security clearance?", {}, None)])
def test_legal_questions_are_answered_only_when_the_same_question_was(label, saved, want):
    assert ask(label, YN, **saved) == want


@pytest.mark.parametrize("label, id", [
    ("Will you now or in the future require visa sponsorship?", "sponsor"), ("Will you require sponsorship, for example F-1 OPT?", "sponsor_named"), ("Are you legally authorized to work in the United States?", "work_now"),
    ("Will you be authorized to work for the full duration of the internship?", "work_without"), ("Are you a U.S. citizen, national, permanent resident, refugee or asylee?", "us_person"),
    ("Do you hold an active security clearance?", "clearance"), ("Gender", "gender"), ("Race", "race"), ("Veteran status", "veteran"), ("Do you have a disability?", "disability"), ("Pronouns", "pronouns")])
def test_a_legal_or_personal_question_is_the_users_until_it_is_answered(label, id):
    assert answers.withheld(label, {**ANSWERS, id: ""}) and not answers.withheld(label, {**ANSWERS, id: "No"})


def test_only_legal_and_personal_questions_are_withheld():
    for label in ("Have you ever been convicted of a felony?", "Do you have a criminal record?"):  # setup never asks this
        assert answers.withheld(label, ANSWERS)
    for label in ("Why us?", "How would you find a race condition?", "Can you attend orientation on June 1?", "What is your major?", "School"):
        assert not answers.withheld(label, {})
    assert ask("How would you find a race condition?") is None and ask("Can you attend orientation on June 1?", orientation="Bisexual") is None
    asked = {q["id"] for g in paths.data("questions.json") for q in g["questions"]}
    assert answers._OWN <= asked and {i for _, ids in answers._TOPICS for i in ids} <= asked


def test_no_never_picks_an_option_that_only_holds_the_word():
    assert answers.fit(["No, but I will in the future", "Yes"], "Yes") == "Yes"
    assert answers.fit(["No, but yes in the future", "I am not sure"], "Yes") is None
    assert answers.fit(["No, I do not need it", "No, not now"], "No") is None  # two could be meant


def test_moving_and_paying_for_it_are_two_questions():
    q = "This internship does not include a housing stipend or relocation assistance. Are you able to secure your own housing?"
    assert ask(q, YN) is None and ask(q, YN, relocate_cost="Yes") == "Yes" and ask("Are you willing to relocate?", YN) == "Yes"


def test_identity_questions():
    race = ["Asian (Not Hispanic or Latino)", "White (Not Hispanic or Latino)", "Hispanic or Latino", "Decline To Self Identify"]
    assert ask("Race", race) == race[1] and ask("Race", race, race="Asian") == race[0]
    assert ask("Race", race, hispanic="Yes") == "Hispanic or Latino"
    assert ask("Race", ["East Asian", "South Asian", "White"], race="Asian") is None
    assert ask("Race", race, race="Decline to answer") == "Decline To Self Identify"
    assert ask("Gender", ["Male", "Female", "I don't wish to answer"]) == "I don't wish to answer"
    assert ask("Gender", ["Man", "Woman"], gender="Female") == "Woman"
    assert ask("Gender", ["Male", "Female"]) is None  # no way to decline: the user's call
    vet = ["I am not a protected veteran", "I identify as one or more of the classifications of a protected veteran", "I don't wish to answer"]
    assert ask("Veteran Status", vet) == vet[0]
    assert ask("Veteran Status", vet, veteran="Yes, a protected veteran") == vet[1]
    assert ask("Veteran Status", vet, veteran="Yes, not a protected veteran") == vet[0]
    assert ask("Are you a veteran?", YN, veteran="Yes, not a protected veteran") == "Yes"


def test_boxes_and_signatures_wait_unless_allowed():
    box = {"kind": "checkbox", "options": ["I agree to the privacy policy"]}
    assert ask("Privacy policy", **box) is None
    assert ask("Privacy policy", **box, st={"terms_boxes": True}) is True
    assert ask("Privacy policy", **box, st={"terms_boxes": True}, required=False) is None
    assert ask("Text me updates by SMS", kind="checkbox", options=["I agree to receive SMS"], st={"terms_boxes": True}) is None
    assert ask("Signature") is None
    assert ask("Signature", st={"signature": True}) == "Jordan Rivera"


def test_answered_fields_are_left_alone():
    f = {"key": "First Name", "kind": "text", "options": [], "required": True, "value": "J."}
    assert answers.known([f], None, ANSWERS, settings.defaults()) == {}


def test_the_bank_and_the_rules_use_the_same_names():
    bank = [q for g in paths.data("questions.json") for q in g["questions"]]
    ids = [q["id"] for q in bank]
    assert len(ids) == len(set(ids))
    assert {q["id"] for q in bank if q.get("to") == "settings"} == set(settings.defaults())
    made = {"", "phone_type", "work_whole", "worked_here", "place_time", "completed_level", "degree_major", "start_end", "hear", "lgbtq", "signature",
            "full_name", "city_state", "current_company", "current_title"}  # put together from other answers
    asked = {q["id"] for q in bank if q.get("to") != "settings"}
    assert {i for i, _, _ in answers.RULES} - made - {"level"} <= asked
    json.dumps(bank)
