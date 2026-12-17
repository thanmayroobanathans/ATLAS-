"""The student as the evaluator sees them: facts from the profile, never guesses.

Anything the profile does not state stays None / empty and is reported as 'unknown' by the evaluator. In particular
citizenship and work authorisation are NEVER derived from `country`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..eligibility import lexicon as lx
from ..eligibility.extract import PROGRAM_YEARS
from ..intel.profile import _terms


@dataclass
class Student:
    today: date
    degree: str = ""
    university: str = ""
    country: str | None = None            # lower-case canonical country name, or None
    citizenship: str | None = None
    work_auth: list[str] = field(default_factory=list)
    graduation_year: int | None = None
    academic_year: int | None = None
    cgpa: float | None = None
    cgpa_scale: float | None = None
    experience_years: float | None = None
    level: str | None = None              # undergraduate | masters | phd
    disciplines: set[str] = field(default_factory=set)
    skills: set[str] = field(default_factory=set)
    skill_text: str = ""
    terms: list[str] = field(default_factory=list)
    projects: list[dict] = field(default_factory=list)
    duration_min: int | None = None
    duration_max: int | None = None
    preferred_locations: list[str] = field(default_factory=list)
    work_modes: list[str] = field(default_factory=list)

    @staticmethod
    def _ay_start(d: date) -> int:
        return d.year if d.month >= 7 else d.year - 1          # academic years run 1 July -> 30 June (assumption, see DECISIONS)

    def year_at(self, d: date) -> int | None:
        """Year of study on date d. Needs graduation_year (preferred) or academic_year as of today; else None."""
        if self.graduation_year:
            return self._ay_start(d) - (self.graduation_year - PROGRAM_YEARS) + 1
        if self.academic_year:
            return self.academic_year + (self._ay_start(d) - self._ay_start(self.today))
        return None

    def missing_facts(self) -> list[dict]:
        """Profile facts that, if absent, stop a requirement from being evaluated."""
        need = [("graduation_year", self.graduation_year, "graduation-year restrictions and year-of-study at the start date"),
                ("citizenship", self.citizenship, "citizenship restrictions"),
                ("work_authorisation", self.work_auth, "work-authorisation requirements"),
                ("cgpa", self.cgpa, "minimum-CGPA requirements"),
                ("cgpa_scale", self.cgpa_scale, "comparing your CGPA with a posting's scale"),
                ("experience_years", self.experience_years, "minimum-experience requirements"),
                ("country", self.country, "location and residency requirements"),
                ("degree", self.degree, "discipline and education-level requirements")]
        return [{"field": f, "limits": why} for f, v, why in need if v in (None, "", [])]


def _level(degree: str) -> str | None:
    d = degree.lower()
    if re.search(r"ph\.?\s?d|doctor", d):
        return "phd"
    if re.search(r"\bm\.?\s?tech|\bm\.?\s?sc|\bmsc|\bmaster|\bmba|\bm\.?e\b", d):
        return "masters"
    if re.search(r"\bb\.?\s?tech|\bb\.?\s?e\b|\bb\.?\s?sc|\bbsc|bachelor|undergrad|\bb\.?a\b", d):
        return "undergraduate"
    return None


def canon_skills(strings: list[str]) -> set[str]:
    out = set()
    for s in strings:
        hit = lx.skills_in(s)
        out |= set(hit) if hit else ({s.strip().lower()} if s.strip() else set())
    return out


def load(db: Session, user: m.User, today: date) -> Student:
    p = user.profile
    projects = db.scalars(select(m.Project).where(m.Project.user_id == user.id).order_by(m.Project.id)).all()
    plist = [{"id": x.id, "title": x.title, "skills": sorted(canon_skills(list(x.skills or []))),
              "text": f"{x.title} {x.description}"} for x in projects]
    skills = canon_skills([*p.tech_skills, *p.nontech_skills, *p.certifications])
    for x in plist:                                   # skills demonstrated by a project count as possessed only if listed on it
        skills |= set(x["skills"])
    country = lx.country_of(p.country or "") if p.country else None
    cit = lx.country_of(p.citizenship or "") or (p.citizenship.strip().lower() or None) if p.citizenship else None
    wa = []
    for a in p.work_authorisation or []:
        wa.append(lx.country_of(a) or str(a).strip().lower())
    return Student(
        today=today, degree=p.degree or "", university=p.university or "", country=country, citizenship=cit, work_auth=wa,
        graduation_year=p.graduation_year, academic_year=p.academic_year or None, cgpa=p.cgpa, cgpa_scale=p.cgpa_scale,
        experience_years=p.experience_years, level=_level(p.degree or ""),
        disciplines=lx.expand_disciplines(lx.disciplines_in(p.degree or "")), skills=skills,
        skill_text=" ".join([x["text"] for x in plist] + list(p.achievements) + list(p.research_interests)).lower(),
        terms=_terms(p, projects), projects=plist, duration_min=p.duration_weeks_min, duration_max=p.duration_weeks_max,
        preferred_locations=[str(x).lower() for x in p.preferred_locations], work_modes=[str(x).lower() for x in p.work_modes])


def skill_status(st: Student, skill: str, any_of: list[str] | None = None) -> str:
    """possessed | partial | missing for one skill (or the best of an any_of group)."""
    best = "missing"
    for s in (any_of or [skill]):
        if s in st.skills:
            return "possessed"
        fam = [f for f, members in lx.FAMILIES.items() if s in members]
        mentioned = bool(re.search(rf"(?<![A-Za-z]){re.escape(s)}(?![A-Za-z])", st.skill_text)) or \
            any(re.search(rx, st.skill_text) for rx in [lx.SKILLS.get(s, "")] if rx and s not in ("r", "c"))
        sibling = any(o in st.skills for f in fam for o in lx.FAMILIES[f] if o != s)
        if mentioned or sibling:
            best = "partial"
    return best
