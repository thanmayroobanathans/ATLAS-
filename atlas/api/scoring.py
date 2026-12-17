"""Eligibility, scoring, queues, pipelines, skill gaps and the application tracker. All per-user; ATLAS never sends or submits anything."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models as m
from ..audit import audit
from ..db import get_db
from ..scoring import score as sc
from ..scoring import brief as briefs
from ..scoring import service
from .deps import current_user

router = APIRouter()

STATUSES = ["discovered", "researching", "shortlisted", "preparing", "ready_to_apply", "applied", "interview", "rejected", "accepted", "withdrawn"]
# status -> statuses it may be reached from (None = from anywhere)
NEEDS_FROM = {"interview": {"applied", "interview"}, "accepted": {"applied", "interview", "accepted"}}


def _opp(db: Session, oid: int) -> m.Opportunity:
    o = db.get(m.Opportunity, oid)
    if not o:
        raise HTTPException(404, "Opportunity not found")
    return o


@router.post("/matches/refresh")
def refresh(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Re-extract requirements where the posting changed, then (re)assess every opportunity for this user and store the matches."""
    return service.refresh_matches(db, u)


@router.get("/opportunities/{oid}/assessment")
def assessment(oid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    return service.assess(db, u, _opp(db, oid))


@router.post("/opportunities/{oid}/rebuild-requirements")
def rebuild(oid: int, apply: bool = False, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """apply=false: report whether the stored requirements are reproducible from the stored posting. apply=true: reconcile them."""
    o = _opp(db, oid)
    r = service.rebuild_requirements(db, o, apply=apply)
    if apply:
        audit(db, "requirements.rebuild", user_id=u.id, entity="opportunity", entity_id=oid, **{k: r[k] for k in ("added", "removed", "changed")})
    return r


@router.get("/queues")
def get_queues(include_leads: bool = True, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    return service.queues(db, u, include_leads=include_leads)[0]


@router.get("/queues/{name}")
def get_queue(name: str, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    if name not in sc.QUEUES:
        raise HTTPException(404, f"Unknown queue. One of: {', '.join(sc.QUEUES)}")
    return service.queues(db, u)[0]["queues"][name]


@router.get("/pipelines/{name}")
def get_pipeline(name: str, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    if name not in ("winter", "summer"):
        raise HTTPException(404, "Pipeline must be 'winter' or 'summer'")
    return service.pipeline(db, u, name)


@router.get("/skill-gaps")
def get_skill_gaps(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    return service.skill_gaps(db, u)


@router.get("/student/readiness")
def readiness(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Which profile facts are missing and what that stops ATLAS from evaluating."""
    from ..scoring.student import load
    st = load(db, u, service.today_utc())
    return {"missing": st.missing_facts(), "year_of_study_today": st.year_at(st.today),
            "note": "Missing facts make requirements 'unclear' (class B); ATLAS never guesses them."}


@router.get("/student/completeness")
def completeness(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    from ..scoring import completeness as cp
    return cp.report(db, u)


class LeadIn(BaseModel):
    note: str = Field("", max_length=2000)


@router.post("/companies/{cid}/speculative-lead", status_code=201)
def speculative_lead(cid: int, body: LeadIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Turn a company-level lead into a trackable *speculative* record (class E). It is never a vacancy."""
    c = db.get(m.Company, cid)
    if not c:
        raise HTTPException(404, "Company not found")
    o, created = service.create_speculative_lead(db, u, c, body.note)
    return {"opportunity_id": o.id, "created": created, "category": o.category, "note": "No vacancy is claimed."}


# ---------------------------------------------------------------- application tracker
class ApplicationIn(BaseModel):
    opportunity_id: int
    resume_id: int | None = None
    contact_id: int | None = None
    notes: str = Field("", max_length=5000)
    follow_up_at: datetime | None = None
    override_ineligible: bool = False


class ApplicationPatch(BaseModel):
    status: str | None = None
    resume_id: int | None = None
    contact_id: int | None = None
    notes: str | None = Field(None, max_length=5000)
    follow_up_at: datetime | None = None
    cover_letter: str | None = None
    cover_letter_status: str | None = None
    confirm_applied: bool = False


def _app_dict(db: Session, a: m.Application) -> dict:
    o = db.get(m.Opportunity, a.opportunity_id)
    return {"id": a.id, "organisation": o.company.name, "company_id": o.company_id, "position": o.title, "opportunity_id": o.id,
            "application_url": a.application_url, "deadline": a.deadline, "eligibility": a.eligibility, "priority_score": a.priority_score,
            "status": a.status, "resume_id": a.resume_id, "cover_letter_status": a.cover_letter_status, "contact_id": a.contact_id,
            "follow_up_at": a.follow_up_at, "notes": a.notes, "created_at": a.created_at, "approved_at": a.approved_at, "submitted_at": a.submitted_at}


def _snapshot(a: m.Application, asm: dict) -> None:
    a.eligibility = asm["classification"]["label"]
    a.priority_score = asm["score"]["priority_score"]
    d = asm["deadline"].get("date")
    a.deadline = datetime.fromisoformat(d).replace(tzinfo=timezone.utc) if d else None
    a.application_url = asm["opportunity"]["apply_url"] or ""


def _suggest_contact(db: Session, company_id: int) -> int | None:
    cs = db.scalars(select(m.Contact).where(m.Contact.company_id == company_id).order_by(m.Contact.id)).all()
    pref = [c for c in cs if any(w in c.role.lower() for w in ("recruit", "talent", "hr", "hiring", "intern", "campus", "people", "career"))]
    return (pref or cs or [None])[0].id if (pref or cs) else None


@router.get("/applications/statuses")
def statuses():
    return {"statuses": STATUSES, "notes": {"applied": "Set only by you, with confirm_applied=true. ATLAS never submits an application or sends an email."}}


@router.get("/applications")
def list_applications(status: str = "", u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(m.Application).where(m.Application.user_id == u.id).order_by(m.Application.priority_score.desc(), m.Application.id)
    if status:
        if status not in STATUSES:
            raise HTTPException(422, f"status must be one of {STATUSES}")
        q = q.where(m.Application.status == status)
    return [_app_dict(db, a) for a in db.scalars(q).all()]


@router.post("/applications", status_code=201)
def create_application(body: ApplicationIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    o = _opp(db, body.opportunity_id)
    asm = service.assess(db, u, o)
    if asm["classification"]["code"] == "C" and not body.override_ineligible:
        raise HTTPException(409, {"message": "Ineligible: a verified mandatory requirement is not satisfied. Set override_ineligible=true to track it anyway.",
                                  "reasons": asm["classification"]["reasons"]})
    resume_id = body.resume_id
    if resume_id is not None:
        r = db.get(m.Resume, resume_id)
        if not r or r.user_id != u.id:
            raise HTTPException(404, "Resume not found")
    else:
        d = db.scalar(select(m.Resume).where(m.Resume.user_id == u.id, m.Resume.is_default.is_(True)))
        resume_id = d.id if d else None
    contact_id = body.contact_id
    if contact_id is not None:
        c = db.get(m.Contact, contact_id)
        if not c or c.company_id != o.company_id:
            raise HTTPException(404, "Contact not found for this company")
    else:
        contact_id = _suggest_contact(db, o.company_id)
    a = m.Application(user_id=u.id, opportunity_id=o.id, resume_id=resume_id, contact_id=contact_id, notes=body.notes,
                      follow_up_at=body.follow_up_at, status="discovered")
    _snapshot(a, asm)
    try:
        with db.begin_nested():
            db.add(a)
            db.flush()
    except IntegrityError:
        raise HTTPException(409, "You are already tracking this opportunity")
    audit(db, "application.create", user_id=u.id, entity="application", entity_id=a.id, opportunity_id=o.id,
          eligibility=a.eligibility, override=bool(body.override_ineligible and asm["classification"]["code"] == "C"))
    return _app_dict(db, a)


def _mine(db: Session, u: m.User, aid: int) -> m.Application:
    a = db.get(m.Application, aid)
    if not a or a.user_id != u.id:
        raise HTTPException(404, "Application not found")
    return a


@router.get("/applications/{aid}")
def get_application(aid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    return _app_dict(db, _mine(db, u, aid))


@router.patch("/applications/{aid}")
def patch_application(aid: int, body: ApplicationPatch, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    a = _mine(db, u, aid)
    data = body.model_dump(exclude_unset=True)
    if "resume_id" in data and data["resume_id"] is not None:
        r = db.get(m.Resume, data["resume_id"])
        if not r or r.user_id != u.id:
            raise HTTPException(404, "Resume not found")
    if "contact_id" in data and data["contact_id"] is not None:
        c = db.get(m.Contact, data["contact_id"])
        if not c or c.company_id != db.get(m.Opportunity, a.opportunity_id).company_id:
            raise HTTPException(404, "Contact not found for this company")
    if "cover_letter_status" in data and data["cover_letter_status"] not in ("none", "drafted", "approved"):
        raise HTTPException(422, "cover_letter_status must be none, drafted or approved")
    st = data.get("status")
    if st:
        if st not in STATUSES:
            raise HTTPException(422, f"status must be one of {STATUSES}")
        if st == "applied" and not body.confirm_applied:
            raise HTTPException(422, "ATLAS never submits applications. Set confirm_applied=true to record that YOU submitted this one.")
        if st in NEEDS_FROM and a.status not in NEEDS_FROM[st]:
            raise HTTPException(409, f"Cannot move from '{a.status}' to '{st}': it must have been applied first")
        now = datetime.now(timezone.utc)
        if st == "ready_to_apply":
            a.approved_at = a.approved_at or now
        if st == "applied":
            a.submitted_at = a.submitted_at or now
        audit(db, "application.status", user_id=u.id, entity="application", entity_id=a.id, old=a.status, new=st)
        a.status = st
    for k in ("resume_id", "contact_id", "notes", "follow_up_at", "cover_letter", "cover_letter_status"):
        if k in data:
            setattr(a, k, data[k] if data[k] is not None or k in ("resume_id", "contact_id", "follow_up_at") else getattr(a, k))
    if "cover_letter" in data and data["cover_letter"] and "cover_letter_status" not in data and a.cover_letter_status == "none":
        a.cover_letter_status = "drafted"
    return _app_dict(db, a)


@router.post("/applications/{aid}/refresh")
def refresh_application(aid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Re-snapshot eligibility, priority score, deadline and URL from the latest assessment."""
    a = _mine(db, u, aid)
    _snapshot(a, service.assess(db, u, db.get(m.Opportunity, a.opportunity_id)))
    return _app_dict(db, a)


@router.delete("/applications/{aid}", status_code=204)
def delete_application(aid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    a = _mine(db, u, aid)
    audit(db, "application.delete", user_id=u.id, entity="application", entity_id=a.id)
    db.delete(a)


@router.get("/opportunities/{oid}/brief")
def application_brief(oid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    return briefs.build(db, u, _opp(db, oid))


@router.get("/briefs")
def top_briefs(limit: int = 5, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Briefs for the highest-priority confirmed vacancies (from stored matches; refresh them first). Speculative leads are excluded."""
    limit = max(1, min(limit, 20))
    rows = db.scalars(select(m.Match).join(m.Opportunity, m.Opportunity.id == m.Match.opportunity_id)
                      .where(m.Match.user_id == u.id, m.Opportunity.category == "confirmed", m.Match.priority_score > 0)
                      .order_by(m.Match.priority_score.desc()).limit(limit)).all()
    return {"count": len(rows), "briefs": [briefs.build(db, u, db.get(m.Opportunity, r.opportunity_id)) for r in rows]}
