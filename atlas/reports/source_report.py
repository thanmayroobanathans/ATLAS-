"""Real-source opportunity report.

Honesty rules baked in:
  * `live_validated` is True only if at least one stored snapshot was fetched live by ATLAS from a public host.
  * every item names the origin of its evidence: live | fixture | imported | none.
  * zeros are reported as zeros; nothing is padded, estimated or invented to reach a count."""
from __future__ import annotations

from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..scoring import service
from ..sources import trust


def origin(snap: m.OpportunitySnapshot | None) -> str:
    if snap is None:
        return "none"
    if snap.retrieval in ("imported", "browser_capture"):
        return snap.retrieval
    return "live" if snap.is_live else "fixture"


def build(db: Session, user: m.User, item_limit: int = 50) -> dict:
    today = service.today_utc()
    assessed = service.all_assessments(db, user, today)
    snaps = {s.id: s for s in db.scalars(select(m.OpportunitySnapshot)).all()}
    attempts = db.scalars(select(m.FetchAttempt).where(m.FetchAttempt.user_id == user.id)).all()
    sources = db.scalars(select(m.Source).where(m.Source.user_id == user.id).order_by(m.Source.id)).all()
    opps = {o.id: o for o in db.scalars(select(m.Opportunity)).all()}

    by_outcome = Counter(a.outcome for a in attempts)
    live_attempts = [a for a in attempts if a.is_live]
    items = []
    for a in assessed:
        o = opps[a["opportunity"]["id"]]
        snap = snaps.get(o.snapshot_id)
        tier = trust.tier_of(o.url or o.source_url, o.source, o.company.domain or "")[0]
        items.append({"opportunity_id": o.id, "title": o.title, "organisation": o.company.name, "official_url": a["opportunity"]["apply_url"],
                      "category": o.category, "vacancy": a["classification"]["is_vacancy"], "class": a["classification"]["code"],
                      "queue": a["queue"]["name"], "source_tier": tier, "evidence_origin": origin(snap), "snapshot_id": o.snapshot_id,
                      "deadline": a["deadline"].get("date"), "deadline_state": a["deadline"]["state"],
                      "evidence": [{"kind": r["kind"], "level": r["level"], "status": r["status"], "claim_check": r.get("claim_check"), "excerpt": r["excerpt"]}
                                   for r in a["requirements"] if r["level"] in ("mandatory", "preferred")][:6]})
    confirmed = [i for i in items if i["vacancy"]]
    leads = [i for i in items if not i["vacancy"]]

    reqs = db.scalars(select(m.OpportunityRequirement)).all()
    issues = {
        "claims_not_found_in_snapshot": sum(1 for r in reqs if r.claim_check == "not_found"),
        "claims_without_snapshot": sum(1 for r in reqs if r.claim_check == "no_snapshot"),
        "unrenderable_pages": by_outcome.get("unrenderable", 0),
        "opportunities_without_snapshot": sum(1 for i in items if i["snapshot_id"] is None),
    }
    missing = Counter(x["item"] for a in assessed for x in a["missing_information"])
    live_snaps = [s for s in snaps.values() if s.is_live]
    return {
        "as_of": today.isoformat(),
        "live_validated": bool(live_snaps),
        "live_snapshots": len(live_snaps),
        "validation_statement": ("Live pages were fetched and stored; see evidence_origin per item." if live_snaps else
                                 "NOT live-validated: no stored snapshot was fetched live from a public host. Anything shown here comes from fixtures or "
                                 "user-imported pages, or nothing at all."),
        "sources_examined": [{"id": s.id, "kind": s.kind, "name": s.name, "last_status": s.last_status, "last_run_at": s.last_run_at} for s in sources],
        "pages_fetched_ok": by_outcome.get("ok", 0),
        "live_fetches": len(live_attempts),
        "failed_retrievals": {k: v for k, v in by_outcome.items() if k != "ok"},
        "failures": [{"url": a.url, "host": a.host, "outcome": a.outcome, "http_status": a.http_status, "detail": a.detail}
                     for a in attempts if a.outcome != "ok"][:item_limit],
        "organisations": len({i["organisation"] for i in items}),
        "confirmed_postings": len(confirmed),
        "research_or_interest_leads": len([i for i in leads if i["category"] in ("interest", "research")]),
        "speculative_organisations": sorted({i["organisation"] for i in leads if i["category"] == "speculative"}),
        "class_counts": {c: sum(1 for i in items if i["class"] == c) for c in "ABCDE"},
        "confirmed_class_counts": {c: sum(1 for i in confirmed if i["class"] == c) for c in "ABCDE"},
        "tier_counts": {t: sum(1 for i in items if i["source_tier"] == t) for t in "ABCD"},
        "evidence_origin_counts": dict(Counter(i["evidence_origin"] for i in items)),
        "missing_information": dict(missing.most_common()),
        "extraction_accuracy_issues": issues,
        "confirmed_vacancies": confirmed[:item_limit],
        "speculative_and_research_targets": leads[:item_limit],
        "note": "Confirmed vacancies and speculative targets are kept apart on purpose. Counts are what was found, never a target.",
    }


def to_markdown(r: dict) -> str:
    L = [f"# ATLAS source report ({r['as_of']})", "", f"**{r['validation_statement']}**", "",
         f"- Sources examined: {len(r['sources_examined'])}; pages fetched OK: {r['pages_fetched_ok']} (live: {r['live_fetches']})",
         f"- Failed retrievals: {r['failed_retrievals'] or 'none'}",
         f"- Organisations: {r['organisations']}; confirmed postings: {r['confirmed_postings']}; research/interest leads: {r['research_or_interest_leads']}; "
         f"speculative organisations: {len(r['speculative_organisations'])}",
         f"- Eligibility classes (all items): {r['class_counts']}; (confirmed only): {r['confirmed_class_counts']}",
         f"- Source tiers: {r['tier_counts']}; evidence origin: {r['evidence_origin_counts']}",
         f"- Extraction issues: {r['extraction_accuracy_issues']}", "", "## Confirmed vacancies"]
    L += [f"- [{i['class']}] **{i['title']}** - {i['organisation']} (tier {i['source_tier']}, evidence: {i['evidence_origin']}, queue: {i['queue']}) {i['official_url']}"
          for i in r["confirmed_vacancies"]] or ["- none found"]
    L += ["", "## Speculative / research targets (NOT vacancies)"]
    L += [f"- {i['organisation']}: {i['title']} ({i['category']})" for i in r["speculative_and_research_targets"]] or ["- none"]
    L += ["", "## Missing information (aggregated)"]
    L += [f"- {k}: {v}" for k, v in r["missing_information"].items()] or ["- none"]
    L += ["", "## Failures"]
    L += [f"- {f['outcome']} {f['http_status'] or ''} {f['url']}" for f in r["failures"]] or ["- none"]
    return "\n".join(L)
