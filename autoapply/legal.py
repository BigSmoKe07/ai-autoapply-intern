"""Legal questions on forms: the right to work, sponsorship, citizenship, export control, clearance, age, checks, contracts, relatives.

One word turns such a question around ("authorized to work without sponsorship", "for any employer"), and a wrong answer is a
false statement by the user. So this file knows only the plain wordings, answers them from what the user saved at setup, and
gives nothing for any other wording: that question is the user's. No AI answers these, see answers.protected()."""
import re

from autoapply import filters

_RESIDENT = r"permanent residen|green card"
_CHECK = r"background (?:check|screen|investigat)|drug[- ](?:test|screen)"
_BANNED = r"cuba|north korea|syria"
_BOUND = r"non-? ?compet|not to compete|non-? ?solicit|restrictive covenant|(?:agreement|contract|obligation)s?\b.{0,80}(?:restrict|limit|prevent|prohibit|interfer|conflict)"
_KIN = r"\b(?:any|a|your) relatives?\b|\brelatives\b|family members?|related to (?:any\w*|an?|someone)\b.{0,60}(?:employ|work|officer|director|staff)"
_AGE = r"(?:least|over|above|are you|age of|older than) (?:18|eighteen)\b|\b(?:18|eighteen)\+? ?(?:years|or (?:older|over|above)|and (?:older|over|above))|working age"
_STATUS = rf"citizen|{_RESIDENT}|\bus (?:persons?|nationals?)\b|protected (?:individual|person)|refugee|asyl"
_SPONSOR = (r"(?:requir|need)\w*\b.{0,100}(?:sponsor|\bvisas?\b|immigration)|sponsor\w*\b.{0,80}(?:requir|need)|to sponsor you"
            r"|(?:file|submit).{0,60}(?:petition|application).{0,80}(?:immigration|visa)")
_ALONE = r"\b(?:work|employ)\w*\b.{0,80}\bwithout\b.{0,80}(?:sponsor|visa)|\bwithout\b.{0,80}(?:sponsor|visa).{0,80}\b(?:work|employ)"
_WORK = (r"(?:authori[sz]\w*|eligib\w*|permitted|permission|allowed|legally able|\bright) (?:\w+ ){0,5}(?:to|for)\b.{0,30}\b(?:work|employ)"
         r"|\bwork(?:ing)? (?:permit|authori[sz]|eligib|rights?\b)|employment (?:authori[sz]|eligib)")
ABOUT = re.compile("|".join((
    r"sponsor|\bvisas?\b|immigra|\bh-?1-?b\b|\b[fj]-?1\b|\bcpt\b|\bopt\b(?! (?:in|out))|\bead\b|nationality|foreign national|clearance|export[- ](?:control|admin|licen|compl|regul|law|rule)|\bitar\b",
    r"convict|felon|criminal|misdemean|\barrest|\bcrimes?\b|probation|bankrupt|(?:been|were you) (?:terminated|discharged|dismissed|fired|debarred|suspended)",
    rf"(?:citizen|national|resident|located|reside|countr).*(?:{_BANNED})|(?:{_BANNED}).*(?:citizen|national|resident|located)", _CHECK, _BOUND, _KIN, _AGE, _STATUS, _WORK)))

# asks for more than yes or no, or asks two things
_OPEN = re.compile(r"^(?:if|which|what|when|why|how|who|where|please|select|list|describe|explain|specify|indicate|provide|enter)\b"
                   r"|\b(?:which|what) (?:of|type|kind|visa|status|is|are|country|one)\b|\bhow (?:many|long|much)\b|\band (?:are|do|can|have) you\b"
                   r"|(?<!willing )\band (?:are |be |also )*(?:able|willing|available|enrolled|comfortable|at least|over)\b|(?<!eligible )(?<!authorized )(?<!authorised )\band (?:legally )?(?:authori[sz]ed|eligible)\b")
# turns the question around, or has the user vouch for something
_TURN = re.compile(r"\b(?:not|cannot|unable|never|neither|nor|except|unless|other than|outside|foreign|ever|previously|in the past|understand|acknowledge|confirm|certify|attest)\b|n't\b")
_NO = re.compile(r"\b(?:no|not|without|never|cannot)\b|n't\b")
_MEET = re.compile(r"\b(?:meet|satisfy|fulfil)")
_HIRED = re.compile(r"^(?:if|when) (?:you are |you're )?(?:hired|offered|selected|employed)\b[^,]*, ?")
_STUDENT = re.compile(r"\b(?:f-?1|cpt|opt)\b(?! (?:in|out)\b)")
STATUS = {"US citizen": r"\bcitizens?(?:hip)?\b", "Green card holder": _RESIDENT, "Refugee": "refugee", "Asylee": "asyl", "None of these": r"^none\b|\bnone of (?:the|these)\b"}


def norm(label):
    t = label.replace("’", "'").lower()
    t = re.sub(r"\bu\.\s?s\.\s?(a\.?)?", "us ", t)
    return re.sub(r"\s+", " ", re.sub(r"[*✱?:]+|\(optional\)|\(required\)", " ", t)).strip()


def _sentences(label):
    t = re.sub(r"\bU\.\s?S\.(?:\s?A\.)?", "US", " ".join(re.sub(r"[*✱]+|\((?:optional|required)\)", " ", label).split()))
    t = re.sub(r"\b(e\.?\s?g|i\.?\s?e|etc|inc|corp|ltd|co|st|vs)\.", r"\1", t, flags=re.I)
    return [s for s in re.split(r"(?<=[.?!])[\"')\]]*\s+(?=[\"'(\[]?[A-Z])", t)]


def _asked(label):
    """The sentences that ask something, without the text around them. The whole label when it has no question mark."""
    return [norm(s) for s in _sentences(label) if re.search(r"\?[\"')\]]*$", s)] or [norm(label)]


def about(label):
    return any(ABOUT.search(q) or _MEET.search(q) and ABOUT.search(norm(label)) for q in _asked(label))


# Each of these gets one plainly worded question and returns (question id, "Yes" or "No"), or None to leave it to the user.

def _work(t, a, label, job):
    t = re.sub(r"\((?:for example|such as|e\.?g|i\.?e|including)\b[^)]*\)", "", t)
    if re.search(r"\b(?:each|every|both)\b|enrolled|pursuing|student|graduat|hours|permit\b|status|temporar|expir|h-?1-?b|\bcpt\b|\bopt\b|\b[fj]-?1\b|\bead\b", t):
        return None
    anyone = re.search(r"\b(?:any|all) (?:\w+ ){0,2}employers?\b|unrestrict|without (?:\w+ ){0,2}(?:restrict|limit)", t)
    free = re.search(r"without\b.{0,80}(?:sponsor|visa)", t)
    if not free and re.search(r"sponsor|visa|\brequir", t) or not anyone and re.search("restrict|limit", t) or "without" in t and not (free or anyone) or re.match(r"(?:is|does|has|was) ", t):
        return None
    later = re.search(r"future|time limit|permanent|indefinite|(?:entire|full|whole) (?:duration|length|term|period)|duration of|throughout|continu", t)
    for s in _sentences(label):  # small print narrows the question: "must be authorized permanently", "not with an F-1"
        s = norm(s) if "?" not in s else ""
        later = later or re.search(r"permanent|without\b.{0,80}(?:sponsor|visa)", s) or _STUDENT.search(s) and _NO.search(s)
    need = ["work_now", *["work_any"] * bool(anyone), *["work_without"] * bool(free or later)]
    if all(a.get(k) == "Yes" for k in need):
        return need[-1], "Yes"
    if a.get("work_now") == "No" and not re.search(r"proof|document|verif|evidence", t):
        return "work_now", "No"
    if anyone and a.get("work_any") == "No":
        return "work_any", "No"
    # "without sponsorship" alone may mean today, and the saved No is about the future too
    return ("work_without", "No") if free and "future" in t and a.get("work_without") == "No" else None


def _sponsor(t, a, label, job):
    if re.search(r"without|citizen|visa (?:that|which)|another employer|relocat|travel|\bare you\b.{0,40}(?:authori|eligib|permit|legal)", t):
        return None
    # a form that calls a student's own work permission a kind of sponsorship
    named = any(_STUDENT.search(norm(s)) and not _NO.search(norm(s)) for s in _sentences(label))
    if named and a.get("sponsor_named") == "Yes":
        return "sponsor_named", "Yes"
    if a.get("sponsor") == "No" and (not named or a.get("sponsor_named") == "No"):
        return "sponsor", "No"
    # "do you need it now?" differs from "ever"
    return ("sponsor", "Yes") if a.get("sponsor") == "Yes" and re.search(r"future|at any (?:time|point)|someday|eventually", t) else None


def _status(t, a, label, job):
    every = lambda x: re.search("citizen", x) and re.search(_RESIDENT, x) and re.search("refugee|asyl|protected", x)
    if re.search(r"\bdual\b|\bother\b|another|\bany\b.*countr|proof|\brequires?\b|licen[sc]e|\btax|non-us|authori|visa|sponsor|otherwise", t) or not re.search(r"\b(?:are|do) you\b|\bi am\b|^us person", t):
        return None
    if re.search(r"\bus persons?\b", t) or every(t):  # export control: citizen, national, green card holder, refugee or asylee
        value = a.get("us_person")
        return ("us_person", value) if value == "Yes" or value and not re.search("obtain|eligib", t) else None
    said = {k for k, p in STATUS.items() if k != "None of these" and re.search(p, t)}
    if not a.get("citizenship") or not said or not re.match(r"(?:are|do) you\b", t) or re.search("obtain|eligib|protected", t) or "US citizen" in said and not re.search(r"\b(?:us|united states|american)\b", t):
        return None
    return "citizenship", "Yes" if a["citizenship"] in said else "No"


def _criteria(t, a, label, job):
    """"You must be a citizen, green card holder, refugee or asylee. Do you meet these criteria?" """
    text = norm(label)
    plain = re.search("citizen", text) and re.search(_RESIDENT, text) and re.search("refugee|asyl|protected", text) and not _TURN.search(text)
    return ("us_person", "Yes") if plain and a.get("us_person") == "Yes" else None


def _sanctioned(t, a, label, job):
    more = r"russia|belarus|china|hong kong|maca[uo]|venezuela|myanmar|burma|afghan|iraq|leban|libya|somalia|sudan|yemen|zimbabwe|eritrea|nicaragua|vietnam|cyprus|haiti|congo|central african"
    return ("sanctioned", a["sanctioned"]) if a.get("sanctioned") and re.search("citizen|national|resident|located|reside", t) and not re.search(more, t) else None


def _clearance(t, a, label, job):
    if not a.get("clearance") or not re.search(r"\b(?:have|hold|possess)\b", t) or re.search(r"obtain|abilit|\bable\b|eligib|willing|held|inactive|level|type|maintain|requir|trust|interim|sponsor", t):
        return None
    return None if a["clearance"] == "Yes" and re.search(r"secret|\bsci\b|\bts\b|\b[ql]\b|poly", t) else ("clearance", a["clearance"])


def _adult(t, a, label, job):
    if re.search(r"under|younger|below|between|less than|minor|\b21\b", t) or a.get("adult") == "No" and re.search("working age|permit|parent|guardian", t):
        return None
    return ("adult", a["adult"]) if a.get("adult") else None


def _checks(t, a, label, job):
    """A background check, a drug test, or both in one question."""
    if not re.search(r"willing|agree|consent|submit|undergo|authori[sz]e|comfortable|open to", t) or re.search(r"convict|fail|crime|felon|concern|object|issue|reveal|show|prevent|result|\bpass|clear|refus|positive", t):
        return None
    ids = [i for i in ("background_check", "drug_test") if i.split("_")[0] in t]
    values = [a.get(i) for i in ids] + [None] * bool(re.search("credit|finger|poly|medical|physical|motor|driving", t))
    return (ids[0], "No") if "No" in values else (ids[0], "Yes") if all(values) else None


def _contract(t, a, label, job):
    if not a.get("noncompete") or not re.search(r"subject to|bound|party to|\bhave\b|\bunder\b|\bon an?\b|signed|entered|limited|prohibited", t) or re.search(r"willing|would you|will you|\bsign\b|free (?:of|from)|comfortable|agree to", t):
        return None
    # a promise of secrecy is signed in most jobs and limits nobody's next one, unless the question says "that could restrict"
    if re.search(r"confidential|disclos|invention|intellectual", t) and not re.search(r"\b(?:that|which) (?:could |would |might |may |will )?(?:restrict|limit|prevent|prohibit|interfer|affect|impact)|limited in", t):
        return None
    return "noncompete", a["noncompete"]


def _relatives(t, a, label, job):
    names = [x.strip().casefold() for x in (a.get("relatives") or "").split(",") if x.strip()]
    if not names or not job or not re.search("work|employ", t) or re.search(r"government|official|politic|competitor|vendor|client|customer|supplier|military|veteran|refer", t):
        return None
    if job["company"].casefold() in names:
        return "relatives", "Yes"
    return None if re.search(r"friend|acquaint|know any", t) else ("relatives", "No")


_KNOWN = [(re.compile(p), reply) for p, reply in ((_CHECK, _checks), (_BANNED, _sanctioned), ("clearance", _clearance), (_BOUND, _contract), (_KIN, _relatives), (_AGE, _adult),
                                                  (_ALONE, _work), (_SPONSOR, _sponsor), (_STATUS, _status), (_WORK, _work), (_MEET, _criteria))]


def _one(t, a, label, job):
    t = _HIRED.sub("", t).replace("not to compete", "noncompete")
    if len(t) > 400 or _OPEN.search(t) or _TURN.search(t):
        return None
    reply = next((reply for p, reply in _KNOWN if p.search(t)), None)
    return reply and reply(t, a, label, job)


def _listed(options, a):
    """The one option that names the user's own status, in a list such as citizen, green card holder, refugee, none of these."""
    mine, low = STATUS.get(a.get("citizenship") or ""), [norm(o) for o in options]
    if not mine or not any(re.search(r"\b(?:us|united states|american)\b", o) and re.search(STATUS["US citizen"], o) for o in low) or any(re.match(r"(?:yes|no|n/a)\b", o) for o in low):
        return None
    hits = [o for o, t in zip(options, low, strict=True) if re.search(mine, t) and not re.search(r"\bnon\b|\bnot\b|\bother\b|another|foreign|dual|pending", t)]
    return hits[0] if len(hits) == 1 else None


# "What is your country of citizenship?", "List the countries of which you are a citizen or permanent resident, and since when"
_OF = re.compile(r"\bcountr(?:y|ies) of citizenship\b|\bcountr(?:y|ies) (?:of which |in which |where )?(?:are |do )?you\b.{0,30}\bcitizen")
_NOT_OF = re.compile(r"^(?:are|is|do|did|have)\b|\bif\b|\bother\b|another|additional|second|former|previous|\bpast\b|birth|\bdual\b|sponsor|\bvisa|passport|authori|proof|\d\)?$")


def answer(label, options, a, st, job=None):
    """(question id, value) when what the user saved settles this question, else None. For a list, value is the option itself."""
    whole = norm(label)
    hit = not whole.startswith("if ") and _listed(options, a)
    if hit:
        return "citizenship", hit
    if a.get("citizen_of") and _OF.search(whole) and not _NOT_OF.search(whole):
        named = [o for o in options if re.search(rf"(?<!\w){re.escape(norm(o))}(?!\w)", norm(a["citizen_of"]))]
        return ("citizen_of", named[0] if options else a["citizen_of"]) if len(named) == 1 or not options else None
    got = {_one(q, a, label, job) for q in _asked(label)}
    if None in got or len({value for _, value in got}) != 1:  # two questions in one label need the same answer
        return None
    i, value = min(got)
    if i in ("work_now", "work_any", "work_without", "sponsor", "sponsor_named"):  # saved for one country only
        home = filters.country(st["where"])
        if (filters.outside(label, home) or job and filters.elsewhere(job.get("location") or "", home)
                or re.search(r"\byou (?:currently |presently |now )?(?:reside|live)\b", whole) and filters.country(a.get("country") or home) != home):
            return None
    return i, value


def backed(option, a):
    """A longer option says more than yes or no ("Yes, for any employer"). Each part it adds must be a saved answer too."""
    t = re.sub(r"^(?:yes|no)\b\W*", "", re.sub(r"\(?\be\.?g\b.*", "", norm(option)))
    if re.search("sponsor|visa", t) and a.get("sponsor") != ("No" if _NO.search(t) else "Yes"):
        return False
    if re.search(r"any (?:\w+ )?employer|restrict", t) and a.get("work_any") != ("No" if re.search(r"\b(?:not|cannot)\b|n't\b", t) else "Yes"):
        return False
    if re.search(rf"citizen|{_RESIDENT}", t):
        return bool(re.search(STATUS.get(a.get("citizenship") or "", "(?!)"), t))
    return not re.search(r"\b(?:cpt|opt|[fj]-?1|h-?1-?b|ead|tn)\b|temporar|expir|refugee|asyl", t)
