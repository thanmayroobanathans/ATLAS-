"""Source intelligence: adapters (incl. pending ones), recorded fetch attempts, stored snapshots and user-supplied snapshot import."""
from __future__ import annotations

from fastapi.responses import PlainTextResponse
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..reports import source_report
from ..sources import adapters, capture
from .deps import current_user

router = APIRouter()


@router.get("/sources/adapters")
def list_adapters(u: m.User = Depends(current_user)):
    return adapters.listing()


@router.get("/fetch-attempts")
def fetch_attempts(outcome: str | None = None, live: bool | None = None, limit: int = Query(100, le=500),
                   u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(m.FetchAttempt).where(m.FetchAttempt.user_id == u.id)
    if outcome:
        q = q.where(m.FetchAttempt.outcome == outcome)
    if live is not None:
        q = q.where(m.FetchAttempt.is_live.is_(live))
    rows = db.scalars(q.order_by(m.FetchAttempt.id.desc()).limit(limit)).all()
    summary = dict(db.execute(select(m.FetchAttempt.outcome, func.count()).where(m.FetchAttempt.user_id == u.id).group_by(m.FetchAttempt.outcome)).all())
    return {"summary": summary, "attempts": [{"id": a.id, "url": a.url, "host": a.host, "outcome": a.outcome, "http_status": a.http_status,
                                              "detail": a.detail, "is_live": a.is_live, "snapshot_id": a.snapshot_id, "attempted_at": a.attempted_at} for a in rows]}


@router.get("/snapshots/{sid}")
def get_snapshot(sid: int, include_body: bool = False, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(m.OpportunitySnapshot, sid)
    if not s:
        raise HTTPException(404, "Snapshot not found")
    d = {"id": s.id, "url": s.url, "final_url": s.final_url, "fetched_at": s.fetched_at, "content_hash": s.content_hash,
         "content_type": s.content_type, "retrieval": s.retrieval, "is_live": s.is_live, "bytes": len(s.body or "")}
    if include_body:
        d["body"] = s.body
    return d


class ImportIn(BaseModel):
    url: str = Field(min_length=8, max_length=1000, description="Where you saved the page from (provenance only; ATLAS does not fetch it)")
    html: str = Field(min_length=1, max_length=2_000_000)
    company_name: str = Field(min_length=1, max_length=200)
    website: str = ""


@router.post("/snapshots/import", status_code=201)
def import_snapshot(b: ImportIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Store a page you saved yourself and, if it holds an explicit internship posting, register it. Never marked live."""
    r = capture.register(db, u, b.url, b.html, b.company_name, b.website, "imported")
    db.commit()
    return r


@router.get("/reports/opportunities")
def opportunity_report(format: str = "json", limit: int = Query(50, le=200), u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    r = source_report.build(db, u, limit)
    return PlainTextResponse(source_report.to_markdown(r), media_type="text/markdown") if format == "md" else r
