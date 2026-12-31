import zipfile

import pytest

from autoapply import connections, filters, jobs, outreach, page, settings
from autoapply.db import Posting
from tests.test_outreach import LI, D, job

EXPORT = f"""Notes:
"When exporting your connection data, you may notice that some of the email addresses are missing."

First Name,Last Name,URL,Email Address,Company,Position,Connected On
Ann,Lee,{LI},,"Acme, Inc.",Software Engineer,12 Mar 2026
Bo,Moe,https://www.linkedin.com/in/bo-moe,bo@example.com,Acme Labs,Recruiter,01 Jan 2025
Cy,,https://www.linkedin.com/in/cy,,,,01 Jan 2025
Di,Ode,https://evil.example/in/di,,Acme,,01 Jan 2025
"""


@pytest.fixture
def export(tmp_path):
    f = tmp_path / "Connections.csv"
    f.write_text(EXPORT, encoding="utf-8")
    return f


def test_the_export_is_read_from_the_csv_and_from_the_zip(conn, export, tmp_path):
    job(conn, status="filled")
    assert connections.load(conn, export) == {"people": 2, "with_open_jobs": ["Acme"]}  # no company or no LinkedIn page: of no use here
    with zipfile.ZipFile(tmp_path / "x.zip", "w") as z:
        z.write(export, "Basic/Connections.csv")
    assert connections.load(conn, tmp_path / "x.zip")["people"] == 2  # again, not twice
    assert connections.known(conn, "ACME LLC") == [{"name": "Ann Lee", "position": "Software Engineer", "since": "12 Mar 2026", "linkedin_url": LI}]
    export.write_text("Name,Mail\na,b\n")
    with pytest.raises(ValueError, match="Get a copy of your data"):
        connections.load(conn, export)
    assert connections.known(conn, "Acme")  # a wrong file takes nothing away


def test_a_company_is_one_whatever_its_legal_form():
    assert len({filters.company(n) for n in ("The Acme Company, Inc.", "ACME", "Acme L.L.C.", "acme corp")}) == 1
    assert len({filters.company(n) for n in ("Acme", "Acme Labs", "Acmetal", "The Company", "")}) == 5


def test_a_job_where_the_user_knows_someone_ranks_higher(conn, export):
    p = Posting("list", "a:1", "Acme", "Software Engineer Intern", "Ohio", "https://x.example/1", "", None)
    connections.load(conn, export)
    assert jobs.rank(p, settings.load(), friends=connections.keys(conn)) == jobs.rank(p, settings.load()) + 2


def test_a_referral_ask_comes_before_the_application_and_the_user_sends_it(conn, export):
    job(conn, status="filled")
    connections.load(conn, export)
    c = outreach.add_contact(conn, "Acme", "Ann Lee", "Software Engineer", "connected since 2026", linkedin_url=LI + "/")
    ask = lambda **k: outreach.queue(conn, c, "g:1", "linkedin_msg", D, **{"body": "Hi Ann, would you refer me?", "kind": "referral", **k})
    settings.save({"linkedin_send": False})  # the user's own choice; the default is on
    with pytest.raises(ValueError, match="turned off"):
        ask(kind="initial")  # any other message still needs the setting
    with pytest.raises(ValueError, match="301 characters"):
        ask(body="x" * 301)
    n = ask()
    with pytest.raises(ValueError, match="already has"):
        ask()
    assert not outreach.ready(conn, D) and [r["id"] for r in outreach.by_hand(conn)] == [n]
    html = page.render(conn)
    assert "Ask before you apply: Ann Lee" in html and f'href="{LI}/"' in html and "You know Ann Lee there" in html
    assert outreach.sent_by_hand(conn, n, D) and not outreach.sent_by_hand(conn, n, D) and not outreach.by_hand(conn)


def test_with_linkedin_on_a_referral_ask_needs_the_same_yes_as_any_message(conn, export):
    settings.save({"linkedin_send": True})
    job(conn, status="picked")
    connections.load(conn, export)
    c = outreach.add_contact(conn, "Acme", "Ann Lee", "Software Engineer", "x", linkedin_url=LI)
    n = outreach.queue(conn, c, "g:1", "linkedin_msg", D, body="Hi", kind="referral")
    assert not outreach.sent_by_hand(conn, n, D) and not outreach.by_hand(conn)
    with pytest.raises(ValueError, match="not approved"):
        outreach.claim(conn, n, D)
    outreach.approve(conn, [n], D)
    assert outreach.claim(conn, n, D)["id"] == n


def test_a_stranger_gets_no_referral_ask(conn, export):
    job(conn, status="filled")
    connections.load(conn, export)
    c = outreach.add_contact(conn, "Acme", "Eve Poe", "Engineer", "x", linkedin_url="https://www.linkedin.com/in/eve-poe", email="eve@acme.example", email_source="published")
    for channel, why in (("linkedin_msg", "accepted invite"), ("email", "LinkedIn connection")):
        with pytest.raises(ValueError, match=why):
            outreach.queue(conn, c, "g:1", channel, D, subject="x", body="Hi", kind="referral")


def test_a_closed_job_needs_no_referral(conn, export):
    job(conn, status="filled")
    connections.load(conn, export)
    c = outreach.add_contact(conn, "Acme", "Ann Lee", "Software Engineer", "x", linkedin_url=LI)
    outreach.queue(conn, c, "g:1", "linkedin_msg", D, body="Hi", kind="referral")
    conn.execute("UPDATE postings SET status='closed'")
    assert not outreach.by_hand(conn)
