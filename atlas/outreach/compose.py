"""Personalised drafts built sentence by sentence from structured evidence. No LLM, no generic template with a name swapped in.
Every sentence records the evidence it rests on; the user can see and edit it. Refuses when the hypothesis is not supported."""
from __future__ import annotations

from sqlalchemy.orm import Session

from .. import models as m
from .util import host


class CannotDraft(ValueError):
    pass


def _clip(s: str, n: int) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def first_name(full: str) -> str:
    return (full or "").strip().split(" ")[0] if full and "maintainers" not in full else ""


def compose(db: Session, user: m.User, org: m.OutreachOrg, contact: m.OutreachContact, hyp: m.OutreachHypothesis,
            settings: m.OutreachSettings | None) -> dict:
    if hyp.strength != "supported":
        raise CannotDraft("Not enough to write: " + hyp.statement)
    if contact.suppressed:
        raise CannotDraft("This contact is on the suppression list.")
    if contact.verification != "verified_public" or contact.channel_type == "none":
        raise CannotDraft("This contact has no verified public channel.")
    profile = user.profile
    sender = (settings.sender_name if settings and settings.sender_name else (profile.full_name if profile else "")) or ""
    if not sender:
        raise CannotDraft("Set your name in the profile (or outreach settings) before drafting; ATLAS will not sign for you.")
    o, u = hyp.org_evidence[0], hyp.user_evidence[0]
    S: list[tuple[str, dict]] = []
    greet = f"Hello {first_name(contact.name)}," if first_name(contact.name) else "Hello,"
    S.append((f"I came across {org.company.name} through its public page at {host(o['source_url'])}, which says: \"{_clip(o['quote'], 160)}\"",
              {"basis": "org_evidence", "source_url": o["source_url"], "quote": o["quote"]}))
    if contact.role and contact.name and "maintainers" not in contact.name:
        S.append((f"I am writing to you because {host(contact.source_url) or 'the page'} lists you as: {_clip(contact.role, 100)}.",
                  {"basis": "contact", "source_url": contact.source_url, "quote": contact.quote}))
    else:
        S.append((f"I am writing to the contact address listed on {host(contact.source_url) or contact.channel_url}.",
                  {"basis": "contact", "source_url": contact.source_url, "quote": contact.quote}))
    built = f"I built {u['title']}" + (f" ({u['url']})" if u.get("url") else "")
    desc = _clip(u.get("description", ""), 200)
    S.append((built + (f": {desc}" if desc else ".") + ("" if not desc or desc.endswith(".") else "."),
              {"basis": "user_evidence", "project_id": u["project_id"]}))
    if profile and profile.university and profile.degree:
        S.append((f"I am a student at {profile.university} studying {profile.degree}.", {"basis": "user_profile"}))
    terms = ", ".join((u.get("shared_terms") or [])[:3])
    kind = hyp.kind
    if kind == "open_source_contribution":
        S.append((f"The overlap I see is {terms}; I would like to start with a small, reviewable contribution and I will read your contributing guide first.",
                  {"basis": "hypothesis", "terms": u.get("shared_terms", [])}))
        S.append(("Is there an issue you would point a new contributor to?", {"basis": "ask"}))
        subject = f"Contributing to {org.company.name}: {terms}"[:120]
    elif kind == "research_collaboration":
        S.append((f"The overlap I see with your published work is {terms}.", {"basis": "hypothesis", "terms": u.get("shared_terms", [])}))
        S.append(("Would you be open to a short conversation about whether a student could help with a small, well-defined part of that work?", {"basis": "ask"}))
        subject = f"A student's question about your work on {terms}"[:120]
    elif kind == "advertised_application":
        S.append((f"The overlap I see is {terms}, which is why I intend to apply through your advertised programme.", {"basis": "hypothesis"}))
        S.append(("Is there anything about the programme I should read before I apply?", {"basis": "ask"}))
        subject = f"Question about your internship programme ({terms})"[:120]
    else:
        S.append((f"The overlap I see is {terms}. I could not find an advertised internship, so this is an enquiry, not an application.",
                  {"basis": "hypothesis", "terms": u.get("shared_terms", [])}))
        S.append(("Do you ever take on a student for a short project, even informally? If not, I would value a pointer to anyone who does.", {"basis": "ask"}))
        subject = f"Student enquiry: {terms} at {org.company.name}"[:120]
    optout = settings.optout_line if settings else ""
    body = greet + "\n\n" + " ".join(s for s, _ in S) + ("\n\n" + optout if optout else "") + f"\n\nThank you for your time,\n{sender}"
    ev = [{"sentence": s, **b} for s, b in S]
    if optout:
        ev.append({"sentence": optout, "basis": "optout"})
    return {"subject": subject, "body": body, "evidence": ev, "channel": "email" if contact.email else "manual", "to_addr": contact.email}
