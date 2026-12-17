"""Evidence-backed opportunity hypotheses.

A hypothesis is 'supported' only when (a) at least one quoted piece of organisation evidence (with its source) shares a technical term
with (b) at least one thing the student has really recorded (a Project or Skill). Otherwise it is 'weak' and no draft can be written.
The terms are matched literally; there is no inference about what the organisation 'might' need."""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..intel.profile import STOP, build_profile
from .util import utcnow

TOKEN = re.compile(r"[A-Za-z][A-Za-z+#.\-]{2,}")


def _tok(text: str) -> set[str]:
    return {t.lower().strip(".-") for t in TOKEN.findall(text or "")} - STOP


def shared_terms(quote: str, u: dict) -> list[str]:
    """The overlap, phrased the way the student phrases it: their own skill phrases found literally in the quote come first,
    then remaining shared words in the order the organisation wrote them (never alphabetical)."""
    q = quote.lower()
    phrases = [s for s in dict.fromkeys(u.get("skills", []) + [u["title"]]) if len(s) > 2 and s.lower() in q]
    covered = set().union(*[_tok(p) for p in phrases]) if phrases else set()
    ut = set(u["terms"])
    words = [t for t in dict.fromkeys(x.lower().strip(".-") for x in TOKEN.findall(quote)) if t in ut and t not in covered and t not in STOP]
    return phrases + words


def org_evidence(db: Session, org: m.OutreachOrg) -> list[dict]:
    """Quoted evidence about the organisation: outreach facts + ATLAS company-research evidence (official pages)."""
    ev = []
    for key, f in (org.facts or {}).items():
        if f.get("status") == "verified" and f.get("quote") and f.get("source_url") and key.startswith(("work_", "repo", "topics")):
            ev.append({"quote": f["quote"], "source_url": f["source_url"], "live": f.get("live", False)})
    cp = build_profile(db, org.company)
    for field in ("products_services", "research_projects", "departments"):
        for it in cp.get(field, []):
            if it.get("status") in ("verified", "partially_verified"):
                v = it["value"]
                q = v["title"] if isinstance(v, dict) else str(v)
                src = (it.get("sources") or [{}])[0].get("url", "")
                ev.append({"quote": q, "source_url": src or (org.company.website or ""), "live": True})
    d = cp["fields"]["description"]
    if d["state"] in ("verified", "partially_verified") and d.get("value"):
        src = (d.get("sources") or [""])[0]
        ev.append({"quote": str(d["value"])[:300], "source_url": src or (org.company.website or ""), "live": True})
    return [e for e in ev if e["quote"] and e["source_url"]]


def user_evidence(db: Session, user_id: int) -> list[dict]:
    out = []
    for p in db.scalars(select(m.Project).where(m.Project.user_id == user_id)):
        out.append({"project_id": p.id, "title": p.title, "url": p.url, "description": p.description, "skills": [str(x) for x in p.skills],
                    "terms": sorted(_tok(" ".join([p.title, p.description, *p.skills])))})
    return out


def kind_for(org: m.OutreachOrg, has_programme: bool) -> str:
    if org.kind == "open_source":
        return "open_source_contribution"
    if org.kind == "lab":
        return "research_collaboration"
    return "advertised_application" if has_programme else "unadvertised_enquiry"


def build(db: Session, user_id: int, org: m.OutreachOrg) -> m.OutreachHypothesis:
    cp = build_profile(db, org.company)
    prog = cp["internship_programme"]
    has_prog = bool(prog and prog.get("state") in ("confirmed_programme", "confirmed_opening"))
    kind = kind_for(org, has_prog)
    oev, uev = org_evidence(db, org), user_evidence(db, user_id)
    pairs, used_org, used_user = [], [], []
    for u in uev:
        ut = set(u["terms"])
        for o in oev:
            shared = shared_terms(o["quote"], u) if _tok(o["quote"]) & ut else []
            if shared:
                pairs.append((o, u, sorted(shared)))
    for o, u, shared in pairs:
        if o not in used_org:
            used_org.append({**o, "shared_terms": shared})
        if u["project_id"] not in [x["project_id"] for x in used_user]:
            used_user.append({k: u[k] for k in ("project_id", "title", "url", "description")} | {"shared_terms": shared})
    strength = "supported" if used_org and used_user else "weak"
    if strength == "supported":
        stmt = (f"{org.company.name}: your project '{used_user[0]['title']}' and their published '{used_org[0]['quote'][:120]}' "
                f"share: {', '.join(used_user[0]['shared_terms'][:4])}.")
    elif not oev:
        stmt = f"{org.company.name}: no quoted evidence about what the organisation does has been collected yet. Research it first."
    elif not uev:
        stmt = f"{org.company.name}: you have no recorded project to connect to their work. Add a real project first."
    else:
        stmt = f"{org.company.name}: no literal overlap between your recorded projects and the evidence collected. Not enough to write."
    h = db.scalar(select(m.OutreachHypothesis).where(m.OutreachHypothesis.user_id == user_id, m.OutreachHypothesis.org_id == org.id,
                                                     m.OutreachHypothesis.kind == kind))
    if h is None:
        h = m.OutreachHypothesis(user_id=user_id, org_id=org.id, kind=kind)
        db.add(h)
    h.statement, h.org_evidence, h.user_evidence, h.strength, h.created_at = stmt, used_org, used_user, strength, utcnow()
    db.flush()
    return h
