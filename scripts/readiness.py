#!/usr/bin/env python3
"""ATLAS status and readiness. Nothing here submits or contacts anyone.
  readiness.py seed            create/refresh checklists for every not-closed opportunity
  readiness.py show            deadlines, checklist progress, capability gaps and next actions (the M10 status view)
  readiness.py done ITEM_ID "note"   mark a checklist item done (a note is required)
  readiness.py undo ITEM_ID
  readiness.py applied APP_ID "where/when/reference"   ONLY after YOU have submitted on the official site"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sqlalchemy import select  # noqa: E402

from atlas import models as m  # noqa: E402
from atlas.db import session_scope  # noqa: E402
from atlas.readiness import capability, service as R  # noqa: E402
from atlas.scoring import service  # noqa: E402

TODAY = date.today()


def _apps(db, u):
    return db.scalars(select(m.Application).where(m.Application.user_id == u.id).order_by(m.Application.id)).all()


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "show"
    with session_scope() as db:
        u = db.scalar(select(m.User))
        if cmd == "seed":
            for o in db.scalars(select(m.Opportunity).order_by(m.Opportunity.id)).all():
                a = service.assess(db, u, o, today=TODAY)
                if a["queue"]["name"] in ("closed", "ineligible") or not R.programme(o) and a["deadline"]["state"] == "unresolved_year":
                    continue
                app = R.seed(db, u, o, TODAY)
                print(f"seeded application {app.id} for #{o.id} {o.title[:50]}: {len(app.readiness['items'])} items")
        elif cmd == "done":
            for app in _apps(db, u):
                if any(i["id"] == argv[2] for i in app.readiness.get("items", [])):
                    R.set_item(db, app, argv[2], True, argv[3] if len(argv) > 3 else ""); print("done")
        elif cmd == "undo":
            for app in _apps(db, u):
                if any(i["id"] == argv[2] for i in app.readiness.get("items", [])):
                    R.set_item(db, app, argv[2], False); print("reopened")
        elif cmd == "applied":
            R.confirm_applied(db, db.get(m.Application, int(argv[2])), argv[3] if len(argv) > 3 else ""); print("recorded (by you)")
        else:
            show(db, u)


def show(db, u):
    print(f"ATLAS status, {TODAY.isoformat()}\n")
    for app in _apps(db, u):
        o = db.get(m.Opportunity, app.opportunity_id)
        s = R.summary(app, TODAY)
        print(f"== {o.title[:60]}  [{app.status}; class {app.eligibility}; priority {app.priority_score}]")
        print(f"   apply: {app.application_url}")
        print(f"   deadline: {app.deadline.date() if app.deadline else 'none stated / rolling'}  days left: {s['days_to_deadline']}  checklist: {s['items']-s['open']}/{s['items']} done, {s['overdue']} overdue")
        for i in sorted([x for x in app.readiness['items'] if not x['done']], key=lambda x: x['due'] or '9999'):
            print(f"   [ ] {i['id']} {i['due'] or '-':10} {i['kind']:9} {i['text'][:105]}")
        for c in capability.assess(db, u, o):
            print(f"   capability: {c['status']:22} {c['expectation'][:70]}")
            if c["task"]:
                print(f"       -> {c['task'][:150]}")
        for e in capability.preparation(o):
            print(f"   prepare ({e['builds_on']}): {e['text'][:140]}")
        print()
    print("Entry routes (evidence level shown; nothing has been contacted):")
    for r in R.routes():
        print(f"   [{r['evidence']:12}] {r['text'][:120]}\n                  next: {r['next_action'][:100]}")


main(sys.argv)
