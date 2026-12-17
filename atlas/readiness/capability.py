"""Capability readiness: what the programme expects the student to be able to DEMONSTRATE, versus what the student's own evidence shows.

Strictly separate from formal eligibility. Evidence statuses (never 'verified' unless ATLAS has inspected the artefact itself):
  public_tests_run     : as public_inspected, and ATLAS also ran the project's own test suite (description contains "TESTS RUN"); the result is recorded verbatim
  public_inspected     : a recorded project with a public URL whose files ATLAS actually read (description starts "INSPECTED"); tests not run
  public_self_reported : a project/skill the student recorded, with a public URL (ATLAS has not inspected it)
  private_self_reported: recorded but no public URL: an interviewer or mentor cannot see it
  none                 : no recorded evidence
Gaps are turned into tasks that improve an EXISTING project first."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from .service import programme


def _norm(s: str) -> str:
    return s.strip().lower()


def evidence(db: Session, user: m.User) -> dict:
    projects = db.scalars(select(m.Project).where(m.Project.user_id == user.id)).all()
    skills = {_norm(s.name) for s in db.scalars(select(m.Skill).where(m.Skill.user_id == user.id)).all()}
    return {"projects": projects, "skills": skills}


def assess(db: Session, user: m.User, opp: m.Opportunity) -> list[dict]:
    ev = evidence(db, user)
    out = []
    for exp in programme(opp).get("capability", []):
        want = {_norm(x) for x in exp["skills"]}
        backing = [p for p in ev["projects"] if want & {_norm(x) for x in (p.skills or [])}]
        public = [p for p in backing if p.url]
        inspected = [p for p in public if (p.description or "").startswith("INSPECTED")]
        tested = [p for p in inspected if "TESTS RUN" in (p.description or "")]
        status = "public_tests_run" if tested else "public_inspected" if inspected else "public_self_reported" if public else "private_self_reported" if backing else "none"
        if status == "none" and want & ev["skills"]:
            status = "private_self_reported"          # a skill is claimed, but no project backs it
        if status in ("public_tests_run", "public_inspected", "public_self_reported"):
            task = None
        elif backing:
            p = backing[0]
            task = (f"Improve your existing project '{p.title}' so a reviewer can see it: a public page or repository that states what it does, how it was checked and "
                    f"how to reproduce it (for code: README, tests, licence), then record the link. Needed: {exp['needs']}.")
        else:
            task = f"No recorded evidence yet. Needed: {exp['needs']}. Prefer extending one of your existing projects to creating a new one."
        out.append({"id": exp["id"], "expectation": exp["text"], "status": status, "projects": [p.title for p in (public or backing)],
                    "task": task, "source_url": exp["source_url"]})
    return out


def preparation(opp: m.Opportunity) -> list[dict]:
    """Curated preparation steps. Always labelled advice (the organisation did not state them) and always built on an EXISTING project."""
    return programme(opp).get("preparation", [])
