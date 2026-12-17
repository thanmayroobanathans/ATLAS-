"""Register a page read by an authorised route other than ATLAS's own fetcher (user-saved HTML or a cloud-browser capture).

retrieval:
  imported         the user supplied the page; never live
  browser_capture  text read verbatim from the live public page through the cloud browser; live, but NOT raw HTML and NOT ATLAS's fetcher
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from .. import models as m
from ..audit import audit
from ..dedup import upsert_company, upsert_opportunity
from ..discovery.signals import remote_mode
from ..scoring import service
from . import importer, trust
from .recorder import store_snapshot

RETRIEVALS = {"imported": False, "browser_capture": True}


def page_html(title: str, lines: list[str], extra_pages: list[tuple[str, list[str]]] | None = None) -> str:
    """Wrap captured text (first page + further official pages). Each further page starts with an '@@PAGE <url>' line so every
    requirement keeps the exact URL of the page it came from."""
    import html as _h
    body = "".join(f"<p>{_h.escape(l)}</p>" for l in lines)
    for u, ls in extra_pages or []:
        body += f"<p>@@PAGE {_h.escape(u)}</p>" + "".join(f"<p>{_h.escape(l)}</p>" for l in ls)
    return f"<html><head><title>{_h.escape(title)}</title></head><body><main><h1>{_h.escape(title)}</h1>{body}</main></body></html>"


def register(db: Session, user: m.User, url: str, html: str, company_name: str, website: str = "", retrieval: str = "imported",
             extra_pages: list[tuple[str, list[str]]] | None = None, force_title: str = "", location: str = "", apply_url: str = "") -> dict:
    """force_title: a person has judged that this official page IS an internship-type opportunity although its title lacks the word
    (e.g. a fellowship or an open-source programme). The page's own title is kept; the judgement is recorded in the audit log."""
    live = RETRIEVALS[retrieval]
    snap = store_snapshot(db, url, url, html, "text/html", retrieval, live)
    for eu, el in extra_pages or []:                    # each further page keeps its own snapshot, with its own retrieval label
        store_snapshot(db, eu, eu, page_html(eu, el), "text/html", retrieval, live)
    jobs, reason = importer.detect(html, url)
    if not jobs and force_title:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        for t in soup(["script", "style"]):
            t.decompose()
        body = soup.find("main") or soup.body or soup
        text = "\n".join(p.get_text(" ", strip=True) for p in body.find_all(["p", "h1", "h2"]))
        jobs = [importer.RawJob(force_title[:300], url, url, text, location, apply_url or url, None, "confirmed")]
        reason = ""
    elif jobs and (location or apply_url):
        for j in jobs:
            j.location = location or j.location
            j.apply_url = apply_url or j.apply_url
    db.add(m.FetchAttempt(user_id=user.id, url=url[:1000], host=trust.host_of(url)[:300], outcome="ok" if jobs else reason.split(":")[0],
                          detail=(reason or f"{retrieval}: posting registered")[:2000], snapshot_id=snap.id, is_live=live))
    if not jobs:
        return {"snapshot_id": snap.id, "opportunities": [], "reason": reason, "live": live}
    company = upsert_company(db, company_name, website)
    out = []
    for j in jobs:
        opp, created = upsert_opportunity(db, company, title=j.title, url=j.url, source="imported", source_url=url, category=j.category,
                                          description=j.description, location=j.location, apply_url=j.apply_url, posted_at=j.posted_at,
                                          remote_mode=remote_mode(j.title, j.location, j.description))
        opp.snapshot_id = snap.id
        db.flush()
        service.rebuild_requirements(db, opp, apply=True)
        out.append({"opportunity_id": opp.id, "title": opp.title, "created": created, "tier": trust.tier_of(opp.url or url, "imported", company.domain or "")[0]})
    audit(db, "snapshot.import", actor=f"user:{user.id}", user_id=user.id, entity="snapshot", entity_id=snap.id, opportunities=len(out), retrieval=retrieval, forced=bool(force_title))
    return {"snapshot_id": snap.id, "opportunities": out, "reason": "", "live": live}


def record_failure(db: Session, user: m.User, url: str, outcome: str, detail: str, status: int | None = None, live: bool = True) -> None:
    db.add(m.FetchAttempt(user_id=user.id, url=url[:1000], host=trust.host_of(url)[:300], outcome=outcome, http_status=status, detail=detail[:2000], is_live=live))
