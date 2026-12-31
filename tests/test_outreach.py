import pytest

from autoapply import outreach as o
from autoapply import settings
from autoapply.linkedin import same_person

D = "2026-12-24"
LI = "https://www.linkedin.com/in/ann-lee"


def job(conn, id="g:1", status="applied", fit=80):
    conn.execute("INSERT INTO postings (id, dedup_key, company, title, status, fit) VALUES (?,?,'Acme','ML Intern',?,?)", (id, id, status, fit))


def person(conn, n=1, company="Acme", **k):
    return o.add_contact(conn, company, f"Ann Lee {n}", "Engineer", "Lakeside alum",
                         **{"email": f"a{n}@acme.example", "email_source": "verified", "linkedin_url": f"{LI}-{n}", **k})


def mail(conn, c, posting="g:1", day=D, **k):
    return o.queue(conn, c, posting, "email", day, **{"subject": "Hi", "body": "Short note.", **k})


def test_guessed_address_is_refused(conn):
    for source in (None, "guess", "low"):
        with pytest.raises(ValueError):
            person(conn, email_source=source)
    with pytest.raises(ValueError):
        person(conn, linkedin_url="https://linkedin.com.evil.io/in/x")


def test_length_limits(conn):
    job(conn)
    c = person(conn)
    with pytest.raises(ValueError, match="81 words; the limit is 80"):
        mail(conn, c, body="word " * 81)
    conn.execute("UPDATE contacts SET invite_status='accepted'")
    settings.save({"linkedin_send": True, "linkedin_chars": 200, "email_words": 60})  # the user's own limits
    with pytest.raises(ValueError, match="201 characters"):
        o.queue(conn, c, "g:1", "linkedin_msg", D, body="x" * 201)
    with pytest.raises(ValueError, match="limit is 60"):
        mail(conn, c, body="word " * 61)
    assert mail(conn, c, body="word " * 60)


def test_a_channel_that_is_off_and_a_placeholder_are_refused(conn):
    job(conn)
    c = person(conn)
    settings.save({"linkedin_send": False})  # the user's own choice; the default is on
    with pytest.raises(ValueError, match="LinkedIn messages are turned off"):
        o.queue(conn, c, "g:1", "linkedin_invite", D)
    for text in ("Hi [name], short note.", "Hi {first}, short note.", "Hi <name>, short note."):
        with pytest.raises(ValueError, match="placeholder"):
            mail(conn, c, body=text)
    settings.save({"emails": False})
    with pytest.raises(ValueError, match="emails are turned off"):
        mail(conn, c)


def test_only_applied_jobs_are_ready_and_old_ones_drop(conn):
    job(conn, "g:1", "filled")
    m = mail(conn, person(conn))
    assert o.ready(conn, D) == []
    with pytest.raises(ValueError):
        o.approve(conn, [m], D)
    conn.execute("UPDATE postings SET status='applied'")
    assert [r["id"] for r in o.ready(conn, "2026-12-31")] == [m]
    assert o.ready(conn, "2027-01-01") == []
    assert conn.execute("SELECT status FROM messages").fetchone()[0] == "dropped"


def test_daily_cap_best_fit_first(conn):
    ids = []
    for i in range(12):
        job(conn, f"g:{i}", fit=60 + i)
        ids.append(mail(conn, person(conn, i, company=f"Co{i}"), f"g:{i}"))
    got = [r["id"] for r in o.ready(conn, D)]
    assert got == ids[:1:-1]
    o.approve(conn, got, D)
    for i in got:
        o.claim(conn, i, D)
        o.finish(conn, i, True, D)
    assert o.ready(conn, D) == [] and len(o.ready(conn, "2026-12-25")) == 2


def test_two_people_per_company_in_30_days(conn):
    job(conn)
    mail(conn, person(conn, 1)), mail(conn, person(conn, 2))
    third = person(conn, 3, company="ACME")
    with pytest.raises(ValueError, match="already 2 people"):
        mail(conn, third)
    assert mail(conn, third, day="2027-01-24")


def test_claim_once_and_only_when_approved(conn):
    job(conn)
    m = mail(conn, person(conn))
    with pytest.raises(ValueError, match="queued, not approved"):
        o.claim(conn, m, D)
    o.approve(conn, [m], D)
    assert o.claim(conn, m, D)["email"] == "a1@acme.example"
    with pytest.raises(ValueError, match="sending, not approved"):
        o.claim(conn, m, D)
    assert o.ready(conn, D) == [] and [r["status"] for r in o.waiting(conn)] == ["sending"]


def test_a_yes_is_for_one_address(conn):
    job(conn)
    m = mail(conn, person(conn))
    o.approve(conn, [m], D)
    person(conn)  # found again, nothing new
    assert conn.execute("SELECT status FROM messages").fetchone()[0] == "approved"
    person(conn, email="ann@other.example")
    with pytest.raises(ValueError, match="queued, not approved"):
        o.claim(conn, m, D)


def test_followups_wait_a_week_stop_at_two_and_at_a_reply(conn):
    settings.save({"followups": 2})
    job(conn)
    c = person(conn)

    def send(day, **k):
        m = mail(conn, c, day=day, **k)
        o.approve(conn, [m], day)
        o.claim(conn, m, day)
        o.finish(conn, m, True, day)
    send("2026-12-01")
    assert o.due_followups(conn, "2026-12-07") == []
    with pytest.raises(ValueError, match="wait 7 days"):
        mail(conn, c, day="2026-12-07", kind="followup")
    [due] = o.due_followups(conn, "2026-12-08")
    assert due["contact_id"] == c and (due["first_subject"], due["first_email"]) == ("Hi", "Short note.")
    send("2026-12-08", kind="followup")
    send("2026-12-15", kind="followup")
    assert o.due_followups(conn, "2026-12-30") == []
    with pytest.raises(ValueError, match="2 times"):
        mail(conn, c, day="2026-12-30", kind="followup")


def test_reply_drops_waiting_messages(conn):
    job(conn)
    c = person(conn)
    m = mail(conn, c)
    o.approve(conn, [m], D)
    o.replied(conn, c)
    with pytest.raises(ValueError):
        o.claim(conn, m, D)
    with pytest.raises(ValueError, match="already replied"):
        mail(conn, c)


def test_invite_then_message(conn):
    settings.save({"linkedin_send": True})
    job(conn)
    c = person(conn)
    m = o.queue(conn, c, "g:1", "linkedin_invite", D, body="ignored")
    with pytest.raises(ValueError, match="accepted invite"):
        o.queue(conn, c, "g:1", "linkedin_msg", D, body="hi")
    o.approve(conn, [m], D)
    assert o.claim(conn, m, D)["body"] == ""
    o.finish(conn, m, True, D)
    assert conn.execute("SELECT invite_status FROM contacts").fetchone()[0] == "sent"


def test_same_person():
    assert same_person("Ann M. Lee, PhD", "Ann Lee") and not same_person("Anna Lee", "Ann Lee") and not same_person("Ann", "")


def test_a_yes_from_a_stopped_run_does_not_carry_over(conn):
    job(conn)
    m = mail(conn, person(conn))
    o.approve(conn, [m], D)
    o.restart(conn)
    with pytest.raises(ValueError, match="not approved"):
        o.claim(conn, m, D)
