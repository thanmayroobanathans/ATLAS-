"""Application readiness: a checklist per application, separate from formal eligibility and from capability.

Seeded from (a) the deterministic assessment (every mandatory condition that is 'unclear' becomes a task for the student) and
(b) curated, source-cited tasks in programmes.json. ATLAS never submits and never sets 'applied': only the student does, explicitly."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from .. import models as m
from ..audit import audit
from ..scoring import service

DATA = json.loads((Path(__file__).parent / "programmes.json").read_text(encoding="utf-8"))
OPEN_STATUSES = ("discovered", "researching", "shortlisted", "preparing", "ready_to_apply")
ATLAS_MAY_SET = OPEN_STATUSES          # 'applied' and later are set only by the student (confirm_applied)


def routes() -> list[dict]:
    return json.loads((Path(__file__).parent / "routes.json").read_text(encoding="utf-8"))


def programme(opp: m.Opportunity) -> dict:
    return DATA.get(opp.url) or DATA.get(opp.source_url) or {}


def _id(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:10]


def _deadline(a: dict) -> date | None:
    d = a["deadline"].get("date")
    return date.fromisoformat(d) if isinstance(d, str) else d


def build_items(a: dict, opp: m.Opportunity) -> list[dict]:
    dl = _deadline(a) if a["deadline"].get("actionable") else None
    items: list[dict] = []
    for c in a["checks"]:
        if c["level"] == "mandatory" and c["result"] == "unclear":
            kind = "profile" if "profile" in c["reason"] else "confirm"
            items.append({"id": _id("check", c["kind"], c["reason"][:60]), "kind": kind, "origin": "assessment",
                          "text": f"{c['kind']}: {c['reason']}", "due": (dl - timedelta(days=14)).isoformat() if dl else None,
                          "source_url": opp.url, "quote": ""})
    for t in programme(opp).get("tasks", []):
        due = t.get("due") or ((dl - timedelta(days=t["days_before_deadline"])).isoformat() if dl and t.get("days_before_deadline") is not None else None)
        items.append({"id": _id("task", opp.id, t["key"]), "kind": t["kind"], "origin": "programme", "text": t["text"], "due": due,
                      "source_url": t["source_url"], "quote": t["quote"]})
    return items


def seed(db: Session, user: m.User, opp: m.Opportunity, today: date | None = None) -> m.Application:
    """Create or refresh the checklist. Items already marked done are never lost; undone items that are no longer generated are dropped."""
    a = service.assess(db, user, opp, today=today)
    app = db.scalar(select(m.Application).where(m.Application.user_id == user.id, m.Application.opportunity_id == opp.id))
    if app is None:
        app = m.Application(user_id=user.id, opportunity_id=opp.id, status="researching")
        db.add(app)
    old = {i["id"]: i for i in (app.readiness or {}).get("items", [])}
    new = {i["id"]: i for i in build_items(a, opp)}
    items = []
    for iid, it in new.items():
        prev = old.get(iid)
        it.update({"done": bool(prev and prev.get("done")), "note": prev.get("note", "") if prev else "", "done_at": prev.get("done_at") if prev else None})
        items.append(it)
    items += [i for iid, i in old.items() if iid not in new and i.get("done")]
    items.sort(key=lambda i: (i["due"] or "9999", i["kind"], i["id"]))
    app.readiness = {**(app.readiness or {}), "items": items, "seeded_at": datetime.now(timezone.utc).isoformat(),      # keep referees and other student-entered keys
                     "assessment": {"class": a["classification"]["code"], "queue": a["queue"]["name"]}}
    app.eligibility = a["classification"]["code"]
    app.priority_score = a["score"]["priority_score"]
    app.application_url = opp.apply_url or opp.url or ""
    app.deadline = datetime.combine(_deadline(a), datetime.min.time(), tzinfo=timezone.utc) if a["deadline"].get("actionable") and _deadline(a) else None
    flag_modified(app, "readiness")
    db.flush()
    return app


class ReadinessError(ValueError):
    pass


def set_item(db: Session, app: m.Application, item_id: str, done: bool, note: str = "") -> dict:
    items = (app.readiness or {}).get("items", [])
    it = next((i for i in items if i["id"] == item_id), None)
    if it is None:
        raise ReadinessError(f"no such item: {item_id}")
    if done and not note.strip():
        raise ReadinessError("a note is required to mark an item done: say what you checked or did, so the record is evidence and not a tick")
    it["done"], it["note"], it["done_at"] = done, note.strip() if done else "", datetime.now(timezone.utc).isoformat() if done else None
    flag_modified(app, "readiness")
    audit(db, "readiness.item", user_id=app.user_id, entity="application", entity_id=app.id, item=item_id, done=done)
    return it


def set_status(db: Session, app: m.Application, status: str) -> None:
    """ATLAS-side statuses only. 'applied' and later need confirm_applied(): ATLAS never submits and never claims a submission."""
    if status not in ATLAS_MAY_SET:
        raise ReadinessError(f"'{status}' can only be recorded by the student through confirm_applied")
    open_items = [i for i in (app.readiness or {}).get("items", []) if not i["done"] and i["kind"] in ("document", "confirm", "profile")]
    if status == "ready_to_apply" and open_items:
        raise ReadinessError(f"{len(open_items)} document/confirm/profile item(s) still open")
    app.status = status


def confirm_applied(db: Session, app: m.Application, note: str) -> None:
    if not note.strip():
        raise ReadinessError("say where and when you applied (e.g. the confirmation reference)")
    app.status, app.submitted_at, app.notes = "applied", datetime.now(timezone.utc), (app.notes + "\n" + note.strip()).strip()
    audit(db, "application.student_confirmed_applied", user_id=app.user_id, entity="application", entity_id=app.id)


def summary(app: m.Application, today: date) -> dict:
    items = (app.readiness or {}).get("items", [])
    open_ = [i for i in items if not i["done"]]
    overdue = [i for i in open_ if i["due"] and date.fromisoformat(i["due"]) < today]
    return {"application": app.id, "status": app.status, "items": len(items), "open": len(open_), "overdue": len(overdue),
            "next": sorted(open_, key=lambda i: i["due"] or "9999")[:3],
            "days_to_deadline": (app.deadline.date() - today).days if app.deadline else None}
