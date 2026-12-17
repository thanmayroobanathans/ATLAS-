"""Application brief: everything needed to decide and prepare, built ONLY from stored evidence and the deterministic assessment.

A brief never sends anything and never drafts claims about the student that the profile does not support. For class E (no vacancy)
it is an outreach note, not an application brief."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..sources import trust
from . import service

APPLY_KINDS = {"documents": "documents the posting asks for", "term": "term / cycle", "compensation": "compensation", "work_location": "work location"}


def _contacts(db: Session, company_id: int) -> list[dict]:
    """Only contacts that were publicly listed on a page ATLAS recorded (source_url); never guessed addresses."""
    rows = db.scalars(select(m.Contact).where(m.Contact.company_id == company_id).limit(10)).all()
    return [{"name": c.name, "role": c.role, "email": c.email, "listed_at": c.source_url} for c in rows]


def build(db: Session, user: m.User, opp: m.Opportunity) -> dict:
    a = service.assess(db, user, opp)
    snap = db.get(m.OpportunitySnapshot, opp.snapshot_id) if opp.snapshot_id else None
    cls = a["classification"]
    reqs = a["requirements"]
    tier, basis = trust.tier_of(opp.apply_url or opp.url or opp.source_url, opp.source, opp.company.domain or "")
    evidence = [r for r in reqs if r["level"] in ("mandatory", "preferred") and r["kind"] not in ("work_mode", "work_location")]
    unverified = [r for r in evidence if r["status"] != "verified" or r.get("claim_check") == "not_found"]
    asks = [{"item": APPLY_KINDS[r["kind"]], "value": r["value"], "excerpt": r["excerpt"]} for r in reqs if r["kind"] in APPLY_KINDS]
    gap = a["skill_gap"]
    dl = a["deadline"]

    if cls["code"] == "E":
        kind, nxt = "outreach_note", "This is a speculative approach, not an application. Decide whether to write; ATLAS will not send anything."
    elif cls["code"] == "C":
        kind, nxt = "not_eligible", "A verified mandatory requirement is not met. Do not apply unless the organisation confirms an exception."
    elif dl["state"] == "closed":
        kind, nxt = "closed", "The stated deadline has passed. Watch for the next cycle."
    elif cls["code"] == "B" or cls["code"] == "D":
        kind, nxt = "application_brief", "Resolve the open questions below with the organisation first, then apply from the official channel."
    elif gap["missing_mandatory"]:
        kind, nxt = "application_brief", f"Close the missing mandatory skill(s) first: {', '.join(gap['missing_mandatory'])}."
    else:
        kind, nxt = "application_brief", "Prepare the materials below and apply through the official channel before the deadline."

    return {
        "kind": kind,
        "opportunity": a["opportunity"],
        "is_confirmed_vacancy": cls["is_vacancy"],
        "relevance": {"company_relevance": a["company"]["relevance"], "components": {k: v["why"] for k, v in a["score"]["components"].items() if v["known"]},
                      "score": a["score"]["raw_score"], "priority": a["score"]["priority_score"], "coverage": a["score"]["coverage"]},
        "eligibility": {"class": cls["code"], "label": cls["label"], "reasons": cls["reasons"],
                        "checks": [{"kind": c["kind"], "level": c["level"], "result": c["result"], "reason": c["reason"]} for c in a["checks"]
                                   if c["kind"] not in ("skill",)]},
        "skill_gaps": {"missing_mandatory": gap["missing_mandatory"], "partial": gap["partially_demonstrated"], "possessed": gap["possessed"],
                       "relevant_projects": gap["relevant_projects"]},
        "application_requirements": asks,
        "preparation": gap["preparation_tasks"],
        "channel": {"apply_url": a["opportunity"]["apply_url"], "source_tier": tier, "tier_basis": basis,
                    "snapshot": None if not snap else {"id": snap.id, "retrieval": snap.retrieval, "is_live": snap.is_live, "fetched_at": snap.fetched_at},
                    "contacts": _contacts(db, opp.company_id)},
        "deadline": dl,
        "evidence_gaps": {"unverified_claims": [{"kind": r["kind"], "status": r["status"], "claim_check": r.get("claim_check"), "excerpt": r["excerpt"]} for r in unverified],
                          "missing_information": a["missing_information"]},
        "next_action": nxt,
        "sent_anything": False,
        "note": "Built from stored evidence only. Check the official page before relying on any eligibility claim marked unverified.",
    }
