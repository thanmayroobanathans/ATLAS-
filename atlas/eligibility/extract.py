"""Deterministic eligibility extraction from a posting's text.

A pure function: (text, title, location, remote_mode, reference date) -> list[Req]. No network, no LLM, no clock.
That is what makes requirements reproducible from the stored posting (see service.rebuild).

Levels
  mandatory  the posting states it as a condition (explicit cue like "must/only/open to/minimum", or it sits under a
             Requirements/Eligibility heading)
  preferred  stated as a plus (nice to have / ideally / welcome ...), or under a Preferred heading
  inferred   only implied (a skill mentioned in the responsibilities, a seniority word in the title). Never disqualifying.
  fact       a posting attribute, not a requirement (dates, duration, pay, documents, location, term)
An unstated requirement produces NO row: absence means "unknown", never "mandatory".
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from . import lexicon as lx

EXTRACTOR_VERSION = 2

# commitments the student must be able to confirm (the profile cannot decide them): workload, minimum age, language, time zone
HOURS_RE = re.compile(r"(?:at least|minimum(?: of)?|min\.?)?\s*(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?\s*\+?\s*hours?\s*(?:per|a|/|each)\s*week", re.I)
FULLTIME_RE = re.compile(r"\b(full[- ]time)\b", re.I)
AGE_RE = re.compile(r"(?:over the age of|at least|minimum age(?: of)?|aged?|older than)\s*(\d{2})\b(?:\s*years?(?:\s*(?:old|of age))?)?|\b(\d{2})\)?\+?\s*years?\s*(?:old|of age)", re.I)
LANG_RE = re.compile(r"\b(?:proficien\w*|fluen\w*|communicat\w*)\b[^.;]{0,40}\b(english|hindi)\b|\b(english|hindi)\b[^.;]{0,20}\b(?:proficien\w*|fluen\w*)", re.I)
TZ_RE = re.compile(r"\b(?:online|available|work)\b[^.;]{0,60}?\b((?:ET|PT|GMT|IST|UTC|CET|EST|PST)(?:\s*,\s*(?:or\s+)?(?:ET|PT|GMT|IST|UTC|CET|EST|PST))*(?:\s*,?\s*or\s+(?:ET|PT|GMT|IST|UTC|CET|EST|PST))?)\b")


@dataclass
class Req:
    kind: str
    level: str
    value: dict
    excerpt: str
    confidence: str            # high | medium | low
    method: str
    key: str = field(default="", repr=False)

    def hash(self) -> str:
        return hashlib.sha1(json.dumps(self.value, sort_keys=True, default=str).encode()).hexdigest()


# ---------------------------------------------------------------- structure
MAND_H = re.compile(r"^(?:minimum |basic |required |key |program(?:me)? )?(?:requirements?|qualifications?|eligibility(?: criteria)?|who you are|about you|"
                    r"what you(?:'|’)?ll need|what you will need|what we(?:'|’)?re looking for|what we are looking for|you have|you bring|"
                    r"must[- ]haves?|prerequisites?|skills(?: required)?|who can apply|who should apply)\b", re.I)
PREF_H = re.compile(r"\b(?:preferred|nice[- ]to[- ]haves?|bonus|desirable|good to have|a plus|pluses|extra credit|ideal candidates?)\b", re.I)
ABOUT_H = re.compile(r"^(?:about (?:us|the company|the team)|who we are|our (?:mission|company|story|values)|why join|benefits|perks|"
                     r"equal opportunity|diversity|legal|privacy|what we offer)\b", re.I)
NEUTRAL_H = re.compile(r"^(?:responsibilit|what you(?:'|’)?ll do|what you will do|the role|role|overview|duties|your impact|description|details|"
                       r"how to apply|application|timeline|dates|the internship|programme|program|logistics)\w*", re.I)
MAND_CUE = re.compile(r"\b(must|required|requires?|need(?:ed)? to|mandatory|only|should be (?:currently )?(?:enrolled|pursuing|studying)|have to|"
                      r"essential|minimum|at least|eligible|eligibility|open to|restricted to|limited to|applicants? (?:must|should)|"
                      r"candidates? (?:must|should))\b", re.I)
PREF_CUE = re.compile(r"\b(preferred|preferably|nice to have|bonus|a plus|is a plus|ideally|ideal|desirable|good to have|beneficial|"
                      r"an advantage|advantageous|would be (?:great|helpful)|welcome|encouraged|typically|usually|generally|familiarity|exposure to)\b", re.I)
SENT_SPLIT = re.compile(r"(?<=[.;!?])\s+(?=[A-Z0-9(])")


def _heading_kind(line: str) -> str | None:
    s = line.strip().rstrip(":").strip()
    if len(s) > 60 or len(s.split()) > 8 or re.search(r"[.!?]$", s) and not line.endswith(":"):
        return None
    if not (line.endswith(":") or len(s.split()) <= 6):
        return None
    if PREF_H.search(s):
        return "preferred"
    if ABOUT_H.search(s):
        return "about"
    if MAND_H.search(s):
        return "mandatory"
    if NEUTRAL_H.search(s):
        return "neutral"
    return None


def units(text: str):
    """Yield (section, sentence) with the section tracked from headings. Works on flattened text too (section stays 'neutral')."""
    section = "neutral"
    for raw in (text or "").split("\n"):
        line = raw.strip()
        bullet = line.startswith("- ")
        line = line[2:].strip() if bullet else line
        if not line:
            continue
        if not bullet:
            hk = _heading_kind(line)
            if hk and not (DEADLINE_CUE.search(line) and re.search(r"\d{4}|\d{1,2}\s+[A-Za-z]{3}", line)):   # a dated deadline line is a fact even without a final full stop
                section = hk
                continue
            m = re.match(r"^([^:.]{3,40}):\s+(\S.*)$", line)         # "Requirements: Python and SQL"
            if m and not DEADLINE_CUE.search(m.group(1)) and (hk := _heading_kind(m.group(1) + ":")):   # "Application deadline: <date>" is a fact, not a heading
                section, line = hk, m.group(2)
        for s in SENT_SPLIT.split(line):
            s = s.strip()
            if s:
                yield section, s


HARD_CUE = re.compile(r"\b(must|required|requires?|need(?:ed)? to|mandatory|essential|have to|only)\b", re.I)


def _level(sent: str, section: str) -> str:
    if PREF_CUE.search(sent):
        return "preferred"
    if section == "preferred" and not HARD_CUE.search(sent):
        return "preferred"      # the posting itself files this under an optional heading; "at least"/"minimum" is a quantity, not an obligation
    if MAND_CUE.search(sent):
        return "mandatory"
    if section == "mandatory":
        return "mandatory"
    if section == "preferred":
        return "preferred"
    return "inferred"


def _conf(level: str, sent: str, strong: bool = True) -> str:
    if level == "inferred":
        return "low"
    return "high" if strong else "medium"


# ---------------------------------------------------------------- academic year
_ORD = r"(?:pre[- ]final|penultimate|first|second|third|fourth|final|last|1st|2nd|3rd|4th|freshm[ae]n|sophomores?)"
_CONN = r"(?:\s*[,/&]\s*|\s+(?:and|or|to|through|thru)\s+|\s*[–—]\s*)"
YEAR_A = re.compile(rf"\b(?P<ords>{_ORD}(?:{_CONN}{_ORD})*)(?:[\s-]*(?P<yr>years?|yrs?)\b)?(?:\s+(?:students?|undergrad\w*|candidates?))?", re.I)
YEAR_B = re.compile(r"\byears?\s+(\d)(?:\s*(?:,|/|&|and|or|to|through|-|–)\s*(\d))?\b", re.I)
RISING = re.compile(r"\brising\s+(freshm[ae]n|sophomores?|juniors?|seniors?|(?:pre[- ]final|first|second|third|fourth|final)[\s-]*year)", re.I)
_NUM = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "final": 4, "last": 4,
        "pre-final": 3, "pre final": 3, "penultimate": 3, "freshman": 1, "freshmen": 1, "sophomore": 2, "sophomores": 2,
        "junior": 3, "juniors": 3, "senior": 4, "seniors": 4}
PROGRAM_YEARS = 4


def _num(w: str) -> int | None:
    return _NUM.get(w.lower().replace("pre final", "pre-final"))


def _year_values(sent: str) -> list[dict]:
    out = []
    for m in RISING.finditer(sent):
        n = _num(re.sub(r"[\s-]*year$", "", m.group(1).lower()).strip())
        if n and n > 1:
            out.append({"allowed": [n - 1], "rising": True})
    spans = [m.span() for m in RISING.finditer(sent)]
    cands = []
    for m in YEAR_A.finditer(sent):
        if any(a <= m.start() < b for a, b in spans):
            continue
        word = m.group("ords")
        has_year = bool(m.group("yr"))
        only_class = re.fullmatch(r"freshm[ae]n|sophomores?", word.strip(), re.I)
        if not (has_year or only_class):
            continue
        toks = re.findall(r"pre[- ]final|penultimate|first|second|third|fourth|final|last|1st|2nd|3rd|4th|freshm[ae]n|sophomores?", word, re.I)
        nums = [n for n in (_num(t.lower().replace("pre final", "pre-final")) for t in toks) if n]
        if not nums:
            continue
        is_range = len(nums) == 2 and re.search(r"\bto\b|through|thru|[–—]", word, re.I)
        cands.append((m, sorted(set(range(nums[0], nums[1] + 1))) if is_range else sorted(set(nums))))
    for m in YEAR_B.finditer(sent):
        a, b = int(m.group(1)), (int(m.group(2)) if m.group(2) else None)
        rng = b is not None and re.search(r"to|through|-|–", m.group(0))
        cands.append((m, list(range(a, b + 1)) if rng else sorted({a, *( [b] if b else [])})))
    for m, nums in cands:
        before, after = sent[max(0, m.start() - 45):m.start()].lower(), sent[m.end():m.end() + 45].lower()
        if re.search(r"\b(not (?:open|available|eligible|accepted|considered)(?: (?:to|for))?|excluding|except|no)\s*$", before) or \
           re.search(r"^\W*(?:are |is )?(?:not eligible|ineligible|cannot apply|can ?not apply|not accepted|not considered|may not apply|should not apply)", after):
            out.append({"disallowed": nums})
        elif re.search(r"(at least|minimum|min\.?|from|starting|beginning)\s+(?:(?:the|a|an)\s+)?$", before) or \
                re.match(r"^\W*(?:or|and)\s+(?:above|higher|later|up|beyond|onwards?)|^\W*\+|^\W*onwards?", after):
            out.append({"min": min(nums)})
        elif re.search(r"(up to|at most|no later than|maximum|max\.?|until)\s+(?:(?:the|a|an)\s+)?$", before):
            out.append({"max": max(nums)})
        else:
            out.append({"allowed": nums})
    merged: list[dict] = []
    for key in ("allowed", "disallowed"):                     # "second-year and third-year students" is ONE restriction
        union = sorted({n for v in out if key in v for n in v[key]})
        if union:
            merged.append({key: union, **({"rising": True} if any(v.get("rising") for v in out if key in v) else {})})
    return merged + [v for v in out if "allowed" not in v and "disallowed" not in v]


# ---------------------------------------------------------------- other kinds
GRAD_RE = re.compile(r"(?:graduat\w*|class of|batch of|passing[- ]out|pass[- ]?outs?)[^.\n;]{0,45}?\b(20\d\d)\b(?:\s*(?P<c>,|/|&|and|or|to|through|-|–)\s*(20\d\d)\b)?(?P<tail>\s*(?:or|and)\s+(?:later|earlier|after|before))?", re.I)
GRAD_RE2 = re.compile(r"\b(20\d\d)\s+(?:graduates?|batch|pass-?outs?|grads?)\b(?:\s*(?P<c>,|/|&|and|or)\s*(20\d\d)\b)?", re.I)
CGPA_RE = re.compile(r"(?:cgpa|gpa|grade point average)\D{0,40}?(\d+(?:\.\d+)?)(?:\s*(?:/|out of|on a scale of|of)\s*(\d+(?:\.\d+)?))?", re.I)
CGPA_RE2 = re.compile(r"(\d+(?:\.\d+)?)\s*(?:/\s*(\d+(?:\.\d+)?))?\s*(?:cgpa|gpa)\b", re.I)
PCT_RE = re.compile(r"(\d{2}(?:\.\d+)?)\s*%", re.I)
EXP_RE = re.compile(r"(\d+)\+?(?:\s*(?:-|–|to)\s*(\d+))?\s*(?:\+\s*)?years?(?:['’]s?)?(?: of)?(?: (?:relevant|professional|prior|industry|work|hands-on|practical))*\s+(?:experience|work experience)", re.I)
NO_EXP_RE = re.compile(r"\bno (?:prior |previous |relevant |professional |industry )*experience(?: is)?(?: (?:required|necessary|needed))?|\bexperience (?:is )?not (?:required|necessary|needed)|\bno prior (?:knowledge|background) (?:is )?(?:required|necessary|needed)|\bfreshers? (?:are )?(?:welcome|eligible|can apply)", re.I)
SENIOR_RE = re.compile(r"\b(senior|sr\.?|lead|principal|staff|manager|director|head of)\b", re.I)
LEVELS = {"undergraduate": r"undergrad\w*|bachelor\w*|b\.?\s?tech|b\.\s?e\b|(?-i:BE|UG)\b|b\.?\s?sc|bsc|b\.?a\b|first degree|bs[- ]ms|dual[- ]degree|integrated (?:b|m)\.?\s?\w+",
          "diploma": r"diploma (?:students?|holders?|course|program(?:me)?|in)|polytechnic",
          "masters": r"master\w*|(?-i:PG)\b|m\.?\s?tech|m\.?\s?sc|msc|mba|postgraduate|post-graduate|graduate (?:students?|degree|programs?|programmes?)",
          "phd": r"ph\.?\s?d|doctoral|doctorate"}
# Indian academic conventions
_ORDNUM = {w: i for i, w in enumerate(["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth"], 1)}
_SEM_N = r"(?P<n>\d|" + "|".join(["one", "two", "three", "four", "five", "six", "seven", "eight", *_ORDNUM]) + r")(?:st|nd|rd|th)?"
SEMESTER_RE = re.compile(rf"\b(?:complet\w*|finish\w*|pass(?:ed|ing)|after)\b[^.;\n]{{0,40}}?\b{_SEM_N}\s+(?:\w+\s+)?semesters?\b", re.I)
_CARD = {w: i for i, w in enumerate(["one", "two", "three", "four", "five", "six", "seven", "eight"], 1)}
# a CGPA cut-off that applies only to students of some institutions ("> 7.5 for IITs, > 8.5 for other institutes")
INST_RE = re.compile(r"\b(IITs?|IISc|NITs?|IISERs?|NISER|IIITs?|IIEST|CFTIs?|centrally funded|(?:all )?other (?:institut\w+|universit\w+|colleges?))\b", re.I)
GPA_TIER_RE = re.compile(r"(?:c?gpa)?\s*(?:>=?|≥|above|at least|minimum|of)?\s*(\d(?:\.\d+)?)\s*(?:/\s*10|out of 10)?\s*(?:\([^)]*\)\s*)?(?:for|in case of)\s+(?P<who>[^;,.]*)", re.I)
# a table row such as "BSc/ Diploma | Only final-year students": the condition belongs to that degree, not to every applicant
_DEG = r"(?:engineering|b\.?\s?e|b\.?\s?tech|m\.?\s?e|m\.?\s?tech|b\.?\s?sc|m\.?\s?sc|b\.?\s?a|m\.?\s?a|bca|mca|mba|diploma|ph\.?\s?d|bs[- ]ms|dual[- ]degree|ug|pg|undergraduates?|postgraduates?)\.?"
DEGREE_ROW_RE = re.compile(rf"^{_DEG}(?:[\s,/&()+-]+(?:(?:and|or)\s+)?{_DEG})*[\s():]*$", re.I)
URL_RE = re.compile(r"https?://\S+|\bwww\.\S+")
STUDENT_WORDS = re.compile(r"\b(students?|enrolled|pursuing|studying|candidates?|applicants?|undergraduates?|postgraduates?|degree|majors?|majoring)\b", re.I)
GRADUATED_RE = re.compile(r"\b(recent graduates?|graduates? only|graduated|have (?:completed|obtained|earned|received) (?:a|an|their|your) (?:bachelor|master|degree)|completed (?:a|an|their|your) (?:bachelor|master|degree)|fresh graduates?)\b", re.I)
ENROLLED_RE = re.compile(r"\b(currently|presently)?\s*(enrolled|pursuing|studying|registered)\b|\bcurrent students?\b", re.I)
RESIDENCY_RES = [
    re.compile(r"(?:must|should|need to)\s+(?:be\s+)?(?:currently\s+)?(?:located|based|residing|resident|living|live|reside)\s+(?:in|within|inside|across)\s+(?P<p>[^.;]{2,80})", re.I),
    re.compile(r"\b(?P<p>[A-Z][A-Za-z.]{1,15})[- ]based\s+(?:candidates|applicants|students|interns)", re.I),
    re.compile(r"(?:open|available|restricted|limited)\s+(?:only\s+)?to\s+(?:residents|candidates|applicants|students)\s+(?:in|of|from|located in|based in|residing in)\s+(?P<p>[^.;]{2,80})", re.I),
    re.compile(r"(?:candidates|applicants|students)\s+(?:located|based|resident|residing)\s+in\s+(?P<p>[^.;]{2,80})", re.I),
    re.compile(r"(?:applicants|candidates|students)\s+from\s+(?P<p>[^.;]{2,60}?)\s+only", re.I),
    re.compile(r"\bremote\s*[\(\-–—]\s*(?P<p>[^)\n.;]{2,40})\s+only\)?", re.I),
]
GLOBAL_RE = re.compile(r"\b(open to|welcomes?|accepts?) (?:all )?(?:nationalit(?:y|ies)|applicants (?:from )?(?:anywhere|worldwide|all countries)|international (?:students|applicants))|any nationality|regardless of (?:nationality|citizenship)|work from anywhere|worldwide", re.I)
CITIZEN_RE = re.compile(r"citizens?\b|citizenship|nationals?\b|passport holders?", re.I)
WORKAUTH_RES = [
    re.compile(r"(?:authori[sz]ed|authori[sz]ation|eligible|right|legally|permitted|permission|entitled)\s+(?:to\s+)?work\s+(?:in|within)\s+(?P<p>[^.;,]{2,60})", re.I),
    re.compile(r"(?:valid\s+)?work\s+(?:permit|visa|authori[sz]ation)\s+(?:for|in)\s+(?P<p>[^.;,]{2,60})", re.I),
]
NOSPONSOR_RE = re.compile(r"(?:do(?:es)? not|cannot|can ?not|unable to|will not|not able to|won(?:'|’)t)\s+(?:offer|provide|sponsor|support)[^.;]{0,30}(?:visa|sponsorship)|no (?:visa )?sponsorship", re.I)
DURATION_RE = re.compile(r"(\d+)(?:\s*(?:-|–|to)\s*(\d+))?[\s-]*(days?|weeks?|months?)\b", re.I)
DURATION_CTX = re.compile(r"intern|duration|programme|program|lasts?|lasting|period|long|runs? for|term", re.I)
TERM_RE = re.compile(r"\b(summer|winter|spring|fall|autumn)\s+(?:intern\w*\s+|programme\s+|program\s+|session\s+|term\s+|cohort\s+)?(?:of\s+)?(20\d\d)(?:\s*[-–/]\s*(?:20)?(\d\d))?", re.I)
TERM_RE2 = re.compile(r"\b(summer|winter)\s+(?:vacation|break|intern\w*)", re.I)
UNPAID_RE = re.compile(r"\bunpaid\b|\bvolunteer(?:ing)? (?:position|role|basis)\b|\bno (?:stipend|pay|compensation)\b|\bwithout (?:pay|a stipend|compensation)\b|\bnot (?:be )?(?:eligible|entitled) (?:for|to) (?:any )?(?:stipend|remuneration|financial)", re.I)
PAY_RE = re.compile(r"(?:stipend|salary|compensation|paid|pay|remuneration|honorarium)[^.\n]{0,40}?(?P<amt>(?:₹|rs\.?|inr|\$|€|£|usd|eur|gbp)\s?[\d,]+(?:\.\d+)?(?:\s?[kK])?(?:\s*(?:-|–|to)\s*(?:₹|rs\.?|inr|\$|€|£)?\s?[\d,]+(?:\.\d+)?(?:\s?[kK])?)?)(?:\s*(?:/|per|a)\s*(?P<per>hour|hr|week|month|day|year|annum))?", re.I)
PAID_RE = re.compile(r"\bpaid (?:internship|position|role|opportunity|placement)|\b(?:stipend|salary|compensation) (?:is |will be )?(?:provided|offered|included|available)|\bwe pay\b|\bwith (?:a )?stipend", re.I)
DOC_RE = re.compile(r"\b(r[ée]sum[ée]|cv|curriculum vitae|cover letter|transcripts?|portfolio|references?|letters? of recommendation|statement of purpose|writing sample|github|no[- ]objection certificate|noc|bonafide(?: certificate)?|sponsorship letter)\b", re.I)
DOC_CTX = re.compile(r"submit|include|attach|upload|provide|send|apply|application|must|please", re.I)
ROLLING_RE = re.compile(r"rolling (?:basis|admissions?|applications?|review|deadline)|reviewed on a rolling|until (?:the )?(?:position|role|internship) is filled|year[- ]round|no (?:fixed )?deadline|open until filled|applications? (?:are )?accepted on an ongoing", re.I)
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MON = r"(?P<mon>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
DATE_RES = [
    ("iso", re.compile(r"\b(?P<y>20\d\d)-(?P<m>\d\d)-(?P<d>\d\d)\b")),
    ("dmy", re.compile(rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MON}(?:,?\s+(?P<y>20\d\d))?\b", re.I)),
    ("mdy", re.compile(rf"\b{_MON}\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<y>20\d\d))?\b", re.I)),
    ("my", re.compile(rf"\b{_MON}\s+(?P<y>20\d\d)\b", re.I)),
]
DEADLINE_CUE = re.compile(r"deadline|apply (?:here )?by|applications? (?:close|closes|closing|due|must be|are open until|open until)|closing date|last date|submit(?:ted)? by|due (?:on|by)|apply before|applications? until|close[sd]? on|applications? close[sd]?:", re.I)
START_CUE = re.compile(r"\bstart(?:s|ing)?(?: date)?|\bbegin(?:s|ning)?|\bcommenc\w+|\bfrom\b|\bjoin(?:ing)?\b|\bstarting on", re.I)
END_CUE = re.compile(r"\bend(?:s|ing)?(?: date)?|\buntil\b|\bthrough\b|\bto\b", re.I)


def _mk_date(kind: str, m: re.Match, ref: date | None) -> tuple[date, str, bool] | None:
    g = m.groupdict()
    try:
        if kind == "iso":
            return date(int(g["y"]), int(g["m"]), int(g["d"])), "day", False
        mon = MONTHS[g["mon"][:3].lower()]
        if kind == "my":
            return date(int(g["y"]), mon, 1), "month", False
        day = int(g["d"])
        if g.get("y"):
            return date(int(g["y"]), mon, day), "day", False
        if ref is None:
            return None
        d = date(ref.year, mon, day)
        if d < ref:
            d = date(ref.year + 1, mon, day)
        return d, "day", True                          # the year was NOT written in the posting: an assumption
    except ValueError:
        return None


def _dates(sent: str, ref: date | None) -> list[tuple[str, date, str, bool, int]]:
    """[(kind, date, precision, year_assumed, position)] with kind in deadline|start|end."""
    found, taken = [], []
    for kind, rx in DATE_RES:
        for m in rx.finditer(sent):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            d = _mk_date(kind, m, ref)
            if d:
                found.append((m.start(), m.end(), *d))
                taken.append((m.start(), m.end()))
    found.sort()
    range_start = set()
    for i in range(len(found) - 1):                       # "Jan 25 – Apr 16, 2027": the first date shares the year the range states
        a, b = found[i], found[i + 1]
        if a[4] and not b[4] and re.search(r"\b(?:programme|program|fellowship|internship|spring|summer|winter|autumn|batch|cohort|term|semester)\b", sent, re.I) and re.match(r"^\s*[–—-]\s*$", sent[a[1]:b[0]]):
            yr = b[2].year - (1 if (a[2].month, a[2].day) > (b[2].month, b[2].day) else 0)
            try:
                found[i] = (a[0], a[1], date(yr, a[2].month, a[2].day), a[3], False)
                range_start.add(i)
            except ValueError:
                pass
    out, prev_kind = [], None
    for i, (s, e, d, prec, assumed) in enumerate(found):
        before = sent[max(0, (found[i - 1][1] if i else 0)):s][-60:]
        after = sent[e:e + 90]
        if re.match(r"^[\s:,\-–—]*(?:\d{1,2}:\d\d\s*)?(?:UTC|GMT|IST)?[\s:,\-–—]*(?:the )?(?:gsoc |contributor |application |applications )*(?:application )?(?:deadline|due|closes?|closing)", after, re.I) and not START_CUE.search(before[-20:]):
            kind = "deadline"                                    # "March 30, 2027 - 18:00 UTC: GSoC contributor application deadline"
        elif re.match(r"^[\s:,\-–—]*(?:\d{1,2}:\d\d\s*)?(?:UTC|GMT|IST)?[\s:,\-–—]*(?:coding|the programme|the program|the fellowship|the internship|projects?)\s+(?:officially\s+)?(?:begins|starts|commences)", after, re.I):
            kind = "start"                                       # "May 24, 2027: Coding officially begins"
        elif DEADLINE_CUE.search(before) or (re.search(r"\bappl", before, re.I) and not START_CUE.search(before)):
            kind = "deadline"
        elif i in range_start:
            kind = "start"
        elif prev_kind == "start" and re.search(r"^\W*(?:to|through|until|[–—-])\W*$", before, re.I):
            kind = "end"
        elif START_CUE.search(before):
            kind = "start"
        elif END_CUE.search(before):
            kind = "end"
        else:
            continue
        prev_kind = kind
        out.append((kind, d, prec, assumed, s))
    return out


def _end_of_month(d: date) -> date:
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1).fromordinal(date(d.year + (d.month == 12), d.month % 12 + 1, 1).toordinal() - 1)


# ---------------------------------------------------------------- main
def extract(text: str, *, title: str = "", location: str = "", remote_mode: str = "", reference: date | None = None) -> list[Req]:
    reqs: list[Req] = []
    seen: set[tuple] = set()
    scope = ""                                         # the degree row we are inside, if any

    def add(kind, level, value, sent, conf, method):
        if scope and kind in ("academic_year", "semesters", "cgpa", "graduation_year", "experience", "enrolment"):
            value, conf = {**value, "applies_to": scope}, "medium" if conf == "high" else conf
        r = Req(kind, level, value, sent[:300], conf, method)
        k = (kind, level, r.hash())
        if k not in seen:
            seen.add(k)
            reqs.append(r)

    docs: list[str] = []
    doc_ex = ""
    skill_sents: list[tuple[str, str, str]] = []
    ctx_country = lx.country_of(location)

    for section, sent in units(text):
        if DEGREE_ROW_RE.match(sent):
            scope = sent.strip(" :")
            continue
        if len(sent) > 80:
            scope = ""                                 # a full sentence ends the table
        if section == "about" and not re.search(r"\b(must|required|eligible|only)\b", sent, re.I):
            # promotional text yields no requirements, but a stated date or rolling flag is a fact wherever it appears
            for kind, d, prec, assumed, _ in _dates(sent, reference):
                if kind == "deadline" and assumed:
                    add("deadline", "fact", {"date": None, "month": d.month, "day": d.day, "year_unresolved": True}, sent, "low", "date-phrase")
                    continue
                if kind == "deadline" and prec == "month":
                    d = _end_of_month(d)
                add(kind, "fact", {"date": d.isoformat(), "precision": prec, "year_assumed": assumed}, sent,
                    "low" if assumed else ("high" if prec == "day" else "medium"), "date-phrase")
            if ROLLING_RE.search(sent):
                add("deadline", "fact", {"rolling": True}, sent, "high", "rolling-phrase")
            continue
        level = _level(sent, section)
        strong_elig = bool(MAND_CUE.search(sent)) or section in ("mandatory", "preferred")

        for v in _year_values(sent):
            lv = "preferred" if PREF_CUE.search(sent) else (level if level != "inferred" or "disallowed" not in v else "mandatory")
            if lv == "inferred" and ("disallowed" in v or "min" in v or "max" in v):
                lv = "mandatory"                       # an explicit bound / exclusion is a restriction even without a cue word
            add("academic_year", lv, v, sent, _conf(lv, sent, strong_elig) if "disallowed" not in v else "high", "year-phrase")

        if not re.search(r"\b(gpa|cgpa)\b", sent, re.I):
            for rx in (GRAD_RE, GRAD_RE2):
                m = rx.search(sent)
                if m:
                    ys = [int(y) for y in re.findall(r"20\d\d", m.group(0))]
                    c = m.groupdict().get("c") or ""
                    tail = (m.groupdict().get("tail") or "").lower()
                    if "later" in tail or "after" in tail:
                        v = {"min": min(ys)}
                    elif "earlier" in tail or "before" in tail:
                        v = {"max": max(ys)}
                    elif len(ys) == 2 and re.search(r"to|through|-|–", c):
                        v = {"min": min(ys), "max": max(ys)}
                    else:
                        v = {"allowed": sorted(set(ys))}
                    lv = level if level != "inferred" else ("mandatory" if re.search(r"\bonly\b", sent, re.I) else "inferred")
                    add("graduation_year", lv, v, sent, _conf(lv, sent, strong_elig), "graduation-phrase")
                    break

        if (sm := SEMESTER_RE.search(sent)):
            n = sm.group("n").lower()
            add("semesters", level, {"completed_min": int(n) if n.isdigit() else _CARD.get(n) or _ORDNUM[n]}, sent, _conf(level, sent, strong_elig), "semester-phrase")

        m = CGPA_RE.search(sent) or CGPA_RE2.search(sent)
        tiers = [t for t in GPA_TIER_RE.finditer(sent) if INST_RE.search(t.group("who"))] if m else []
        if tiers:       # different cut-offs for different institutions: keep each with whom it applies to; none decides eligibility by itself
            for t in tiers:
                add("cgpa", level, {"min": float(t.group(1)), "scale": 10.0, "scale_inferred": True, "applies_to": t.group("who").strip()}, sent, "medium", "cgpa-by-institution")
        elif m:
            x, s_ = float(m.group(1)), (float(m.group(2)) if m.group(2) else None)
            inferred_scale = s_ is None
            if s_ is None and x > 4.5:
                s_ = 10.0 if x <= 10 else 100.0
            elif s_ is None:
                s_ = 4.0
            if 0 < x <= (s_ or 100):
                add("cgpa", level, {"min": x, "scale": s_, "scale_inferred": inferred_scale}, sent,
                    "medium" if inferred_scale or level == "inferred" else _conf(level, sent, strong_elig), "cgpa-phrase")
        elif re.search(r"aggregate|marks|percentage|academic|throughout|score|semesters?", sent, re.I) and (pm := PCT_RE.search(sent)) and 33 <= float(pm.group(1)) <= 100:
            add("cgpa", level, {"min": float(pm.group(1)), "scale": 100.0, "scale_inferred": False}, sent, _conf(level, sent, strong_elig), "percentage-phrase")

        if NO_EXP_RE.search(sent):
            add("experience", "mandatory", {"years": 0}, sent, "high", "no-experience-phrase")
        else:
            m = EXP_RE.search(sent)
            if m and int(m.group(1)) > 0:
                add("experience", level, {"years": int(m.group(1))}, sent, _conf(level, sent, strong_elig), "years-experience")

        if STUDENT_WORDS.search(sent):
            lv_words = [k for k, rx in LEVELS.items() if re.search(rf"\b(?:{rx})", sent, re.I)]
            if lv_words and not re.search(r"\b(?:knowledge|skills?|experience|coursework|level)\b.*\b(?:master|degree)", sent, re.I):
                lv = level if level != "inferred" else ("mandatory" if re.search(r"\bonly\b", sent, re.I) else "inferred")
                add("education_level", lv, {"allowed": sorted(lv_words)}, sent, _conf(lv, sent, strong_elig), "level-phrase")
        if GRADUATED_RE.search(sent):
            add("enrolment", level, {"required": "graduated"}, sent, _conf(level, sent, strong_elig), "graduated-phrase")
        elif ENROLLED_RE.search(sent) and re.search(r"\b(?:university|college|degree|program|programme|bachelor|master|ph\.?d|undergrad|student)", sent, re.I):
            add("enrolment", level, {"required": "enrolled"}, sent, _conf(level, sent, strong_elig), "enrolled-phrase")

        if GLOBAL_RE.search(sent):
            add("residency", "mandatory" if level != "inferred" else "preferred", {"regions": ["global"], "countries": []}, sent, "high", "global-phrase")
        else:
            for rx in RESIDENCY_RES:
                m = rx.search(sent)
                if m:
                    cs, rs = lx.places_in(m.group("p"))
                    if cs or rs:
                        lv = "mandatory" if level != "preferred" else "preferred"
                        add("residency", lv, {"countries": sorted(cs), "regions": sorted(rs)}, sent, "high" if MAND_CUE.search(sent) or "only" in sent.lower() else "medium", "residency-phrase")
                    break
        if CITIZEN_RE.search(sent) and not GLOBAL_RE.search(sent) and not re.search(r"\bnon-?\w+\s+(?:citizens?|nationals?)", sent, re.I):
            cs, rs = lx.places_in(sent)
            if cs or rs:
                lv = "preferred" if PREF_CUE.search(sent) else ("mandatory" if (MAND_CUE.search(sent) or section == "mandatory") else "inferred")
                add("citizenship", lv, {"countries": sorted(cs), "regions": sorted(rs)}, sent, "high" if lv == "mandatory" else "low", "citizenship-phrase")
        for rx in WORKAUTH_RES:
            m = rx.search(sent)
            if m:
                cs, rs = lx.places_in(m.group("p"))
                if cs or rs:
                    lv = "preferred" if PREF_CUE.search(sent) else "mandatory"
                    add("work_authorisation", lv, {"countries": sorted(cs), "regions": sorted(rs), "sponsorship": None}, sent, "high", "work-auth-phrase")
                break
        else:
            if NOSPONSOR_RE.search(sent):
                cs, rs = lx.places_in(sent)
                cs = cs or ({ctx_country} if ctx_country else set())
                add("work_authorisation", "mandatory", {"countries": sorted(cs), "regions": sorted(rs), "sponsorship": False}, sent,
                    "high" if cs else "medium", "no-sponsorship-phrase")

        # skills
        if section != "about":
            ss = lx.skills_in(URL_RE.sub(" ", sent))
            if ss:
                skill_sents.append((section, sent, level))
                alt = len(ss) >= 2 and re.search(r"\bor\b|one of|any of|either|such as|e\.g\.", sent, re.I) and level != "inferred"
                for s_ in ss:
                    v = {"skill": s_}
                    if alt:
                        v["any_of"] = sorted(ss)
                    add("skill", level, v, sent, _conf(level, sent, strong_elig) if level != "inferred" else "low", "skill-lexicon")
            ds = lx.disciplines_in(sent)
            if ds and re.search(r"\b(major|majoring|studying|pursuing|enrolled|degree|background|field|discipline|students? (?:of|in|from)|programme|program|b\.?tech|bachelor|master)", sent, re.I) \
                    and (STUDENT_WORDS.search(sent)) and level != "inferred":
                loose = bool(re.search(r"related|equivalent|similar|relevant|such as|e\.g\.|or a|including|any|other", sent, re.I))
                strict = bool(re.search(r"\b(only|must be|required)\b", sent, re.I)) and not loose
                add("discipline", level, {"allowed": sorted(ds), "or_related": loose}, sent, "high" if strict else "medium", "discipline-phrase")


        # commitments: workload, minimum age, language, time zone (kept as requirements so the checklist lists them; never guessed)
        if (hm := HOURS_RE.search(sent)):
            add("workload", level, {"hours_per_week_min": int(hm.group(1)), "hours_per_week_max": int(hm.group(2)) if hm.group(2) else None}, sent,
                _conf(level, sent, strong_elig), "hours-phrase")
        elif (ft := FULLTIME_RE.search(sent)) and re.search(r"\b(available|work|commit|candidates?|must|be)\b", sent, re.I):
            add("workload", level, {"full_time": True}, sent, _conf(level, sent, strong_elig), "fulltime-phrase")
        if (am := AGE_RE.search(sent)) and re.search(r"\b(age|old|years)\b", sent, re.I) and 14 <= int(am.group(1) or am.group(2)) <= 30:
            add("age", level, {"min": int(am.group(1) or am.group(2)) + (1 if re.search(r"over the age|older than", sent, re.I) else 0)}, sent,
                _conf(level, sent, strong_elig), "age-phrase")
        if re.search(r"\b(?:be\s+)?eligible to work in the country\b", sent, re.I):
            add("work_authorisation", level, {"countries": [], "regions": [], "sponsorship": None, "own_country_of_residence": True}, sent,
                _conf(level, sent, strong_elig), "work-eligibility-phrase")
        if (lm := LANG_RE.search(sent)):
            add("language", level, {"language": (lm.group(1) or lm.group(2)).lower()}, sent, _conf(level, sent, strong_elig), "language-phrase")
        if (tm := TZ_RE.search(sent)):
            add("timezone", level, {"zones": sorted(set(re.findall(r"ET|PT|GMT|IST|UTC|CET|EST|PST", tm.group(1))))}, sent, _conf(level, sent, strong_elig), "timezone-phrase")

        # facts
        for kind, d, prec, assumed, _ in _dates(sent, reference):
            if kind == "deadline" and assumed:
                # a deadline written without a year is NEVER given a year: the posting date and today's date are not evidence of which year it means
                add("deadline", "fact", {"date": None, "month": d.month, "day": d.day, "year_unresolved": True}, sent, "low", "date-phrase")
                continue
            if kind == "deadline" and prec == "month":
                d = _end_of_month(d)
            add(kind, "fact", {"date": d.isoformat(), "precision": prec, "year_assumed": assumed}, sent,
                "low" if assumed else ("high" if prec == "day" else "medium"), "date-phrase")
        if ROLLING_RE.search(sent):
            add("deadline", "fact", {"rolling": True}, sent, "high", "rolling-phrase")
        m = TERM_RE.search(sent)
        if m:
            y1 = int(m.group(2))
            y2 = (int(str(y1)[:2] + m.group(3)) if m.group(3) else None)
            add("term", "fact", {"season": m.group(1).lower().replace("autumn", "fall"), "year": y1, "year_end": y2}, sent, "high", "term-phrase")
        elif (m := TERM_RE2.search(sent)):
            add("term", "fact", {"season": m.group(1).lower(), "year": None, "year_end": None}, sent, "medium", "term-phrase")
        if DURATION_CTX.search(sent):
            m = DURATION_RE.search(sent)
            if m:
                lo = int(m.group(1)); hi = int(m.group(2)) if m.group(2) else lo
                k = {"m": 4.33, "d": 1 / 7}.get(m.group(3)[0].lower(), 1)
                if m.group(3)[0].lower() != "d" or lo >= 14:             # "within 5 days" is not a programme length
                    add("duration", "fact", {"weeks_min": round(lo * k), "weeks_max": round(hi * k)}, sent, "high", "duration-phrase")
        if UNPAID_RE.search(sent):
            add("compensation", "fact", {"paid": False}, sent, "high", "pay-phrase")
        elif (m := PAY_RE.search(sent)):
            add("compensation", "fact", {"paid": True, "amount": m.group("amt").strip(), "period": (m.group("per") or "").lower()}, sent, "high", "pay-phrase")
        elif PAID_RE.search(sent):
            add("compensation", "fact", {"paid": True, "amount": "", "period": ""}, sent, "medium", "pay-phrase")
        if DOC_RE.search(sent) and DOC_CTX.search(sent):
            docs += [re.sub(r"[ée]", "e", d.lower()) for d in DOC_RE.findall(sent)]
            doc_ex = doc_ex or sent

    if docs:
        add("documents", "fact", {"documents": sorted(set(re.sub(r"curriculum vitae", "cv", re.sub(r"resum.*", "resume", re.sub(r"transcripts", "transcript", d))) for d in docs))}, doc_ex, "medium", "document-phrase")

    # title-level facts
    if SENIOR_RE.search(title):
        add("experience", "inferred", {"years": 3, "from_title": SENIOR_RE.search(title).group(1).lower()}, title, "low", "title-seniority")
    mode = remote_mode or ({"remote": "remote", "hybrid": "hybrid", "onsite": "onsite"}.get(
        next(iter(re.findall(r"\b(remote|hybrid|on-?site)\b", f"{title} {location}", re.I)), "").lower().replace("-", ""), ""))
    if mode:
        add("work_mode", "fact", {"mode": mode}, f"work mode field: {remote_mode}"[:300] if remote_mode else f"title/location: {title} | {location}"[:300],
            "high" if remote_mode else "medium", "mode-field")
    if location.strip():
        add("work_location", "fact", {"location": location.strip(), "country": ctx_country, "mode": mode or None}, f"location field: {location.strip()}"[:300], "high", "location-field")
    return reqs
