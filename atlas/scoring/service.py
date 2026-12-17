"""Orchestration: store requirements as evidence, assess an opportunity for a user, refresh matches, queues, pipelines, gaps."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..audit import audit
from ..dedup import upsert_opportunity
from ..eligibility.extract import EXTRACTOR_VERSION, extract
from ..intel.profile import build_profile, relevance
from ..sources import trust
from . import evaluate as ev
from . import gaps, score
from . import student as S


def today_utc() -> date:
    return datetime.now(timezone.utc).date()


def _snapshot(db: Session, opp: m.Opportunity) -> m.OpportunitySnapshot | None:
    return db.get(m.OpportunitySnapshot, opp.snapshot_id) if opp.snapshot_id else None


PAGE_MARK = "@@PAGE "


def _pages(opp: m.Opportunity) -> list[tuple[str, str]]:
    """[(source url, text)]. A posting assembled from several official pages carries '@@PAGE <url>' marker lines; text before the first marker belongs to opp.url."""
    first = opp.url or opp.source_url
    parts, url, buf = [], first, [f"{opp.title}"]
    for line in (opp.description or "").split("\n"):
        if line.startswith(PAGE_MARK):
            parts.append((url, "\n".join(buf)))
            url, buf = line[len(PAGE_MARK):].strip(), []
        else:
            buf.append(line)
    parts.append((url, "\n".join(buf)))
    return parts


def compute_requirements(opp: m.Opportunity, company: m.Company, snap: m.OpportunitySnapshot | None = None,
                         page_snaps: dict[str, m.OpportunitySnapshot] | None = None) -> list[dict]:
    """Extract page by page, then attach provenance: each requirement carries the exact URL of the page it was read from, that page's
    trust tier (a ceiling) and a per-claim check against that page's stored snapshot."""
    ref = (opp.posted_at or opp.first_seen_at).date()
    out = []
    for url, text in _pages(opp):
        psnap = (page_snaps or {}).get(url) or (snap if url == (opp.url or opp.source_url) else None)
        tier, basis = trust.tier_of(url, opp.source, company.domain or "")
        snap_norm = trust.snapshot_text(psnap.body, psnap.content_type) if psnap else None
        for r in extract(text, title=opp.title, location=opp.location or "", remote_mode=opp.remote_mode or "", reference=ref):
            check = trust.check_claim(r.excerpt, r.method, snap_norm)
            out.append({"kind": r.kind, "level": r.level, "value": r.value, "value_hash": r.hash(), "excerpt": r.excerpt,
                        "confidence": trust.cap_confidence(tier, r.confidence), "status": trust.claim_status(tier, r.level, check), "method": r.method,
                        "source_url": url, "extractor_version": EXTRACTOR_VERSION, "source_tier": tier, "claim_check": check,
                        "snapshot_id": psnap.id if psnap else None})
    seen, uniq = set(), []
    for d in out:                       # the same claim on two pages is stored once, against the first page
        k = (d["kind"], d["level"], d["value_hash"])
        if k not in seen:
            seen.add(k); uniq.append(d)
    return uniq


def _key(d) -> tuple:
    return (d["kind"], d["level"], d["value_hash"])


def stored_requirements(db: Session, opp_id: int) -> list[dict]:
    rows = db.scalars(select(m.OpportunityRequirement).where(m.OpportunityRequirement.opportunity_id == opp_id).order_by(m.OpportunityRequirement.id)).all()
    return [{"id": r.id, "kind": r.kind, "level": r.level, "value": r.value, "value_hash": r.value_hash, "excerpt": r.excerpt,
             "confidence": r.confidence, "status": r.status, "method": r.method, "source_url": r.source_url,
             "extractor_version": r.extractor_version, "extracted_at": r.extracted_at, "source_tier": r.source_tier,
             "claim_check": r.claim_check, "snapshot_id": r.snapshot_id} for r in rows]


def rebuild_requirements(db: Session, opp: m.Opportunity, apply: bool = False) -> dict:
    """Recompute requirements from the stored posting. apply=False only reports whether the stored rows are reproducible."""
    urls = [u for u, _ in _pages(opp)]
    page_snaps = {}
    for u in urls:
        sn = db.scalar(select(m.OpportunitySnapshot).where(m.OpportunitySnapshot.url == u).order_by(m.OpportunitySnapshot.id.desc()))
        if sn:
            page_snaps[u] = sn
    new = {_key(d): d for d in compute_requirements(opp, opp.company, _snapshot(db, opp), page_snaps)}
    old_rows = db.scalars(select(m.OpportunityRequirement).where(m.OpportunityRequirement.opportunity_id == opp.id)).all()
    old = {(r.kind, r.level, r.value_hash): r for r in old_rows}
    added, removed = [k for k in new if k not in old], [k for k in old if k not in new]
    prov = ("status", "confidence", "excerpt", "source_tier", "claim_check", "snapshot_id", "source_url")
    changed = [k for k in new if k in old and tuple(getattr(old[k], f) for f in prov) != tuple(new[k][f] for f in prov)]
    report = {"reproducible": not (added or removed or changed), "added": len(added), "removed": len(removed), "changed": len(changed),
              "stored": len(old), "recomputed": len(new), "applied": False}
    if apply and not report["reproducible"]:
        for k in removed:
            db.delete(old[k])
        for k in added:
            db.add(m.OpportunityRequirement(opportunity_id=opp.id, **{f: new[k][f] for f in new[k]}))
        for k in changed:
            for f in ("status", "confidence", "excerpt", "method", "extractor_version", "source_tier", "claim_check", "snapshot_id", "source_url"):
                setattr(old[k], f, new[k][f])
        db.flush()
        report["applied"] = True
    return report


def ensure_requirements(db: Session, opp: m.Opportunity) -> list[dict]:
    """Extract and store on first use, re-extract when the posting changed. Idempotent."""
    rebuild_requirements(db, opp, apply=True)
    return stored_requirements(db, opp.id)


# ---------------------------------------------------------------- assessment
def _hash(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def assess(db: Session, user: m.User, opp: m.Opportunity, st: S.Student | None = None, today: date | None = None, cp_cache: dict | None = None) -> dict:
    today = today or today_utc()
    st = st or S.load(db, user, today)
    company = opp.company
    reqs = ensure_requirements(db, opp)
    cp_cache = cp_cache if cp_cache is not None else {}
    if company.id not in cp_cache:
        cp = build_profile(db, company)
        cp_cache[company.id] = (cp, relevance(db, user, company, cp))
    cp, rel = cp_cache[company.id]

    checks = ev.evaluate(st, reqs)
    dl, loc = ev.deadline_state(reqs, today), ev.location_state(st, reqs)
    cls, reasons = ev.classify(opp.category, checks, len(opp.description or ""), loc)
    pipe = score.assign_pipeline(reqs, today)
    sc = score.compute(st, title=opp.title, description=opp.description or "", category=opp.category, checks=checks, reqs=reqs,
                       company_rel=rel["score"], cp=cp, dl=dl, loc=loc, pipeline=pipe["pipeline"], cls=cls)
    fresh = (today - opp.last_seen_at.date()).days <= score.FRESH_DAYS
    queue, qwhy = score.choose_queue(cls, dl, pipe["pipeline"], loc, sc["raw_score"], checks, fresh)
    gap = gaps.per_opportunity(st, checks, dl, reasons, cls)

    kinds_seen = {r["kind"] for r in reqs}
    missing = []
    for kind, label in (("academic_year", "which years of study may apply"), ("graduation_year", "graduation-year restriction"),
                        ("deadline", "application deadline"), ("duration", "duration"), ("compensation", "pay / stipend"),
                        ("start", "start date")):
        if kind not in kinds_seen:
            missing.append({"item": label, "side": "posting", "effect": "unknown, not assumed"})
    needed = {c.kind for c in checks if c.result == "unclear" and c.kind in ev.ELIGIBILITY_KINDS and c.level == "mandatory"}
    for f in st.missing_facts():
        missing.append({"item": f["field"], "side": "your profile", "effect": f"limits {f['limits']}"})
    if cp is None or score.credibility(cp)[0] is None:
        missing.append({"item": "company research", "side": "company", "effect": "organisation credibility excluded from the score"})

    inputs = _hash(S.Student.__name__, st.__dict__ | {"today": st.today.isoformat(), "disciplines": sorted(st.disciplines), "skills": sorted(st.skills)},
                   [(r["kind"], r["level"], r["value_hash"], r["status"], r["confidence"]) for r in reqs],
                   opp.category, opp.location, opp.remote_mode, opp.last_seen_at.date().isoformat(), cp["internship_programme"]["state"])
    return {
        "opportunity": {"id": opp.id, "title": opp.title, "company_id": company.id, "company": company.name, "url": opp.url,
                        "apply_url": opp.apply_url or opp.url, "category": opp.category, "location": opp.location, "remote_mode": opp.remote_mode,
                        "source": opp.source, "last_seen_at": opp.last_seen_at},
        "classification": {"code": cls, "label": ev.CLASSES[cls], "meaning": ev.CLASS_MEANING[cls], "reasons": reasons,
                           "is_vacancy": opp.category == "confirmed"},
        "score": sc, "queue": {"name": queue, "n": score.QUEUES[queue]["n"], "title": score.QUEUES[queue]["title"], "why": qwhy},
        "pipeline": {**pipe, "windows_are_assumed": True, "windows": {k: [a.isoformat(), b.isoformat()] for k, (a, b) in score.WINDOWS.items()}},
        "deadline": dl, "location_access": loc,
        "checks": [c.asdict() for c in checks], "requirements": [{k: v for k, v in r.items() if k != "value_hash"} for r in reqs],
        "skill_gap": gap, "missing_information": missing,
        "company": {"id": company.id, "programme_state": cp["internship_programme"]["state"], "relevance": rel["score"],
                    "credibility": {"value": score.credibility(cp)[0], "why": score.credibility(cp)[1]},
                    "conflicts": cp["conflicts"], "assumptions": cp["assumptions"],
                    "note": "Company relevance is not a vacancy; only the posting's own category/evidence establishes one."},
        "inputs_hash": inputs, "as_of": today.isoformat(),
    }


def _store_match(db: Session, user: m.User, a: dict) -> m.Match:
    mt = db.scalar(select(m.Match).where(m.Match.user_id == user.id, m.Match.opportunity_id == a["opportunity"]["id"]))
    if not mt:
        mt = m.Match(user_id=user.id, opportunity_id=a["opportunity"]["id"])
        db.add(mt)
    code = a["classification"]["code"]
    mt.score = a["score"]["raw_score"] or 0.0
    mt.priority_score = a["score"]["priority_score"]
    mt.classification = a["classification"]["label"]
    mt.queue = a["queue"]["name"]
    mt.pipeline = a["pipeline"]["pipeline"]
    mt.qualified = code in ("A", "B")
    mt.inputs_hash = a["inputs_hash"]
    mt.breakdown = {"components": a["score"]["components"], "coverage": a["score"]["coverage"], "notes": a["score"]["notes"],
                    "class_code": code, "queue_why": a["queue"]["why"], "deadline": a["deadline"], "as_of": a["as_of"]}
    mt.strengths = [c["reason"] for c in a["checks"] if c["result"] == "satisfied"][:10]
    mt.gaps = [c["reason"] for c in a["checks"] if c["result"] in ("violated", "gap", "unclear")][:10]
    mt.computed_at = datetime.now(timezone.utc)
    return mt


def refresh_matches(db: Session, user: m.User, today: date | None = None) -> dict:
    today = today or today_utc()
    st = S.load(db, user, today)
    cache, counts, classes = {}, {}, {}
    n = 0
    for opp in db.scalars(select(m.Opportunity).order_by(m.Opportunity.id)).all():
        a = assess(db, user, opp, st, today, cache)
        _store_match(db, user, a)
        counts[a["queue"]["name"]] = counts.get(a["queue"]["name"], 0) + 1
        classes[a["classification"]["code"]] = classes.get(a["classification"]["code"], 0) + 1
        n += 1
    audit(db, "matches.refresh", user_id=user.id, count=n, queues=counts)
    return {"assessed": n, "queues": counts, "classes": classes, "as_of": today.isoformat(), "profile_gaps": st.missing_facts()}


# ---------------------------------------------------------------- queues, pipelines, gaps (read stored matches; assess live for detail)
def _card(a: dict) -> dict:
    return {"opportunity_id": a["opportunity"]["id"], "title": a["opportunity"]["title"], "company": a["opportunity"]["company"],
            "company_id": a["opportunity"]["company_id"], "classification": a["classification"]["code"], "class_label": a["classification"]["label"],
            "priority_score": a["score"]["priority_score"], "raw_score": a["score"]["raw_score"], "coverage": a["score"]["coverage"],
            "pipeline": a["pipeline"]["pipeline"], "deadline": a["deadline"].get("date"), "deadline_state": a["deadline"]["state"],
            "queue_why": a["queue"]["why"], "reasons": a["classification"]["reasons"][:3], "apply_url": a["opportunity"]["apply_url"],
            "missing_mandatory_skills": a["skill_gap"]["missing_mandatory"], "accessible": a["location_access"]["accessible"], "kind": "opportunity"}


def all_assessments(db: Session, user: m.User, today: date | None = None) -> list[dict]:
    today = today or today_utc()
    st, cache = S.load(db, user, today), {}
    return [assess(db, user, o, st, today, cache) for o in db.scalars(select(m.Opportunity).order_by(m.Opportunity.id)).all()]


def company_leads(db: Session, user: m.User, assessed: list[dict]) -> list[dict]:
    """Company-level items (NOT vacancies): read-only until the user turns one into a speculative opportunity."""
    have_open = {a["opportunity"]["company_id"] for a in assessed if a["classification"]["is_vacancy"] and a["queue"]["name"] not in ("closed", "ineligible")}
    out = []
    for c in db.scalars(select(m.Company).order_by(m.Company.id)).all():
        cp = build_profile(db, c)
        if not cp["sources"]:
            continue
        rel = relevance(db, user, c, cp)
        prog = cp["internship_programme"]["state"]
        base = {"kind": "company_lead", "opportunity_id": None, "company_id": c.id, "company": c.name, "programme_state": prog,
                "relevance": rel["score"], "vacancy": False, "priority_score": None}
        if prog in ("confirmed_programme", "confirmed_opening") and c.id not in have_open:
            out.append({**base, "queue": "future_cycle", "title": "Confirmed programme, no open posting found",
                        "queue_why": "official pages show an internship programme, but no open vacancy was found: a future cycle, not a vacancy"})
        elif prog == "open_applications_only" or rel["speculative"]:
            out.append({**base, "queue": "speculative_outreach", "title": "No advertised internship",
                        "queue_why": rel["approach"]})
    return out


def queues(db: Session, user: m.User, today: date | None = None, include_leads: bool = True) -> dict:
    assessed = all_assessments(db, user, today)
    by = {k: [] for k in score.QUEUES}
    for a in assessed:
        by[a["queue"]["name"]].append(_card(a))
    if include_leads:
        for lead in company_leads(db, user, assessed):
            by[lead["queue"]].append(lead)
    for k in by:
        by[k].sort(key=lambda c: (-(c["priority_score"] or 0), c["title"]))
    return {"queues": {k: {**score.QUEUES[k], "count": len(v), "items": v} for k, v in by.items()}, "as_of": (today or today_utc()).isoformat(),
            "note": "Eligibility is decided before scoring; company_lead items are never vacancies."}, assessed


def pipeline(db: Session, user: m.User, name: str, today: date | None = None) -> dict:
    today = today or today_utc()
    key = {"winter": "winter_2026_27", "summer": "summer_2027"}[name]
    assessed = all_assessments(db, user, today)
    items = []
    for a in assessed:
        if a["pipeline"]["pipeline"] != key or a["queue"]["name"] in ("closed",):
            continue
        reqs = {r["kind"]: r["value"] for r in a["requirements"]}
        yr_checks = [c for c in a["checks"] if c["kind"] == "academic_year" and c["level"] == "mandatory"]
        card = _card(a)
        dur = reqs.get("duration")
        card["fits"] = {"open_now": a["deadline"]["state"] in ("open", "rolling", "possibly_closed", "unknown"),
                        "accepting_immediate_applications": a["deadline"]["state"] in ("open", "rolling"),
                        "short_term": None if not dur else dur["weeks_max"] <= score.SHORT_TERM_WEEKS,
                        "accessible_from_your_country": a["location_access"]["accessible"],
                        "first_year_suitable": None if not yr_checks else all(c["result"] != "violated" for c in yr_checks),
                        "dated_in_window": True}
        items.append(card)
    items.sort(key=lambda c: (-c["priority_score"], c["title"]))
    out = {"pipeline": key, "window": [score.WINDOWS[key][0].isoformat(), score.WINDOWS[key][1].isoformat()], "window_is_assumed": True,
           "items": items, "count": len(items)}
    if name == "summer":
        out["expected_windows"] = expected_windows(db, items)
        out["note"] = "Expected application windows appear ONLY where an earlier-cycle deadline was stated by the organisation; they are estimates."
    return out


def expected_windows(db: Session, items: list[dict]) -> list[dict]:
    """Estimate next cycle's deadline from a PAST SUMMER-cycle deadline stated in a posting of the same company.
    Only postings whose own term/start says 'summer <year <= 2026>' count. Estimates, labelled as such; never invented."""
    out = []
    for c in sorted({i["company_id"] for i in items}):
        for o in db.scalars(select(m.Opportunity).where(m.Opportunity.company_id == c).order_by(m.Opportunity.id)).all():
            rows = db.scalars(select(m.OpportunityRequirement).where(m.OpportunityRequirement.opportunity_id == o.id)).all()
            summer_past = any((r.kind == "term" and r.value.get("season") == "summer" and (r.value.get("year") or 9999) <= 2026) or
                              (r.kind == "start" and date.fromisoformat(r.value["date"]).year <= 2026 and 5 <= date.fromisoformat(r.value["date"]).month <= 9)
                              for r in rows)
            if not summer_past:
                continue
            for r in rows:
                d = r.value.get("date") if r.kind == "deadline" else None
                if d and not r.value.get("year_assumed"):
                    dd = date.fromisoformat(d)
                    est = date(2027, dd.month, min(dd.day, 28 if dd.month == 2 else dd.day))
                    out.append({"company_id": c, "estimated_deadline": est.isoformat(), "estimate": True,
                                "basis": f"earlier summer-cycle deadline {d} stated at {r.source_url}", "excerpt": r.excerpt})
    return out


def skill_gaps(db: Session, user: m.User, today: date | None = None) -> dict:
    assessed = all_assessments(db, user, today)
    items = [{"opportunity_id": a["opportunity"]["id"], "title": a["opportunity"]["title"], "company": a["opportunity"]["company"],
              "queue": a["queue"]["name"], "gap": a["skill_gap"]} for a in assessed
             if a["classification"]["code"] in ("A", "B") and a["queue"]["name"] not in ("closed",)]
    return {"skills": gaps.consolidate(items), "opportunities_considered": len(items),
            "note": "Ranked by how many eligible/potentially-eligible opportunities list the skill as mandatory and missing."}


def create_speculative_lead(db: Session, user: m.User, company: m.Company, note: str = "") -> tuple[m.Opportunity, bool]:
    opp, created = upsert_opportunity(db, company, title=f"Speculative approach: {company.name}", url=company.website or company.careers_url or "",
                                      source="user_lead", source_url=company.website or "", category="speculative", description=note)
    audit(db, "lead.speculative", user_id=user.id, entity="opportunity", entity_id=opp.id, created=created)
    return opp, created
