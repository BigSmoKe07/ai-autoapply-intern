import json
from datetime import date

from autoapply import page, tailor

TODAY = date(2026, 12, 24)


def sent(conn, n, outcome=None, fit=85, applied="2026-11-20", posted="2026-11-19", project="RideBoard", letter=False):
    id = f"a:{n}"
    conn.execute("INSERT INTO postings (id, dedup_key, source, company, title, status, role, fit, posted, applied_at, outcome) VALUES (?,?,'list','Acme','Intern','applied','software',?,?,?,?)",
                 (id, id, fit, posted, f"{applied}T10:00", outcome))
    d = tailor.out_dir(id)
    (d / "resume.json").write_text(json.dumps({"projects": [{"name": project}]}))
    if letter:
        (d / "cover.txt").write_text("x")


def test_what_works_counts_only_applications_that_can_say_something(conn):
    for n in range(12):
        sent(conn, n, "interview" if n < 3 else None)
    sent(conn, 20, "offer", fit=65, project="Trailcam", letter=True, posted=None)
    sent(conn, 21, applied="2026-12-20")  # too new to say anything
    sent(conn, 22, "rejected", applied="2026-12-20", fit=None)
    got = page.works(conn, TODAY)
    assert got["fit"] == {"80 and up": {"applied": 12, "interviews": 3, "share": "25%"}, "under 70": {"applied": 1, "interviews": 1}}  # one of one is no 100%
    assert got["project on the resume"]["Trailcam"] == {"applied": 1, "interviews": 1} and got["letter"]["with"]["applied"] == 1
    assert got["days after posting"] == {"0 to 1": {"applied": 12, "interviews": 3, "share": "25%"}, "over 7": {"applied": 1, "interviews": 0}}
    assert got["people"]["nobody"]["applied"] == 14


def test_a_message_and_a_referral_count_for_their_application(conn):
    sent(conn, 1, "interview")
    sent(conn, 2)
    conn.execute("INSERT INTO messages (posting_id, channel, kind, status) VALUES ('a:1', 'linkedin_msg', 'referral', 'sent'), ('a:2', 'email', 'initial', 'queued')")
    assert page.works(conn, TODAY)["people"] == {"asked for a referral": {"applied": 1, "interviews": 1}, "nobody": {"applied": 1, "interviews": 0}}


def test_the_page_shows_what_works_only_with_enough_numbers(conn):
    for n in range(10):
        sent(conn, n, "interview" if n else None)
        sent(conn, 100 + n, fit=65) if n else None
    assert "What works" not in page.render(conn, today=TODAY)  # ten strong ones, but only nine others to compare them with
    sent(conn, 100, fit=65)
    html = page.render(conn, today=TODAY)
    assert "<td>Fit<td>80 and up<td>10<td>9<td>90%" in html and "<td>under 70<td>10<td>0<td>0%" in html and "<td>Letter" not in html
