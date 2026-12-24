from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..dedup import upsert_company, upsert_opportunity
from ..http import Fetcher, FetchError
from ..models import Source, Task, now
from ..sources.adapters import PENDING_ADAPTERS
from ..sources.recorder import DbRecorder
from ..tasks import handler
from .signals import remote_mode
from .sources import REQUIRED, SOURCES

log = logging.getLogger("atlas.discovery")


def validate_source(kind: str, config: dict) -> None:
    if kind in PENDING_ADAPTERS:
        raise ValueError(f"source kind {kind!r} is a pending adapter: {PENDING_ADAPTERS[kind]['reason']}")
    if kind not in SOURCES:
        raise ValueError(f"unknown source kind {kind!r}; choose from {sorted(SOURCES)}")
    missing = [k for k in REQUIRED[kind] if not config.get(k)]
    if missing:
        raise ValueError(f"{kind} source needs config keys: {missing}")
    if not config.get("company_name"):
        raise ValueError("config.company_name is required (the organisation the source belongs to)")


def run_source(db: Session, src: Source, fetcher: Fetcher) -> dict:
    rec = DbRecorder(src.user_id, src.id)
    fetcher.recorder = rec
    stats = {"found": 0, "new": 0, "updated": 0, "error": ""}
    try:
        jobs = SOURCES[src.kind](src.config, fetcher)
    except FetchError as e:  # robots/blocked/network: recorded, never bypassed
        stats["error"] = str(e)
        jobs = []
    except Exception as e:  # noqa: BLE001 - one broken source must not stop the others
        log.exception("source %s failed", src.name)
        stats["error"] = f"{type(e).__name__}: {e}"
        jobs = []
    if jobs:
        company = upsert_company(db, src.config["company_name"], src.config.get("website", ""),
                                 industry=src.config.get("industry", ""), location=src.config.get("company_location", ""),
                                 careers_url=src.config.get("url", "") if src.kind == "career_page" else "")
        for j in jobs:
            opp, created = upsert_opportunity(
                db, company, title=j.title, url=j.url or j.source_url, source=src.kind, source_url=j.source_url,
                category=j.category, description=j.description, location=j.location, apply_url=j.apply_url,
                posted_at=j.posted_at, remote_mode=remote_mode(j.title, j.location, j.description))
            if snap := rec.snapshots.get(j.evidence_url or j.source_url):
                opp.snapshot_id = snap
            stats["found"] += 1
            stats["new" if created else "updated"] += 1
            try:   # extract requirements + their evidence now, so a discovered posting is inspectable without anyone opening it first
                from ..scoring.service import ensure_requirements
                with db.begin_nested():
                    ensure_requirements(db, opp)
            except Exception:  # noqa: BLE001 - extraction trouble must not lose the discovered posting
                log.exception("requirement extraction failed for %s", opp.title)
    fetcher.recorder = None
    src.last_run_at = now()
    src.last_status = stats["error"] or f"ok: {stats['found']} found, {stats['new']} new"
    audit(db, "discovery.source_run", actor="agent:discovery", user_id=src.user_id, entity="source", entity_id=src.id, **stats)
    return stats


def run_discovery(db: Session, user_id: int, source_ids: list[int] | None = None, fetcher: Fetcher | None = None,
                  progress=None) -> dict:
    q = select(Source).where(Source.user_id == user_id, Source.enabled.is_(True))
    if source_ids:
        q = q.where(Source.id.in_(source_ids))
    own = fetcher is None
    fetcher = fetcher or Fetcher()
    try:
        per = {}
        for s in db.scalars(q).all():
            per[s.name] = run_source(db, s, fetcher)
            db.commit()   # SQLite has ONE writer: the retrieval recorder writes on its own connection while the next source is fetched,
            #               so no write transaction of ours may stay open across a fetch (it deadlocked: attempts/snapshots were lost).
            #               Committing per source also keeps finished sources if a later one crashes.
            if progress:
                progress()
    finally:
        if own:
            fetcher.close()
    return {"sources": per, "found": sum(v["found"] for v in per.values()), "new": sum(v["new"] for v in per.values()),
            "updated": sum(v["updated"] for v in per.values()),
            "errors": {k: v["error"] for k, v in per.items() if v["error"]}}


@handler("discover")
def discover_task(db: Session, t: Task) -> dict:
    from ..config import settings
    from ..tasks import heartbeat
    expansion = None
    spec = t.payload.get("spec") or {}
    if t.payload.get("expand") and settings.topic_expansion and (spec.get("keywords") or spec.get("raw")):
        from .topic import expand
        expansion = expand(db, t.user_id, spec)
    out = run_discovery(db, t.user_id, t.payload.get("source_ids"), progress=lambda: heartbeat(t.id))
    if expansion is not None:
        out["topic_expansion"] = expansion
    return out
