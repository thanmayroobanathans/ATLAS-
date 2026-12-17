"""Profile completeness: which stated facts are missing, and exactly which stored requirements they leave unevaluated."""
from __future__ import annotations

from sqlalchemy.orm import Session

from .. import models as m
from . import service
from . import student as S

# profile fact -> requirement kinds it is needed to evaluate
NEEDED_FOR = {"graduation_year": ["academic_year", "graduation_year"], "cgpa": ["cgpa"], "cgpa_scale": ["cgpa"], "experience_years": ["experience"],
              "citizenship": ["citizenship"], "work_authorisation": ["work_authorisation"], "country": ["residency"],
              "degree": ["discipline", "education_level"]}
PREFERENCE_FIELDS = [("tech_skills", "skills used to match skill requirements"), ("research_interests", "relevance scoring"),
                     ("career_goals", "relevance scoring"), ("preferred_industries", "relevance scoring")]


def report(db: Session, user: m.User) -> dict:
    today = service.today_utc()
    st = S.load(db, user, today)
    missing = st.missing_facts()
    assessed = service.all_assessments(db, user, today)
    prof = user.profile
    elig_total = 8
    known = elig_total - len(missing)
    out = []
    for f in missing:
        kinds = NEEDED_FOR.get(f["field"], [])
        affected = [{"opportunity_id": a["opportunity"]["id"], "title": a["opportunity"]["title"], "company": a["opportunity"]["company"],
                     "kind": c["kind"], "excerpt": c.get("excerpt", "")}
                    for a in assessed for c in a["checks"] if c["kind"] in kinds and c["level"] == "mandatory" and c["result"] == "unclear"]
        out.append({"field": f["field"], "limits": f["limits"], "stored_requirements_left_unclear": len(affected), "examples": affected[:5]})
    prefs = [{"field": k, "known": bool(getattr(prof, k, None)), "used_for": why} for k, why in PREFERENCE_FIELDS]
    return {"eligibility_facts": {"known": known, "total": elig_total, "percent": round(100 * known / elig_total), "missing": out},
            "preference_facts": prefs,
            "year_of_study_today": st.year_at(today),
            "note": "Only facts you stated count as known. ATLAS never derives citizenship or work authorisation from your country, and "
                    "an 'unclear' check may also come from weak posting evidence, not only from a missing fact."}
