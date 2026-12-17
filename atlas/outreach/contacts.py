"""Public professional contact channels. Only what a page publishes. Never guessed, never pattern-derived, never SMTP-probed."""
from __future__ import annotations

import hashlib
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..intel.extract import is_official
from .util import host, utcnow, valid_email

ROLE_KINDS = [
    ("founder", r"\b(co-?)?founder\b|\bceo\b|chief executive"),
    ("lab_head", r"principal investigator|\bpi\b|lab (head|director|lead)|head of (the )?lab|professor"),
    ("research_lead", r"research (lead|director|scientist|manager)|head of research|chief scientist"),
    ("engineering_manager", r"engineering manager|head of engineering|\bcto\b|vp (of )?engineering|tech(nical)? lead"),
    ("programme_coordinator", r"programme|program (coordinator|manager|director)|university relations|campus|internship coordinator"),
    ("recruiter", r"recruit\w*|talent|human resources|\bhr\b|people (operations|partner|team)|careers?"),
]


def role_kind(role: str, channel_kind: str = "") -> str:
    for kind, pat in ROLE_KINDS:
        if re.search(pat, role or "", re.I):
            return kind
    return {"hiring_channel": "recruiter"}.get(channel_kind, "general")


def dedupe_key(org_id: int, email: str, channel_url: str, name: str) -> str:
    if email:
        return "e:" + email.lower()
    raw = f"{org_id}|{channel_url.lower().rstrip('/')}|{name.strip().lower()}"
    return "c:" + hashlib.sha1(raw.encode()).hexdigest()


def add_contact(db: Session, user_id: int, org: m.OutreachOrg, *, name="", role="", email="", channel_type="none", channel_url="",
                source_url="", quote="", verification="unverified", kind_hint="") -> tuple[m.OutreachContact, bool]:
    email = (email or "").strip().lower()
    if email and not valid_email(email):
        email = ""
    key = dedupe_key(org.id, email, channel_url, name)
    row = db.scalar(select(m.OutreachContact).where(m.OutreachContact.user_id == user_id, m.OutreachContact.dedupe_key == key))
    if row:
        row.checked_at = utcnow()
        return row, False
    row = m.OutreachContact(user_id=user_id, org_id=org.id, name=name[:200], role=role[:200], role_kind=role_kind(role, kind_hint),
                            email=email, channel_type="email" if email else channel_type, channel_url=channel_url[:1000],
                            source_url=source_url[:1000], quote=quote[:500], verification=verification, dedupe_key=key,
                            suppressed=is_suppressed(db, user_id, email))
    db.add(row)
    db.flush()
    return row, True


def is_suppressed(db: Session, user_id: int, email: str) -> bool:
    if not email:
        return False
    dom = email.rsplit("@", 1)[-1]
    return db.scalar(select(m.OutreachSuppression.id).where(
        m.OutreachSuppression.user_id == user_id,
        ((m.OutreachSuppression.kind == "email") & (m.OutreachSuppression.value == email.lower())) |
        ((m.OutreachSuppression.kind == "domain") & (m.OutreachSuppression.value == dom)))) is not None


def sync_from_research(db: Session, user_id: int, org: m.OutreachOrg) -> int:
    """Turn the ATLAS company-research contact evidence (official pages only) into outreach contacts. Returns new count."""
    c = org.company
    n = 0
    pages = {p.id: p for p in db.scalars(select(m.CompanyPage).where(m.CompanyPage.company_id == c.id))}
    for ev in db.scalars(select(m.CompanyEvidence).where(m.CompanyEvidence.company_id == c.id, m.CompanyEvidence.field == "contact")):
        v = ev.value or {}
        page = pages.get(ev.page_id)
        official = bool(page and page.official and is_official(ev.source_url, c.domain or ""))
        _, created = add_contact(db, user_id, org, name=v.get("name", ""), role=v.get("role", ""), email=v.get("email", ""),
                                 source_url=ev.source_url, quote=ev.excerpt, kind_hint=v.get("kind", ""),
                                 verification="verified_public" if official else "unverified")
        n += int(created)
    return n
