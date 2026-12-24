"""Normalisation and idempotent upserts. The DB unique constraints are the source of truth;
these helpers make 'insert or merge' race-safe."""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import Company, Contact, Opportunity, now

_SUFFIX = re.compile(r"\b(inc|incorporated|ltd|limited|llc|llp|gmbh|ag|sa|plc|corp|corporation|co|company|pvt|private|pte|bv|nv|oy|ab|the)\b\.?")


def norm_name(name: str) -> str:
    n = re.sub(r"[^\w\s]", " ", name.lower())
    n = _SUFFIX.sub(" ", n)
    return re.sub(r"\s+", " ", n).strip()


def domain_of(url: str) -> str | None:
    host = (urlparse(url if "//" in url else "//" + url).hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    return host or None


def canonical_url(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc.lower()}{p.path.rstrip('/')}"


def upsert_company(db: Session, name: str, website: str = "", **fields) -> Company:
    """Find by domain, then by normalised name; create if absent. Never creates a duplicate."""
    nn, dom = norm_name(name), (domain_of(website) if website else None)
    c = None
    if dom:
        c = db.scalar(select(Company).where(Company.domain == dom))
    if c is None and nn:
        c = db.scalar(select(Company).where(Company.norm_name == nn))
    if c is None:
        try:
            with db.begin_nested():
                c = Company(name=name.strip(), norm_name=nn, domain=dom, website=website, **fields)
                db.add(c)
                db.flush()
            return c
        except IntegrityError:
            c = db.scalar(select(Company).where((Company.domain == dom) if dom else (Company.norm_name == nn)))
    if dom and not c.domain:
        c.domain, c.website = dom, website or c.website
    for k, v in fields.items():
        if v and not getattr(c, k):
            setattr(c, k, v)
    return c


def fingerprint(company_id: int, title: str, location: str) -> str:
    key = f"{company_id}|{re.sub(r'\s+', ' ', title.lower()).strip()}|{re.sub(r'\s+', ' ', location.lower()).strip()}"
    return hashlib.sha256(key.encode()).hexdigest()


def upsert_opportunity(db: Session, company: Company, *, title: str, url: str, source: str, source_url: str,
                       category: str = "confirmed", **fields) -> tuple[Opportunity, bool]:
    """Returns (opportunity, created). A repeat sighting only updates last_seen_at and records provenance."""
    fp = fingerprint(company.id, title, fields.get("location", ""))
    sighting = {"source": source, "url": source_url, "at": now().isoformat()}
    o = db.scalar(select(Opportunity).where(Opportunity.fingerprint == fp))
    if o is None and source in ("greenhouse", "lever", "ashby") and url:
        # a job board gives every posting its own permanent address: same address and place = the same posting with an edited title
        o = db.scalar(select(Opportunity).where(Opportunity.company_id == company.id, Opportunity.source == source, Opportunity.url == url,
                                                Opportunity.location == fields.get("location", "")).order_by(Opportunity.id.desc()))
        if o is not None:
            o.title, o.fingerprint = title.strip(), fp
    created = o is None
    if created:
        try:
            with db.begin_nested():
                o = Opportunity(company_id=company.id, title=title.strip(), url=url, source=source, source_url=source_url,
                                category=category, fingerprint=fp, requirements={"seen_in": [sighting]}, **fields)
                db.add(o)
                db.flush()
            return o, True
        except IntegrityError:
            o, created = db.scalar(select(Opportunity).where(Opportunity.fingerprint == fp)), False
    o.last_seen_at = now()
    seen = list(o.requirements.get("seen_in", []))
    if not any(s["source"] == source and s["url"] == source_url for s in seen):
        seen.append(sighting)
        o.requirements = {**o.requirements, "seen_in": seen}
    for k, v in fields.items():
        if v and not getattr(o, k):
            setattr(o, k, v)
    new_desc = fields.get("description")
    if new_desc and o.description and new_desc != o.description and source == o.source:
        # The posting's OWN source changed its text (a deadline moved, eligibility widened). Take the fresh text and keep a trace;
        # other sources (aggregators) can never overwrite it. Requirements are re-extracted from the new text on next use.
        changes = list(o.requirements.get("changes", []))
        changes.append({"at": now().isoformat(), "field": "description", "old_sha256": hashlib.sha256(o.description.encode()).hexdigest()})
        o.requirements = {**o.requirements, "changes": changes[-20:]}
        o.description = new_desc
    return o, False


def upsert_contact(db: Session, company: Company, email: str, source_url: str, name: str = "", role: str = "") -> tuple[Contact, bool]:
    email = email.strip().lower()
    c = db.scalar(select(Contact).where(Contact.company_id == company.id, Contact.email == email))
    if c:
        return c, False
    try:
        with db.begin_nested():
            c = Contact(company_id=company.id, email=email, source_url=source_url, name=name, role=role)
            db.add(c)
            db.flush()
        return c, True
    except IntegrityError:
        return db.scalar(select(Contact).where(Contact.company_id == company.id, Contact.email == email)), False
