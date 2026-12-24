#!/usr/bin/env python3
"""Discovery run for the GitHub website. Runs inside GitHub Actions (which has real internet access).

  python scripts/gh_discover.py --topic "perovskite solar cell research internship" --db public-data/atlas.db --out site/data

Uses ATLAS's own code: robots.txt first, rate limits, every attempt recorded, opportunities kept only when a posting carries an explicit
internship signal, requirements extracted with quoted evidence. The SQLite file is committed back to the repository, so records persist
between runs and duplicates are merged. Then everything is exported as JSON for the static site. Nothing is invented: a run that
finds nothing exports nothing new, and failures are exported with their reasons.

Only public data lives here (public postings, public pages, fetch logs). No profile, CV, login or e-mail data is created or exported."""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PUBLIC_EMAIL = "public-discovery@atlas.invalid"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", action="append", default=[], help="free text; finds organisations working on it and reads their official careers pages")
    ap.add_argument("--db", default="public-data/atlas.db")
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--no-starter", action="store_true", help="do not add the built-in starter job boards or the India registry")
    ap.add_argument("--export-only", action="store_true")
    ap.add_argument("--topics-file", default="topics.txt", help="standing topics, one per line, searched when no --topic is given")
    a = ap.parse_args()
    topics = [t.strip() for t in a.topic if t.strip()]
    tf = ROOT / a.topics_file
    if not topics and tf.exists():
        topics = [ln.strip() for ln in tf.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]

    db_path = Path(a.db).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ.setdefault("ATLAS_SCHEDULER", "false")
    os.environ.setdefault("ATLAS_SECRET_KEY", secrets.token_hex(32))   # never used for login here; only so the app can import

    from sqlalchemy import select

    from atlas import db as dbm
    from atlas import models as m
    from atlas.discovery.india import seed_india
    from atlas.discovery.query import parse_instruction
    from atlas.discovery.runner import run_discovery
    from atlas.discovery.starter import seed_starter
    from atlas.discovery.topic import retire_mislinked
    from atlas.migrate import run_migrations
    from atlas.security import hash_password

    run_migrations()
    with dbm.session_scope() as db:
        u = db.scalar(select(m.User).where(m.User.email == PUBLIC_EMAIL))
        if not u:   # owner of the public sources; it has a random password nobody knows and is never used to log in
            u = m.User(email=PUBLIC_EMAIL, password_hash=hash_password(secrets.token_urlsafe(32)))
            u.profile = m.Profile()
            db.add(u)
            db.flush()
        uid = u.id
        if not a.no_starter and not a.export_only:
            seed_starter(db, uid)
            seed_india(db, uid)
            retire_mislinked(db, uid)

    run = {"started_at": datetime.now(timezone.utc).isoformat(), "topic": "; ".join(topics), "where": "GitHub Actions" if os.getenv("GITHUB_ACTIONS") else "local"}
    if not a.export_only:
        if topics:
            from atlas.discovery.topic import expand
            agg = {"orgs_found": 0, "sources_added": 0, "no_website": 0, "no_careers_link": 0, "errors": []}
            for t in topics:
                with dbm.session_scope() as db:
                    e = expand(db, uid, parse_instruction(t))
                for k in ("orgs_found", "sources_added", "no_website", "no_careers_link"):
                    agg[k] += e[k]
                agg["errors"] += [f"{t}: {x}" for x in e["errors"]]
            run["topic_expansion"] = agg
        with dbm.session_scope() as db:
            r = run_discovery(db, uid)
        run.update(found=r["found"], new=r["new"], updated=r["updated"], errors=r["errors"],
                   sources={k: {kk: v[kk] for kk in ("found", "new", "updated", "error")} for k, v in r["sources"].items()})
        run["finished_at"] = datetime.now(timezone.utc).isoformat()
    export(Path(a.out), run if not a.export_only else None)
    print(json.dumps(run, indent=1, default=str))
    return 0


def export(out: Path, run: dict | None) -> None:
    from sqlalchemy import select

    from atlas import db as dbm
    from atlas import models as m
    from atlas.discovery import quality
    from atlas.discovery.india import organisations

    today = datetime.now(timezone.utc).date()
    out.mkdir(parents=True, exist_ok=True)
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    with dbm.session_scope() as db:
        opps, excluded = [], []
        for o in db.scalars(select(m.Opportunity).order_by(m.Opportunity.first_seen_at.desc())):
            snap = db.get(m.OpportunitySnapshot, o.snapshot_id) if o.snapshot_id else None
            reqs = [{"kind": r.kind, "level": r.level, "value": r.value, "status": r.status, "confidence": r.confidence,
                     "excerpt": r.excerpt, "source_url": r.source_url}
                    for r in db.scalars(select(m.OpportunityRequirement).where(m.OpportunityRequirement.opportunity_id == o.id).order_by(m.OpportunityRequirement.id))]
            rec = {"id": o.id, "title": o.title, "company": o.company.name, "website": o.company.website, "category": o.category,
                         "location": o.location, "remote_mode": o.remote_mode, "url": o.url, "apply_url": o.apply_url, "source": o.source,
                         "source_url": o.source_url, "posted_at": iso(o.posted_at), "first_seen_at": iso(o.first_seen_at),
                         "last_seen_at": iso(o.last_seen_at), "description": (o.description or "")[:6000],
                         "live": bool(snap and snap.is_live), "retrieved_at": iso(snap.fetched_at) if snap else None,
                         "snapshot_hash": snap.content_hash if snap else None, "requirements": reqs}
            q = quality.assess({"title": o.title, "category": o.category, "source": o.source, "last_seen": o.last_seen_at.date(), "description": o.description,
                                "location": o.location, "url": o.url, "apply_url": o.apply_url, "live": rec["live"]}, reqs, today)
            if q["excluded"]:       # kept in the database and shown under "Filtered out" with the reason, so a wrong exclusion can be seen
                excluded.append({"id": o.id, "title": o.title, "company": o.company.name, "url": o.url, "source_url": o.source_url, "reason": q["excluded"]})
            else:
                opps.append({**rec, "quality": q})
        records = len(opps)
        opps = quality.group(opps)
        names = {}
        for g in opps:
            names.setdefault(g["company"], []).append(g["quality"]["opening"])
        orgs = [{**x, "opportunities": len(names.get(x["organisation"], [])), "open": names.get(x["organisation"], []).count("open")} for x in organisations()]
        count = lambda f, v: sum(g["quality"][f] == v for g in opps)  # noqa: E731
        top = max(((len(v), k) for k, v in names.items()), default=(0, ""))
        summary = {"generated_at": datetime.now(timezone.utc).isoformat(), "opportunities": len(opps), "records": records, "filtered_out": len(excluded),
                   "opening": {k: count("opening", k) for k in quality.OPENING}, "india_access": {k: count("india_access", k) for k in ("in_india", "check", "restricted")},
                   "largest_organisation": {"name": top[1], "opportunities": top[0]}}
        attempts = [{"at": iso(x.attempted_at), "url": x.url, "host": x.host, "outcome": x.outcome, "http": x.http_status,
                     "detail": x.detail, "live": x.is_live}
                    for x in db.scalars(select(m.FetchAttempt).order_by(m.FetchAttempt.id.desc()).limit(500))]
        sources = [{"name": s.name, "kind": s.kind, "url": s.config.get("url") or s.config.get("board") or s.config.get("company"),
                    "company": s.config.get("company_name"), "found_via": s.config.get("found_via", "starter set"),
                    "last_run_at": iso(s.last_run_at), "last_status": s.last_status}
                   for s in db.scalars(select(m.Source).order_by(m.Source.id))]
    runs_f = out / "runs.json"
    runs = json.loads(runs_f.read_text()) if runs_f.exists() else []
    if run:
        runs = [run, *runs][:100]
    for name, data in (("opportunities.json", opps), ("excluded.json", excluded), ("organisations.json", orgs), ("summary.json", summary), ("attempts.json", attempts), ("sources.json", sources), ("runs.json", runs)):
        (out / name).write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
