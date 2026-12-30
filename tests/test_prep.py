import json

import pytest

from autoapply import deadlines, page, prep, tailor
from tests.test_apply import job


def test_the_pack_holds_what_went_out(conn, home):
    job(conn, "g:1", "applied")
    conn.execute("UPDATE postings SET description='We use Python, React and Kafka.' WHERE id='g:1'")
    d = tailor.out_dir("g:1")
    with pytest.raises(ValueError, match="no resume was made"):
        prep.pack(conn, "g:1")
    (d / "resume.json").write_text(json.dumps({"experience": [{"org": "Lakeside IT", "title": "Developer", "bullets": ["Rebuilt the booking tool in Python."]}],
                                               "projects": [{"name": "RideBoard", "stack": "TypeScript, React", "bullets": ["Fixed double bookings."]}], "skills": [{"label": "Languages", "items": "Python"}]}))
    long = "I like that your robots sort waste, because I built a photo sorter for a nature club."
    (d / "answers.json").write_text(json.dumps({"https://x.example": [["Why us?", long], ["First name", "Jordan"], ["Gender", "Decline to answer"]], "files": {"Resume": "0" * 80}}))
    deadlines.add(conn, {"id": "g:1", "kind": "interview", "due": "2099-01-14T17:00", "what": "45 minutes"})
    deadlines.add(conn, {"company": "Other", "kind": "interview", "due": "2099-01-15"})
    got = prep.pack(conn, "g:1")
    assert got["asked_and_shown"] == ["Python", "React"] and got["asked_not_shown"] == ["Kafka"]
    assert got["answers"] == [["Why us?", long]] and got["letter"] is None and got["missing"] == ["the letter"]
    assert [e["name"] for e in got["resume"]] == ["Lakeside IT", "RideBoard"] and [x["what"] for x in got["dates"]] == ["45 minutes"]
    assert "/prep Acme in Claude Code" in page.render(conn)
