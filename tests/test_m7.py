import os
"""Milestone 7-9: readiness tracker, capability evidence, programme data integrity, migration 0005."""
import json
import re
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select, text

from atlas import migrate, models as m
from atlas.db import Base, engine, session_scope
from atlas.readiness import capability, service as R
from atlas.sources import capture

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 17)


def _user(db):
    u = m.User(email="s@example.com", password_hash="x")
    db.add(u); db.flush()
    db.add(m.Profile(user_id=u.id, university="VIT Vellore", degree="B.Tech Mechanical Engineering", academic_year=1, country="India", graduation_year=2030))
    db.flush()
    return u


def _srfp(db, u):
    lines = ["Summer Research Fellowship Programme (SRFP)-2027 for B.Tech students.",
             "Students pursuing undergraduate or postgraduate programmes in Science, Engineering are eligible to apply.",
             "Applicants must have secured at least 65% marks in aggregate as well as in their core/main subjects.",
             "First, second or third year of B.S./B.E./B.Tech. (4-year programme)."]
    pages = [("https://srfp.aitchnu.tech/landing", ["Application for SRFP 2027 open. Deadline: 15 Jan 2027."])]
    html = capture.page_html("SRFP 2027", lines, pages)
    r = capture.register(db, u, "https://www.jncasr.ac.in/academic/fandeprogrammes/srfp/", html, "JNCASR", "https://www.jncasr.ac.in", "browser_capture",
                         extra_pages=pages, force_title="Summer Research Fellowship Programme (SRFP)-2027", location="Bengaluru", apply_url="https://srfp.aitchnu.tech/")
    return db.get(m.Opportunity, r["opportunities"][0]["opportunity_id"])


def test_programme_quotes_are_really_in_the_stored_captures():
    """Every curated task/quote must appear verbatim in a capture of the official page: the data file cannot drift from the evidence."""
    caps = " ".join(f.read_text(encoding="utf-8") for f in (ROOT / "captures").glob("*.txt"))
    norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()
    hay = norm(caps)
    missing = []
    for url, prog in R.DATA.items():
        if url.startswith("_"):
            continue
        for t in prog["tasks"]:
            for part in t["quote"].split(" ... "):
                if norm(part) not in hay:
                    missing.append((t["key"], part))
        for c in prog.get("capability", []):
            if norm(c["quote"]) not in hay:
                missing.append((c["id"], c["quote"]))
    assert not missing, missing


def test_seed_is_idempotent_and_preserves_completed_items():
    with session_scope() as db:
        u = _user(db); opp = _srfp(db, u)
        app = R.seed(db, u, opp, TODAY)
        n = len(app.readiness["items"]); assert n > 3
        first = next(i for i in app.readiness["items"] if i["kind"] == "confirm")
        R.set_item(db, app, first["id"], True, "checked the portal")
        app2 = R.seed(db, u, opp, TODAY)
        assert app2.id == app.id and len(app2.readiness["items"]) == n
        assert next(i for i in app2.readiness["items"] if i["id"] == first["id"])["done"] is True
        assert db.scalar(select(m.Application).where(m.Application.opportunity_id == opp.id)).deadline.date() == date(2027, 1, 15)


def test_done_requires_a_note_and_unknown_items_are_rejected():
    with session_scope() as db:
        u = _user(db); app = R.seed(db, u, _srfp(db, u), TODAY)
        iid = app.readiness["items"][0]["id"]
        with pytest.raises(R.ReadinessError):
            R.set_item(db, app, iid, True, "  ")
        with pytest.raises(R.ReadinessError):
            R.set_item(db, app, "nope", True, "x")


def test_atlas_can_never_mark_an_application_applied_and_ready_requires_documents_done():
    with session_scope() as db:
        u = _user(db); app = R.seed(db, u, _srfp(db, u), TODAY)
        for s in ("applied", "interview", "accepted", "rejected"):
            with pytest.raises(R.ReadinessError):
                R.set_status(db, app, s)
        with pytest.raises(R.ReadinessError):
            R.set_status(db, app, "ready_to_apply")        # open document/confirm/profile items remain
        assert app.submitted_at is None
        with pytest.raises(R.ReadinessError):
            R.confirm_applied(db, app, "")
        R.confirm_applied(db, app, "submitted on the portal, ref 123")
        assert app.status == "applied" and app.submitted_at is not None


def test_unclear_mandatory_conditions_become_tasks_for_the_student():
    with session_scope() as db:
        u = _user(db); app = R.seed(db, u, _srfp(db, u), TODAY)
        texts = " ".join(i["text"] for i in app.readiness["items"])
        assert "cgpa" in texts.lower()                        # the 65% threshold cannot be checked from the profile
        assert all(i["done"] is False for i in app.readiness["items"])


def test_capability_is_never_verified_and_prefers_improving_an_existing_project():
    with session_scope() as db:
        u = _user(db); opp = _srfp(db, u)
        opp.url = "https://fellowship.mlh.com/programs/software-engineering"        # reuse the MLH capability expectations
        assert {c["status"] for c in capability.assess(db, u, opp)} == {"none"}
        db.add(m.Project(user_id=u.id, title="PFMS", skills=["python", "git"], url=""))
        db.flush()
        got = {c["id"]: c for c in capability.assess(db, u, opp)}
        assert got["code"]["status"] == "private_self_reported" and "Improve your existing project 'PFMS'" in got["code"]["task"]
        db.scalar(select(m.Project)).url = "https://github.com/example/pfms"
        db.flush()
        got = {c["id"]: c for c in capability.assess(db, u, opp)}
        assert got["code"]["status"] == "public_self_reported" and got["code"]["task"] is None
        assert "verified" not in {c["status"] for c in got.values()}


@pytest.mark.skipif(os.environ.get("ATLAS_TEST_DATABASE_URL", "").startswith("sqlite"), reason="PostgreSQL migration chain")
def test_migration_0005_downgrades_and_upgrades_without_losing_applications():
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE")); c.execute(text("CREATE SCHEMA public"))
    migrate.run_migrations()
    with session_scope() as db:
        u = _user(db); app = R.seed(db, u, _srfp(db, u), TODAY); aid = app.id
    # run_migrations only upgrades: downgrade explicitly with alembic
    from alembic import command
    cfg = migrate._cfg()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0004")
    with engine.connect() as c:
        cols = {r[0] for r in c.execute(text("select column_name from information_schema.columns where table_name='applications'"))}
        assert "readiness" not in cols and c.execute(text("select count(*) from applications")).scalar() == 1
    migrate.run_migrations()
    with engine.connect() as c:
        assert c.execute(text("select id from applications")).scalar() == aid
        assert "readiness" in {r[0] for r in c.execute(text("select column_name from information_schema.columns where table_name='applications'"))}


def test_inspected_public_project_is_stronger_than_self_reported_but_still_not_verified():
    with session_scope() as db:
        u = _user(db); opp = _srfp(db, u)
        opp.url = "https://fellowship.mlh.com/programs/software-engineering"
        db.add(m.Project(user_id=u.id, title="P", skills=["python"], url="https://github.com/x/p", description="INSPECTED 2026-12-17: files read"))
        db.flush()
        got = {c["id"]: c for c in capability.assess(db, u, opp)}
        assert got["code"]["status"] == "public_inspected" and got["code"]["task"] is None
        assert "git" not in got                                  # an expectation the captured page does not state is not invented
        db.scalar(select(m.Project).where(m.Project.title == "P")).description = "INSPECTED 2026-12-17: files read. TESTS RUN 2026-12-17 by ATLAS: 10 passed, 0 failed"
        db.flush()
        got = {c["id"]: c for c in capability.assess(db, u, opp)}
        assert got["code"]["status"] == "public_tests_run" and got["code"]["task"] is None


def test_routes_quotes_are_in_captures_and_every_route_states_its_evidence_level():
    caps = " ".join(f.read_text(encoding="utf-8") for f in (ROOT / "captures").glob("*.txt"))
    norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()
    for r in R.routes():
        assert r["evidence"] in ("official", "student_stated", "pattern")
        if r["evidence"] in ("official", "pattern"):
            assert r["source_url"] and norm(r["quote"]) in norm(caps), r["id"]
        else:
            assert not r["source_url"] and not r["quote"]                 # a student statement is never dressed up as a source


def test_preparation_is_labelled_advice_and_builds_only_on_existing_projects():
    import json
    titles = {p["title"] for p in json.loads((ROOT / "data" / "self_reported.json").read_text(encoding="utf-8"))["projects"]}
    n = 0
    for url, prog in R.DATA.items():
        if url.startswith("_"):
            continue
        for e in prog.get("preparation", []):
            n += 1
            assert e["kind"] == "advice" and "not stated by the organisation" in e["label"]
            assert e["builds_on"] in titles, e                            # improve what exists; never invent a new project
    assert n >= 10
