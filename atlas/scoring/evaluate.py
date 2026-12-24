"""Eligibility evaluation: requirements x student -> checks -> classification A-E.

THE HARD CONSTRAINT. A check can only be 'violated' (and so make the opportunity ineligible) when ALL hold:
    level == mandatory  AND  status == verified  AND  confidence == high
Any weaker violation becomes 'unclear' ("possible disqualifier"). A skill gap is never a violation, and nothing
here reads a score: eligibility is decided before, and independently of, scoring.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from ..eligibility import lexicon as lx
from . import student as S

ELIGIBILITY_KINDS = ["academic_year", "graduation_year", "cgpa", "experience", "education_level", "enrolment", "discipline",
                     "residency", "citizenship", "work_authorisation",
                     "workload", "age", "language", "timezone", "semesters"]
CLASSES = {"A": "eligible", "B": "potentially_eligible", "C": "ineligible", "D": "unverified", "E": "speculative"}
CLASS_MEANING = {
    "A": "Eligible: every verified mandatory requirement is satisfied and none is unmet.",
    "B": "Potentially eligible: no verified disqualifier, but some requirements are unclear, unstated or only weakly evidenced.",
    "C": "Ineligible: a verified, high-confidence mandatory requirement is not satisfied.",
    "D": "Unverified: too little information to assess eligibility.",
    "E": "Speculative: no advertised vacancy has been established (open-application / interest / research lead).",
}


@dataclass
class Check:
    kind: str
    level: str
    result: str                 # satisfied | violated | unclear | gap
    reason: str
    req_id: int | None = None
    value: dict | None = None
    source_url: str = ""
    excerpt: str = ""
    confidence: str = ""
    status: str = ""
    conflict: bool = False

    def asdict(self) -> dict:
        return self.__dict__.copy()


def _hard(r: dict) -> bool:
    return r["level"] == "mandatory" and r["status"] == "verified" and r["confidence"] == "high"


def _mk(r: dict, result: str, reason: str) -> Check:
    return Check(r["kind"], r["level"], result, reason, r.get("id"), r["value"], r["source_url"], r["excerpt"], r["confidence"], r["status"])


def _violation(r: dict, reason: str) -> Check:
    """Downgrade a violation that is not verified+high+mandatory to 'unclear'."""
    if _hard(r):
        return _mk(r, "violated", reason)
    if r["level"] != "mandatory":
        return _mk(r, "unclear", f"{reason} (only {r['level']}: not a disqualifier)")
    return _mk(r, "unclear", f"possible disqualifier, but evidence is {r['status']} / {r['confidence']} confidence: {reason}")


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


# ---------------------------------------------------------------- per-kind evaluators
def _year(st: S.Student, r: dict, start: date | None) -> Check:
    v = r["value"]
    y_now = st.year_at(st.today)
    if y_now is None:
        return _mk(r, "unclear", "your year of study is not known (add graduation_year to the profile)")
    y_start = st.year_at(start) if start else None
    if "disallowed" in v:
        if y_now in v["disallowed"]:
            return _violation(r, f"year {y_now} students are excluded (excluded years: {v['disallowed']})")
        return _mk(r, "satisfied", f"year {y_now} is not an excluded year")
    ok = (lambda y: y in v["allowed"]) if "allowed" in v else (lambda y: y >= v["min"]) if "min" in v else (lambda y: y <= v["max"])
    want = v.get("allowed") or v.get("min") or v.get("max")
    if ok(y_now):
        return _mk(r, "satisfied", f"you are in year {y_now}; the posting asks for {_fmt_year(v)}")
    if y_start is not None and y_start != y_now and ok(y_start):
        return _mk(r, "unclear", f"you are in year {y_now} now but will be in year {y_start} at the start date; the posting asks for {_fmt_year(v)}")
    return _violation(r, f"you are in year {y_now}; the posting asks for {_fmt_year(v)}")


def _fmt_year(v: dict) -> str:
    if "allowed" in v:
        return "year " + "/".join(map(str, v["allowed"]))
    if "min" in v:
        return f"year {v['min']} or above"
    if "max" in v:
        return f"year {v['max']} or below"
    return str(v)


def _grad(st: S.Student, r: dict) -> Check:
    v, g = r["value"], st.graduation_year
    if g is None:
        return _mk(r, "unclear", "graduation_year is not in the profile")
    ok = (g in v["allowed"]) if "allowed" in v else (v.get("min", -1) <= g <= v.get("max", 9999))
    return _mk(r, "satisfied", f"you graduate in {g}") if ok else _violation(r, f"you graduate in {g}; the posting restricts graduation to {v}")


def _cgpa(st: S.Student, r: dict) -> Check:
    v = r["value"]
    if st.cgpa is None or not st.cgpa_scale:
        return _mk(r, "unclear", "your CGPA and its scale are not in the profile")
    need, mine = v["min"] / v["scale"], st.cgpa / st.cgpa_scale
    if mine + 1e-9 >= need:
        return _mk(r, "satisfied", f"CGPA {st.cgpa}/{st.cgpa_scale:g} meets the minimum {v['min']}/{v['scale']:g}")
    return _violation(r, f"CGPA {st.cgpa}/{st.cgpa_scale:g} is below the minimum {v['min']}/{v['scale']:g}"
                      + (" (the posting did not state its scale; it was inferred)" if v.get("scale_inferred") else ""))


def _exp(st: S.Student, r: dict) -> Check:
    n = r["value"]["years"]
    if r["level"] == "inferred":
        return _mk(r, "unclear", f"title suggests ~{n}y experience ('{r['value'].get('from_title')}'); inferred only, never a disqualifier")
    if n == 0:
        return _mk(r, "satisfied", "the posting says no prior experience is required")
    if st.experience_years is None:
        return _mk(r, "unclear", f"posting asks for {n}+ years; your experience_years is not in the profile")
    return _mk(r, "satisfied", f"{st.experience_years:g}y meets {n}y") if st.experience_years >= n else _violation(r, f"posting asks for {n}+ years; you have {st.experience_years:g}")


def _edu(st: S.Student, r: dict) -> Check:
    if not st.level:
        return _mk(r, "unclear", "your degree level is not clear from the profile")
    ok = st.level in r["value"]["allowed"]
    return _mk(r, "satisfied", f"{st.level} is accepted") if ok else _violation(r, f"posting is for {r['value']['allowed']}; you are {st.level}")


def _enrol(st: S.Student, r: dict) -> Check:
    if not st.degree:
        return _mk(r, "unclear", "your enrolment status is not clear from the profile")
    if r["value"]["required"] == "enrolled":
        return _mk(r, "satisfied", "you are enrolled in a degree")
    return _violation(r, "the posting is for graduates; you are still a student")


def _disc(st: S.Student, r: dict) -> Check:
    if not st.disciplines:
        return _mk(r, "unclear", "your discipline could not be read from the degree")
    allowed = set(r["value"]["allowed"])
    if st.disciplines & allowed:
        return _mk(r, "satisfied", f"your discipline ({', '.join(sorted(st.disciplines & allowed))}) is listed")
    if r["value"].get("or_related"):
        return _mk(r, "unclear", f"posting lists {sorted(allowed)} 'or related'; whether your degree counts is not stated")
    return _violation(r, f"posting lists {sorted(allowed)}; your degree maps to {sorted(st.disciplines)}")


def _covers(country: str | None, countries: list[str], regions: list[str]) -> bool:
    return bool(country) and (lx.place_covers(country, set(countries), set(regions)))


def _resid(st: S.Student, r: dict) -> Check:
    v = r["value"]
    if "global" in v["regions"]:
        return _mk(r, "satisfied", "open to applicants worldwide")
    if not st.country:
        return _mk(r, "unclear", "your country is not in the profile")
    if _covers(st.country, v["countries"], v["regions"]):
        return _mk(r, "satisfied", f"you are in {st.country}, which is covered")
    return _violation(r, f"posting requires residence in {v['countries'] + v['regions']}; you are in {st.country}")


def _cit(st: S.Student, r: dict) -> Check:
    v = r["value"]
    if not st.citizenship:
        return _mk(r, "unclear", "citizenship is not in the profile (it is never assumed from your country)")
    if _covers(st.citizenship, v["countries"], v["regions"]):
        return _mk(r, "satisfied", f"citizenship {st.citizenship} is accepted")
    return _violation(r, f"posting requires citizenship of {v['countries'] + v['regions']}; profile says {st.citizenship}")


def _auth(st: S.Student, r: dict) -> Check:
    v = r["value"]
    if not v["countries"] and not v["regions"]:
        return _mk(r, "unclear", "the work location the authorisation refers to is not stated")
    held = [c for c in [st.citizenship, *st.work_auth] if c]
    if any(_covers(c, v["countries"], v["regions"]) for c in held):
        return _mk(r, "satisfied", "you hold the required work authorisation")
    if not held:
        return _mk(r, "unclear", "work authorisation is not in the profile")
    return _violation(r, f"posting requires authorisation to work in {v['countries'] + v['regions']}; profile lists {held}")


def _confirm(st: S.Student, r: dict) -> Check:
    """Commitments (hours, age, language, time zone) are not in the profile: always 'unclear' until the student confirms. Never assumed satisfied."""
    return _mk(r, "unclear", f"needs your confirmation ({r['kind']}): {r['excerpt'][:120]}")


EVAL = {"semesters": _confirm, "workload": _confirm, "age": _confirm, "language": _confirm, "timezone": _confirm, "graduation_year": _grad, "cgpa": _cgpa, "experience": _exp, "education_level": _edu, "enrolment": _enrol, "discipline": _disc,
        "residency": _resid, "citizenship": _cit, "work_authorisation": _auth}
# kinds where two mandatory rows can contradict each other
CONFLICT_KINDS = {"academic_year", "graduation_year", "education_level", "discipline", "residency", "citizenship", "work_authorisation", "enrolment"}


def evaluate(st: S.Student, reqs: list[dict]) -> list[Check]:
    start = None
    for r in reqs:
        if r["kind"] == "start":
            start = _d(r["value"]["date"]) if start is None else min(start, _d(r["value"]["date"]))
    checks: list[Check] = []
    for r in reqs:
        if r["value"].get("applies_to"):         # stated for one group of applicants only: never decides for everyone
            checks.append(_mk(r, "unclear", f"this condition applies only to: {r['value']['applies_to']}. Confirm whether that is you: {r['excerpt'][:120]}"))
        elif r["kind"] == "academic_year":
            checks.append(_year(st, r, start))
        elif r["kind"] in EVAL:
            checks.append(EVAL[r["kind"]](st, r))
        elif r["kind"] == "skill":
            status = S.skill_status(st, r["value"]["skill"], r["value"].get("any_of"))
            res = {"possessed": "satisfied", "partial": "unclear", "missing": "gap"}[status]
            label = "/".join(r["value"].get("any_of") or [r["value"]["skill"]])
            checks.append(_mk(r, res, {"possessed": f"you have {label}", "partial": f"{label}: only partially demonstrated (related skill or project text)",
                                       "missing": f"{label} is not in your profile"}[status]))
            checks[-1].value = {**r["value"], "status": status}
    # conflicting mandatory requirements of the same kind -> neither side decides
    for kind in CONFLICT_KINDS:
        mand = [c for c in checks if c.kind == kind and c.level == "mandatory"]
        if {c.result for c in mand} >= {"satisfied", "violated"}:
            for c in mand:
                if c.result == "violated":
                    c.result, c.conflict = "unclear", True
                    c.reason = f"CONFLICTING mandatory {kind} requirements in the posting; not treated as a disqualifier. ({c.reason})"
    return checks


# ---------------------------------------------------------------- location, deadline, access
def location_state(st: S.Student, reqs: list[dict]) -> dict:
    """accessible: True (remote/in-country, no violated residency) | False | None, plus a note. Never a disqualifier by itself."""
    mode = next((r["value"]["mode"] for r in reqs if r["kind"] == "work_mode"), None)
    loc = next((r["value"] for r in reqs if r["kind"] == "work_location"), None)
    country = loc.get("country") if loc else None
    if mode == "remote":
        if country and st.country and country != st.country:
            return {"accessible": None, "mode": mode, "note": f"remote role listed for {country}; eligibility to work from {st.country} is not stated"}
        return {"accessible": True, "mode": mode, "note": "remote"}
    if country and st.country:
        if country == st.country:
            return {"accessible": True, "mode": mode or "unspecified", "note": f"located in {country}"}
        return {"accessible": False, "mode": mode or "unspecified", "note": f"requires presence in {country} (relocation / visa not established)"}
    return {"accessible": None, "mode": mode, "note": "location or your country is unknown"}


def deadline_state(reqs: list[dict], today: date) -> dict:
    """open | rolling | closed | unresolved_year | unknown. Only `open` (future dated) and `rolling` are actionable.
    A dated deadline that has passed closes the opportunity even if the page also says applications are reviewed on a rolling basis.
    A deadline written without a year is never resolved: state `unresolved_year`, not actionable until a person confirms the year."""
    dl = [r for r in reqs if r["kind"] == "deadline"]
    ends = [_d(r["value"]["date"]) for r in reqs if r["kind"] == "end"]
    rolling = any(r["value"].get("rolling") for r in dl)
    dates = [_d(r["value"]["date"]) for r in dl if r["value"].get("date")]
    yearless = [r for r in dl if r["value"].get("year_unresolved")]
    if dates:
        future = [d for d in dates if d >= today]
        if future:
            d = max(future)
            return {"state": "open", "date": d.isoformat(), "estimated": False, "days_left": (d - today).days, "note": "deadline is in the future",
                    "conflict": len(set(dates)) > 1, "rolling_also_stated": rolling, "actionable": True}
        return {"state": "closed", "date": max(dates).isoformat(), "estimated": False, "days_left": (max(dates) - today).days,
                "note": "the stated deadline has passed", "actionable": False}
    if yearless:
        v = yearless[0]["value"]
        return {"state": "unresolved_year", "date": None, "estimated": False, "month": v["month"], "day": v["day"],
                "note": f"the page gives a deadline of {v['day']}/{v['month']} without a year; the year is not guessed. Confirm on the page.", "actionable": False}
    if rolling:
        if ends and max(ends) < today:
            return {"state": "closed", "date": max(ends).isoformat(), "estimated": False, "note": "the programme's stated end date has passed", "actionable": False}
        return {"state": "rolling", "date": None, "estimated": False, "note": "rolling applications; no fixed deadline", "actionable": True}
    if ends and max(ends) < today:
        return {"state": "closed", "date": max(ends).isoformat(), "estimated": False, "note": "the programme's stated end date has passed", "actionable": False}
    return {"state": "unknown", "date": None, "estimated": False, "note": "no deadline stated", "actionable": False}


def classify(category: str, checks: list[Check], description_len: int, loc: dict | None = None) -> tuple[str, list[str]]:
    if category in ("speculative", "interest", "research"):
        return "E", ["No advertised vacancy was established (category: %s). Company relevance is not an opening." % category]
    elig = [c for c in checks if c.kind in ELIGIBILITY_KINDS and c.level == "mandatory"]
    viol = [c for c in elig if c.result == "violated"]
    if viol:
        return "C", [f"{c.kind}: {c.reason}" for c in viol]
    unclear = [c for c in elig if c.result == "unclear"]
    sat = [c for c in elig if c.result == "satisfied"]
    if unclear:
        return "B", [f"{c.kind}: {c.reason}" for c in unclear]
    if sat:
        if loc and loc.get("accessible") is False:          # presence in another country is an implicit condition: not proven satisfiable
            return "B", [f"location: {loc['note']}"] + [f"{c.kind}: {c.reason}" for c in sat]
        return "A", [f"{c.kind}: {c.reason}" for c in sat]
    if description_len >= 300:
        return "B", ["The posting states no verifiable eligibility conditions: nothing disqualifies you, and nothing has been confirmed either."]
    return "D", ["Not enough posting text to establish eligibility."]
