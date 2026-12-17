"""The single place that decides whether a message may leave. Every send path calls `send_blockers`; an empty list means allowed.
Approval is bound to a hash of recipient+subject+body, so editing after approval silently revokes it."""
from __future__ import annotations

import hashlib
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from .contacts import is_suppressed
from .util import email_domain, utcnow, valid_email

FOLLOW_UP_AFTER_DAYS = 7
DUPLICATE_WINDOW_DAYS = 30


def content_hash(to_addr: str, subject: str, body: str) -> str:
    return hashlib.sha256(f"{(to_addr or '').strip().lower()}\n{subject}\n{body}".encode()).hexdigest()


def get_settings(db: Session, user_id: int) -> m.OutreachSettings:
    s = db.get(m.OutreachSettings, user_id)
    if s is None:
        s = m.OutreachSettings(user_id=user_id)
        db.add(s)
        db.flush()
    return s


def sent_since(db: Session, user_id: int, since, org_id: int | None = None) -> int:
    q = select(func.count(m.OutreachDraft.id)).where(m.OutreachDraft.user_id == user_id, m.OutreachDraft.status == "sent",
                                                     m.OutreachDraft.sent_at >= since)
    if org_id:
        q = q.where(m.OutreachDraft.org_id == org_id)
    return db.scalar(q) or 0


def send_blockers(db: Session, d: m.OutreachDraft, now=None) -> list[str]:
    now = now or utcnow()
    s = get_settings(db, d.user_id)
    why: list[str] = []
    if s.kill_switch:
        why.append("Sending is switched off (kill switch).")
    if d.status != "approved":
        why.append(f"Draft is '{d.status}', not approved.")
    if d.channel != "email":
        why.append("This draft has no email channel; send it manually through the page or profile it came from.")
    if d.status == "approved" and (not d.approved_at or d.approved_hash != content_hash(d.to_addr, d.subject, d.body)):
        why.append("The approval does not match the current text or recipient (it was edited after approval). Approve again.")
    c = db.get(m.OutreachContact, d.contact_id)
    if c is None or c.user_id != d.user_id:
        return why + ["Contact not found."]
    if c.verification != "verified_public" or not c.email:
        why.append("Recipient is not a verified public email address.")
    if (d.to_addr or "").lower() != (c.email or "").lower() or not valid_email(d.to_addr):
        why.append("Recipient differs from the verified contact's address.")
    if c.suppressed or is_suppressed(db, d.user_id, (d.to_addr or "").lower()):
        why.append("Recipient or domain is on the suppression list.")
    if s.optout_line and s.optout_line not in d.body:
        why.append("The opt-out line is missing from the message.")
    if not (s.gmail or {}).get("refresh_token_enc"):
        why.append("Gmail is not connected.")
    day = now - timedelta(hours=24)
    if sent_since(db, d.user_id, day) >= s.daily_cap:
        why.append(f"Daily cap of {s.daily_cap} reached.")
    if sent_since(db, d.user_id, now - timedelta(days=DUPLICATE_WINDOW_DAYS), d.org_id) >= s.per_org_cap:
        why.append(f"Per-organisation cap of {s.per_org_cap} reached.")
    last = db.scalar(select(func.max(m.OutreachDraft.sent_at)).where(m.OutreachDraft.user_id == d.user_id, m.OutreachDraft.status == "sent"))
    if last and (now - last).total_seconds() < s.min_gap_seconds:
        why.append(f"Wait {int(s.min_gap_seconds - (now - last).total_seconds())}s: minimum gap between sends.")
    dup = db.scalar(select(func.count(m.OutreachDraft.id)).where(
        m.OutreachDraft.user_id == d.user_id, m.OutreachDraft.status == "sent", m.OutreachDraft.id != d.id,
        func.lower(m.OutreachDraft.to_addr) == (d.to_addr or "").lower(), m.OutreachDraft.sent_at >= now - timedelta(days=DUPLICATE_WINDOW_DAYS),
        m.OutreachDraft.follow_up_of.is_(None) if d.follow_up_of is None else m.OutreachDraft.id == -1))
    if dup:
        why.append("Already sent to this address in the last 30 days.")
    if d.follow_up_of:
        prev = db.get(m.OutreachDraft, d.follow_up_of)
        if not prev or prev.user_id != d.user_id or prev.status != "sent":
            why.append("Follow-up refers to a message that was not sent.")
        elif prev.reply_state != "none":
            why.append("The recipient has replied; a follow-up is not appropriate.")
        elif (now - prev.sent_at).days < FOLLOW_UP_AFTER_DAYS:
            why.append(f"Follow-up not before {FOLLOW_UP_AFTER_DAYS} days after the first message.")
        elif db.scalar(select(func.count(m.OutreachDraft.id)).where(m.OutreachDraft.follow_up_of == prev.id, m.OutreachDraft.status == "sent")):
            why.append("One follow-up has already been sent; no more.")
    return why
