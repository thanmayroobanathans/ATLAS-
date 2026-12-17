from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models as m
from ..audit import audit
from ..db import get_db
from ..dedup import domain_of
from ..http import FetchError, check_host_public
from ..intel import pipeline  # noqa: F401  (registers the 'research_company' task)
from ..intel.profile import build_profile, load_evidence, relevance
from ..tasks import enqueue
from .deps import current_user

router = APIRouter()


def _company(db: Session, cid: int) -> m.Company:
    c = db.get(m.Company, cid)
    if not c:
        raise HTTPException(404, "Company not found")
    return c


@router.get("/companies/{cid}")
def company_profile(cid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    c = _company(db, cid)
    cp = build_profile(db, c)
    return {"profile": cp, "relevance": relevance(db, u, c, cp)}


@router.get("/companies/{cid}/evidence")
def company_evidence(cid: int, field: str = "", current_only: bool = False, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    _company(db, cid)
    rows, _ = load_evidence(db, cid)
    return [r for r in rows if (not field or r["field"] == field) and (r["current"] or not current_only)]


@router.get("/companies/{cid}/contacts")
def company_contacts(cid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    _company(db, cid)
    return [{"id": k.id, "email": k.email, "name": k.name, "role": k.role, "source_url": k.source_url}
            for k in db.scalars(select(m.Contact).where(m.Contact.company_id == cid).order_by(m.Contact.id))]


class WebsiteIn(BaseModel):
    website: str = Field(min_length=4, max_length=500)


@router.put("/companies/{cid}/website")
def set_website(cid: int, b: WebsiteIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Attach the organisation's official website (only if none is set). Research then checks it matches the company."""
    c = _company(db, cid)
    if c.website:
        raise HTTPException(409, "Website already set")
    url = b.website if "//" in b.website else "https://" + b.website
    try:
        check_host_public(url)
    except FetchError as e:
        raise HTTPException(422, str(e))
    dom = domain_of(url)
    other = db.scalar(select(m.Company).where(m.Company.domain == dom))
    if other and other.id != c.id:
        raise HTTPException(409, f"Domain already belongs to company #{other.id} ({other.name})")
    c.website, c.domain = url, dom
    audit(db, "company.website_set", user_id=u.id, entity="company", entity_id=c.id, website=url)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "Domain already in use")
    return {"id": c.id, "website": c.website, "domain": c.domain}


class ResearchIn(BaseModel):
    max_pages: int = Field(10, ge=1, le=20)


@router.post("/companies/{cid}/research", status_code=202)
def research(cid: int, b: ResearchIn = ResearchIn(), u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    c = _company(db, cid)
    if not c.website:
        raise HTTPException(422, "Set the organisation's official website first (PUT /companies/{id}/website).")
    t = enqueue(db, "research_company", {"company_id": c.id, "max_pages": b.max_pages}, user_id=u.id)
    audit(db, "research.start", user_id=u.id, entity="company", entity_id=c.id, task_id=t.id)
    return {"task_id": t.id}


class BatchIn(BaseModel):
    limit: int = Field(20, ge=1, le=100)
    stale_days: int = Field(30, ge=1)


@router.post("/companies/research", status_code=202)
def research_batch(b: BatchIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Queue research for companies with a website that were never researched or are stale."""
    from ..models import now
    stale = now() - timedelta(days=b.stale_days)
    cs = db.scalars(select(m.Company).where(m.Company.website != "", (m.Company.researched_at.is_(None)) | (m.Company.researched_at < stale))
                    .order_by(m.Company.id).limit(b.limit)).all()
    ids = [enqueue(db, "research_company", {"company_id": c.id}, user_id=u.id).id for c in cs]
    audit(db, "research.batch", user_id=u.id, queued=len(ids))
    return {"queued": len(ids), "task_ids": ids}


@router.post("/companies/{cid}/rebuild")
def rebuild_evidence(cid: int, apply: bool = False, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Recompute evidence from stored page snapshots (no network). apply=false only reports differences."""
    return pipeline.rebuild(db, _company(db, cid), apply=apply)


@router.get("/tasks/{tid}")
def get_task(tid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    t = db.get(m.Task, tid)
    if not t or t.user_id != u.id:
        raise HTTPException(404)
    return {"id": t.id, "type": t.type, "status": t.status, "attempts": t.attempts, "last_error": t.last_error, "result": t.result}
