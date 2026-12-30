"""LinkedIn invites and messages, off unless the user turned them on. LinkedIn offers no official way to do this: these are the
calls its own site makes, with the session copied from the tool's browser window. Its terms forbid it and the account can be restricted.

Only messages the user approved are sent, one at a time. The calls were recorded in December 2026. When LinkedIn answers 500 to every
read, it has retired a query id: record the calls of its site again and replace the ids below."""
import base64
import functools
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from urllib.parse import quote, unquote

from autoapply import keys, window
from autoapply.http import NoRedirect

ITEM = "linkedin"  # in the system's password store: this session opens the account just as the password does
SITE = "https://www.linkedin.com"
API = SITE + "/voyager/api/"
PERSON = "graphql?includeWebMetadata=true&variables=(memberIdentity:{})&queryId=voyagerIdentityDashProfiles.273a499c117721535e6da078bee17e9c"
RELATION = "graphql?includeWebMetadata=true&variables=(profileId:{})&queryId=voyagerIdentityDashProfiles.4be600f2992df8cd036dba7aef973bab"
INVITE = ("voyagerRelationshipsDashMemberRelationships?action=verifyQuotaAndCreateV2"
          "&decorationId=com.linkedin.voyager.dash.deco.relationships.InvitationCreationResultWithInvitee-3")
MESSAGE = "voyagerMessagingDashMessengerMessages?action=createMessage"
VERSION = "1.13.49047"  # of LinkedIn's own web client when the calls were recorded
WHERE = """() => ({timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, timezoneOffset: -new Date().getTimezoneOffset() / 60,
  displayDensity: devicePixelRatio, displayWidth: Math.round(screen.width * devicePixelRatio), displayHeight: Math.round(screen.height * devicePixelRatio)})"""
NOBODY = "no profile with this name at the contact's link"


class NotSent(ValueError):
    """Nothing changed at LinkedIn; the text says why."""


_open = urllib.request.build_opener(NoRedirect).open  # a redirect means "sign in" or "prove it is you", so it is the answer


def _call(path, body=None, headers=None):
    """One request, never repeated. NotSent when it was a read or LinkedIn turned it down; RuntimeError when a write may have gone out."""
    kept = keys.get(ITEM)
    if not kept:
        raise NotSent("not signed in")
    s = json.loads(kept)
    req = urllib.request.Request(API + path, None if body is None else json.dumps(body).encode(), {
        "User-Agent": s["agent"], "Cookie": "; ".join(f"{k}={v}" for k, v in s["cookies"].items()),
        "csrf-token": s["cookies"]["JSESSIONID"].strip('"'), "accept": "application/vnd.linkedin.normalized+json+2.1",
        "x-restli-protocol-version": "2.0.0", "x-li-lang": "en_US",
        "x-li-track": json.dumps({"clientVersion": VERSION, "mpVersion": VERSION, "osName": "web", "deviceFormFactor": "DESKTOP", "mpName": "voyager-web", **s["where"]}),
        "x-li-page-instance": "urn:li:page:d_flagship3_profile_view_base;" + base64.b64encode(os.urandom(16)).decode(),
        **({} if body is None else {"origin": SITE, "referer": SITE + "/preload/?_bprMode=vanilla"}), **(headers or {})})
    try:
        with _open(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        turned_down = e.code < 500 or e.code == 999
        why = "not signed in" if e.code < 400 or e.code == 401 else f"LinkedIn answered {e.code} {e.read(200).decode(errors='replace')}".strip()
    except Exception as e:  # only the type: the text of some errors quotes the headers, and so the session
        turned_down, why = False, f"LinkedIn did not answer ({type(e).__name__})"
    if body is None or turned_down:
        raise NotSent(why)
    raise RuntimeError(f"{why}; check by hand whether it went out")


def _reading(fn):
    """Reading changes nothing, so an answer that no longer fits this code is NotSent too, never "may have gone out"."""
    @functools.wraps(fn)
    def run(*a):
        try:
            return fn(*a)
        except NotSent:
            raise
        except Exception as e:
            raise NotSent(f"LinkedIn's answer has changed ({type(e).__name__} in {fn.__name__})") from None
    return run


def login(ctx):
    """Copy the session from the tool's window, where the user signs in by hand. Needed again only when LinkedIn ends it."""
    cookies = {c["name"]: c["value"] for c in ctx.cookies(API)}
    page = next((p for p in ctx.pages if p.url.startswith(SITE)), None) or ctx.new_page()
    if not {"li_at", "JSESSIONID"} <= cookies.keys():
        page.goto(SITE + "/login")
        page.bring_to_front()
        raise NotSent("sign in to LinkedIn in the window that opened, then run this again")
    keys.save(ITEM, json.dumps({"agent": window.user_agent(), "cookies": cookies, "where": page.evaluate(WHERE)}))
    signed_in()


@_reading
def signed_in():
    """The user's own profile urn."""
    return next(x["dashEntityUrn"] for x in _call("me")["included"] if "dashEntityUrn" in x)


def _words(name):
    return re.findall(r"\w+", name.casefold())


def same_person(shown, wanted):
    """Every word of the contact's name is in the name on the page."""
    return bool(_words(wanted)) and set(_words(wanted)) <= set(_words(shown))


@_reading
def _person(url, name):
    """The profile at this link, or None when there is none or it carries another name."""
    slug = unquote(url.rstrip("/").rsplit("/", 1)[1])
    answer = _call(PERSON.format(quote(slug, safe="")))
    found = answer["data"]["data"]["identityDashProfilesByMemberIdentity"]
    if not found or not found["*elements"]:
        return None
    who = next(x for x in answer["included"] if x.get("entityUrn") == found["*elements"][0])
    return who if same_person(f"{who['firstName']} {who['lastName']}", name) else None


@_reading
def _relation(urn):
    """"connected", "none", or the open invite between them: "SENT" by the user or "RECEIVED"."""
    seen = _call(RELATION.format(quote(urn, safe="")))["included"]
    state = next(x["memberRelationship"] for x in seen if "memberRelationship" in x)
    if state.get("*connection"):
        return "connected"
    open_invite = state["noConnection"]["invitation"].get("*invitation")
    return next(x["invitationType"] for x in seen if x.get("entityUrn") == open_invite) if open_invite else "none"


@_reading
def _restricted():
    return _call("voyagerGrowthIWERestriction")["data"]["iweRestricted"]


def is_connected(url, name):
    who = _person(url, name)
    return who is not None and _relation(who["entityUrn"]) == "connected"


def invite(url, name):
    """Returns None when the invite went out, else why not. Raises when it cannot tell, which leaves the message unconfirmed."""
    try:
        who = _person(url, name)
        if who is None:
            return NOBODY
        state = _relation(who["entityUrn"])
        if state != "none":
            return f"not open to an invite ({state})"
        if who.get("emailRequired"):
            return "this person takes invites only from people who know their email address"
        if _restricted():
            return "LinkedIn restricts invites from this account"
        made = _call(INVITE, {"invitee": {"inviteeUnion": {"memberProfile": who["entityUrn"]}}}, {
            "content-type": "application/json; charset=UTF-8", "x-li-deco-include-micro-schema": "true",
            "x-li-pem-metadata": "Voyager - Profile Actions=topcard-primary-connect-action-click,Voyager - Invitations - Actions=invite-send"})
    except NotSent as e:
        return str(e)
    if not ((made.get("data") or {}).get("value") or {}).get("invitationUrn"):
        raise RuntimeError("LinkedIn did not confirm the invite; check by hand whether it went out")
    return None


def message(url, name, text):
    """Returns None when the message went out, else why not. Raises when it cannot tell."""
    try:
        me, who = signed_in(), _person(url, name)
        if who is None:
            return NOBODY
        if _relation(who["entityUrn"]) != "connected":
            return "not connected"
        sent = _call(MESSAGE, {
            "message": {"body": {"attributes": [], "text": text}, "originToken": str(uuid.uuid4()), "renderContentUnions": []},
            "mailboxUrn": me, "trackingId": os.urandom(16).decode("latin-1"), "dedupeByClientGeneratedToken": False,
            "hostRecipientUrns": [who["entityUrn"]]}, {"accept": "application/json", "content-type": "text/plain;charset=UTF-8"})
    except NotSent as e:
        return str(e)
    if not (sent.get("value") or {}).get("deliveredAt"):
        raise RuntimeError("LinkedIn did not confirm the message; check by hand whether it went out")
    return None


def accepted(conn):
    """Which invites were accepted since the last look."""
    out = []  # shortcut: two reads a person, fine for a few dozen; past that, read LinkedIn's list of new connections instead
    for c in conn.execute("SELECT id AS contact_id, name, company, linkedin_url, (SELECT posting_id FROM messages WHERE contact_id=contacts.id AND channel='linkedin_invite' AND status='sent') AS posting_id"
                          " FROM contacts WHERE invite_status='sent' AND replied=0 AND linkedin_url IS NOT NULL ORDER BY id DESC").fetchall():
        time.sleep(2)
        try:
            if not is_connected(c["linkedin_url"], c["name"]):
                continue
        except NotSent as e:  # the ones already found are not looked up again, so they must be reported now
            return {"accepted": out, "error": str(e)}
        conn.execute("UPDATE contacts SET invite_status='accepted' WHERE id=?", (c["contact_id"],))
        conn.commit()
        out.append(dict(c))
    return {"accepted": out}
