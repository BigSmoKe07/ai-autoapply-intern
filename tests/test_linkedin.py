"""LinkedIn calls against a stand-in that answers in the shapes its own site got in December 2026."""
import io
import json
import types
import urllib.error

import pytest

from autoapply import __main__ as cli
from autoapply import keys, linkedin, settings, window
from autoapply import outreach as o

LINK, ANN, ME, D = "https://www.linkedin.com/in/ann-lee/", "urn:li:fsd_profile:ANN", "urn:li:fsd_profile:ME", "2026-12-24"
COOKIES = {"li_at": "s3cr3t-session", "JSESSIONID": '"ajax:42"'}


class Site:
    """state: how Ann and Jordan are connected. fail: what a write gets instead of an answer; fail_read: the same for one kind of read.
    A write does not change what later reads say: LinkedIn may take a moment, and nothing here may depend on it."""

    def __init__(self, state="none", name=("Ann", "Lee"), email=False, restricted=False, fail=None, fail_read=None, keeps=True):
        self.state, self.name, self.email, self.restricted = state, name, email, restricted
        self.fail, self.fail_read, self.keeps, self.posts, self.reads = fail, fail_read, keeps, [], []

    def answer(self, url):
        if url.endswith("/me"):
            return {"included": [{"dashEntityUrn": ME}]}
        if "memberIdentity:ann-lee)" in url:
            person = lambda urn, first, last: {"entityUrn": urn, "firstName": first, "lastName": last, "emailRequired": self.email}
            found = {"*elements": [ANN]} if self.name else None
            return {"data": {"data": {"identityDashProfilesByMemberIdentity": found}},
                    "included": [person("urn:li:fsd_profile:OTHER", "Ann", "Lee"), person(ANN, *self.name)] if self.name else []}
        if "profileId:urn%3Ali%3Afsd_profile%3AANN)" in url:
            if self.state == "connected":
                return {"included": [{"memberRelationship": {"*connection": "urn:li:fsd_connection:ANN", "noConnection": None}}]}
            urn = "urn:li:fsd_invitation:1"
            invite = {"invitation": None} if self.state == "none" else {"*invitation": urn}
            return {"included": [{"memberRelationship": {"connection": None, "noConnection": {"memberDistance": "DISTANCE_3", "invitation": invite}}},
                                 *([] if self.state == "none" else [{"entityUrn": urn, "invitationType": self.state}])]}
        if url.endswith("/voyagerGrowthIWERestriction"):
            return {"data": {"iweRestricted": self.restricted}}
        raise AssertionError(f"not a captured call: {url}")

    def __call__(self, req, timeout):
        url, h = req.full_url, {k.lower(): v for k, v in req.header_items()}
        assert url.startswith("https://www.linkedin.com/voyager/api/") and h["csrf-token"] == "ajax:42" and "li_at=s3cr3t-session" in h["cookie"]
        write = req.get_method() == "POST"
        fail = self.fail if write else self.fail_read[1] if self.fail_read and self.fail_read[0] in url else None
        assert write == (h.get("origin") == "https://www.linkedin.com")
        if write:
            self.posts.append((url.rsplit("/", 1)[1].split("&")[0], json.loads(req.data)))
        else:
            self.reads.append(url)
        if isinstance(fail, dict):
            return io.BytesIO(json.dumps(fail).encode())
        if isinstance(fail, int):
            raise urllib.error.HTTPError(url, fail, "", {}, io.BytesIO(b"{}"))
        if fail:
            raise fail
        if not write:
            return io.BytesIO(json.dumps(self.answer(url)).encode())
        if "createMessage" in url:
            return io.BytesIO(json.dumps({"value": {"deliveredAt": 1} if self.keeps else {}}).encode())
        return io.BytesIO(json.dumps({"data": {"value": {"invitationUrn": "urn:li:fsd_invitation:1"} if self.keeps else None}}).encode())


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setattr(keys, "get", lambda item: json.dumps({"agent": "Browser", "cookies": COOKIES, "where": {}}))

    def use(**k):
        s = Site(**k)
        monkeypatch.setattr(linkedin, "_open", s)
        return s
    return use


invite = lambda: linkedin.invite(LINK, "Ann Lee")
message = lambda: linkedin.message(LINK, "Ann Lee", "hello")


def test_a_message_goes_to_that_person_only(site):
    s = site(state="connected")
    assert message() is None
    [(call, body)] = s.posts
    assert call == "voyagerMessagingDashMessengerMessages?action=createMessage"
    assert (body["hostRecipientUrns"], body["mailboxUrn"], body["message"]["body"]["text"]) == ([ANN], ME, "hello")


def test_an_invite_goes_out_once(site):
    s = site()
    assert invite() is None
    assert s.posts == [("voyagerRelationshipsDashMemberRelationships?action=verifyQuotaAndCreateV2",
                        {"invitee": {"inviteeUnion": {"memberProfile": ANN}}})]


@pytest.mark.parametrize("send, k", [
    (message, {"state": "connected", "name": ("Bob", "Ray")}), (message, {"state": "connected", "name": None}),
    (message, {"state": "none"}), (message, {"state": "SENT"}),
    (message, {"state": "connected", "fail_read": ("profileId", 500)}), (message, {"state": "connected", "fail_read": ("/me", 401)}),
    (invite, {"name": ("Bob", "Ray")}), (invite, {"name": None}), (invite, {"state": "connected"}), (invite, {"state": "SENT"}),
    (invite, {"state": "RECEIVED"}), (invite, {"email": True}), (invite, {"restricted": True}),
    (invite, {"fail_read": ("memberIdentity", TimeoutError())}), (invite, {"fail_read": ("IWERestriction", 429)})])
def test_nothing_is_written_when_anything_is_off(site, send, k):
    s = site(**k)
    assert send() and s.posts == []


@pytest.mark.parametrize("send, state", [(invite, "none"), (message, "connected")])
def test_a_write_is_never_repeated_and_an_unclear_one_is_not_called_unsent(site, send, state):
    for code in (302, 400, 401, 403, 422, 429, 999):
        s = site(state=state, fail=code)
        assert send() and len(s.posts) == 1  # turned down: certainly not sent
    for fail in (500, 503, TimeoutError(), ConnectionResetError()):
        s = site(state=state, fail=fail)
        with pytest.raises(RuntimeError, match="^LinkedIn .*check by hand"):
            send()
        assert len(s.posts) == 1
    s = site(state=state, keeps=False)  # accepted, but nothing to show for it
    with pytest.raises(RuntimeError, match="check by hand"):
        send()


@pytest.mark.parametrize("answer", [{}, {"included": []}, {"included": [{}]}, {"data": None, "included": None},
                                    {"included": [{"memberRelationship": {"*connection": None, "noConnection": None}}]}])
@pytest.mark.parametrize("send, state, reads", [(invite, "none", ("memberIdentity", "profileId", "IWERestriction")),
                                                (message, "connected", ("/me", "memberIdentity", "profileId"))])
def test_an_answer_it_cannot_read_stops_before_the_write(site, send, state, reads, answer):
    for kind in reads:
        s = site(state=state, fail_read=(kind, answer))
        assert send().startswith("LinkedIn") and s.posts == []


def test_signed_out(site, monkeypatch):
    for code in (302, 401):
        site(fail_read=("/me", code))
        with pytest.raises(ValueError, match="^not signed in$"):
            linkedin.signed_in()
    monkeypatch.setattr(keys, "get", lambda item: None)
    with pytest.raises(ValueError, match="^not signed in$"):
        linkedin.signed_in()


def test_no_error_shows_the_session(site):
    s = site(fail_read=("/me", ValueError("Invalid header value b'li_at=s3cr3t-session'")))
    with pytest.raises(ValueError) as e:
        linkedin.signed_in()
    assert s.reads and "s3cr3t" not in str(e.value)


def test_login_copies_the_windows_session(site, monkeypatch):
    s, saved, went = site(), [], []
    monkeypatch.setattr(keys, "save", lambda item, value: saved.append((item, json.loads(value))))
    monkeypatch.setattr(window, "user_agent", lambda: "Browser")
    tab = types.SimpleNamespace(url="about:blank", goto=went.append, bring_to_front=lambda: None, evaluate=lambda js: {"timezone": "UTC"})
    ctx = lambda jar: types.SimpleNamespace(cookies=lambda url: [{"name": k, "value": v} for k, v in jar.items()], pages=[], new_page=lambda: tab)
    with pytest.raises(ValueError, match="sign in to LinkedIn in the window"):
        linkedin.login(ctx({"JSESSIONID": "x"}))
    assert saved == [] and s.reads == [] and went == ["https://www.linkedin.com/login"]
    linkedin.login(ctx(COOKIES))
    assert saved == [("linkedin", {"agent": "Browser", "cookies": COOKIES, "where": {"timezone": "UTC"}})] and len(s.reads) == 1


@pytest.fixture
def run(conn, monkeypatch):
    settings.save({"linkedin_send": True})
    monkeypatch.setattr(cli.db, "today", lambda: D)
    waits = []
    monkeypatch.setattr(cli.time, "sleep", waits.append)
    fn = lambda *a: cli._linkedin(cli.parser().parse_args(["linkedin", *a]))
    fn.waits = waits
    return fn


def approved(conn, company="Acme", name="Ann Lee", url=LINK):
    conn.execute("INSERT OR IGNORE INTO postings (id, dedup_key, company, title, status, fit) VALUES ('g:1','g:1','Acme','ML Intern','applied',80)")
    m = o.queue(conn, o.add_contact(conn, company, name, "Engineer", "alum", linkedin_url=url), "g:1", "linkedin_invite", D)
    o.approve(conn, [m], D)
    return m, lambda: conn.execute("SELECT status FROM messages").fetchone()[0]


@pytest.mark.parametrize("k, status", [({}, "sent"), ({"fail": 429}, "queued"), ({"fail": 422}, "dropped"), ({"restricted": True}, "queued"), ({"fail": 500}, "sending"), ({"keeps": False}, "sending"),
                                       ({"fail_read": ("memberIdentity", {"included": [{}]})}, "dropped"), ({"fail_read": ("/me", 401)}, "approved")])
def test_send_records_what_is_known(site, run, conn, k, status):
    m, now = approved(conn)
    site(**k)
    try:
        assert run("send", str(m))["sent"] is (status == "sent")
    except (ValueError, RuntimeError):
        assert status in ("sending", "approved")
    assert now() == status


def test_check_looks_at_every_open_invite(site, run, conn, monkeypatch):
    for n in range(15):
        o.add_contact(conn, f"C{n}", f"Ann Lee {n}", "Engineer", "alum", linkedin_url=f"https://www.linkedin.com/in/ann-lee-{n}")
    conn.execute("UPDATE contacts SET invite_status='sent'")
    conn.commit()
    site()
    monkeypatch.setattr(linkedin, "is_connected", lambda url, name: name == "Ann Lee 0")  # the oldest one
    assert [c["name"] for c in run("check")["accepted"]] == ["Ann Lee 0"]


def test_check_reports_those_found_before_linkedin_refused(site, run, conn):
    for n, name in enumerate(["Old Ray", "Ann Lee"]):
        o.add_contact(conn, f"C{n}", name, "Engineer", "alum", linkedin_url=LINK if n else "https://www.linkedin.com/in/old-ray")
    conn.execute("UPDATE contacts SET invite_status='sent'")
    conn.execute("INSERT INTO messages (contact_id, posting_id, channel, kind, status) VALUES (2, 'g:1', 'linkedin_invite', 'initial', 'sent')")
    conn.commit()
    site(state="connected", fail_read=("old-ray", 429))
    out = run("check")
    assert [(c["name"], c["contact_id"], c["posting_id"]) for c in out["accepted"]] == [("Ann Lee", 2, "g:1")] and "429" in out["error"]
    assert [r[0] for r in conn.execute("SELECT invite_status FROM contacts ORDER BY id")] == ["sent", "accepted"]


def test_a_minute_passes_between_two_and_an_email_is_not_touched(site, run, conn):
    site()
    first, _ = approved(conn)
    second, _ = approved(conn, "Other", "Bob Ray", LINK.replace("ann-lee", "bob-ray"))
    run("send", str(first))
    assert run.waits == []
    run("send", str(second))
    assert len(run.waits) == 1 and 55 < run.waits[0] <= 60
    c = o.add_contact(conn, "Third", "Cy Dow", "Engineer", "alum", email="cy@third.example", email_source="published")
    mail = o.queue(conn, c, "g:1", "email", D, body="Short note.", subject="Hi")
    with pytest.raises(ValueError, match="no LinkedIn message"):
        run("send", str(mail))
    assert conn.execute("SELECT status FROM messages WHERE id=?", (mail,)).fetchone()[0] == "queued"


def test_nothing_happens_while_it_is_turned_off(site, conn):
    s = site()
    settings.save({"linkedin_send": False})  # the user's own choice; the default is on
    for action in ("login", "check", "send"):
        with pytest.raises(ValueError, match="turned off"):
            cli._linkedin(cli.parser().parse_args(["linkedin", action, "1"]))
    assert s.reads == s.posts == []
