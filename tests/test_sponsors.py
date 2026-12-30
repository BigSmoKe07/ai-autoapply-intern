from urllib.error import HTTPError

import pytest

from autoapply import sponsors

HEAD = "Fiscal Year,Employer,Initial Approval,Initial Denial,Continuing Approval,Continuing Denial,NAICS,Tax ID,State,City,ZIP\n"
FILES = {2023: HEAD + "2023,ACME INC,1,0,2,0,54,1,OH,LAKESIDE,43440\n2023,,9,0,0,0,54,1,OH,LAKESIDE,43440\n2023,NOBODY LLC,0,3,0,0,54,1,OH,LAKESIDE,43440\n",
         2022: HEAD + '2022,"ACME, INC.",4,0,0,0,54,1,OH,LAKESIDE,43440\n2022,ACME DATA SERVICES LLC,50,0,0,0,54,1,OH,LAKESIDE,43440\n',
         2021: HEAD + "2021,ACMETAL CORP,7,0,0,0,54,1,OH,LAKESIDE,43440\n2021,BETA ROBOTICS HOLDINGS LLC,6,0,0,0,54,1,OH,LAKESIDE,43440\n"}


@pytest.fixture
def fetch(home):
    asked = []

    def get(url):
        year = int(url[-8:-4])
        asked.append(year)
        if year not in FILES:
            raise HTTPError(url, 404, "Not Found", {}, None)
        return FILES[year]
    get.asked = asked
    return get


def test_the_newest_files_are_added_up_by_employer(fetch):
    t = sponsors.table(fetch)
    assert t["years"] == [2021, 2022, 2023] and fetch.asked[-1] == 2021
    n = len(fetch.asked)
    assert sponsors.table(fetch) == t and len(fetch.asked) == n  # from the copy
    assert sponsors.h1b("Acme", t) == "H-1B approvals 2021 to 2023: 7 (ACME INC, ACME, INC.); names that begin the same: ACME DATA SERVICES LLC (50)"


def test_a_name_that_is_not_there_says_nothing_about_the_employer(fetch):
    t = sponsors.table(fetch)
    assert sponsors.h1b("Beta Robotics", t) == "H-1B approvals 2021 to 2023: none under this name; names that begin the same: BETA ROBOTICS HOLDINGS LLC (6)"
    assert sponsors.h1b("Nobody", t).endswith("none under this name") and "ACMETAL" not in sponsors.h1b("Acme", t)


def test_a_refusal_is_said_and_asked_again_only_the_next_day(home, capsys, tmp_path):
    asked = []

    def refused(url):
        asked.append(url)
        raise HTTPError(url, 403, "Forbidden", {}, None)
    assert sponsors.table(refused) is None and sponsors.table(refused) is None and len(asked) == 1
    assert "not read: 403" in capsys.readouterr().err and sponsors.PAGE in sponsors.h1b("Acme", None)
    for year, text in FILES.items():
        (tmp_path / f"{year}.csv").write_text(text, encoding="utf-8")
    assert sponsors.from_files([tmp_path / "2023.csv", tmp_path / "2022.csv"])["years"] == [2022, 2023]  # the user saved them
    assert "2022 to 2023: 7" in sponsors.h1b("Acme", sponsors.table(refused)) and len(asked) == 1


def test_another_file_does_not_replace_the_record(fetch, tmp_path):
    t = sponsors.table(fetch)
    (tmp_path / "x.csv").write_text("a,b" + chr(10) + "1,2")
    with pytest.raises((ValueError, KeyError)):
        sponsors.from_files([tmp_path / "x.csv"])
    assert sponsors.table(fetch) == t


@pytest.mark.parametrize("text, says", [("Acme participates in E-Verify.", True), ("We are an E-Verify employer", True), ("We do not participate in E-Verify.", False), ("Acme participates in E-Verify. Employers may not use E-Verify to pre-screen applicants.", True), ("", False), ("Verify your email", False)])
def test_e_verify_is_taken_from_the_posting_only(text, says):
    got = sponsors.about("Acme", text)["e_verify"]
    assert ("says the company uses it" in got) is says and (sponsors.E_VERIFY in got) is not says
