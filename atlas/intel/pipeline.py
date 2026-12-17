"""Company research: fetch official pages (robots/SSRF-safe), snapshot them, derive evidence, upsert contacts.

Evidence is a pure function of stored snapshots (extract.extract_page), so rebuild() can always recompute it offline.
"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..dedup import upsert_contact
from ..http import Fetcher, FetchError
from ..models import Company, CompanyEvidence, CompanyPage, Contact, Task, now
from ..tasks import handler
from .extract import Ctx, Item, classify_links, extract_page, is_official, plan_pages, registrable

log = logging.getLogger("atlas.intel")
MAX_HTML = 300_000


def value_hash(v) -> str:
    return hashlib.sha1(json.dumps(v, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _ctx(company: Company, page: CompanyPage) -> Ctx:
    return Ctx(domain=company.domain or "", company_name=company.name, kind=page.kind, official=page.official)


def _store_page(db: Session, company: Company, url: str, final_url: str, kind: str, html: str, error: str) -> CompanyPage:
    h = hashlib.sha256(html.encode()).hexdigest() if not error else f"error:{error.split(':')[0]}"
    page = db.scalar(select(CompanyPage).where(CompanyPage.company_id == company.id, CompanyPage.url == url, CompanyPage.content_hash == h))
    if page:
        page.fetched_at = now()   # unchanged content re-confirmed
        return page
    official = is_official(final_url or url, company.domain or "")
    page = CompanyPage(company_id=company.id, url=url, final_url=final_url, kind=kind, official=official, content_hash=h,
                       html=html[:MAX_HTML], error=error[:500])
    db.add(page)
    db.flush()
    return page


def _store_evidence(db: Session, company: Company, page: CompanyPage, items: list[Item]) -> int:
    have = {(f, h) for f, h in db.execute(select(CompanyEvidence.field, CompanyEvidence.value_hash).where(CompanyEvidence.page_id == page.id))}
    new = 0
    for it in items:
        vh = value_hash(it.value)
        if (it.field, vh) in have:
            continue
        have.add((it.field, vh))
        db.add(CompanyEvidence(company_id=company.id, page_id=page.id, field=it.field, value=it.value, value_hash=vh,
                               source_url=page.final_url or page.url, retrieved_at=page.fetched_at, status=it.status,
                               confidence=it.confidence, method=it.method, excerpt=it.excerpt))
        new += 1
    db.flush()
    return new


def _fetch(f: Fetcher, url: str) -> tuple[str, str, str]:
    """-> (final_url, html, error). Errors are data: they are stored, never raised."""
    try:
        r = f.get(url)
        ctype = r.headers.get("content-type", "")
        if "html" not in ctype and "xml" not in ctype and ctype:
            return str(r.request.url), "", f"nothtml: {ctype}"
        return str(r.request.url), r.text, ""
    except FetchError as e:
        return url, "", f"{e.kind}: {e}"[:480]


def research_company(db: Session, company: Company, fetcher: Fetcher, *, user_id: int | None = None, max_pages: int = 10,
                     progress: Callable[[], None] | None = None) -> dict:
    stats = {"pages_ok": 0, "pages_failed": 0, "errors": {}, "evidence_new": 0, "contacts_new": 0, "status": "ok"}
    if not company.website:
        stats["status"] = "needs_website"
        audit(db, "intel.skipped", actor="agent:research", user_id=user_id, entity="company", entity_id=company.id, reason="no website")
        return stats

    queue: list[tuple[str, str, int]] = [(company.website, "home", 0)]
    if company.careers_url:
        queue.append((company.careers_url, "careers", 1))
    done: set[str] = set()
    fetched = 0
    while queue and fetched < max_pages:
        url, kind, depth = queue.pop(0)
        if url in done:
            continue
        done.add(url)
        fetched += 1
        final, html, err = _fetch(fetcher, url)
        done.add(final)
        page = _store_page(db, company, url, final, kind, html, err)
        if progress:
            progress()
        if err:
            stats["pages_failed"] += 1
            stats["errors"][url] = err
            audit(db, "intel.page_failed", actor="agent:research", user_id=user_id, entity="company", entity_id=company.id, url=url, error=err[:200])
            continue
        stats["pages_ok"] += 1
        if kind == "home" and not company.domain:
            pass  # domain is set when the website is attached; nothing to infer here
        stats["evidence_new"] += _store_evidence(db, company, page, extract_page(page.final_url or url, html, _ctx(company, page)))
        links = classify_links(final, html, company.domain or "")
        if depth == 0:
            for l in plan_pages(links, max_pages):
                if l.url not in done:
                    queue.append((l.url, l.kind, 1))
        elif depth == 1 and kind in ("careers",):
            for l in [x for x in links if x.kind == "internships" and x.official][:2]:  # careers -> internships (2nd hop)
                if l.url not in done:
                    queue.insert(0, (l.url, "internships", 2))   # strongest evidence: fetch before low-priority pages

    # contacts straight from evidence (official pages only; see extract._contacts)
    for ev in db.scalars(select(CompanyEvidence).where(CompanyEvidence.company_id == company.id, CompanyEvidence.field == "contact")):
        v = ev.value
        _, created = upsert_contact(db, company, v["email"], ev.source_url, name=v.get("name", ""),
                                    role=v.get("role") or v["kind"].replace("_", " "))
        stats["contacts_new"] += int(created)
    if not company.careers_url:
        best = db.scalar(select(CompanyEvidence).where(CompanyEvidence.company_id == company.id, CompanyEvidence.field == "careers_page",
                                                       CompanyEvidence.status == "verified").order_by(CompanyEvidence.id))
        if best and not best.value.get("ats"):
            company.careers_url = best.value["url"]
    company.researched_at = now()
    company.research = {"last_run": {k: v for k, v in stats.items() if k != "errors"}, "errors": stats["errors"]}
    audit(db, "intel.researched", actor="agent:research", user_id=user_id, entity="company", entity_id=company.id,
          **{k: v for k, v in stats.items() if k != "errors"}, failed=len(stats["errors"]))
    return stats


def rebuild(db: Session, company: Company, apply: bool = False) -> dict:
    """Recompute evidence from stored snapshots only (no network). With apply=True, missing rows are added and
    rows no extractor produces any more are removed. Used to prove (and re-establish) reproducibility."""
    missing, extra = [], []
    for page in db.scalars(select(CompanyPage).where(CompanyPage.company_id == company.id, CompanyPage.error == "")):
        expected = {(i.field, value_hash(i.value)): i for i in extract_page(page.final_url or page.url, page.html, _ctx(company, page))}
        stored = {(e.field, e.value_hash): e for e in db.scalars(select(CompanyEvidence).where(CompanyEvidence.page_id == page.id))}
        missing += [k for k in expected if k not in stored]
        extra += [k for k in stored if k not in expected]
        if apply:
            _store_evidence(db, company, page, [expected[k] for k in expected if k not in stored])
            for k in (k for k in stored if k not in expected):
                db.execute(delete(CompanyEvidence).where(CompanyEvidence.id == stored[k].id))
    if apply:
        audit(db, "intel.rebuilt", actor="agent:research", entity="company", entity_id=company.id, added=len(missing), removed=len(extra))
    return {"reproducible": not missing and not extra, "missing": len(missing), "extra": len(extra)}


@handler("research_company")
def research_task(db: Session, t: Task) -> dict:
    from ..tasks import heartbeat
    company = db.get(Company, t.payload["company_id"])
    if not company:
        raise ValueError("company no longer exists")
    f = Fetcher()
    try:
        return research_company(db, company, f, user_id=t.user_id, max_pages=int(t.payload.get("max_pages", 10)),
                                progress=lambda: heartbeat(t.id))
    finally:
        f.close()
