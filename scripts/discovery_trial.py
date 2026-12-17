#!/usr/bin/env python3
"""Prove live discovery from THIS machine, then print exactly what happened. Adds nothing fake.

  python scripts/discovery_trial.py                        # default small set of official public job boards
  python scripts/discovery_trial.py --source greenhouse:anthropic:Anthropic --source lever:palantir:Palantir
  python scripts/discovery_trial.py --report-only          # show what is stored, retrieve nothing

Source spec = kind:token:Company   (kind: greenhouse | lever | ashby)   or   career_page:https://official.page/url:Company
It uses ATLAS's own Fetcher: robots.txt is read first, requests are rate limited, a 401/403/CAPTCHA means "skip".
Every attempt, success or failure, is stored in fetch_attempts; every body in opportunity_snapshots. Opportunities are
stored only when a posting title carries an explicit internship signal, so 0 postings from a board is a legitimate result.
The database is the one ATLAS uses (DATABASE_URL). Nothing is deleted or reset."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sqlalchemy import func, select  # noqa: E402

from atlas import db as dbm  # noqa: E402
from atlas import models as m  # noqa: E402
from atlas.discovery.runner import run_discovery, validate_source  # noqa: E402
from atlas.migrate import run_migrations  # noqa: E402

DEFAULTS = ["greenhouse:anthropic:Anthropic", "lever:palantir:Palantir", "ashby:openai:OpenAI"]
KEY = {"greenhouse": "board", "ashby": "board", "lever": "company", "career_page": "url"}


def parse(spec: str) -> tuple[str, str, dict]:
    kind, _, rest = spec.partition(":")
    value, _, company = rest.rpartition(":")
    if kind not in KEY or not value or not company:
        sys.exit(f"bad --source {spec!r}: expected kind:token:Company")
    return kind, f"{company} ({kind})", {KEY[kind]: value, "company_name": company}


def counts(db) -> dict:
    n = lambda t: db.scalar(select(func.count()).select_from(t))  # noqa: E731
    return {"opportunities": n(m.Opportunity), "organisations": n(m.Company), "snapshots": n(m.OpportunitySnapshot),
            "requirements": n(m.OpportunityRequirement), "fetch_attempts": n(m.FetchAttempt), "sources": n(m.Source)}


def report(db, uid: int) -> None:
    print("\n== fetch attempts (newest first) ==")
    rows = db.scalars(select(m.FetchAttempt).where(m.FetchAttempt.user_id == uid).order_by(m.FetchAttempt.id.desc()).limit(30)).all()
    for a in rows:
        print(f"  {a.attempted_at:%Y-%m-%d %H:%M:%S}Z  {a.outcome:<11} http={a.http_status or '-':<4} live={'yes' if a.is_live else 'NO '}  {a.url}")
        if a.outcome != "ok":
            print(f"      why: {a.detail[:300]}")
    if not rows:
        print("  none recorded")
    print("\n== stored opportunities ==")
    opps = db.scalars(select(m.Opportunity).order_by(m.Opportunity.id)).all()
    for o in opps:
        snap = db.get(m.OpportunitySnapshot, o.snapshot_id) if o.snapshot_id else None
        how = "LIVE fetch" if (snap and snap.is_live) else f"not live ({o.source})"
        print(f"  #{o.id} {o.title}  [{o.company.name}]  {how}")
        print(f"      source: {o.source_url}   first seen {o.first_seen_at:%Y-%m-%d %H:%M}Z   snapshot {o.snapshot_id or 'none'}")
        for r in db.scalars(select(m.OpportunityRequirement).where(m.OpportunityRequirement.opportunity_id == o.id).limit(3)):
            print(f"      requirement [{r.kind}/{r.level}/{r.status}] evidence: {r.excerpt[:140]!r}")
    if not opps:
        print("  none stored")
    print("\n== record counts ==\n  " + ", ".join(f"{k}={v}" for k, v in counts(db).items()))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", action="append", help="kind:token:Company (repeatable). Default: a small public set.")
    ap.add_argument("--email", help="which ATLAS account owns the sources (default: the only/first account)")
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args()
    run_migrations()
    print(f"database: {dbm.engine.url.render_as_string(hide_password=True)}")
    with dbm.session_scope() as db:
        q = select(m.User).order_by(m.User.id)
        if a.email:
            q = q.where(m.User.email == a.email.lower())
        u = db.scalars(q).first()
        if not u:
            sys.exit("no ATLAS account found: run scripts/create_user.py first")
        uid = u.id
        print(f"account : {u.email}\nbefore  : " + ", ".join(f"{k}={v}" for k, v in counts(db).items()))
        if not a.report_only:
            for spec in (a.source or DEFAULTS):
                kind, name, cfg = parse(spec)
                validate_source(kind, cfg)
                if not db.scalar(select(m.Source).where(m.Source.user_id == uid, m.Source.kind == kind, m.Source.name == name)):
                    db.add(m.Source(user_id=uid, kind=kind, name=name, config=cfg))
    if not a.report_only:
        with dbm.session_scope() as db:
            r = run_discovery(db, uid)
        print("\n== run result ==")
        for name, st in r["sources"].items():
            print(f"  {name}: found={st['found']} new={st['new']} updated={st['updated']}" + (f"  ERROR: {st['error']}" if st["error"] else ""))
        bad = len(r["errors"])
        print(f"  sources ok: {len(r['sources']) - bad}, failed: {bad}")
    with dbm.session_scope() as db:
        report(db, uid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
