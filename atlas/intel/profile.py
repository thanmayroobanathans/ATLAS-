"""Company profile = a view over evidence. Nothing here is stored: it is recomputed from rows, so it is reproducible.

Rules
- Only 'current' evidence (from the latest successful snapshot of each URL) forms the profile; older rows stay as history.
- Single-valued fields: if two *different* values share the highest status rank, the field is a CONFLICT: no value is
  chosen, all candidates are shown. Lower-ranked values (e.g. assumptions) are listed as alternatives, never as the value.
- Multi-valued fields: union of items, each with all its sources.
"""
from __future__ import annotations

import re
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..discovery.query import FIELDS

RANK = {"verified": 3, "partially_verified": 2, "assumed": 1}
SINGLE = ["name", "description", "industry", "sub_industry", "business_model", "size", "founded", "website"]
MULTI = ["products_services", "locations", "departments", "announcements", "research_projects", "contact",
         "careers_page", "internship_page", "internship_posting"]
EXPECTED = ["name", "description", "industry", "products_services", "locations", "departments", "careers_page", "contact", "size", "founded"]


def _row(e: m.CompanyEvidence, p: m.CompanyPage, current: bool) -> dict:
    return {"evidence_id": e.id, "value": e.value, "status": e.status, "confidence": e.confidence, "method": e.method,
            "source_url": e.source_url, "retrieved_at": e.retrieved_at, "last_confirmed_at": p.fetched_at,
            "official_source": p.official, "excerpt": e.excerpt, "current": current}


def load_evidence(db: Session, company_id: int) -> tuple[list[dict], list[m.CompanyPage]]:
    pages = db.scalars(select(m.CompanyPage).where(m.CompanyPage.company_id == company_id).order_by(m.CompanyPage.id)).all()
    latest = {}
    for p in pages:
        if not p.error:
            latest[p.url] = p.id     # later snapshots win
    pmap = {p.id: p for p in pages}
    rows = []
    for e in db.scalars(select(m.CompanyEvidence).where(m.CompanyEvidence.company_id == company_id).order_by(m.CompanyEvidence.id)):
        p = pmap[e.page_id]
        rows.append({"field": e.field, **_row(e, p, latest.get(p.url) == p.id)})
    return rows, pages


def _single(rows: list[dict]) -> dict:
    cur = [r for r in rows if r["current"]]
    if not cur:
        return {"state": "unknown", "value": None, "evidence": [], "history": len(rows)}
    top = max(RANK[r["status"]] for r in cur)
    top_rows = [r for r in cur if RANK[r["status"]] == top]
    distinct: dict[str, list[dict]] = defaultdict(list)
    for r in top_rows:
        distinct[repr(r["value"])].append(r)
    alts = [{"value": r["value"], "status": r["status"], "confidence": r["confidence"], "source_url": r["source_url"]}
            for r in cur if RANK[r["status"]] < top]
    if len(distinct) > 1:
        cands = [{"value": g[0]["value"], "status": g[0]["status"], "sources": [x["source_url"] for x in g]} for g in distinct.values()]
        return {"state": "conflict", "value": None, "candidates": cands, "alternatives": alts, "evidence": [r["evidence_id"] for r in top_rows]}
    g = next(iter(distinct.values()))
    order = {"high": 3, "medium": 2, "low": 1}
    best = max(g, key=lambda r: order[r["confidence"]])
    return {"state": best["status"], "value": best["value"], "confidence": best["confidence"], "method": best["method"],
            "sources": sorted({r["source_url"] for r in g}), "retrieved_at": best["retrieved_at"],
            "last_confirmed_at": max(r["last_confirmed_at"] for r in g), "excerpt": best["excerpt"],
            "alternatives": alts, "evidence": [r["evidence_id"] for r in g]}


def _multi(rows: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r["current"]:
            groups[repr(r["value"])].append(r)
    out = []
    for g in groups.values():
        best = max(g, key=lambda r: RANK[r["status"]])
        out.append({"value": g[0]["value"], "status": best["status"], "confidence": best["confidence"], "method": best["method"],
                    "sources": [{"url": r["source_url"], "retrieved_at": r["retrieved_at"], "evidence_id": r["evidence_id"]} for r in g]})
    return sorted(out, key=lambda x: -RANK[x["status"]])


def programme_state(db: Session, company: m.Company, rows: list[dict], pages: list[m.CompanyPage]) -> dict:
    cur = lambda f: [r for r in rows if r["field"] == f and r["current"]]  # noqa: E731
    openings = [{"opportunity_id": o.id, "title": o.title, "url": o.url, "source": o.source, "source_url": o.source_url}
                for o in db.scalars(select(m.Opportunity).where(m.Opportunity.company_id == company.id, m.Opportunity.category == "confirmed"))]
    formal = [r for r in cur("internship_signal")
              if r["value"]["terms"] >= 2 and ("programme" in r["value"]["features"]
                                              or len(set(r["value"]["features"]) & {"eligibility", "duration", "apply", "deadline"}) >= 2)]
    postings = cur("internship_posting")
    checked = sorted({p.url for p in pages if not p.error and p.kind in ("careers", "internships")})
    blocked = [{"url": p.url, "error": p.error} for p in pages if p.error and p.kind in ("careers", "internships", "home")]
    base = {"confirmed_openings": openings, "pages_checked": checked, "pages_unreachable": blocked}
    if formal:
        dedicated = any(r["value"]["page_kind"] == "internships" for r in formal)
        return {**base, "state": "confirmed_programme", "status": "verified", "confidence": "high" if dedicated else "medium",
                "basis": [{"url": r["source_url"], "terms": r["value"]["terms"], "features": r["value"]["features"]} for r in formal]}
    if postings or openings:
        return {**base, "state": "confirmed_opening", "status": "verified", "confidence": "high",
                "basis": [{"url": r["source_url"], "title": r["value"]["title"]} for r in postings] + [{"url": o["source_url"], "title": o["title"]} for o in openings]}
    if cur("open_applications"):
        return {**base, "state": "open_applications_only", "status": "partially_verified", "confidence": "medium",
                "basis": [{"url": r["source_url"], "excerpt": r["excerpt"]} for r in cur("open_applications")]}
    if checked:
        return {**base, "state": "none_found", "status": "partially_verified", "confidence": "low",
                "basis": [{"note": "No internship programme or opening found on the pages checked. Absence of evidence is not proof of absence."}]}
    return {**base, "state": "unknown", "status": "assumed", "confidence": "low",
            "basis": [{"note": "No careers or internship page could be read (not found, blocked by robots.txt, or not yet researched)."}]}


def build_profile(db: Session, company: m.Company) -> dict:
    rows, pages = load_evidence(db, company.id)
    by = defaultdict(list)
    for r in rows:
        by[r["field"]].append(r)
    fields = {f: _single(by[f]) for f in SINGLE}
    lists = {f: _multi(by[f]) for f in MULTI}
    missing = [f for f in EXPECTED if (fields[f]["state"] == "unknown" if f in fields else not lists[f])]
    if not company.website:
        missing.insert(0, "website")
    return {
        "company": {"id": company.id, "name": company.name, "domain": company.domain, "website": company.website,
                    "careers_url": company.careers_url, "researched_at": company.researched_at},
        "fields": fields, **lists,
        "internship_programme": programme_state(db, company, rows, pages),
        "missing": missing,
        "assumptions": [f for f in SINGLE if fields[f]["state"] == "assumed"],
        "conflicts": [f for f in SINGLE if fields[f]["state"] == "conflict"],
        "sources": [{"url": p.url, "final_url": p.final_url, "kind": p.kind, "official": p.official, "fetched_at": p.fetched_at,
                     "content_hash": p.content_hash, "error": p.error} for p in pages],
    }


# ---------------- relevance to the student ----------------
STOP = set("the and for with from that this your our are was were will can who has have not but all any into out about than then them they "
           "their you its more most over such also other which what when where how use using based work works make new one two".split())


def _fields_of(text: str) -> set[str]:
    t = text.lower()
    return {f for f, words in FIELDS.items() if any(re.search(rf"\b{re.escape(w)}\b", t) for w in words)}


def _terms(profile: m.Profile, projects: list[m.Project]) -> list[str]:
    raw = [*profile.tech_skills, *profile.nontech_skills, *profile.research_interests, *profile.career_goals,
           *profile.preferred_industries, *profile.certifications]
    for p in projects:
        raw += [p.title, *p.skills]
    raw += re.findall(r"[A-Za-z][A-Za-z+#.-]{3,}", profile.degree or "")
    out, seen = [], set()
    for t in raw:
        t = re.sub(r"\s+", " ", str(t).strip().lower())
        if len(t) >= 3 and t not in STOP and t not in seen:
            seen.add(t)
            out.append(t)
    return out[:80]


def relevance(db: Session, user: m.User, company: m.Company, cp: dict | None = None) -> dict:
    cp = cp or build_profile(db, company)
    profile, projects = user.profile, db.scalars(select(m.Project).where(m.Project.user_id == user.id)).all()
    terms = _terms(profile, projects)
    texts = []   # (field, text, status, evidence_ref)
    for f in ("description", "industry", "sub_industry"):
        v = cp["fields"][f]
        for val, st in ([(v["value"], v["state"])] if v["state"] in RANK else []) + [(c["value"], c["status"]) for c in v.get("candidates", [])]:
            texts.append((f, str(val), st))
    for f in ("products_services", "departments", "research_projects", "announcements"):
        for it in cp[f]:
            v = it["value"]
            texts.append((f, v["title"] if isinstance(v, dict) else str(v), it["status"]))
    weight = {"verified": 1.0, "partially_verified": 0.8, "assumed": 0.4}
    matched, score_sum = {}, 0.0
    for term in terms:
        pat = re.compile(rf"(?<![A-Za-z]){re.escape(term)}(?![A-Za-z])", re.I)
        for f, text, st in texts:
            if pat.search(text):
                if term not in matched:
                    matched[term] = {"term": term, "where": f, "status": st, "text": text[:120]}
                    score_sum += weight[st]
                break
    term_score = min(1.0, score_sum / 5) if terms else None
    u_fields = _fields_of(" ".join(terms))
    c_fields = _fields_of(" ".join(t for _, t, _ in texts))
    field_score = len(u_fields & c_fields) / len(u_fields) if u_fields else None
    ind_pref = [p.lower() for p in profile.preferred_industries]
    ctext = " ".join(t for f, t, _ in texts if f in ("industry", "sub_industry", "description")).lower()
    industry_score = (1.0 if any(p in ctext or any(w in ctext for w in p.split() if len(w) > 4) for p in ind_pref) else 0.0) if ind_pref and ctext else None
    locs = [str(it["value"]).lower() for it in cp["locations"]]
    pref_loc = [p.lower() for p in profile.preferred_locations]
    location_score = (1.0 if any(p in l or l in p for p in pref_loc for l in locs) else 0.0) if pref_loc and locs else None
    comps = {"terms": (term_score, 0.5), "fields": (field_score, 0.3), "industry": (industry_score, 0.1), "location": (location_score, 0.1)}
    avail = {k: v for k, v in comps.items() if v[0] is not None}
    score = round(sum(s * w for s, w in avail.values()) / sum(w for _, w in avail.values()), 2) if avail else None

    def hits(items):
        out = []
        for it in items:
            v = it["value"]
            txt = v["title"] if isinstance(v, dict) else str(v)
            hit = [t for t in terms if re.search(rf"(?<![A-Za-z]){re.escape(t)}(?![A-Za-z])", txt, re.I)]
            if hit or (_fields_of(txt) & u_fields):
                out.append({"name": txt, "matched_terms": hit, "status": it["status"], "sources": [s["url"] for s in it["sources"]]})
        return out

    prog = cp["internship_programme"]["state"]
    if prog in ("confirmed_programme", "confirmed_opening"):
        approach, speculative = "Confirmed internship channel exists: prepare an application via the official channel.", False
    elif prog == "open_applications_only":
        approach, speculative = "Open/general applications are invited (no specific vacancy): a tailored expression of interest is reasonable.", False
    elif score is not None and score >= 0.5:
        approach, speculative = ("SPECULATIVE: no public internship found, but the organisation is a strong fit. Treat as an assumption-based approach; "
                                 "lead with a relevant piece of work, do not claim a vacancy exists."), True
    else:
        approach, speculative = "Low priority: weak fit and no confirmed internship channel.", False
    gaps = [g for g, v in (("skills", profile.tech_skills or profile.nontech_skills), ("research interests or career goals", profile.research_interests or profile.career_goals),
                           ("preferred industries", profile.preferred_industries), ("preferred locations", profile.preferred_locations)) if not v]
    return {"score": score, "components": {k: v[0] for k, v in comps.items()}, "matched_terms": list(matched.values()),
            "suggested_departments": hits(cp["departments"]), "suggested_areas": hits(cp["products_services"]) + hits(cp["research_projects"]),
            "programme_state": prog, "speculative": speculative, "approach": approach,
            "profile_gaps_that_limit_this_analysis": gaps,
            "note": "Score is a relevance estimate from text overlap; assumed evidence is weighted down. It is not a prediction of acceptance."}
