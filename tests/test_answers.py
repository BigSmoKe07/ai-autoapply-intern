import json

import pytest

from autoapply import answers, legal, paths, profile, settings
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
    ("Address Line 1", (), "12 Lake Road"), ("Address Line 2", (), None), ("State", ("Ohio", "Oregon"), "Ohio"), ("What is your State or Province?", ("NY", "OH", "OR"), "OH"), ("Location (City)", (), "Lakeside, Ohio"),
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


CITIZEN = {"work_now": "Yes", "sponsor": "No", "sponsor_named": "No", "work_without": "Yes", "work_any": "Yes", "us_person": "Yes", "citizenship": "US citizen",
           "sanctioned": "No", "clearance": "No", "background_check": "Yes", "drug_test": "No", "noncompete": "No"}
STUDENT = {**CITIZEN, "sponsor": "Yes", "sponsor_named": "Yes", "work_without": "No", "work_any": "No", "us_person": "No", "citizenship": "None of these"}  # on F-1, with CPT


@pytest.mark.parametrize("label, citizen, student", [
    ("Are you legally authorized to work in the United States?", "Yes", "Yes"),
    ("Are you presently authorized under U.S. immigration laws to work for Acme?", "Yes", "Yes"),
    ("We cannot provide visa sponsorship. Are you legally authorised to work in the US?", "Yes", "Yes"),
    ("Are you legally authorized to work in the U.S.? Candidates must be permanently authorized, and without sponsorship now or in the future.", "Yes", None),
    ("Are you authorized to work in the US? You are likely NOT eligible with one of these: F-1 Visa (OPT), H-1B.", "Yes", None),
    ("Do you have the unrestricted right to work in the United States?", "Yes", "No"),
    ("Are you authorized to work in the US for any U.S. employer, now and in the future?", "Yes", "No"),
    ("Are you authorized to work in the US without sponsorship?", "Yes", None),  # today, or later too?
    ("Can you work in the US without requiring Acme to sponsor you now or in the future (e.g., H-1B)?", "Yes", "No"),
    ("Will you be authorized to work in the US for the full duration of the internship?", "Yes", None),
    ("Are you authorized to work in the US and able to work from our Austin office?", None, None),
    ("Are you able to work full time and authorized to work in the US?", None, None),
    ("Are you not authorized to work in the US?", None, None), ("Is your work authorization in the US limited in any way?", None, None),
    ("Do you have the right to work in the US without any time limit?", "Yes", "No"),
    ("Are you legally authorized to work in Canada?", None, None),
    ("Do you have the right to work in London, without sponsorship?", None, None),
    ("For each location you selected, do you have the legal right to work there?", None, None),
    ("What type of work authorization do you hold?", None, None),
    ("Will you now or in the future require sponsorship for employment visa status (e.g., H-1B)?", "No", "Yes"),
    ("Do you now require sponsorship to work in the United States?", "No", None),  # needing it later is not needing it now
    ("Do you currently require sponsorship (such as H-1B or F-1 CPT)?", "No", "Yes"),
    ("You must be a U.S. citizen, green card holder, refugee or asylee. Do you require visa sponsorship now or in the future?", "No", "Yes"),
    ("Will you now or in the future require sponsorship to work in the UK?", None, None),
    ("Will you not require sponsorship?", None, None),
    ("I understand that Acme does not sponsor visas", None, None),
    ("Are you authorized to work in the US? Will you now or in the future require sponsorship?", None, "Yes"),  # both are yes for one, not for the other
    ("If yes, please describe the visa sponsorship you need", None, None),
    ("Are you a U.S. citizen, national, lawful permanent resident, refugee or asylee?", "Yes", "No"),
    ("Are you a U.S. Person as defined by the ITAR requirements above?", "Yes", "No"),
    ("Applicants must be a U.S. citizen, permanent resident or refugee. Do you meet these criteria?", "Yes", None),
    ("Are you a U.S. citizen?", "Yes", "No"), ("Are you a U.S. citizen or green card holder?", "Yes", "No"),
    ("Is a U.S. Person status required for your current job?", None, None), ("Are you a U.S. citizen, or do you require a visa?", None, None),
    ("Are you a foreign national?", None, None), ("Are you a citizen of any other country?", None, None), ("Do you require an export license?", None, None),
    ("Are you a citizen or resident of Cuba, Iran, North Korea or Syria?", "No", "No"),
    ("Will you be located outside Cuba, Iran, North Korea and Syria?", None, None),
    ("Are you a citizen of China, Cuba, Iran, North Korea, Russia or Syria?", None, None),  # setup did not ask about two of these
    ("Do you hold an active U.S. security clearance?", "No", "No"), ("Are you able to obtain a security clearance?", None, None),
    ("Are you 18 years of age or older?", "Yes", "Yes"), ("Are you under 18 years of age?", None, None),
    ("Do you consent to a background check and a credit check?", None, None),
    ("Are you willing to undergo a background check?", "Yes", "Yes"), ("Are you willing to undergo a background check and a drug test?", "No", "No"),
    ("Would a background check show a felony conviction?", None, None), ("Have you ever failed a drug test?", None, None),
    ("Are you subject to a non-compete agreement?", "No", "No"), ("Would you sign a non-compete agreement?", None, None), ("Have you signed a confidentiality agreement with an employer?", None, None),
    ("Do you have a relative who works at Acme?", "No", "No"), ("Is any family member working for the government?", None, None)])
def test_a_legal_question_is_answered_only_in_plain_words(label, citizen, student):
    assert ask(label, YN, **CITIZEN) == citizen and ask(label, YN, **STUDENT) == student
    assert ask(label, YN, **dict.fromkeys(CITIZEN, ""), adult="", relatives="") is None  # nothing saved, nothing said


def test_an_option_that_says_more_than_yes_needs_all_of_it_saved():
    label, options = "Are you authorized to work in the country of this job?", ["Yes, I am authorized to work in this country for any employer", "No, I am not", "Only for my present employer"]
    assert ask(label, options, **CITIZEN) == options[0] and ask(label, options, **STUDENT) is None
    assert ask(label, ["Yes, and I will require sponsorship", "No"], **CITIZEN) is None
    label, options = "Will you now or in the future require sponsorship?", ["No, I am a US citizen or green card holder", "Yes, now", "Yes, in the future"]
    assert ask(label, options, **CITIZEN) == options[0] and ask(label, options, **{**CITIZEN, "citizenship": ""}) is None and ask(label, options, **STUDENT) is None
    assert ask("Are you subject to a non-compete? If yes, please explain.", **CITIZEN) == "No" and ask("Are you subject to a non-compete? If yes, please explain.", noncompete="Yes") is None


def test_a_list_of_citizenships_gets_the_users_own():
    options = ["1) U.S. citizen or national of the United States", "2) U.S. lawful permanent resident", "3) Refugee under 8 U.S.C. 1157", "4) Asylee under 8 U.S.C. 1158", "None of the above"]
    assert [ask("Citizenship Status", options, citizenship=c) for c in ("US citizen", "Green card holder", "Refugee", "Asylee", "None of these")] == options
    assert ask("Citizenship Status", options) is None and ask("Citizenship Status", ["US citizen", "Dual citizen, US and other"], citizenship="Green card holder") is None
    assert list(legal.STATUS) == answers.questions()["citizenship"]["options"]


def test_countries_of_citizenship_are_given_in_the_users_words():
    saved = {"citizen_of": "Brazil, since birth"}
    for label in ("Export Control & Compliance: please list any countries of which you are a citizen or legal permanent resident, and when you obtained such status.",
                  "What is your country of citizenship?", "Country/Countries of citizenship:", "In which country do you hold citizenship?", "What country are you a citizen of?"):
        assert ask(label, **saved) == saved["citizen_of"] and ask(label) is None
    countries = ["Belgium", "Brazil", "British Virgin Islands"]
    assert ask("Country of citizenship", countries, "select", **saved) == "Brazil" and ask("Country of citizenship", countries, "select", citizen_of="Brazil and Belgium") is None
    for label in ("List any other countries of citizenship", "Country of citizenship, if not the United States", "Country of birth", "Secondary country of citizenship",
                  "Country of citizenship (2)", "Are you a citizen of any country other than the US?", "Are you a citizen of the country where you study?"):
        assert ask(label, **saved) is None, label


def test_saved_work_answers_are_for_one_country():
    label = "Are you authorized to work in the country where this job is?"
    assert ask(label, YN) == "Yes" and ask(label, YN, job={**JOB, "location": "Toronto, Canada"}) is None
    assert ask("Are you authorized to work where you live now?", YN, country="Canada") is None and ask("Are you authorized to work in the country where you live?", YN, country="Canada") is None
    assert [ask(f"Are you legally authorized to work in {c}?", YN, st={"where": "Canada"}) for c in ("Canada", "the United States", "the UK")] == ["Yes", None, None]


def test_legal_and_personal_questions_take_only_the_users_own_answer():
    st, q = settings.defaults(), lambda key, *options: {"key": key, "kind": "radio" if options else "text", "options": list(options)}
    for label in ("Will you require visa sponsorship?", "Work authorization", "What is your nationality?", "Do you hold a clearance?", "Have you ever been convicted of a felony?", "Do you have a criminal record?", "Gender", "Race", "Veteran status",
                  "Do you have a disability?", "Pronouns", "Date of birth", "Have you ever been terminated by an employer?", "May we text you by SMS?", "Signature"):
        assert answers.protected(q(label), st), label
    for label in ("Why us?", "How would you find a race condition?", "Can you attend orientation on June 1?", "What is your major?", "School", "Do you have any AWS certifications?", "Can you work in our office three days a week?", "Are you 100% confident in Python?"):
        assert not answers.protected(q(label), st), label
    assert ask("How would you find a race condition?") is None and ask("Can you attend orientation on June 1?", orientation="Bisexual") is None
    assert answers.protected(q("Why Visa?"), st) and not answers.protected(q("Why Visa?"), st, "Visa")
    assert answers.protected(q("Please choose one", "US citizen", "Permanent resident"), st) and answers.protected(q("Please choose one", "Male", "Female"), st)
    vouch = q("Do you certify that all of this is true?", *YN)
    assert answers.protected(q("Yes", "Yes", "No"), st) and answers.protected(q("Yes (2)", "Yes", "No"), st) and answers.protected(q("No", "No"), st) and not answers.protected(q("Which team?", "Web", "Data"), st)  # a name that says nothing
    assert answers.protected(vouch, st) and not answers.protected(vouch, {**st, "terms_boxes": True})


def test_a_saved_yes_answers_no_other_question():
    for label in ("When are you able to join Acme? (12 week minimum)", "Please include the university you are currently enrolled in.", "Please provide your home address. We use it for relocation assistance.",
                  "What is your availability for Summer 2027? This is a full-time internship at 40 hours per week.", "What are you studying, and how did you choose that major?", "Which high school did you attend?",
                  "Please provide one reference: name, email address, phone number", "Emergency contact phone number", "Where will you be located during the internship (city, state)?"):
        assert ask(label) is None, label
    for label in ("Our office is in Austin. Do you have housing in the area?", "Are you within a commutable distance from the office location?", "Are you able to work in our London office 3 days a week?",
                  "Are you available for a 12-week internship in Fall 2027?", "Do you know any former employee of Acme?", "Have you previously applied to work at Acme?", "Have you worked for another bank other than Acme?"):
        assert ask(label, YN) is None, label
    assert ask("Are you willing to work onsite?", YN) == "Yes" and ask("Are you willing to work onsite?", YN, job={**JOB, "location": "Toronto, Canada"}) is None


@pytest.mark.parametrize("dates, fits", [("June 7th to August 20th, 2027", True), ("6/7/2027 - 8/27/2027", True), ("June through mid-August", True), ("June 15 - December 16", False), ("May 24 to August 6", False), ("8/30", False), ("24/7", True), ("the marketing team", True)])
def test_a_yes_counts_only_inside_the_saved_dates(dates, fits):  # June 1 to August 27
    label = f"Can you work the full internship on site ({dates})?"
    assert ask(label, YN) == ("Yes" if fits else None)
    assert ask(label, YN, end="") == ("Yes" if dates in ("24/7", "the marketing team") else None)


def test_a_question_that_asks_for_several_things_is_not_half_answered():
    assert ask("What is your current year in school, area of study, and expected graduation month and year?") is None and ask("Major and GPA") is None
    assert ask("What is your expected month and year of graduation?") == "May 2029"
    assert ask("Undergraduate GPA") == ask("GPA") and ask("What is your undergraduate major?") == ask("Major")


def test_an_office_question_that_pays_no_move_needs_a_yes_to_that_too():
    for label in ("We are hybrid, in-office twice a week. Candidates must be local or able to relocate independently - relocation assistance is not provided. Can you meet this requirement?",
                  "This role is on site and we offer no relocation assistance. Can you work on site?"):
        assert [ask(label, YN, relocate="Yes", onsite="Yes", relocate_cost=c) for c in ("Yes", "No", "")] == ["Yes", "No", None], label


def test_dates_addresses_and_sources_as_the_form_wants_them():
    assert ask("What is your expected graduation date (MM/YYYY)?") == "05/2029" and ask("Start date (MM/DD/YYYY)") == "06/01/2027"
    assert ask("Earliest start date", ["YYYY-MM-DD"], "text") == "2027-06-01" and ask("Graduation date", ["YYYY-MM"], "text") == "2029-05"
    assert ask("What dates are you available to start and finish your internship?") == "June 1, 2027 to August 27, 2027"
    assert ask("Preferred start date", ["May 10, 2027 - July 30, 2027", "June 14, 2027 - September 3, 2027"]) is None and ask("Preferred start date", ["May 17, 2027", "June 14, 2027"]) == "June 14, 2027"
    assert ask("What is your full address (including city and zip code)?") == "12 Lake Road, Lakeside, Ohio 43440" and ask("What is your full address?", zip="") is None
    assert ask("State", ("Ohio", "Oregon"), state="OH") == "Ohio" and ask("State", state="OH") == "OH"
    assert ask("City", kind="combobox") == "Lakeside, OH" and ask("City", kind="combobox", state="Ontario") == "Lakeside, Ontario" and ask("City") == "Lakeside"
    assert ask("How did you hear about us?", ["University Job Board (e.g. Handshake)", "Employee", "Other"]) == "Other"
    assert ask("What degree and field of study are you pursuing?") == "Bachelor of Science in Computer Science"


def test_no_never_picks_an_option_that_only_holds_the_word():
    assert answers.fit(["No, but I will in the future", "Yes"], "Yes") == "Yes"
    assert answers.fit(["No, but yes in the future", "I am not sure"], "Yes") is None
    assert answers.fit(["No, I do not need it", "No, not now"], "No") is None  # two could be meant
    assert answers.fit(["United States Minor Outlying Islands (+1)", "United States (+1)"], "United States") == "United States (+1)"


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
    assert ask("Terms", ["I acknowledge"], st={"terms_boxes": True}) == "I acknowledge"  # a list with one entry is a box too
    assert ask("Statement", kind="checkbox", options=["I certify that I may work in the US without sponsorship"], st={"terms_boxes": True}) is None  # a fact, not a consent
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
    made = {"", "address", "phone_type", "worked_here", "place_time", "completed_level", "degree_major", "start_end", "hear", "lgbtq", "signature",
            "full_name", "city_state", "current_company", "current_title"}  # put together from other answers
    asked = {q["id"] for q in bank if q.get("to") != "settings"}
    assert {i for i, _, _ in answers.RULES} - made - {"level"} <= asked
    json.dumps(bank)


def test_a_choice_nobody_can_name_is_the_users():
    for key in ("YesNo", "Yes No", "Yes", "Yes (2)"):
        assert answers.protected({"key": key, "kind": "radio", "options": ["Yes", "No"]}, {"terms_boxes": True})
    assert not answers.protected({"key": "Do you own a car?", "kind": "radio", "options": ["Yes", "No"]}, {"terms_boxes": True})
