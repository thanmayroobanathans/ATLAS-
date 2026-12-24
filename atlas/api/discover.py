from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models as m
from ..audit import audit
from ..db import get_db
from ..discovery.query import matches_spec, parse_instruction
from ..discovery.runner import validate_source
from ..discovery.india import organisations, seed_india
from ..discovery.starter import STARTER, seed_starter
from ..discovery.sources import SOURCES
from ..tasks import enqueue
from .deps import current_user

router = APIRouter()


class SourceIn(BaseModel):
    kind: str
    name: str = Field(min_length=1, max_length=200)
    config: dict
    enabled: bool = True


def source_dict(s: m.Source) -> dict:
    return {"id": s.id, "kind": s.kind, "name": s.name, "config": s.config, "enabled": s.enabled,
            "last_run_at": s.last_run_at, "last_status": s.last_status}


@router.get("/sources")
def list_sources(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    return {"kinds": sorted(SOURCES),
            "sources": [source_dict(s) for s in db.scalars(select(m.Source).where(m.Source.user_id == u.id).order_by(m.Source.id))]}


@router.post("/sources", status_code=201)
def add_source(b: SourceIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        validate_source(b.kind, b.config)
    except ValueError as e:
        raise HTTPException(422, str(e))
    s = m.Source(user_id=u.id, **b.model_dump())
    db.add(s)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "A source with this kind and name already exists")
    audit(db, "source.create", user_id=u.id, entity="source", entity_id=s.id, kind=b.kind)
    return source_dict(s)


@router.post("/sources/starter")
def add_starter_sources(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Add the built-in starter set of official public job boards (idempotent). They only say where to look; they are not results."""
    n = seed_starter(db, u.id)
    audit(db, "source.starter", user_id=u.id, added=n)
    return {"added": n, "starter": [{"kind": k, "name": nm} for k, nm, _ in STARTER]}


@router.post("/sources/india")
def add_india_sources(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Add the India registry's official programme pages (idempotent). They only say where to look; they are not results."""
    n = seed_india(db, u.id)
    audit(db, "source.india", user_id=u.id, added=n)
    return {"added": n, "organisations": organisations()}


@router.delete("/sources/{sid}", status_code=204)
def delete_source(sid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(m.Source, sid)
    if not s or s.user_id != u.id:
        raise HTTPException(404)
    db.delete(s)


class SearchIn(BaseModel):
    instruction: str = Field(min_length=3, max_length=1000)
    expand: bool = True        # also find organisations working on the topic and add their official careers pages as sources


@router.post("/search", status_code=202)
def start_search(b: SearchIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Natural-language instruction -> parsed spec -> background discovery over the user's enabled sources."""
    spec = parse_instruction(b.instruction)
    seeded = 0
    if not db.scalar(select(func.count()).select_from(m.Source).where(m.Source.user_id == u.id)):
        seeded = seed_starter(db, u.id)   # a fresh install has no sources, so "run discovery" would do nothing: start from the built-in set
    n = db.scalar(select(func.count()).select_from(m.Source).where(m.Source.user_id == u.id, m.Source.enabled.is_(True)))
    t = enqueue(db, "discover", {"spec": spec, "expand": b.expand}, user_id=u.id)
    audit(db, "search.start", user_id=u.id, entity="task", entity_id=t.id, instruction=b.instruction[:200])
    return {"task_id": t.id, "spec": spec, "sources_queued": n,
            "note": (f"Added {seeded} starter sources (official public job boards) because you had none. " if seeded else "") if n else "No sources are enabled."}


def opp_dict(o: m.Opportunity) -> dict:
    return {"id": o.id, "title": o.title, "company": o.company.name, "company_id": o.company_id, "location": o.location,
            "remote_mode": o.remote_mode, "category": o.category, "url": o.url, "apply_url": o.apply_url, "source": o.source,
            "source_url": o.source_url, "posted_at": o.posted_at, "first_seen_at": o.first_seen_at,
            "last_seen_at": o.last_seen_at, "seen_in": o.requirements.get("seen_in", [])}


@router.get("/search/{task_id}")
def search_results(task_id: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    t = db.get(m.Task, task_id)
    if not t or t.user_id != u.id or t.type != "discover":
        raise HTTPException(404)
    spec = t.payload.get("spec") or parse_instruction("")
    opps = [o for o in db.scalars(select(m.Opportunity).join(m.Company).order_by(m.Opportunity.id.desc()))
            if matches_spec(spec, o.title, o.description, o.location, o.remote_mode)]
    return {"status": t.status, "error": t.last_error, "stats": t.result, "spec": spec, "results": [opp_dict(o) for o in opps]}


SORTS = {"newest": m.Opportunity.first_seen_at.desc(), "title": m.Opportunity.title, "seen": m.Opportunity.last_seen_at.desc()}


def _opp_query(q, category, remote, source, company_id, sort):
    stmt = select(m.Opportunity).join(m.Company)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(m.Opportunity.title.ilike(like), m.Opportunity.description.ilike(like), m.Company.name.ilike(like)))
    if category:
        stmt = stmt.where(m.Opportunity.category == category)
    if remote:
        stmt = stmt.where(m.Opportunity.remote_mode == remote)
    if source:
        stmt = stmt.where(m.Opportunity.source == source)
    if company_id:
        stmt = stmt.where(m.Opportunity.company_id == company_id)
    return stmt.order_by(SORTS.get(sort, SORTS["newest"]))


@router.get("/opportunities")
def list_opportunities(q: str = "", category: str = "", remote: str = "", source: str = "", company_id: int = 0,
                       sort: str = "newest", limit: int = Query(50, le=500), offset: int = 0,
                       u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = _opp_query(q, category, remote, source, company_id, sort)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    return {"total": total, "items": [opp_dict(o) for o in db.scalars(stmt.limit(limit).offset(offset))]}


@router.get("/opportunities/export.csv")
def export_opportunities(q: str = "", category: str = "", u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "company", "title", "category", "location", "remote_mode", "url", "source", "source_url", "first_seen_at"])
    for o in db.scalars(_opp_query(q, category, "", "", 0, "newest")):
        w.writerow([o.id, o.company.name, o.title, o.category, o.location, o.remote_mode, o.url, o.source, o.source_url, o.first_seen_at])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=opportunities.csv"})


@router.get("/companies")
def list_companies(q: str = "", limit: int = Query(100, le=500), u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(m.Company, func.count(m.Opportunity.id)).outerjoin(m.Opportunity).group_by(m.Company.id).order_by(m.Company.name)
    if q:
        stmt = stmt.where(m.Company.name.ilike(f"%{q}%"))
    return [{"id": c.id, "name": c.name, "domain": c.domain, "website": c.website, "industry": c.industry,
             "location": c.location, "careers_url": c.careers_url, "opportunities": n} for c, n in db.execute(stmt.limit(limit))]
