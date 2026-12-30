"""The answers given once at setup, and the rules that recognise the same question on any form.

Everything here is plain code: no AI reads or guesses these. A question that is not clearly one of the known ones,
or whose options do not clearly hold the answer, is left open for the AI or the user."""
import re
from datetime import date

from autoapply import filters, legal, paths
from autoapply.legal import norm

DECLINE = "Decline to answer"
SIGNED = ("date", "today's date", "date signed")  # the day of a signature
MONTHS = "January February March April May June July August September October November December".split()
LEVELS = {  # the wordings forms use for a degree level
    "associate": ("Associate", "Associate's Degree", "Associates"),
    "bachelor": ("Bachelor's Degree", "Bachelor's", "Bachelors", "Bachelor", "Bachelor of Science", "BS", "B.S.", "BS/BA", "Undergraduate"),
    "master": ("Master's Degree", "Master's", "Masters", "Master", "Master of Science", "MS", "M.S.", "MS/MA", "Graduate"),
    "phd": ("Doctor of Philosophy (Ph.D.)", "Doctorate", "Doctoral", "PhD", "Ph.D.", "Doctor of Philosophy"),
    "school": ("High School", "High School Diploma", "High School or equivalent", "GED")}
SAME = {  # other wordings of a fixed choice
    "Male": ("Man",), "Female": ("Woman",), "Non-binary": ("Nonbinary", "Non binary"), "Heterosexual": ("Straight", "Heterosexual or straight", "Straight/Heterosexual"),
    "Gay or lesbian": ("Gay/Lesbian", "Gay", "Lesbian", "Homosexual"), "Bisexual": ("Bi",),
    "Two or more races": ("Two or More", "Multiracial"), "Black or African American": ("Black", "African American"),
    "American Indian or Alaska Native": ("American Indian", "Native American"), "Native Hawaiian or Other Pacific Islander": ("Native Hawaiian", "Pacific Islander"),
    "He/him": ("He/Him/His", "He / Him"), "She/her": ("She/Her/Hers", "She / Her"), "They/them": ("They/Them/Theirs", "They / Them")}
_DECLINED = re.compile(r"decline|prefer not|rather not|(don'?t|do not) (wish|want)|not (to )?(say|answer|disclose|specify)|choose not|no answer|undisclosed", re.I)
_VET_NO = re.compile(r"^no\b|(am|was) not a|not a (protected )?veteran|never served", re.I)
_VET_YES = re.compile(r"^yes\b|identify as one or more|^i am a|^i'm a", re.I)
_HERE = re.compile(r"\b(for|with|by) us\b|\bour (company|organi[sz]ation|team)\b|\bthis (company|organi[sz]ation|employer)\b|\b(employee|intern) (of|at) (the|this|our) company\b|\bworked here\b")
_PERSONAL = re.compile(r"\brace\b(?! condition)|racial|ethnic|gender|\bsex\b|sexual|lgbt|queer|disabilit|disabled|veteran|armed forces|military|hispanic|latin[oax]\b|pronouns?\b|religio|marital|pregnan"
                       r"|date of birth|birth ?(?:date|day)|\bdob\b|social security|\bssn\b|passport|driver'?s? licen|vaccin")
_PERSONAL_OPTION = re.compile(r"^(?:male|female|man|woman|white|asian|hispanic|black or african)\b|protected veteran|have a disability")
_AGREE = re.compile(r"agree|consent|acknowledg|certif|confirm|privacy|terms|accurate|have read|understand|attest|accept", re.I)  # on a single box
_VOUCH = re.compile(r"\b(?:i|you|we) (?:hereby |do |also )?(?:agree|consent|acknowledge|certify|confirm|understand|attest|accept|authori[sz]e)\b|\bhave read\b|acknowledg"
                    r"|\bby (?:checking|clicking|submitting|signing|selecting|typing)\b|privacy (?:policy|notice|statement)|terms (?:and conditions|of (?:use|service))", re.I)

# Asks for more than a known answer: "If yes, which visa?"
_DETAIL = re.compile(r"^if\b|if (yes|so|you (answered|selected|chose))|(please|kindly) (explain|describe|elaborate|specify(?! the gpa)|provide (more|additional|details))|(which|what) (type|kind) of (visa|sponsor)")
# a text box that asks this wants words, never a bare Yes
_OPEN = re.compile(r"\b(?:what|when|which|where|why|how)\b|\b(?:please|kindly) (?:include|list|provide|describe|share|enter|give|tell|explain|specify|state)\b")
_DATE = re.compile(r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May(?! (?:we|you|I|be|the|this|not)\b)|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b"
                   r"\.?(?: (\d{1,2})(?:st|nd|rd|th)?\b)?|\b(\d{1,2})/(\d{1,2})\b")
_NOT_HEARD = re.compile(r"universit|college|(?<!non-)campus|school|handshake|alumni|career (?:fair|cent)", re.I)  # no job comes from there
_CHOICES = ("radio", "select", "buttons", "checkbox", "listbox", "combobox", "prompt", "select2")

_OWN_COST = (r"relocat.*(own (expense|cost)|without (relocation )?assistance)|(own (expense|cost)|without (relocation )?assistance).*relocat|\b(not|no|without)\b[^.?]*relocation (assistance|support|stipend|package)"
             r"|relocation (assistance|support|stipend|package)[^.?]*\bnot\b|relocate (independently|on your own|yourself)|own housing")
# First match wins, so the narrow ones come first. (question id, the label holds this, but not this). Legal questions are in legal.py.
RULES = [(i, re.compile(a), re.compile(b) if b else None) for i, a, b in (
    ("sms", r"\bsms\b|text messag|whatsapp", None),
    ("marketing", r"talent (community|network|pool)|newsletter|marketing (email|commun)|job alerts|(future|other) (job )?(opportunities|openings).*(contact|email|notif|consider)", None),
    ("phone_type", r"phone (device )?type|type of phone|device type", None),
    ("", r"emergency contact|\breferences?\b|relationship to you|\b(supervisor|manager|professor|parent|guardian|recommender|referrer)('?s)? (full )?(name|e-?mail|phone|title|address|contact)", None),
    ("", r"phone extension|extension$|country (phone )?code|alternat\w+ (e-?mail|phone)|secondary (e-?mail|phone)|address line ?[23]", None),
    ("worked_here", r"(previously|ever|currently|formerly|past).{0,45}\b(work(ed)? (at|for|with|in)|been employed|employed (at|by|with)|an? employee)|\b(work(ed)?|employed) .{0,60}(before|previously|in the past)\b|former (employee|intern)|^have you (worked|interned|been employed) (at|for|with|by)\b",
     r"visa|sponsor|authori|relevant|experience|interview|competitor|government|\bappl(y|ied)\b|\bknow\b|other than|another"),
    ("transport", r"reliable (means of )?transport", None),
    ("travel", r"(willing|able|open|comfortable).{0,12} travel", None),
    ("place_time", r"(on-?\s?site|in[- ]person|in (the|our|an) .{0,40}office|in office|office).*(duration|entire|full summer|weeks)|(duration|entire).*(on-?\s?site|in[- ]person|office)", r"which|select|preferred|preference"),
    ("onsite", r"on-?\s?site|in[- ]person|in[- ]office|(from|in|at) (the|our|an) .{0,40}office|office .{0,30}(days|x) ?(a|per|/)? ?week|(days|x) ?(a|per|/) ?week.{0,60}office|office (location|setting)|hybrid|commute|work location",
     r"which|select|prefer|remote or|describe|accommodat|have .{0,20}housing|commutable|commuting distance|\blocal to\b"),
    ("relocate_cost", _OWN_COST, None),
    ("relocate", r"relocat", r"which|select|please indicate|assistance\?"),
    ("full_term", r"(entire|full|whole|complete).{0,25}(duration|term|summer|internship|program)|(10|11|12|13|14|16)[- ]week", r"full[- ]time (position|role|job|offer|employment|opportunit)|graduat|previously|experience|completed"),
    ("convert", r"(full[- ]time|permanent).*(after|following|upon|within).*(intern|graduat)|return offer", None),
    ("hours", r"hours.{0,30}(per|a|each) week|hours.*week", None),
    ("returning", r"(return|returning|go(ing)? back|back) (to|at) (an? |your )?(\w+ ){0,5}(school|university|college|program|studies|degree)|continu\w+ your (studies|education|degree)", None),
    ("enrolled", r"(currently|presently|actively).{0,20}(enrolled|a student|pursuing|attending)", r"what|which|highest|list|graduat|master|ph\.?d|bachelor|major"),
    ("completed_level", r"highest.*(completed|received|attained|obtained|earned|achieved)", r"currently (enrolled|pursuing)|in progress"),
    ("level", r"(highest|level).*(education|degree|schooling)|degree (type|level)|(education|degree) level|^degree$|type of degree|(what|which|current) degree\b", r"\band major|major\b|field of study"),
    ("standing", r"class standing|year (in|of) (school|college|university|study)|academic (year|standing|level)|current year of", None),
    ("gpa_scale", r"(gpa|grade point).*scale|scale.*(gpa|grade point)", None),
    ("gpa", r"\bgpa\b|grade point average", None),
    ("degree_major", r"degree.*(\bmajor|field of study)|\bmajor.*degree", r"pursuing a degree in"),
    ("major", r"^(your )?(major|discipline|field of study|area of study|course of study|concentration)|(what|which) (is your )?(\w+ )?(major|field of study)|(major|field of study)$", r"^(are|is|do) |equivalent|\b(how|why)\b"),
    ("grad", r"(graduation|graduate|graduating|completion) ?(date|month|year)?|end date (month|year)", r"after (you )?graduat|post[- ]graduat|new grad|graduate (program|school|student|degree)|undergraduate|bachelor|class of"),
    ("school_start", r"^start date (month|year)$", None),
    ("school", r"^(your )?(current )?(school|university|college|institution)( name)?$|(what|which|name of).{0,20}(school|university|college)|select a (school|university)|university or college|college or university", r"degree|major|year|club|career fair|event|high school"),
    ("start_end", r"start( date)?( and | to | ?/ ?)(\w+ )?(end|finish)|(dates|availability).*(from|start).*(to|end)", None),
    ("start", r"(earliest|available|desired|potential|possible|anticipated|expected|preferred).{0,40}(start|begin|availab)|when (can|could|would|are) you.{0,30}(start|begin|available)|^start date$|available (to|for) start|availab\w+ (to start|date)|want to start", r"immediately|full[- ]time"),
    ("end", r"(latest|expected|available).{0,20}end date|^end date$|available until", None),
    ("salary", r"salary|compensation|pay (rate|expect|range)|(hourly|desired) (rate|pay)", r"^(are|is|do|does|can|will) "),
    ("interview_language", r"language.*(interview|coding (test|challenge|assessment))|(interview|coding (test|challenge)).*language", None),
    ("hear", r"how did you.{0,25}(hear|learn|find|discover|come across)|where did you.{0,20}(hear|learn|find|see)|heard? about (us|this|the)|^(referral |application |job )?source$", None),
    ("hispanic", r"hispanic|latin[oax]", r"\brace\b|racial|ethnicity\b.*select|black|white|asian"),
    ("race", r"\brace\b(?! condition)|racial|ethnic", None),
    ("lgbtq", r"lgbt|queer", None),
    ("transgender", r"transgender", None),
    ("orientation", r"sexual orientation|^(your )?orientation$", None),
    ("pronouns", r"pronouns?\b", None),
    ("gender", r"gender|\bsex\b", None),
    ("veteran", r"veteran|armed forces|military (service|status)", None),
    ("disability", r"disabilit", r"accommodat"),
    ("signature", r"signature|sign (here|below)|type (your )?(full )?(legal )?name", None),
    ("preferred_name", r"preferred (first )?name|nickname|name you go by|goes by", None),
    ("first_name", r"^(your |legal |full )*(first|given) name", None),
    ("last_name", r"^(your |legal |full )*(last|family) name|^surname", None),
    ("full_name", r"^(your |legal |candidate |applicant )*(full )?(legal )?name$|first and last name|^full (legal )?name", None),
    ("email", r"^(please )?(confirm |your |primary |personal |verify |re-?enter |provide )*(your )?e-?mail( address)?|email address", None),
    ("phone", r"^(please )?(provide )?(your |primary |mobile |cell |home |contact )*(phone|telephone|mobile|cell)( number)?|phone number", None),
    ("linkedin", r"linked ?in", r"how|where|source"),
    ("github", r"^(your )?git ?hub|git ?hub (url|link|profile|username)", r"portfolio|project|repositor|contribution"),
    ("website", r"^(your |personal |other )*(website|portfolio|web site|personal site)|portfolio (url|link|site|website)|personal (site|website|url)", r"provided your"),
    ("address", r"(full|complete) (\w+ )?address|\baddress\b.{0,40}\b(city|zip)\b|(what is|provide) your (\w+ ){0,3}address", r"e-?mail|web"),
    ("zip", r"\bzip\b|postal", None),
    ("street", r"^(your |home |mailing |street |current |permanent )*(address|street)( line ?1?)?( 1)?$|street address", None),
    ("city_state", r"^(current |your |home |candidate )*location( \(city\))?$|where are you (currently |presently )?(based|located|living)|current(ly)? (location|city and state|residence|reside)|city and state|city, state|where do you (currently )?(live|reside)|what is your (current )?location", r"^(do|are|will|is) |select\.\.\.|\bduring\b|will be"),
    ("current_company", r"^(your )?current (company|employer|organi[sz]ation)( name)?$", None),
    ("current_title", r"^(your )?current (job )?(title|position|role)$", None),
    ("city", r"^(current |your |home )*(city|town)\b|city (of residence|where you)", r"birth"),
    ("state", r"^(current |your |home )*(state|province|region)\b|state (of residence|where you)|(what|which) ((is|will be) your )?(state|province)\b", r"statement|birth|issu"),
    ("country", r"^(current |your |home )*country( of residence)?( ?/ ?region)?\b|country where you", r"authori|work|birth|origin|issu"),
)]


_STUDIES = [re.compile(p) for p in (r"\bgpa\b|grade point", r"\bmajor\b|(?:field|area|course) of study", r"\bgraduati(?:on|ng)", r"year (?:in|of) (?:school|college|university|study)|class standing")]


def rule(label):
    """The id of the known question this label asks, or None."""
    t = norm(re.sub(r" \(\d+\)$| \(?\bMM/(?:DD/)?YYYY\b\)?", "", label, flags=re.I))
    if not t or _DETAIL.search(t):
        return None
    i = next((i for i, a, b in RULES if a.search(t) and not (b and b.search(t))), None) or None
    # "your year in school, area of study and graduation date": one of them alone is no answer
    return None if i in ("standing", "grad", "major", "gpa") and sum(bool(p.search(t)) for p in _STUDIES) > 1 else i


def _consent(q):
    """Makes the user agree to something or vouch for it."""
    return bool((_AGREE if len(q["options"]) == 1 else _VOUCH).search(" ".join([q["key"], *q["options"]])))


_SECRET = re.compile(r"\bsocial (?:security|insurance)\b|\bssn\b|\bpassport\b|\blicen[cs]e n|\b(?:national|tax(?:payer)?|government) id|\bidentification number\b|\bidentity (?:card|number)\b"
                     r"|\bbank account\b|\baccount number\b|\brouting number\b|\biban\b|\bbirth ?(?:date|day)\b|\bdate of birth\b|\bdob\b")


def secret(question):
    """An ID number, a bank account or a birth date: the user types it, and it stays on the page."""
    return bool(_SECRET.search(norm(question)))


def shown(question, kind, value):
    """An answer as it may be written down or shown to an AI."""
    return "(only on the page)" if value and kind not in ("radio", "checkbox", "buttons") and secret(question) else value


def nameless(q):
    """A choice named by its own options, such as "YesNo": nobody knows what it asks."""
    bare = lambda s: re.sub(r"\W+", "", s).casefold()
    key, options = bare(re.sub(r" \(\d+\)$", "", q["key"])), [bare(o) for o in q["options"]]
    return (q["kind"] == "radio" or len(options) > 1) and key in ("".join(options), *options)


def protected(q, st, company=""):
    """A legal or personal question, a consent or a signature: only what the user saved may go in, never what an AI worked out."""
    text = norm(re.sub(re.escape(company), " ", q["key"], flags=re.I) if company else q["key"])  # "Why Visa?" is no visa question
    return bool(legal.ABOUT.search(text) or _PERSONAL.search(text) or any(legal.ABOUT.search(o) or _PERSONAL_OPTION.search(o) for o in map(norm, q["options"]))
                or nameless(q) or rule(q["key"]) in ("sms", "marketing", "signature") or _consent(q) and not st["terms_boxes"])


def load():
    return paths.load_json(paths.home() / "answers.json") or {}


def learned():
    """{the words of a question: {"question", "answer", "saved"}}: answers the user gave in a form and said to keep, see learn.py."""
    return paths.load_json(paths.home() / "learned.json") or {}


def vouches(text):
    return bool(_VOUCH.search(text))


def _kept(answer, f):
    """A kept answer the way this form wants it, or None."""
    options = f["options"]
    if f["kind"] not in _CHOICES:
        return answer if not options or re.fullmatch(re.sub("[YMD]", r"\\d", options[0]), answer) else None
    if f["kind"] == "checkbox":
        picks = [fit(options, a) for a in answer.split("; ")] if len(options) > 1 else [None]
        return picks if all(picks) else None
    return fit(options, answer)


def questions():
    """Every setup question with its default, as {id: question}."""
    return {q["id"]: q for g in paths.data("questions.json") for q in g["questions"]}


def fit(options, value):
    """The one option that means value. None when none does, or when more than one could: a wrong pick is worse than an open question."""
    if not options:
        return value
    low = [re.sub(r"\s+", " ", o.replace("’", "'")).strip().casefold() for o in options]

    def only(test):
        hits = [i for i, o in enumerate(low) if test(o)]
        return options[hits[0]] if len(hits) == 1 else None
    if value == DECLINE:
        return only(_DECLINED.search)
    for v in (value, *SAME.get(value, ())):
        v = v.casefold()
        whole = re.compile(rf"(?<!\w){re.escape(v)}(?!\w)")
        tests = (lambda o, v=v: re.sub(r"\s*\(\+\d+\)$", "", o) == v, whole.match, whole.search)  # "United States (+1)" is not "United States Minor Outlying Islands (+1)"
        for test in tests[:2] if v in ("yes", "no") else tests:  # "No, but yes later" holds a yes and means no
            hit = only(test)
            if hit is not None:
                return hit
            if any(test(o) for o in low):
                return None
    return None


def fit_number(options, value):
    """The one range that holds a number: "3.5 - 3.69", "3.7 or above", "Below 3.0"."""
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    hits = []
    for o in options:
        n = [float(v) for v in re.findall(r"\d+(?:\.\d+)?", o)]
        if len(n) == 2 and n[0] <= x <= n[1]:
            hits.append(o)
        elif len(n) == 1 and (re.search(r"\+|above|more|higher|over|at least|>", o, re.I) and x >= n[0] or re.search(r"below|less|under|lower|<", o, re.I) and x < n[0] or x == n[0]):
            hits.append(o)
    return hits[0] if len(hits) == 1 else None


def _day(iso, style):
    """A saved date (2027-06-01, or 2029-05) the way the box wants it."""
    y, m, *d = iso.split("-")
    if style == "MM/YYYY":
        return f"{m}/{y}"
    if style == "MM/DD/YYYY":
        return f"{m}/{d[0] if d else '01'}/{y}"
    if style.startswith("YYYY-MM"):  # the browser's own date and month boxes
        return f"{y}-{m}-{d[0] if d else '01'}"[:len(style)]
    return f"{MONTHS[int(m) - 1]} {int(d[0])}, {y}" if d else f"{MONTHS[int(m) - 1]} {y}"


def _style(field):
    if field["kind"] == "date":
        return "/".join({"Month": "MM", "Day": "DD", "Year": "YYYY"}[o] for o in field["options"])
    asked = re.search(r"\bMM/(?:DD/)?YYYY\b", field["key"].upper())
    if asked and not field["options"]:
        return asked.group()
    return field["options"][0] if field["kind"] == "text" and field["options"] else ""


def level_of(degree):
    """bachelor for "B.Tech in Physics". None when the words do not say."""
    kinds = (("phd", r"ph\.?\s?d|doctor"), ("master", r"master|\bm\.?\s?(s|a|sc|eng|tech|ba)\b"), ("bachelor", r"bachelor|\bb\.?\s?(s|a|sc|e|eng|tech|ba)\b"), ("associate", r"associate|\ba\.?\s?(s|a|as)\b"))
    return next((level for level, words in kinds if re.search(words, degree, re.I)), None)


def _completed(profile):
    """The level of the highest degree already finished."""
    done = {level_of(x["degree"]) for x in profile["education"] if not x["dates"].startswith("Expected")}
    return next((level for level in ("phd", "master", "bachelor", "associate") if level in done), "school")


def _fits(text, a):
    """Every date the text names lies between the saved start and end."""
    named = [([x[:3] for x in MONTHS].index(name[:3]) + 1, int(d or 0)) if name else (int(m), int(n)) for name, d, m, n in _DATE.findall(text)]
    named = [(m, d) for m, d in named if 0 < m < 13 and d < 32]  # not "24/7"
    if not named or not (a.get("start") and a.get("end")):
        return not named
    (first, day), (last, until) = (map(int, f"{a[k]}-1".split("-")[1:3]) for k in ("start", "end"))
    return all((m - first) % 12 < (last - first) % 12 + (d <= until) and not (m == first and 0 < d < day) for m, d in named)


def _yes_all(*values):
    """Several conditions in one question: Yes needs all of them, one No is enough for No."""
    return "No" if "No" in values else "Yes" if all(v == "Yes" for v in values) else ""


def _answer(i, field, a, st, profile, job):
    """The saved answer to known question i for this field: a value, several to try in turn, or None to leave it open."""
    t, options = norm(field["key"]), field["options"]
    get = lambda k: a.get(k) or None
    if i == "full_name":
        return " ".join(filter(None, (get("first_name"), get("last_name")))) or None
    if i == "preferred_name":
        return get("preferred_name") or get("first_name")
    if i == "signature":
        return " ".join(filter(None, (get("first_name"), get("last_name")))) if st["signature"] else None
    if i == "phone_type":
        return ("Mobile", "Cell", "Personal Cell", "Mobile Phone")
    if i == "city_state":
        city = ", ".join(filter(None, (get("city"), get("state"))))
        return (city, get("city")) if city and options else city or None
    if i == "city" and field["kind"] == "combobox" and get("city") and get("state"):  # it suggests cities, and many share a name
        return f"{a['city']}, {filters.STATE.get(a['state'].casefold(), a['state'])}"
    if i == "state" and get("state"):  # a list has "Ohio" or "OH"
        low = a["state"].casefold()
        return a["state"], filters.STATE.get(low) or next((name for name, code in filters.STATE.items() if code.casefold() == low), None)
    if i == "country" and get("country") == "United States":
        return ("United States", "United States of America", "USA", "US")
    if i in ("level", "completed_level"):
        level = st["level"] if i == "level" else _completed(profile) if profile else ""
        if not options and i == "level":
            return get("degree")
        return LEVELS.get(level)
    if i == "degree_major":
        return f"{a['degree']} in {a['major']}" if get("degree") and get("major") and not options else None
    if i in ("grad", "school_start"):
        when = get(i)
        if not when or options and set(map(str.casefold, options)) & {"yes", "no"}:
            return None
        month, year = "month" in t, "year" in t
        if month != year:
            return MONTHS[int(when[5:7]) - 1] if month else when[:4]
        return (_day(when, ""), when[:4]) if field["kind"] in _CHOICES else _day(when, _style(field))
    if i in ("start", "end"):
        if get(i) and options and field["kind"] in _CHOICES:
            return _day(a[i], ""), _day(a[i][:7], ""), MONTHS[int(a[i][5:7]) - 1]
        return _day(a[i], _style(field)) if get(i) else None
    if i == "start_end":
        return f"{_day(a['start'], '')} to {_day(a['end'], '')}" if get("start") and get("end") else None
    if i == "address":
        parts = [get(k) for k in ("street", "city", "state", "zip")]
        return "{}, {}, {} {}".format(*parts) if all(parts) and not options else None
    if i in ("gpa", "hours") and options:
        return None  # fit_number does these
    if i in ("full_term", "place_time", "onsite", "relocate") and (not _fits(field["key"], a) or filters.other_term(field["key"], " ".join(st["terms"]))):
        return None  # other dates than the user gave
    if i in ("place_time", "onsite", "relocate") and (filters.outside(t, st["where"]) or filters.elsewhere((job or {}).get("location") or "", st["where"])):
        return None  # asked about moving, not about moving abroad
    cost = [get("relocate_cost")] if re.search(_OWN_COST, t) else []  # "on site, and we pay no relocation"
    if i == "place_time":
        return _yes_all(get("full_term"), get("onsite"), get("relocate"), *cost)
    if i == "onsite":
        here = get("city") and a["city"].lower() in t
        return _yes_all(get("onsite"), *(["Yes"] if here else [get("relocate"), *cost]))
    if i == "relocate" and re.search(r"days (a|per) week|on-?\s?site|office", t):
        return _yes_all(get("relocate"), get("onsite"))
    if i == "race" and get("hispanic") == "Yes" and any(re.match(r"hispanic", o, re.I) for o in options):
        return next(o for o in options if re.match(r"hispanic", o, re.I))
    if i == "veteran" and get("veteran") and a["veteran"] != DECLINE:
        protected = "protected" in t or any("protected" in o.lower() for o in options)
        yes = a["veteran"] == "Yes, a protected veteran" or a["veteran"].startswith("Yes") and not protected
        hits = [o for o in options if (_VET_YES if yes else _VET_NO).search(o.replace("’", "'"))]
        return hits[0] if len(hits) == 1 else None
    if i == "lgbtq":
        return DECLINE if DECLINE in (get("orientation"), get("transgender")) else None
    if i == "worked_here":  # "Have you worked with Python?" is another question: it must name this employer
        if not job or not profile or not (job["company"].casefold().split()[0] in t or _HERE.search(t)):
            return None
        here = job["company"].casefold()
        mine = {re.sub(r"\s*\(.*", "", x["org"]).casefold() for x in profile["experience"] + profile["volunteering"]}
        return "Yes" if here in mine else None if any(m in t or re.search(rf"(?<!\w){re.escape(min(m, here, key=len))}(?!\w)", max(m, here, key=len)) for m in mine) else "No"
    if i in ("current_company", "current_title"):
        now = next((x for x in profile["experience"] if x["dates"].endswith("Present")), None) if profile else None
        return now and now["org" if i == "current_company" else "title"]
    if i == "hear":
        return HEARD.get((job or {}).get("source") or "", ("Job board", "Online job board", "Internet", "Online", "Other"))
    return get(i)


HEARD = {  # where the tool really found the job
    "board": ("Company website", "Company Website", "Careers page", "Career site", "Corporate website", "Website"),
    "list": ("GitHub", "Simplify", "Online job board", "Job board", "Job Boards", "Internet", "Online", "Other"),
    "web": ("Google", "Search engine", "Internet search", "Internet", "Online", "Job board", "Other")}


def known(fields, job=None, answers=None, settings=None, profile=None):
    """{field key: {"value", "from": question id}} for each field a saved answer settles."""
    from autoapply import settings as cfg
    a, st, out = load() if answers is None else answers, settings or cfg.load(), {}
    keys, own = {f["key"] for f in fields}, learned()
    for f in fields:
        if f["kind"] == "file" or f["value"]:
            continue
        i, options, mine = rule(f["key"]), f["options"], own.get(norm(f["key"]))
        if mine and mine["saved"] == a.get(i) and not protected(f, {"terms_boxes": False}, (job or {}).get("company") or "") and (value := _kept(mine["answer"], f)):
            out[f["key"]] = {"value": value, "from": "learned"}
            continue
        ranges = options and f["kind"] in _CHOICES
        box = f["kind"] == "checkbox"
        if ranges and len(options) == 1 and (box or _consent(f)):  # one box is a consent, whatever it mentions
            text = norm(f"{f['key']} {options[0]}")
            if i in ("sms", "marketing"):
                ok = a.get(i) == "Yes" and i
            else:  # but never one that states a legal fact about the user
                ok = f["required"] and st["terms_boxes"] and _consent(f) and not legal.ABOUT.search(text) and "terms_boxes"
            if ok:
                out[f["key"]] = {"value": True if box else options[0], "from": ok}
            continue
        if legal.about(f["key"]):
            i, value = (f["kind"] not in _CHOICES or options) and legal.answer(f["key"], options if ranges else [], a, st, job) or (None, None)
            if ranges and value in ("Yes", "No"):
                value = fit(options, value)
                value = value if value and legal.backed(value, a) else None
            if value and (ranges or value != "Yes" or not re.search(r"\bif (?:yes|so)\b|explain|describe|detail", norm(f["key"]))):  # a text box that wants the story too
                out[f["key"]] = {"value": value, "from": i}
            continue
        if i == "grad" and re.match(r"end date", norm(f["key"])) and keys & {"Company name", "Company", "Title", "Job title"}:
            continue  # the dates of a job, not of a school
        if norm(f["key"]) in SIGNED and st["signature"] and any(rule(k) == "signature" for k in keys):
            out[f["key"]] = {"value": _day(date.today().isoformat(), _style(f) or "MM/DD/YYYY"), "from": "signature"}
            continue
        if not i:
            continue
        if i in ("gpa", "hours") and ranges:
            value = fit_number(options, a.get(i))
        else:
            got = _answer(i, f, a, st, profile, job)
            tries = got if isinstance(got, tuple) else (got,)
            can = [o for o in options if not (i == "hear" and _NOT_HEARD.search(o) or i in ("start", "end") and not _fits(o, a))]
            value = next((v for v in (t if not ranges else fit(can, t) if can else None for t in tries if t) if v), None)
        if value and (ranges or value not in ("Yes", "No") or not _OPEN.search(norm(f["key"]))):
            out[f["key"]] = {"value": value, "from": i}
    return out
