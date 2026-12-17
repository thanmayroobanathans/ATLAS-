"""Opportunity scoring (0-100), pipelines and the seven priority queues.

Scoring never decides eligibility: `priority_score` is forced to 0 for ineligible (C) and for closed opportunities, and
capped for unverified (D), speculative (E) and low-coverage assessments. There are NO acceptance probabilities anywhere.

Unknown components are excluded and the score is normalised over the weight that IS known, with `coverage` reported:
an unknown is never silently scored as 0 (or as 1).
"""
from __future__ import annotations

import re
from datetime import date

from ..intel.profile import _fields_of
from . import student as S

WEIGHTS = {"eligibility_compatibility": 30, "skills": 20, "academic_career_relevance": 15,
           "learning_potential": 15, "organisation_credibility": 10, "timing_feasibility": 10}
# ASSUMED vacation windows: the student's real vacation dates are not in the profile (see docs/DECISIONS.md #19)
WINDOWS = {"winter_2026_27": (date(2026, 12, 1), date(2027, 3, 31)), "summer_2027": (date(2027, 5, 1), date(2027, 9, 30))}
SHORT_TERM_WEEKS = 12
STRONG = 60
CAPS = {"D": 40, "E": 40}
LOW_COVERAGE, LOW_COVERAGE_CAP = 0.4, 50
FRESH_DAYS = 30

QUEUES = {
    "apply_immediately": {"n": 1, "title": "Apply immediately",
                          "criteria": "Class A (all verified mandatory requirements met); not closed; start/term falls in the winter 2026-27 window; accessible from your country; "
                                      "listing seen within 30 days; score >= 60; no missing mandatory skill."},
    "strong_match": {"n": 2, "title": "Strong match: prepare application",
                     "criteria": "Class A; not closed; score >= 60; no missing mandatory skill; (not in the winter window or timing unknown)."},
    "potential_match": {"n": 3, "title": "Potential match: investigate eligibility",
                        "criteria": "Class B or D (no verified disqualifier but unclear/unverified), or class A with score < 60; not closed."},
    "build_skills": {"n": 4, "title": "Build skills before applying",
                     "criteria": "Class A or B, in the current cycle, with at least one mandatory skill you do not have (a skill gap never makes you ineligible)."},
    "future_cycle": {"n": 5, "title": "Future application cycle",
                     "criteria": "A real posting (class A/B/D) whose start or term is after the winter window (e.g. summer 2027), or a company with a confirmed programme and no open posting yet."},
    "speculative_outreach": {"n": 6, "title": "Speculative outreach",
                             "criteria": "Class E: no advertised vacancy (open-application invitation, research lead, or a company-level lead). Approach as an assumption, never as a vacancy."},
    "ineligible": {"n": 7, "title": "Ineligible",
                   "criteria": "Class C: a verified, high-confidence mandatory requirement is not satisfied."},
    "closed": {"n": 8, "title": "Closed (not actionable)",
               "criteria": "Deadline or programme end has passed. Kept for reference; not a priority queue."},
}


def assign_pipeline(reqs: list[dict], today: date) -> dict:
    starts = [date.fromisoformat(r["value"]["date"]) for r in reqs if r["kind"] == "start"]
    ends = [date.fromisoformat(r["value"]["date"]) for r in reqs if r["kind"] == "end"]
    terms = [r["value"] for r in reqs if r["kind"] == "term" and r["value"].get("year")]
    wlo, whi = WINDOWS["winter_2026_27"]
    slo, shi = WINDOWS["summer_2027"]
    basis = None
    if starts:
        s = min(starts)
        basis = f"stated start date {s.isoformat()}"
        if ends and max(ends) < today:
            return {"pipeline": "expired", "basis": "stated end date has passed"}
        if wlo <= s <= whi:
            return {"pipeline": "winter_2026_27", "basis": basis}
        if slo <= s <= shi:
            return {"pipeline": "summer_2027", "basis": basis}
        return {"pipeline": "later" if s > shi else ("expired" if s < today and not ends else "unscheduled"), "basis": basis}
    for t in terms:
        y, y2 = t["year"], t.get("year_end")
        label = f"stated term {t['season']} {y}" + (f"-{str(y2)[-2:]}" if y2 else "")
        if t["season"] == "winter" and (y == 2026 or (y == 2027 and not y2)):
            return {"pipeline": "winter_2026_27", "basis": label}
        if t["season"] == "summer" and y == 2027:
            return {"pipeline": "summer_2027", "basis": label}
        if y >= 2028 or (y == 2027 and t["season"] in ("fall", "autumn")):
            return {"pipeline": "later", "basis": label}
        if y < 2026 or (y == 2026 and t["season"] in ("summer", "spring")):
            return {"pipeline": "expired", "basis": label}
    return {"pipeline": "unscheduled", "basis": "no start date or term stated"}


# ---------------------------------------------------------------- components
def _eligibility(checks) -> tuple[float | None, str]:
    elig = [c for c in checks if c.kind in ("academic_year", "graduation_year", "cgpa", "experience", "education_level", "enrolment",
                                            "discipline", "residency", "citizenship", "work_authorisation") and c.level == "mandatory"]
    if not elig:
        return None, "no mandatory eligibility conditions were stated"
    pts = {"satisfied": 1.0, "unclear": 0.0, "violated": 0.0}   # an unknown condition earns NOTHING: unknown is not eligible
    return sum(pts[c.result] for c in elig) / len(elig), f"{sum(c.result == 'satisfied' for c in elig)}/{len(elig)} mandatory conditions satisfied, {sum(c.result == 'unclear' for c in elig)} unclear"


def _skills(checks) -> tuple[float | None, str]:
    sk = [c for c in checks if c.kind == "skill"]
    if not sk:
        return None, "no skills stated in the posting"
    w = {"mandatory": 1.0, "preferred": 0.5, "inferred": 0.25}
    pts = {"satisfied": 1.0, "unclear": 0.5, "gap": 0.0}
    tot = sum(w[c.level] for c in sk)
    val = sum(w[c.level] * pts[c.result] for c in sk) / tot
    miss = [c.value["skill"] for c in sk if c.result == "gap" and c.level == "mandatory"]
    return val, f"{sum(c.result == 'satisfied' for c in sk)}/{len(sk)} skills held" + (f"; missing mandatory: {', '.join(miss)}" if miss else "")


def _relevance(st: S.Student, title: str, description: str, company_rel: float | None) -> tuple[float | None, str]:
    if not st.terms:
        return None, "profile has no skills/interests to compare against"
    text = f"{title}\n{description}"
    hits = [t for t in st.terms if re.search(rf"(?<![A-Za-z]){re.escape(t)}(?![A-Za-z])", text, re.I)]
    term_score = min(1.0, len(hits) / 4)
    u_fields, p_fields = _fields_of(" ".join(st.terms)), _fields_of(text)
    field_score = len(u_fields & p_fields) / len(u_fields) if u_fields else None
    posting = term_score if field_score is None else 0.6 * term_score + 0.4 * field_score
    val = posting if company_rel is None else 0.7 * posting + 0.3 * company_rel
    return val, f"matched terms: {', '.join(hits[:6]) or 'none'}; shared fields: {', '.join(sorted(u_fields & p_fields)) or 'none'}" + \
        ("" if company_rel is None else f"; company relevance {company_rel:.2f}")


LEARN_RE = re.compile(r"\b(mentor\w*|supervis\w*|train(?:ing)?|learn\w*|research|hands-on|real-world|capstone|publication|workshops?|portfolio|"
                      r"projects?|exposure|guidance|onboarding|rotation|shadow\w*)\b", re.I)
EARLY_RE = re.compile(r"no (?:prior )?experience|freshers?|first[- ]year|beginners?|all (?:years|levels)|students? (?:of|from) any|willing to learn", re.I)


def _learning(description: str, checks) -> tuple[float | None, str]:
    if len(description) < 200:
        return None, "posting too short to judge learning content"
    cues = {m.lower() for m in LEARN_RE.findall(description)}
    early = bool(EARLY_RE.search(description)) or any(c.kind == "experience" and c.value and c.value.get("years") == 0 for c in checks)
    val = min(1.0, len(cues) / 4) * 0.75 + (0.25 if early else 0)
    return val, f"{len(cues)} learning cues ({', '.join(sorted(cues)[:5])}); early-career friendly: {'yes' if early else 'not stated'}"


def credibility(cp: dict | None) -> tuple[float | None, str]:
    """From Milestone-3 evidence only. Assumed facts earn nothing; no research at all -> unknown (not zero)."""
    if not cp or not (cp["sources"] or any(v["state"] != "unknown" for v in cp["fields"].values())):
        return None, "company not researched yet"
    pts, why = 0.0, []

    def st(f):
        return cp["fields"][f]["state"]

    for f, w in (("website", .2), ("description", .2), ("industry", .15)):
        if st(f) == "verified":
            pts += w; why.append(f"{f} verified")
        elif st(f) == "partially_verified":
            pts += w * 0.6; why.append(f"{f} partially verified")
    prog = cp["internship_programme"]["state"]
    if prog in ("confirmed_programme", "confirmed_opening"):
        pts += .2; why.append("confirmed programme")
    elif prog == "open_applications_only":
        pts += .1; why.append("open applications only")
    if cp["contact"]:
        pts += .1; why.append("official contact")
    if cp["careers_page"]:
        pts += .1; why.append("careers page")
    if cp["locations"]:
        pts += .05; why.append("locations")
    pts -= .05 * len(cp["conflicts"])
    return max(0.0, min(1.0, pts)), "; ".join(why) + (f"; {len(cp['conflicts'])} conflicting field(s)" if cp["conflicts"] else "") if why else "no verified company facts"


def _timing(st: S.Student, dl: dict, loc: dict, reqs, pipeline: str) -> tuple[float | None, str]:
    parts, notes = [], []
    s = dl["state"]
    if s in ("open", "rolling", "possibly_closed", "closed"):
        v = {"closed": 0.0, "rolling": 0.9, "possibly_closed": 0.5}.get(s)
        if v is None:
            dleft = dl.get("days_left", 99)
            v = 1.0 if dleft >= 14 else 0.7 if dleft >= 7 else 0.4
        parts.append(v); notes.append(f"deadline {s}")
    if loc["accessible"] is True:
        parts.append(1.0); notes.append("accessible")
    elif loc["accessible"] is False:
        parts.append(0.1); notes.append("requires relocation")
    dur = next((r["value"] for r in reqs if r["kind"] == "duration"), None)
    if dur:
        lo, hi = st.duration_min, st.duration_max
        if lo or hi:
            fit = (not lo or dur["weeks_max"] >= lo) and (not hi or dur["weeks_min"] <= hi)
            parts.append(1.0 if fit else 0.3); notes.append(f"{dur['weeks_min']}-{dur['weeks_max']}w {'fits' if fit else 'outside'} your range")
        elif pipeline == "winter_2026_27":
            parts.append(1.0 if dur["weeks_max"] <= SHORT_TERM_WEEKS else 0.4); notes.append(f"{dur['weeks_max']}w in the winter window")
    if pipeline in ("winter_2026_27", "summer_2027"):
        parts.append(1.0); notes.append(f"dated in {pipeline}")
    elif pipeline in ("later",):
        parts.append(0.4); notes.append("later cycle")
    return (sum(parts) / len(parts) if parts else None), "; ".join(notes) or "no timing information"


def compute(st, *, title, description, category, checks, reqs, company_rel, cp, dl, loc, pipeline, cls) -> dict:
    comps = {}
    for key, fn in (("eligibility_compatibility", lambda: _eligibility(checks)), ("skills", lambda: _skills(checks)),
                    ("academic_career_relevance", lambda: _relevance(st, title, description, company_rel)),
                    ("learning_potential", lambda: _learning(description, checks)),
                    ("organisation_credibility", lambda: credibility(cp)),
                    ("timing_feasibility", lambda: _timing(st, dl, loc, reqs, pipeline))):
        v, why = fn()
        comps[key] = {"weight": WEIGHTS[key], "value": None if v is None else round(v, 3),
                      "points": None if v is None else round(v * WEIGHTS[key], 1), "known": v is not None, "why": why}
    known_w = sum(c["weight"] for c in comps.values() if c["known"])
    coverage = known_w / 100
    raw = round(100 * sum(c["value"] * c["weight"] for c in comps.values() if c["known"]) / known_w, 1) if known_w else None
    priority, notes = raw or 0.0, []
    if cls == "C":
        priority = 0.0; notes.append("Ineligible: priority is 0 regardless of the raw score (eligibility is a hard constraint).")
    else:
        if cls in CAPS and priority > CAPS[cls]:
            priority = float(CAPS[cls]); notes.append(f"Capped at {CAPS[cls]}: class {cls} has no confirmed vacancy / insufficient evidence.")
        if coverage < LOW_COVERAGE and priority > LOW_COVERAGE_CAP:
            priority = float(LOW_COVERAGE_CAP); notes.append(f"Capped at {LOW_COVERAGE_CAP}: only {coverage:.0%} of the score weight is known.")
        if dl["state"] == "unresolved_year" and priority > UNRESOLVED_YEAR_CAP:
            priority = float(UNRESOLVED_YEAR_CAP); notes.append(f"Capped at {UNRESOLVED_YEAR_CAP}: the deadline has no year, so nobody can act on it until it is confirmed.")
        if dl["state"] == "closed":
            priority = 0.0; notes.append("Closed: not actionable, priority 0.")
    return {"components": comps, "raw_score": raw, "priority_score": round(priority, 1), "coverage": round(coverage, 2), "notes": notes,
            "note": "A prioritisation heuristic over stated evidence. It is NOT a probability of acceptance."}


UNRESOLVED_YEAR_CAP = 25


def choose_queue(cls: str, dl: dict, pipeline: str, loc: dict, priority_raw: float | None, checks, fresh: bool, has_vacancy: bool = True) -> tuple[str, str]:
    if dl["state"] == "closed" or pipeline == "expired" or dl.get("actionable") is False and dl["state"] == "closed":
        return "closed", dl["note"] if dl["state"] == "closed" else "the programme's dates have passed"
    if cls == "C":
        return "ineligible", "a verified mandatory requirement is not satisfied"
    if cls == "E":
        return "speculative_outreach", "no advertised vacancy was established"
    if pipeline in ("summer_2027", "later"):
        return "future_cycle", f"starts in a later cycle ({pipeline})"
    missing = [c for c in checks if c.kind == "skill" and c.level == "mandatory" and c.result == "gap"]
    if cls in ("A", "B") and missing:
        return "build_skills", "missing mandatory skill(s): " + ", ".join(sorted({c.value['skill'] for c in missing}))
    strong = priority_raw is not None and priority_raw >= STRONG
    if cls == "A" and strong:
        if pipeline == "winter_2026_27" and loc["accessible"] is not False and fresh and dl.get("actionable") is True:
            return "apply_immediately", "eligible, open, in the winter window, accessible, score >= 60"
        return "strong_match", "eligible and score >= 60" + ("" if pipeline == "winter_2026_27" else "; timing not confirmed as winter 2026-27")
    if dl["state"] == "unresolved_year":
        return "potential_match", "the deadline is written without a year: confirm it on the official page before anything else"
    return "potential_match", "eligibility or fit not fully established: investigate before applying"
