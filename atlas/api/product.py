"""Browser-product API: the views the web application needs, built ONLY from stored records and the existing services.

Nothing here fetches the web, sends anything or submits anything. Opportunities and organisations are a shared catalogue; everything the
student owns (applications, contributions, profile, projects) is scoped to the signed-in user. Statements about verification, limits of
live discovery and search method are computed from real rows, not written as marketing text."""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .. import models as m
from ..audit import audit
from ..db import get_db
from ..discovery.query import FIELDS
from ..readiness import capability as cap
from ..readiness import service as R
from ..scoring import brief as briefs
from ..scoring import service
from ..security import hash_password, verify_password
from ..sources import capture, trust
from .deps import current_user

router = APIRouter(prefix="/product")

BUCKETS = {
    "apply_now": "Apply now",
    "potentially_eligible": "Potentially eligible",
    "build_towards": "Build towards",
    "high_ambition": "High ambition",
    "not_actionable": "Not currently actionable",
}
STRETCH_KINDS = {"academic_year", "graduation_year", "education_level", "experience", "cgpa", "enrolment"}   # a gap the student can grow into
FIXED_KINDS = {"citizenship", "residency", "work_authorisation"}                                              # a gap that preparation does not close


def today() -> date:
    return service.today_utc()


# ------------------------------------------------------------------ classification into the five discovery buckets
def bucket(a: dict) -> tuple[str, str]:
    """Map the deterministic assessment onto the five product buckets. Nothing is discarded: every opportunity lands in exactly one."""
    cls, q, dl = a["classification"]["code"], a["queue"]["name"], a["deadline"]
    if q == "closed" or dl["state"] == "closed":
        return "not_actionable", "the stated deadline or programme dates have passed"
    if cls == "E":
        return "not_actionable", "no advertised vacancy was established (a lead, not an opening)"
    if cls == "C":
        violated = [c for c in a["checks"] if c["level"] == "mandatory" and c["result"] == "violated"]
        kinds = {c["kind"] for c in violated}
        if kinds & FIXED_KINDS:
            return "not_actionable", "a mandatory condition that preparation cannot change is not met: " + ", ".join(sorted(kinds & FIXED_KINDS))
        return "high_ambition", "not eligible today (" + ", ".join(sorted(kinds)) + "), but a gap you can grow into; recheck when it changes"
    if dl["state"] == "unresolved_year":
        return "not_actionable", "the deadline is written without a year: confirm it on the official page first"
    if q in ("future_cycle", "build_skills"):
        return "build_towards", a["queue"]["why"]
    if cls == "A" and dl.get("actionable") is True and q in ("apply_immediately", "strong_match"):
        return "apply_now", "verified eligible and open"
    if dl.get("actionable") is True:
        return "potentially_eligible", "no verified disqualifier, but at least one condition needs your confirmation or evidence"
    return "not_actionable", "no actionable deadline: " + dl.get("note", "unknown")


FETCHED_BY = {"fetcher": "ATLAS fetcher (live request from this server)", "browser_capture": "a person-operated browser capture (not fetched by ATLAS)",
              "imported": "pasted by you (not fetched by ATLAS)", "fixture": "test fixture (not real)"}


def opp_type(o: m.Opportunity) -> str:
    t = f"{o.title} {o.url}".lower()
    for word, label in (("summer of code", "open-source programme"), ("fellowship", "fellowship"), ("research", "research programme"),
                        ("intern", "internship"), ("apprentice", "apprenticeship"), ("scholar", "scholarship")):
        if word in t:
            return label
    return "research programme" if o.category == "research" else "opportunity"


def _snap(db: Session, o: m.Opportunity) -> m.OpportunitySnapshot | None:
    return db.get(m.OpportunitySnapshot, o.snapshot_id) if o.snapshot_id else None


def verification(reqs: list[dict], snap: m.OpportunitySnapshot | None) -> dict:
    core = [r for r in reqs if r["level"] == "mandatory" or r["kind"] in ("deadline", "start", "end")]
    n = Counter(r["status"] for r in core)
    if not core:
        status = "unverified"
    elif n.get("verified", 0) == len(core):
        status = "verified"
    elif n.get("verified", 0) or n.get("partially_verified", 0):
        status = "partially_verified"
    else:
        status = "unverified"
    origin = {"browser_capture": "official page, transcribed from a rendered browser capture", "fetcher": "fetched by ATLAS from the live web",
              "imported": "page you imported yourself", "fixture": "test fixture (not real)"}.get(snap.retrieval if snap else "", "no snapshot stored")
    return {"status": status, "counts": dict(n), "origin": origin, "retrieval": snap.retrieval if snap else None,
            "claims_checked": sum(1 for r in core if r.get("claim_check") == "supported"), "claims_total": len(core)}


def _saved(db: Session, u: m.User) -> dict[int, m.Application]:
    return {a.opportunity_id: a for a in db.scalars(select(m.Application).where(m.Application.user_id == u.id))}


def card(db: Session, a: dict, o: m.Opportunity, saved: dict) -> dict:
    b, why = bucket(a)
    snap = _snap(db, o)
    ap = saved.get(o.id)
    return {"id": o.id, "title": o.title, "organisation": o.company.name, "company_id": o.company_id, "type": opp_type(o), "location": o.location,
            "remote_mode": o.remote_mode, "official_url": o.url, "apply_url": o.apply_url or o.url, "bucket": b, "bucket_label": BUCKETS[b], "bucket_why": why,
            "class": a["classification"]["code"], "priority": a["score"]["priority_score"], "coverage": a["score"]["coverage"],
            "deadline": {"state": a["deadline"]["state"], "date": a["deadline"].get("date"), "days_left": a["deadline"].get("days_left"),
                         "actionable": a["deadline"].get("actionable")},
            "pipeline": a["pipeline"]["pipeline"], "verification": verification(a["requirements"], snap)["status"],
            "last_checked": (snap.fetched_at if snap else o.last_seen_at), "source_origin": snap.retrieval if snap else o.source,
            "skills": sorted({r["value"].get("skill") for r in a["requirements"] if r["kind"] == "skill" and r["value"].get("skill")}),
            "saved": ap is not None, "application_id": ap.id if ap else None, "application_status": ap.status if ap else None}


def _all(db: Session, u: m.User) -> list[tuple[m.Opportunity, dict]]:
    t = today()
    st, cache = service.S.load(db, u, t), {}
    return [(o, service.assess(db, u, o, st, t, cache)) for o in db.scalars(select(m.Opportunity).order_by(m.Opportunity.id)).all()]


# ------------------------------------------------------------------ discovery list, profile, compare
@router.get("/opportunities")
def opportunities(q: str = "", bucket_: str = Query("", alias="bucket"), type_: str = Query("", alias="type"), remote: str = "", saved: str = "",
                  org: int = 0, deadline_within_days: int = 0, sort: str = "priority", u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    sv = _saved(db, u)
    rows = []
    terms = _terms(q)
    for o, a in _all(db, u):
        c = card(db, a, o, sv)
        if type_ and c["type"] != type_:
            continue
        if remote and o.remote_mode != remote:
            continue
        if org and o.company_id != org:
            continue
        if saved == "yes" and not c["saved"]:
            continue
        if deadline_within_days and not (c["deadline"]["days_left"] is not None and 0 <= c["deadline"]["days_left"] <= deadline_within_days):
            continue
        if terms:
            hit = _score_text(terms, o.title, o.company.name, (o.description or "")[:6000], o.location)
            if not hit:
                continue
            c["match"] = hit
        rows.append(c)
    keys = {"priority": lambda c: (-(c["priority"] or 0), c["title"]), "deadline": lambda c: (c["deadline"]["days_left"] is None, c["deadline"]["days_left"] or 0),
            "newest": lambda c: -c["id"], "title": lambda c: c["title"].lower(), "relevance": lambda c: -(c.get("match") or 0)}
    counts = Counter(c["bucket"] for c in rows)                     # counts ignore the bucket filter so the tabs stay meaningful
    if bucket_:
        rows = [c for c in rows if c["bucket"] == bucket_]
    rows.sort(key=keys.get(sort, keys["priority"]))
    return {"items": rows, "total": len(rows), "buckets": [{"key": k, "label": v, "count": counts.get(k, 0)} for k, v in BUCKETS.items()],
            "criteria": {"text": q, "terms": terms, "bucket": bucket_, "type": type_, "remote": remote, "saved": saved, "organisation": org,
                         "deadline_within_days": deadline_within_days, "sort": sort},
            "scope": "stored opportunities only (see /api/product/system for whether live retrieval has ever worked from this server)"}


def profile_of(db: Session, u: m.User, o: m.Opportunity, a: dict | None = None) -> dict:
    a = a or service.assess(db, u, o)
    snap = _snap(db, o)
    reqs = a["requirements"]
    sv = _saved(db, u)
    c = card(db, a, o, sv)
    tier, basis = trust.tier_of(o.apply_url or o.url or o.source_url, o.source, o.company.domain or "")
    facts = {k: [r for r in reqs if r["kind"] == k] for k in ("deadline", "start", "end", "duration", "term", "compensation", "documents")}
    br = briefs.build(db, u, o)
    ap = sv.get(o.id)
    pages = sorted({r["source_url"] for r in reqs if r.get("source_url")})
    return {
        **c,
        "organisation_profile": {"id": o.company.id, "name": o.company.name, "website": o.company.website, "domain": o.company.domain},
        "description": (o.description or "")[:4000],
        "programme_dates": [{"kind": r["kind"], "value": r["value"], "source_url": r.get("source_url"), "excerpt": r["excerpt"]}
                            for k in ("start", "end", "duration", "term") for r in facts[k]],
        "deadline_detail": {**a["deadline"], "sources": [{"source_url": r.get("source_url"), "excerpt": r["excerpt"], "value": r["value"]}
                                                                         for r in sorted(facts["deadline"], key=lambda r: "date" not in r["value"])]},
        "eligibility": {"class": a["classification"]["code"], "label": a["classification"]["label"], "meaning": a["classification"]["meaning"],
                        "reasons": a["classification"]["reasons"], "checks": [{k: v for k, v in ch.items() if k != "value"} for ch in a["checks"]]},
        "mandatory_requirements": [_req(r) for r in reqs if r["level"] == "mandatory"],
        "preferred_requirements": [_req(r) for r in reqs if r["level"] == "preferred"],
        "other_facts": [_req(r) for r in reqs if r["level"] in ("fact", "inferred") and r["kind"] not in ("work_mode", "work_location")],
        "evidence": {"snapshot": None if not snap else {"id": snap.id, "url": snap.url, "retrieval": snap.retrieval, "is_live": snap.is_live,
                                                         "fetched_by": FETCHED_BY.get(snap.retrieval, snap.retrieval),
                                                         "fetched_at": snap.fetched_at, "bytes": len(snap.body or "")},
                     "pages": pages, "source_tier": tier, "tier_basis": basis, "verification": verification(reqs, snap)},
        "last_checked": c["last_checked"],
        "skills": {"required": c["skills"], "missing_mandatory": a["skill_gap"]["missing_mandatory"], "possessed": a["skill_gap"]["possessed"]},
        "capability": cap.assess(db, u, o), "preparation": cap.preparation(o),
        "score": {"components": a["score"]["components"], "raw": a["score"]["raw_score"], "priority": a["score"]["priority_score"], "notes": a["score"]["notes"]},
        "missing_information": a["missing_information"], "next_action": br["next_action"], "brief_kind": br["kind"],
        "application": None if not ap else {"id": ap.id, "status": ap.status},
    }


def _req(r: dict) -> dict:
    return {"id": r["id"], "kind": r["kind"], "level": r["level"], "value": r["value"], "status": r["status"], "confidence": r["confidence"],
            "claim_check": r.get("claim_check"), "source_url": r.get("source_url"), "excerpt": r["excerpt"], "tier": r.get("source_tier")}


@router.get("/opportunities/{oid}")
def opportunity(oid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    o = db.get(m.Opportunity, oid)
    if not o:
        raise HTTPException(404, "Opportunity not found")
    return profile_of(db, u, o)


@router.get("/compare")
def compare(ids: str, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        want = [int(x) for x in ids.split(",") if x][:4]
    except ValueError:
        raise HTTPException(422, "ids must be comma-separated integers")
    if len(want) < 2:
        raise HTTPException(422, "choose at least two opportunities")
    out = []
    for i in want:
        o = db.get(m.Opportunity, i)
        if not o:
            raise HTTPException(404, f"Opportunity {i} not found")
        p = profile_of(db, u, o)
        ded = p["deadline_detail"]
        out.append({"id": i, "title": p["title"], "organisation": p["organisation"], "bucket": p["bucket_label"], "class": p["class"], "priority": p["priority"],
                    "deadline": ded.get("date") or ded["state"], "days_left": ded.get("days_left"), "location": p["location"] or p["remote_mode"] or "not stated",
                    "mandatory": len(p["mandatory_requirements"]), "unclear": sum(1 for c in p["eligibility"]["checks"] if c["result"] == "unclear" and c["level"] == "mandatory"),
                    "verification": p["verification"], "pipeline": p["pipeline"], "next_action": p["next_action"], "official_url": p["official_url"]})
    return {"items": out}


# ------------------------------------------------------------------ save / import
@router.post("/opportunities/{oid}/save", status_code=201)
def save(oid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Track an opportunity: creates the application record and its readiness checklist. Idempotent. Never contacts anyone."""
    o = db.get(m.Opportunity, oid)
    if not o:
        raise HTTPException(404, "Opportunity not found")
    existed = db.scalar(select(m.Application).where(m.Application.user_id == u.id, m.Application.opportunity_id == oid)) is not None
    app = R.seed(db, u, o, today())
    if not existed:
        audit(db, "application.save", user_id=u.id, entity="application", entity_id=app.id, opportunity_id=oid)
    return {"application_id": app.id, "status": app.status, "created": not existed}


class ImportIn(BaseModel):
    url: str = Field(min_length=8, max_length=1000)
    organisation: str = Field(min_length=1, max_length=200)
    website: str = Field("", max_length=500)
    title: str = Field(min_length=3, max_length=300)
    text: str = Field(min_length=40, max_length=200_000)
    location: str = Field("", max_length=300)
    apply_url: str = Field("", max_length=1000)


def _http(url: str, what: str) -> None:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise HTTPException(422, f"{what} must be an http(s) address")


@router.post("/import", status_code=201)
def import_page(b: ImportIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Add an opportunity from the OFFICIAL page text you copied. ATLAS does not fetch it: the record is labelled 'imported' and never 'live'."""
    _http(b.url, "url")
    if b.apply_url:
        _http(b.apply_url, "apply_url")
    lines = [ln.strip() for ln in b.text.splitlines() if ln.strip()]
    html = capture.page_html(b.title, lines, [])
    r = capture.register(db, u, b.url, html, b.organisation, b.website, "imported", force_title=b.title, location=b.location, apply_url=b.apply_url)
    ids = [x["opportunity_id"] for x in r["opportunities"]]
    return {"opportunity_ids": ids, "reason": r["reason"], "note": "Stored as an imported page, not a live retrieval. Check every extracted requirement against the official page."}


# ------------------------------------------------------------------ global search
STOP = set("find me a an the and or for of in on to with that i can is are my open some any all about worth good best new world worldwide".split())
SYN = {"ai": ["artificial intelligence", "machine learning", "ml"], "ml": ["machine learning"], "quant": ["quantitative"], "quantitative": ["quant", "mathematics", "statistics"],
       "maths": ["mathematics"], "math": ["mathematics"], "software": ["software engineering", "developer", "coding"], "research": ["researcher", "scientist"],
       "internship": ["intern", "internships"], "internships": ["internship", "intern"], "fellowship": ["fellowships", "fellow"], "fellowships": ["fellowship"],
       "oss": ["open source", "open-source"], "opensource": ["open source", "open-source"], "solar": ["photovoltaic", "semiconductor"]}


def _terms(q: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9+#.\-]+", (q or "").lower()) if w not in STOP and len(w) > 1]
    return list(dict.fromkeys(words))


def _expand(terms: list[str]) -> dict[str, list[str]]:
    return {t: [t] + SYN.get(t, []) for t in terms}


def _score_text(terms: list[str], *fields: str) -> int:
    hay = [(f or "").lower() for f in fields]
    n = 0
    for t, forms in _expand(terms).items():
        for i, h in enumerate(hay):
            if any(re.search(r"(?<![a-z0-9])" + re.escape(f), h) for f in forms):
                n += 3 if i == 0 else 2 if i == 1 else 1
                break
    return n


@router.get("/search")
def global_search(q: str = Query("", max_length=300), u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Keyword search with a small synonym list over stored records. It is NOT semantic search and not a knowledge graph; the criteria used are returned."""
    terms = _terms(q)
    remote = bool(re.search(r"\bremote(ly)?\b", q.lower()))
    crit = {"query": q, "terms": terms, "synonyms": {t: SYN[t] for t in terms if t in SYN}, "filters": {"remote": remote or None},
            "method": "keyword match (word start) over titles, organisation names and descriptions; synonyms from a fixed list; no semantic ranking",
            "scope": ["opportunities", "organisations", "projects", "skills", "contributions", "entry routes"]}
    out = {"criteria": crit, "opportunities": [], "organisations": [], "projects": [], "skills": [], "contributions": [], "routes": []}
    if not terms:
        return {**out, "note": "Type a few words, for example: mathematics research programme"}
    sv = _saved(db, u)
    for o, a in _all(db, u):
        if remote and o.remote_mode != "remote":
            continue
        s = _score_text(terms, o.title, o.company.name, (o.description or "")[:6000], o.location)
        if s:
            out["opportunities"].append({**card(db, a, o, sv), "score": s})
    out["opportunities"].sort(key=lambda c: (-c["score"], -(c["priority"] or 0)))
    for c in db.scalars(select(m.Company)).all():
        s = _score_text(terms, c.name, c.industry, c.website)
        if s:
            out["organisations"].append({"id": c.id, "name": c.name, "website": c.website, "score": s})
    for p in db.scalars(select(m.Project).where(m.Project.user_id == u.id)).all():
        s = _score_text(terms, p.title, (p.description or "")[:2000], " ".join(p.skills or []))
        if s:
            out["projects"].append({"id": p.id, "title": p.title, "url": p.url, "score": s})
    for sk in db.scalars(select(m.Skill).where(m.Skill.user_id == u.id)).all():
        if _score_text(terms, sk.name):
            out["skills"].append({"name": sk.name})
    for c in db.scalars(select(m.Contribution).where(m.Contribution.user_id == u.id)).all():
        if _score_text(terms, c.title, c.organisation, c.note):
            out["contributions"].append(_contrib(c))
    for r in R.routes():
        if _score_text(terms, r["text"], r["kind"]):
            out["routes"].append(r)
    out["counts"] = {k: len(v) for k, v in out.items() if isinstance(v, list)}
    return out


# ------------------------------------------------------------------ organisations
@router.get("/organisations")
def organisations(q: str = "", u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    by_org: dict[int, list] = {}
    sv = _saved(db, u)
    for o, a in _all(db, u):
        by_org.setdefault(o.company_id, []).append(card(db, a, o, sv))
    out = []
    for c in db.scalars(select(m.Company).order_by(m.Company.name)).all():
        if q and q.lower() not in c.name.lower():
            continue
        items = by_org.get(c.id, [])
        ver = (c.research or {}).get("verified", {})
        out.append({"id": c.id, "name": c.name, "website": c.website, "domain": c.domain, "location": c.location, "industry": c.industry,
                    "opportunities": len(items), "open": sum(1 for i in items if i["bucket"] != "not_actionable"),
                    "types": sorted({i["type"] for i in items}), "researched": bool(ver), "researched_at": c.researched_at})
    return {"items": out, "total": len(out)}


@router.get("/organisations/{cid}")
def organisation(cid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(m.Company, cid)
    if not c:
        raise HTTPException(404, "Organisation not found")
    sv = _saved(db, u)
    items = [card(db, a, o, sv) for o, a in _all(db, u) if o.company_id == cid]
    research = c.research or {}
    verified = [{"field": k, "value": v.get("value"), "source_url": v.get("source_url"), "fetched_at": v.get("fetched_at")} for k, v in (research.get("verified") or {}).items()]
    assumptions = [{"field": k, "value": v} for k, v in (research.get("assumptions") or {}).items()]
    pages = db.scalars(select(m.CompanyPage).where(m.CompanyPage.company_id == cid).limit(50)).all()
    contacts = db.scalars(select(m.Contact).where(m.Contact.company_id == cid).limit(20)).all()
    # official pages ATLAS holds for this organisation's opportunities (these ARE evidence even when no company research has run)
    opp_pages = sorted({r["source_url"] for o, a in _all(db, u) if o.company_id == cid for r in a["requirements"] if r.get("source_url")})
    return {"id": c.id, "name": c.name, "website": c.website, "domain": c.domain, "careers_url": c.careers_url, "location": c.location, "industry": c.industry,
            "opportunities": items, "verified_facts": verified, "assumptions": assumptions, "researched_at": c.researched_at,
            "official_pages": [{"url": p.url, "fetched_at": getattr(p, "fetched_at", None)} for p in pages], "pages_from_opportunities": opp_pages,
            "public_contacts": [{"name": x.name, "role": x.role, "listed_at": x.source_url} for x in contacts],
            "products_services": [f for f in verified if f["field"] in ("products", "services", "product", "what_they_do")],
            "technical_fields": [f for f in verified if f["field"] in ("technical_fields", "fields", "research_areas")],
            "teams": [f for f in verified if f["field"] in ("teams", "team")],
            "coverage_note": ("No organisation research has been run for this organisation: the facts above come only from its opportunity pages."
                              if not verified else "Facts shown are those with a recorded source page; assumptions are listed separately and are not verified.")}


# ------------------------------------------------------------------ research intelligence
RESEARCH_WORDS = re.compile(r"research|fellowship|scientist|laborator|institute|summer of code|open.source", re.I)


@router.get("/research")
def research(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    sv = _saved(db, u)
    items, topics, institutions = [], Counter(), {}
    evidence: dict[str, list] = {}
    for o, a in _all(db, u):
        txt = f"{o.title} {(o.description or '')[:6000]}"
        if not (o.category == "research" or RESEARCH_WORDS.search(txt)):
            continue
        cd = card(db, a, o, sv)
        items.append(cd)
        inst = institutions.setdefault(o.company_id, {"id": o.company_id, "name": o.company.name, "website": o.company.website, "opportunities": 0})
        inst["opportunities"] += 1
        low = txt.lower()
        for field, words in FIELDS.items():
            hit = next((w for w in words if re.search(r"(?<![a-z])" + re.escape(w), low)), None)
            if hit:
                topics[field] += 1
                evidence.setdefault(field, []).append({"opportunity_id": o.id, "organisation": o.company.name, "matched_term": hit})
    p = u.profile
    mine = [{"topic": t, "source": "your profile"} for t in (p.research_interests or [])]
    mine += [{"topic": pr.title, "source": "your recorded project", "url": pr.url} for pr in db.scalars(select(m.Project).where(m.Project.user_id == u.id)) if "research" in (pr.title + (pr.description or "")).lower()]
    return {"topics": [{"field": f, "opportunities": n, "connections": evidence[f]} for f, n in topics.most_common()],
            "institutions": sorted(institutions.values(), key=lambda i: -i["opportunities"]), "programmes": sorted(items, key=lambda c: (-(c["priority"] or 0), c["title"])),
            "your_research": mine, "routes": [r for r in R.routes() if r["kind"] in ("research", "watch")],
            "laboratories": [], "publications": [],
            "not_available": ["Laboratories, publications and technical problems are not recorded: ATLAS has no publication or laboratory source. "
                              "Connections shown are only those where a topic word appears in a stored opportunity page (the matched term is shown)."]}


# ------------------------------------------------------------------ capability
def _evidence_level(p: m.Project) -> str:
    d = p.description or ""
    return "tests_run" if "TESTS RUN" in d else "inspected" if d.startswith("INSPECTED") else "public_self_reported" if p.url else "private_self_reported"


@router.get("/capability")
def capability(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    projects = db.scalars(select(m.Project).where(m.Project.user_id == u.id).order_by(m.Project.id)).all()
    skills = [s.name for s in db.scalars(select(m.Skill).where(m.Skill.user_id == u.id))]
    p = u.profile
    exp, prep = [], []
    sv = _saved(db, u)
    for o in db.scalars(select(m.Opportunity).order_by(m.Opportunity.id)).all():
        ap = sv.get(o.id)
        if not ap and not R.programme(o):
            continue
        for c in cap.assess(db, u, o):
            exp.append({**c, "opportunity_id": o.id, "opportunity": o.title})
        for e in cap.preparation(o):
            prep.append({**e, "opportunity_id": o.id, "opportunity": o.title})
    gaps = service.skill_gaps(db, u, today())
    seen = set()
    prep = [e for e in prep if not (e["id"], e["builds_on"]) in seen and not seen.add((e["id"], e["builds_on"]))]
    return {"skills": skills, "profile_skills": p.tech_skills or [],
            "projects": [{"id": x.id, "title": x.title, "url": x.url, "skills": x.skills or [], "evidence": _evidence_level(x), "description": (x.description or "")[:700]} for x in projects],
            "expectations": exp, "preparation": prep, "skill_gaps": gaps,
            "evidence_scale": {"tests_run": "ATLAS read the files and ran the project's own tests (result recorded)", "inspected": "ATLAS read the files; tests not run",
                               "public_self_reported": "you recorded it with a public link; ATLAS has not inspected it", "private_self_reported": "you recorded it; no public link, nobody else can see it"},
            "separation_note": "Capability readiness is separate from formal eligibility. A strong project does not make you eligible, and being eligible does not show you can do the work."}


# ------------------------------------------------------------------ contributions
KINDS = ("pull_request", "issue", "proposal", "research_note", "other")
CSTATUS = ("planned", "in_progress", "submitted", "merged", "closed")


class ContribIn(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    organisation: str = Field("", max_length=300)
    kind: str = "pull_request"
    status: str = "planned"
    url: str = Field("", max_length=1000)
    note: str = Field("", max_length=5000)


class ContribPatch(BaseModel):
    title: str | None = Field(None, min_length=2, max_length=300)
    organisation: str | None = Field(None, max_length=300)
    kind: str | None = None
    status: str | None = None
    url: str | None = Field(None, max_length=1000)
    note: str | None = Field(None, max_length=5000)


def _contrib(c: m.Contribution) -> dict:
    return {"id": c.id, "title": c.title, "organisation": c.organisation, "kind": c.kind, "status": c.status, "url": c.url, "note": c.note,
            "created_at": c.created_at, "updated_at": c.updated_at}


def _check_contrib(d: dict) -> None:
    if d.get("kind") is not None and d["kind"] not in KINDS:
        raise HTTPException(422, f"kind must be one of {KINDS}")
    if d.get("status") is not None and d["status"] not in CSTATUS:
        raise HTTPException(422, f"status must be one of {CSTATUS}")
    if d.get("url"):
        _http(d["url"], "url")


@router.get("/contributions")
def contributions(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(m.Contribution).where(m.Contribution.user_id == u.id).order_by(m.Contribution.id.desc())).all()
    projects = db.scalars(select(m.Project).where(m.Project.user_id == u.id)).all()
    return {"items": [_contrib(c) for c in rows], "kinds": KINDS, "statuses": CSTATUS,
            "routes": [r for r in R.routes() if r["kind"] in ("open_source", "research")],
            "your_public_projects": [{"title": p.title, "url": p.url, "evidence": _evidence_level(p)} for p in projects if p.url],
            "not_available": "ATLAS lists the entry routes it has official evidence for. It does not browse GitHub for projects: accepted GSoC organisations are published on 18 Feb 2027."}


@router.post("/contributions", status_code=201)
def add_contribution(b: ContribIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    _check_contrib(b.model_dump())
    c = m.Contribution(user_id=u.id, **b.model_dump())
    db.add(c)
    db.flush()
    audit(db, "contribution.add", user_id=u.id, entity="contribution", entity_id=c.id)
    return _contrib(c)


def _own_c(db: Session, u: m.User, cid: int) -> m.Contribution:
    c = db.get(m.Contribution, cid)
    if not c or c.user_id != u.id:
        raise HTTPException(404, "Contribution not found")
    return c


@router.patch("/contributions/{cid}")
def patch_contribution(cid: int, b: ContribPatch, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    c = _own_c(db, u, cid)
    d = b.model_dump(exclude_unset=True)
    _check_contrib(d)
    for k, v in d.items():
        setattr(c, k, v)
    return _contrib(c)


@router.delete("/contributions/{cid}", status_code=204)
def delete_contribution(cid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(_own_c(db, u, cid))


# ------------------------------------------------------------------ application workspace
def _own_app(db: Session, u: m.User, aid: int) -> m.Application:
    a = db.get(m.Application, aid)
    if not a or a.user_id != u.id:
        raise HTTPException(404, "Application not found")
    return a


def _items(a: m.Application) -> list[dict]:
    return (a.readiness or {}).get("items", [])


@router.get("/workspace")
def workspace(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    t = today()
    out = []
    for a in db.scalars(select(m.Application).where(m.Application.user_id == u.id).order_by(m.Application.id)).all():
        o = db.get(m.Opportunity, a.opportunity_id)
        s = R.summary(a, t)
        out.append({"id": a.id, "opportunity_id": o.id, "title": o.title, "organisation": o.company.name, "status": a.status, "eligibility_class": (a.readiness or {}).get("assessment", {}).get("class"),
                    "deadline": a.deadline.date().isoformat() if a.deadline else None, "days_left": s["days_to_deadline"], "items": s["items"], "open": s["open"], "overdue": s["overdue"],
                    "next": s["next"], "apply_url": a.application_url, "applied_at": a.submitted_at})
    out.sort(key=lambda x: (x["days_left"] is None, x["days_left"] if x["days_left"] is not None else 0))
    return {"items": out, "statuses": list(R.OPEN_STATUSES), "student_only_statuses": ["applied", "interview", "accepted", "rejected", "withdrawn"]}


@router.get("/workspace/{aid}")
def workspace_item(aid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own_app(db, u, aid)
    o = db.get(m.Opportunity, a.opportunity_id)
    br = briefs.build(db, u, o)
    rd = a.readiness or {}
    ints = db.scalars(select(m.Interview).where(m.Interview.application_id == a.id, m.Interview.user_id == u.id).order_by(m.Interview.id)).all()
    offer = db.scalar(select(m.Offer).where(m.Offer.application_id == a.id))
    rej = db.scalar(select(m.Rejection).where(m.Rejection.application_id == a.id))
    prep_topics = [f"{c['expectation']}" for c in cap.assess(db, u, o) if c["status"] in ("none", "private_self_reported")]
    return {"id": a.id, "status": a.status, "opportunity": {"id": o.id, "title": o.title, "organisation": o.company.name, "official_url": o.url},
            "apply_url": a.application_url or o.apply_url or o.url, "deadline": a.deadline, "notes": a.notes, "submitted_at": a.submitted_at,
            "brief": br, "checklist": _items(a), "referees": rd.get("referees", []), "documents": [i for i in _items(a) if i["kind"] == "document"],
            "interviews": [{"id": i.id, "scheduled_at": i.scheduled_at, "format": i.format, "status": i.status, "prep": i.prep} for i in ints],
            "interview_prep_suggestions": prep_topics + ["Be ready to explain every part of any code or research you show"],
            "outcome": {"offer": None if not offer else {"details": offer.details, "received_at": offer.received_at},
                        "rejection": None if not rej else {"reason": rej.reason, "received_at": rej.received_at}},
            "rules": "ATLAS never submits an application or contacts an organisation. 'Applied' and later statuses are recorded only by you."}


class ItemIn(BaseModel):
    id: str
    done: bool
    note: str = Field("", max_length=2000)


@router.patch("/workspace/{aid}/item")
def set_item(aid: int, b: ItemIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own_app(db, u, aid)
    try:
        return R.set_item(db, a, b.id, b.done, b.note)
    except R.ReadinessError as e:
        raise HTTPException(422, str(e))


class StatusIn(BaseModel):
    status: str


@router.post("/workspace/{aid}/status")
def set_status(aid: int, b: StatusIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own_app(db, u, aid)
    try:
        R.set_status(db, a, b.status)
    except R.ReadinessError as e:
        raise HTTPException(422, str(e))
    audit(db, "application.status", user_id=u.id, entity="application", entity_id=a.id, status=b.status)
    return {"status": a.status}


class AppliedIn(BaseModel):
    confirm: bool
    note: str = Field(min_length=3, max_length=2000)


@router.post("/workspace/{aid}/applied")
def confirm_applied(aid: int, b: AppliedIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Record that YOU submitted on the official site. ATLAS cannot submit; this only records your statement."""
    if not b.confirm:
        raise HTTPException(422, "confirm must be true: this records that you submitted the application yourself")
    a = _own_app(db, u, aid)
    try:
        R.confirm_applied(db, a, b.note)
    except R.ReadinessError as e:
        raise HTTPException(422, str(e))
    return {"status": a.status, "submitted_at": a.submitted_at}


class RefIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    role: str = Field("", max_length=200)
    status: str = "to_ask"
    note: str = Field("", max_length=1000)


REF_STATUS = ("to_ask", "asked", "agreed", "submitted", "declined")


def _refs(a: m.Application) -> list[dict]:
    return list((a.readiness or {}).get("referees", []))


def _save_refs(a: m.Application, refs: list[dict]) -> None:
    from sqlalchemy.orm.attributes import flag_modified
    rd = dict(a.readiness or {})
    rd["referees"] = refs
    a.readiness = rd
    flag_modified(a, "readiness")


@router.post("/workspace/{aid}/referees", status_code=201)
def add_referee(aid: int, b: RefIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    if b.status not in REF_STATUS:
        raise HTTPException(422, f"status must be one of {REF_STATUS}")
    a = _own_app(db, u, aid)
    refs = _refs(a)
    r = {"id": f"r{len(refs) + 1}{int(datetime.now(timezone.utc).timestamp()) % 100000}", **b.model_dump()}
    _save_refs(a, refs + [r])
    return r


@router.patch("/workspace/{aid}/referees/{rid}")
def patch_referee(aid: int, rid: str, b: RefIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    if b.status not in REF_STATUS:
        raise HTTPException(422, f"status must be one of {REF_STATUS}")
    a = _own_app(db, u, aid)
    refs = _refs(a)
    r = next((x for x in refs if x["id"] == rid), None)
    if not r:
        raise HTTPException(404, "Referee not found")
    r.update(b.model_dump())
    _save_refs(a, refs)
    return r


@router.delete("/workspace/{aid}/referees/{rid}", status_code=204)
def delete_referee(aid: int, rid: str, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own_app(db, u, aid)
    _save_refs(a, [x for x in _refs(a) if x["id"] != rid])


class InterviewIn(BaseModel):
    scheduled_at: datetime | None = None
    format: str = Field("", max_length=50)
    topics: list[str] = []
    notes: str = Field("", max_length=3000)


@router.post("/workspace/{aid}/interviews", status_code=201)
def add_interview(aid: int, b: InterviewIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own_app(db, u, aid)
    if a.status not in ("applied", "interview"):
        raise HTTPException(409, "Interviews are recorded after you have applied (status applied or interview)")
    i = m.Interview(user_id=u.id, application_id=a.id, scheduled_at=b.scheduled_at, format=b.format, prep={"topics": b.topics, "notes": b.notes})
    db.add(i)
    a.status = "interview"
    db.flush()
    return {"id": i.id}


class OutcomeIn(BaseModel):
    kind: str
    note: str = Field("", max_length=3000)


@router.post("/workspace/{aid}/outcome")
def outcome(aid: int, b: OutcomeIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Outcomes are recorded by you after you hear from the organisation."""
    a = _own_app(db, u, aid)
    if b.kind not in ("offer", "rejection", "withdrawn"):
        raise HTTPException(422, "kind must be offer, rejection or withdrawn")
    if b.kind != "withdrawn" and a.status not in ("applied", "interview"):
        raise HTTPException(409, "An offer or rejection can be recorded only after you have applied")
    if b.kind == "offer":
        if not db.scalar(select(m.Offer).where(m.Offer.application_id == a.id)):
            db.add(m.Offer(user_id=u.id, application_id=a.id, details=b.note))
        a.status = "accepted"
    elif b.kind == "rejection":
        if not db.scalar(select(m.Rejection).where(m.Rejection.application_id == a.id)):
            db.add(m.Rejection(user_id=u.id, application_id=a.id, reason=b.note))
        a.status = "rejected"
    else:
        a.status = "withdrawn"
    audit(db, "application.outcome", user_id=u.id, entity="application", entity_id=a.id, kind=b.kind)
    return {"status": a.status}


@router.patch("/workspace/{aid}/notes")
def notes(aid: int, b: dict, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own_app(db, u, aid)
    t = str(b.get("notes", ""))[:5000]
    a.notes = t
    return {"notes": a.notes}


# ------------------------------------------------------------------ overview and system health
def system_state(db: Session, u: m.User) -> dict:
    rev = db.execute(text("select version_num from alembic_version")).scalar()
    q = select(m.FetchAttempt).where(m.FetchAttempt.user_id == u.id).order_by(m.FetchAttempt.id.desc())
    snaps = {sid: r for sid, r in db.execute(select(m.OpportunitySnapshot.id, m.OpportunitySnapshot.retrieval))}
    # Browser captures and imports are recorded as fetch attempts too, but ATLAS did not fetch them: they say nothing about live access.
    attempts = [x for x in db.scalars(q.limit(500)).all() if snaps.get(x.snapshot_id) in (None, "fetcher")]
    ok_live = [x for x in attempts if x.is_live and x.outcome == "ok"]
    fails = Counter(x.outcome for x in attempts if x.outcome != "ok")
    if ok_live:
        status, why = "working", f"{len(ok_live)} live retrieval(s) succeeded; the latest was {ok_live[0].attempted_at:%Y-%m-%d %H:%M} UTC"
    elif attempts:
        status = "unavailable"
        why = ("No live retrieval from this server has succeeded. Recorded attempts: "
               + ", ".join(f"{n} {k}" for k, n in fails.most_common()) + ". Pages can still be added with Import page.")
    else:
        status, why = "untested", "No live retrieval has been attempted from this server. Search runs only over stored records until a source is configured and run."
    sources = db.scalars(select(m.Source).where(m.Source.user_id == u.id)).all()
    from ..config import settings
    from ..sources import adapters
    return {"version": rev, "migration_revision": rev, "scheduler": bool(settings.run_scheduler), "registration_open": bool(settings.allow_registration),
            "live_discovery": {"status": status, "detail": why, "last_attempt": attempts[0].attempted_at if attempts else None, "attempts_recorded": len(attempts),
                               "failure_outcomes": dict(fails)},
            "sources": [{"id": s.id, "kind": s.kind, "name": s.name, "enabled": s.enabled, "last_status": s.last_status, "last_run_at": s.last_run_at} for s in sources],
            "adapters": adapters.listing(),
            "counts": {"opportunities": db.scalar(select(func.count()).select_from(m.Opportunity)), "organisations": db.scalar(select(func.count()).select_from(m.Company)),
                       "snapshots": db.scalar(select(func.count()).select_from(m.OpportunitySnapshot)), "requirements": db.scalar(select(func.count()).select_from(m.OpportunityRequirement)),
                       "applications": db.scalar(select(func.count()).select_from(m.Application).where(m.Application.user_id == u.id))},
            "snapshot_origins": dict(db.execute(select(m.OpportunitySnapshot.retrieval, func.count()).group_by(m.OpportunitySnapshot.retrieval)).all())}


@router.get("/system")
def system(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    return system_state(db, u)


@router.get("/overview")
def overview(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    t = today()
    sv = _saved(db, u)
    cards = [(o, card(db, a, o, sv), a) for o, a in _all(db, u)]
    by_bucket = Counter(c["bucket"] for _, c, _ in cards)
    deadlines = sorted([c for _, c, _ in cards if c["deadline"]["actionable"] and c["deadline"]["days_left"] is not None and c["deadline"]["days_left"] >= 0],
                       key=lambda c: c["deadline"]["days_left"])
    actions = []
    apps = db.scalars(select(m.Application).where(m.Application.user_id == u.id)).all()
    for a in apps:
        o = db.get(m.Opportunity, a.opportunity_id)
        for i in _items(a):
            if not i["done"]:
                actions.append({"application_id": a.id, "opportunity": o.title, "item_id": i["id"], "kind": i["kind"], "text": i["text"], "due": i["due"],
                                "overdue": bool(i["due"] and date.fromisoformat(i["due"]) < t)})
    actions.sort(key=lambda x: (x["due"] is None, x["due"] or ""))
    recent = sorted(cards, key=lambda x: x[0].first_seen_at, reverse=True)[:5]
    pipeline = Counter(a.status for a in apps)
    orgs = db.execute(select(m.Company.id, m.Company.name, func.count(m.Opportunity.id)).join(m.Opportunity, isouter=True).group_by(m.Company.id).order_by(func.count(m.Opportunity.id).desc()).limit(6)).all()
    res = [c for o, c, _ in cards if o.category == "research" or RESEARCH_WORDS.search(f"{o.title} {(o.description or '')[:3000]}")]
    since = datetime.now(timezone.utc) - timedelta(days=14)
    discoveries = sorted([c for o, c, _ in cards if o.first_seen_at >= since and c["bucket"] in ("apply_now", "potentially_eligible", "build_towards")],
                         key=lambda c: -(c["priority"] or 0))[:5]
    comp = service.S.load(db, u, t).missing_facts()
    return {"as_of": t.isoformat(), "totals": {"opportunities": len(cards), "organisations": len(orgs), "saved": len(apps)},
            "buckets": [{"key": k, "label": v, "count": by_bucket.get(k, 0)} for k, v in BUCKETS.items()],
            "discoveries": discoveries, "recent": [c for _, c, _ in recent], "deadlines": deadlines[:6], "saved": [c for _, c, _ in cards if c["saved"]],
            "pipeline": [{"status": s, "count": pipeline.get(s, 0)} for s in service_statuses()], "organisations": [{"id": i, "name": n, "opportunities": k} for i, n, k in orgs],
            "research": {"programmes": len(res), "items": res[:4]}, "pending_actions": actions[:12], "pending_total": len(actions),
            "profile_missing": [{"field": f["field"], "limits": f["limits"]} for f in comp], "system": system_state(db, u),
            "contributions": dict(Counter(c.status for c in db.scalars(select(m.Contribution).where(m.Contribution.user_id == u.id))))}


def service_statuses() -> list[str]:
    from .scoring import STATUSES
    return STATUSES


# ------------------------------------------------------------------ account
class PasswordIn(BaseModel):
    current: str
    new: str = Field(min_length=10, max_length=200)


@router.post("/account/password")
def change_password(b: PasswordIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(b.current, u.password_hash):
        audit(db, "user.password_change_failed", user_id=u.id)
        db.commit()
        raise HTTPException(403, "Current password is wrong")
    u.password_hash = hash_password(b.new)
    audit(db, "user.password_change", user_id=u.id)
    return {"ok": True}
