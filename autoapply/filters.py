"""Which postings can be this user's at all: season, work status, degree level, country. Also cleans posting text, which is written by strangers."""
import html
import re
import unicodedata

_COOP = r"co-?op(?:erative)?s?"
_INTERN = re.compile(rf"\b(?:interns?|internships?|{_COOP})\b", re.I)
_COOP = re.compile(rf"\b{_COOP}\b", re.I)
# not preceded by $ , . or digits (amounts) and not followed by a digit
_YEAR = re.compile(r"(?<![\$\d,.])20\d\d(?!\d)")
_SHORT_RANGE = re.compile(r"(?<![\$\d,.])20\d\d\s?[-\u2013]\s?(\d\d)(?!\d)")
_SEASON = re.compile(r"\b(summer|fall|autumn|spring|winter)\b", re.I)

_SPONSOR = r"(?:provide |offer )?(?:visa )?sponsor"
_PERSONS = re.compile(r"\bus persons? only|must be (?:an? )?us persons?", re.I)
_CLEARANCE = re.compile("|".join([
    r"(?:active|current) security clearance (?:is )?required",
    r"\brequires (?:an? )?(?:active |current )?security clearance",
    r"must (?:have|hold|possess|obtain) (?:an? )?(?:active )?security clearance",
]), re.I)
_NO_SPONSOR = re.compile("|".join([
    r"(?:(?:do|does|will|would|can) not|cannot|can't|won't|don't|doesn't|wouldn't) (?:currently )?(?:be able to )?" + _SPONSOR,
    r"(?:unable|not able) to " + _SPONSOR,
    r"no (?:visa )?sponsorship", r"sponsorship is (?:not available|unavailable)",
    r"not eligible for (?:visa )?sponsorship", r"sponsorship will not be provided",
    r"will not be provided\b[^.]{0,40}\bsponsorship",
]), re.I)
_FLAG = re.compile(
    r"without (?:visa )?sponsorship|requires? (?:visa )?sponsorship|authorized to work in the (?:u\.?s\b|united states)|\bexport control|\bitar\b|security clearance",
    re.I)

# sentence-level rules; "U.S." becomes "US" first so its dots don't split sentences
_US_DOTS = re.compile(r"\bu\.s\.(?:a\.)?|\bu\.s\b", re.I)
# OPT upper-case only ("opt out" is a verb); F-1 with hyphen only ("F1 score")
_CPT_WORD = re.compile(r"\bOPT\b|\b[Ff]-1\b")
_SENTENCE = re.compile(r"[.;!?\n]")
# "no H-1B, but CPT is welcome", and the same without the "but"
_CLAUSE = re.compile(r"\b(?:but|however|although|though|whereas)\b|,(?=\s*no\b|\s*we\b[^,]*\bcpt\b|\s*cpt(?: \w+){0,3} (?:is|are|may|can|will|welcome)\b)", re.I)
_CPT = re.compile(r"\bcpt\b", re.I)
_NEG = re.compile(r"\b(?:no|not|never|nor|cannot|unable|no longer|ineligible|not eligible)\b|n't\b", re.I)
_NOT_NEEDED = re.compile(r"\bno (?:visa )?sponsorship (?:is )?(?:needed|required)\b"
                         r"|\b(?:not|n't) (?:need|require) (?:visa )?sponsorship\b", re.I)
_POS = re.compile(r"\b(?:welcome[ds]?|eligible|accept(?:ed|s|ing)?|encourag(?:ed|es?)|may (?:apply|use)|invited|allowed|considered"
                  r"|support(?:ed|s|ing)?|sponsor(?:ed|s|ing)?|open to)\b", re.I)
# bare "citizens" counts only next to a country ("tools for citizens" is not a requirement)
_COUNTRY = r"(?:(?-i:US)|united states|american)"
_CITIZEN = re.compile(r"\bcitizenship\b|\bpermanent residen(?:ts?|cy|ce)\b|\bgreen card|\bonly citizens\b|\bcitizens only\b"
                      rf"|\b{_COUNTRY}(?: [\w-]+){{0,2}}? citizens?\b|\bcitizens?(?: [\w-]+){{0,2}}? {_COUNTRY}\b", re.I)
_NOT_CITIZEN = re.compile(r"citizenship and immigration services|global citizens?", re.I)  # E-Verify boilerplate
_MUST = re.compile(r"\b(?:must|required|requires?|requirement|only|need to|has to)\b", re.I)
_OR_AUTH = re.compile(r"\bor\b[^.]{0,30}?\bauthoriz", re.I)
_NOT_REQ = re.compile(r"\b(?:not|no)\b(?: [\w-]+){0,3}? (?:required|requirement|necessary|needed)\b", re.I)
_EEO = re.compile(r"\bwithout regard\b|\bregardless of\b|\bdiscriminat|\bon the basis of\b|\bprotected\b", re.I)

_INJECTION = re.compile(
    r"ignore (all |any )?(previous|prior|above) instructions|you are (an? )?(ai\b|assistant|language model)|system prompt|disregard",
    re.I)
_INVISIBLE = re.compile("[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\U000e0000-\U000e007f]")
_BLOCK_TAG = re.compile(r"</?(?:p|br|div|li|ul|ol|h[1-6]|tr)\b[^>]*>", re.I)
_TAG = re.compile(r"</?[a-zA-Z!][^>]*>")


def _years(text):
    # "2026-27" counts as 2026 and 2027
    return set(_YEAR.findall(text)) | {"20" + yy for yy in _SHORT_RANGE.findall(text)}


def term(title):
    """The seasons and the years a title names."""
    return {s.lower().replace("autumn", "fall") for s in _SEASON.findall(title)}, _years(title)


def season(title, text, terms):
    """Is this one of the wanted seasons, such as "Summer 2027"? yes, no or maybe. "no" comes from the title only."""
    if not _INTERN.search(title):
        return "no"
    wanted = [t.lower().split() for t in terms]
    seasons, years = term(title)
    if years and not years & {y for _, y in wanted} or seasons and not seasons & {s for s, _ in wanted}:
        return "no"
    if years and seasons and not any(s in seasons and y in years for s, y in wanted):
        return "no"
    blob = f"{title} {text}".lower().replace("autumn", "fall")
    return "yes" if years and years <= {y for _, y in wanted} or any(re.search(rf"{s}(?: (?:intern\w*|term|semester))?[\s,-]+(?:of )?{y}", blob) for s, y in wanted) else "maybe"


def _citizens_only(sentence, status):
    """The sentence asks for a citizenship or a green card this user does not have."""
    if not (_CITIZEN.search(_NOT_CITIZEN.sub("", sentence)) and _MUST.search(sentence)) or _NOT_REQ.search(sentence) or _EEO.search(sentence):
        return False
    return status != "resident" or not re.search(r"permanent residen|green card|\bpersons?\b", sentence, re.I)


def visa(text, status):
    """ok, flag (read it) or blocked, for this work status: citizen, resident, student (F-1 or J-1), sponsor, or "" for no filter."""
    text = _CPT_WORD.sub("cpt", _US_DOTS.sub("US", text.replace(chr(0x2019), "'")))
    flat = " ".join(text.split())
    if status in ("", "citizen"):
        return "flag" if _CLEARANCE.search(flat) else "ok"
    cpt_ok = cpt = authorized = False
    for s in _SENTENCE.split(text):
        s = " ".join(s.split())
        if _citizens_only(s, status):
            if not _OR_AUTH.search(s):  # "citizens or those authorized to work" is not citizens-only
                return "blocked"
            authorized = True
        for c in _CLAUSE.split(s) if status == "student" else ():
            if not _CPT.search(c):
                continue
            cpt = True
            if _NOT_NEEDED.search(c) or not _NEG.search(c) and _POS.search(c):
                cpt_ok = True
            elif _NEG.search(c):
                return "blocked"
    if _CLEARANCE.search(flat) or status != "resident" and _PERSONS.search(flat):
        return "blocked"
    if status != "resident" and _NO_SPONSOR.search(flat):
        # a student on CPT or OPT needs no sponsor for an internship: only a refusal of CPT rules it out
        return "blocked" if status == "sponsor" or cpt and not cpt_ok else "flag"
    return "flag" if cpt or authorized or _FLAG.search(flat) else "ok"


_PHD = r"\bph\.?\s?d\b|\bdoctoral\b"
_GRAD = r"\b(?:ms|m\.s|msc|master'?s?|graduate|grad)\b|" + _PHD
_UNDER = r"\b(?:bs|b\.s|bsc|ba|bachelor'?s?|undergrad\w*|sophomore|freshman|junior year)\b"


def wrong_level(title, level):
    """The title asks for another degree level than the user's: a PhD-only internship for a bachelor's student."""
    phd, grad, under = (re.search(p, title, re.I) for p in (_PHD, _GRAD, _UNDER))
    if re.search(r"\bhigh school\b", title, re.I) or re.search(r"\bmba\b", title, re.I):
        return True
    if level in ("bachelor", "associate"):
        return bool(grad) and not under
    if level == "master":
        return bool(under and not grad) or bool(phd) and not re.search(r"\b(?:ms|m\.s|msc|master'?s?)\b", title, re.I) and not under
    return level == "phd" and bool(under) and not grad


_PLACES = {  # country: its names and big cities, as postings and questions write them
    "canada": r"canada|ontario|toronto|vancouver|montr[eé]al|qu[eé]bec|british columbia|alberta|ottawa|calgary", "united kingdom": r"united kingdom|uk|great britain|(?<!new )england|scotland|london",
    "ireland": r"ireland|dublin", "germany": r"germany|berlin|munich", "france": r"france|paris", "spain": r"spain|madrid|barcelona", "italy": r"italy|milan", "netherlands": r"(?:the )?netherlands|amsterdam",
    "switzerland": r"switzerland|zurich|geneva", "sweden": r"sweden|stockholm", "norway": "norway", "denmark": r"denmark|copenhagen", "finland": "finland", "poland": r"poland|warsaw|krakow", "romania": r"romania|bucharest",
    "portugal": r"portugal|lisbon", "india": r"india|bangalore|bengaluru|hyderabad|mumbai|pune|chennai|delhi|gurgaon|noida", "singapore": "singapore", "japan": r"japan|tokyo", "china": r"china|shanghai|beijing|shenzhen",
    "hong kong": "hong kong", "taiwan": r"taiwan|taipei", "south korea": r"(?:south )?korea|seoul", "australia": r"australia|sydney|melbourne", "new zealand": "new zealand", "israel": r"israel|tel aviv", "brazil": r"brazil|s[aã]o paulo",
    "mexico": r"(?<!new )mexico", "costa rica": "costa rica", "argentina": "argentina", "united arab emirates": r"united arab emirates|uae|dubai", "philippines": r"(?:the )?philippines|manila", "vietnam": "vietnam", "thailand": "thailand", "malaysia": "malaysia"}
_USA = r"(?:US|USA|U\.\s?S\.(?:\s?A\.)?|(?i:united states|america))(?!\w)"
_STATES = ("alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana"
           "|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming")
STATE = dict(zip(_STATES.split("|"), "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split(), strict=True))
_HOME = re.compile(rf"\b(?:{_USA}|(?i:{_STATES})\b)|,\s*(?:A[LKZR]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\b")


def country(name):
    """One name for a country, however the user typed it: "UK" is united kingdom."""
    n = name.strip().casefold()
    return "united states" if re.fullmatch(r"(?:the )?(?:united states(?: of america)?|u\.?s\.?(?:a\.?)?|america)", n) else next((c for c, p in _PLACES.items() if re.fullmatch(p, n)), n)


def _abroad(text):
    return {c for c, p in _PLACES.items() if re.search(rf"\b(?:{p})\b", text, re.I)}


def elsewhere(location, where):
    """The posting names places, and none of them is in the user's country."""
    home, named = country(where), _abroad(location)
    if not location.strip() or home in named or home in location.casefold():
        return False
    if home == "united states":
        return bool(named) and not _HOME.search(location)
    return bool(named or _HOME.search(location) or not re.search(r"\bremote\b", location, re.I))


def outside(text, where):
    """The text names a country other than the user's own."""
    return bool((_abroad(text) | ({"united states"} if re.search(r"\b" + _USA, text) else set())) - {country(where)})


def sanitize(text):
    """(plain text, warnings). A posting is data: a line that talks to an AI is reported, never followed."""
    hidden = 0
    for _ in range(2):  # Greenhouse ships its HTML escaped (&lt;p&gt;), so what that HTML escapes itself (is&nbsp;required) is escaped twice
        text, n = _INVISIBLE.subn("", html.unescape(text))
        text, hidden = _TAG.sub("", _BLOCK_TAG.sub("\n", text)), hidden + n
    text = text.replace("\xa0", " ")
    warnings = [f"possible prompt injection: {line.strip()[:120]}"
                for line in text.splitlines() if _INJECTION.search(line)]
    if hidden:
        warnings.append("invisible characters removed")
    return text, warnings


def other_term(a, b):
    """Both titles name a season or a year and they differ: the summer and the fall internship are two jobs."""
    return any(x and y and not x & y for x, y in zip(term(a), term(b), strict=True))


_LEGAL_FORM = set("incorporated inc llc llp lp ltd limited corporation corp company co plc gmbh ag sa nv bv pbc and".split())


def company(name):
    """A company's name without its legal form: "The Acme Company, Inc." and "ACME" are one, "Acme Labs" is another."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if not unicodedata.combining(c)).replace("&", " and ")
    plain = re.sub(r"['’]|(?<=\b\w)\.(?=\w\b|\s|,|$)", "", plain)  # McDonald's, L.L.C.
    words = re.sub(r"[\W_]+", " ", plain).split()
    if len(words) > 1 and words[0] == "the":
        words = words[1:]
    while len(words) > 1 and words[-1] in _LEGAL_FORM:
        words.pop()
    return " ".join(words)


def dedup_key(company, title, location):
    title = _YEAR.sub(" ", _SEASON.sub(" ", title.lower()))
    title = re.sub(r"[^a-z0-9]+", " ", title).strip()
    return f"{company.lower()}|{title}|{location.lower().split(',')[0].strip()}"
