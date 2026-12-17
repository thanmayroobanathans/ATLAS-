"""Browser-product API: authentication, buckets, evidence, save/workspace, search, isolation. Uses the REAL official-page captures (labelled browser_capture)."""
import importlib.util
import json
from pathlib import Path

import pytest
from sqlalchemy import select

from atlas import models as m
from atlas.api import product
from atlas.db import session_scope
from atlas.sources import capture
from tests.conftest import register

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("load_captures", ROOT / "scripts" / "load_captures.py")
LC = importlib.util.module_from_spec(spec); spec.loader.exec_module(LC)


def load_real(email="a@example.com", skills=True):
    with session_scope() as db:
        u = db.scalar(select(m.User).where(m.User.email == email))
        p = u.profile
        p.university, p.degree, p.academic_year, p.country, p.graduation_year = "VIT Vellore", "B.Tech Mechanical Engineering", 1, "India", 2030
        p.semester = 2
        if skills:
            p.research_interests = ["AI", "software engineering", "economics", "finance", "mathematics", "quantitative research", "data science", "business strategy"]
        if skills:
            data = json.loads((ROOT / "data" / "self_reported.json").read_text(encoding="utf-8"))     # the student's real, self-reported evidence
            for pr in data["projects"]:
                db.add(m.Project(user_id=u.id, title=pr["title"], description="SELF-REPORTED, not inspected by ATLAS. " + pr["description"], skills=pr["skills"], url=pr.get("url", "")))
            for sk in data["skills"]:
                db.add(m.Skill(user_id=u.id, name=sk["name"], level=sk.get("level", "")))
            db.flush()
        for f in sorted((ROOT / "captures").glob("*.txt")):
            h, text, pages = LC.parse(f)
            capture.register(db, u, h["url"], capture.page_html(h["title"], text, pages), h["company"], h.get("website", ""), "browser_capture",
                             extra_pages=pages, force_title=h["title"], location=h.get("location", ""), apply_url=h.get("apply_url", ""))


@pytest.fixture
def real(client, auth):
    load_real()
    return auth


def titles(items):
    return {i["title"][:20]: i["bucket"] for i in items}


def test_every_product_endpoint_requires_authentication(client):
    for path in ("/overview", "/opportunities", "/opportunities/1", "/search?q=x", "/organisations", "/research", "/capability", "/contributions", "/workspace", "/system", "/compare?ids=1,2"):
        assert client.get("/api/product" + path).status_code in (401, 403), path
    assert client.post("/api/product/import", json={}).status_code in (401, 403, 422)


def test_five_buckets_cover_every_opportunity_and_none_is_discarded(client, real):
    r = client.get("/api/product/opportunities", headers=real).json()
    assert r["total"] == 7
    assert [b["key"] for b in r["buckets"]] == list(product.BUCKETS)
    assert sum(b["count"] for b in r["buckets"]) == r["total"]
    by = {i["title"][:12]: i for i in r["items"]}
    assert by["Summer Resea"]["bucket"] == "potentially_eligible"          # open, marks unknown: never "apply now"
    assert by["Google Summe"]["bucket"] == "build_towards"                 # summer cycle
    assert by["Science Acad"]["bucket"] == "not_actionable"                # closed 30 Nov 2026
    assert by["Anthropic Fe"]["bucket"] == "not_actionable"                # deadline without a year
    assert "apply_now" not in {i["bucket"] for i in r["items"]}            # nothing is verified-eligible without the student's marks


def test_filters_and_criteria_are_returned(client, real):
    r = client.get("/api/product/opportunities?q=research&bucket=potentially_eligible&sort=deadline", headers=real).json()
    assert r["criteria"]["terms"] == ["research"] and r["criteria"]["bucket"] == "potentially_eligible"
    assert r["total"] >= 1 and all(i["bucket"] == "potentially_eligible" for i in r["items"])
    assert client.get("/api/product/opportunities?deadline_within_days=40", headers=real).json()["total"] >= 1


def test_profile_has_deadline_source_evidence_and_verification(client, real):
    items = client.get("/api/product/opportunities?q=Fellowship+Programme", headers=real).json()["items"]
    oid = next(i["id"] for i in items if i["title"].startswith("Summer Research"))
    p = client.get(f"/api/product/opportunities/{oid}", headers=real).json()
    assert p["deadline_detail"]["date"] == "2027-01-15"
    assert p["deadline_detail"]["sources"][0]["source_url"] == "https://srfp.aitchnu.tech/landing"          # the page that actually states it
    assert p["evidence"]["snapshot"]["retrieval"] == "browser_capture" and "not fetched by ATLAS" in p["evidence"]["snapshot"]["fetched_by"]
    assert p["evidence"]["verification"]["origin"].startswith("official page, transcribed")
    for key in ("organisation_profile", "official_url", "location", "programme_dates", "eligibility", "mandatory_requirements", "preferred_requirements",
                "last_checked", "skills", "next_action", "capability"):
        assert key in p, key
    assert any(r["kind"] == "cgpa" for r in p["mandatory_requirements"])
    assert p["eligibility"]["class"] == "B"                                                                    # not upgraded without the student's marks


def test_mlh_deadline_comes_from_the_application_page(client, real):
    mlh = next(i for i in client.get("/api/product/opportunities?q=MLH", headers=real).json()["items"])
    p = client.get(f"/api/product/opportunities/{mlh['id']}", headers=real).json()
    assert p["deadline"]["date"] == "2027-01-04" and p["deadline_detail"]["sources"][0]["source_url"] == "https://www.tfaforms.com/4956119"


def test_save_creates_checklist_idempotently_and_keeps_student_entries(client, real):
    oid = client.get("/api/product/opportunities?q=Summer+Research", headers=real).json()["items"][0]["id"]
    a = client.post(f"/api/product/opportunities/{oid}/save", headers=real)
    assert a.status_code == 201 and a.json()["created"] is True
    aid = a.json()["application_id"]
    assert client.post(f"/api/product/opportunities/{oid}/save", headers=real).json()["created"] is False
    w = client.get(f"/api/product/workspace/{aid}", headers=real).json()
    assert len(w["checklist"]) >= 8 and w["brief"]["sent_anything"] is False
    ref = client.post(f"/api/product/workspace/{aid}/referees", headers=real, json={"name": "Prof X", "role": "faculty"})
    assert ref.status_code == 201
    client.post(f"/api/product/opportunities/{oid}/save", headers=real)                                       # re-seed must not wipe referees
    assert [r["name"] for r in client.get(f"/api/product/workspace/{aid}", headers=real).json()["referees"]] == ["Prof X"]
    assert client.get("/api/product/opportunities?saved=yes", headers=real).json()["total"] == 1


def test_checklist_item_needs_a_note_and_applied_needs_explicit_confirmation(client, real):
    oid = client.get("/api/product/opportunities?q=Summer+Research", headers=real).json()["items"][0]["id"]
    aid = client.post(f"/api/product/opportunities/{oid}/save", headers=real).json()["application_id"]
    item = client.get(f"/api/product/workspace/{aid}", headers=real).json()["checklist"][0]["id"]
    assert client.patch(f"/api/product/workspace/{aid}/item", headers=real, json={"id": item, "done": True, "note": ""}).status_code == 422
    assert client.patch(f"/api/product/workspace/{aid}/item", headers=real, json={"id": item, "done": True, "note": "checked mark sheet"}).status_code == 200
    assert client.post(f"/api/product/workspace/{aid}/status", headers=real, json={"status": "applied"}).status_code == 422       # ATLAS cannot set it
    assert client.post(f"/api/product/workspace/{aid}/status", headers=real, json={"status": "ready_to_apply"}).status_code == 422  # open items remain
    assert client.post(f"/api/product/workspace/{aid}/applied", headers=real, json={"confirm": False, "note": "ref 123"}).status_code == 422
    assert client.post(f"/api/product/workspace/{aid}/outcome", headers=real, json={"kind": "offer"}).status_code == 409          # not applied yet
    ok = client.post(f"/api/product/workspace/{aid}/applied", headers=real, json={"confirm": True, "note": "submitted on portal, ref 123"})
    assert ok.status_code == 200 and ok.json()["status"] == "applied"
    assert client.post(f"/api/product/workspace/{aid}/interviews", headers=real, json={"format": "video", "topics": ["research note"]}).status_code == 201
    assert client.post(f"/api/product/workspace/{aid}/outcome", headers=real, json={"kind": "rejection", "note": "no seat"}).json()["status"] == "rejected"


def test_users_cannot_see_each_others_workspace_or_contributions(client, real):
    oid = client.get("/api/product/opportunities?q=Summer+Research", headers=real).json()["items"][0]["id"]
    aid = client.post(f"/api/product/opportunities/{oid}/save", headers=real).json()["application_id"]
    cid = client.post("/api/product/contributions", headers=real, json={"title": "fix typo", "organisation": "X"}).json()["id"]
    other = register(client, "b@example.com")
    assert client.get(f"/api/product/workspace/{aid}", headers=other).status_code == 404
    assert client.patch(f"/api/product/contributions/{cid}", headers=other, json={"status": "merged"}).status_code == 404
    assert client.delete(f"/api/product/contributions/{cid}", headers=other).status_code == 404
    assert client.get("/api/product/workspace", headers=other).json()["items"] == []
    assert client.get("/api/product/contributions", headers=other).json()["items"] == []
    assert client.patch(f"/api/product/workspace/{aid}/item", headers=other, json={"id": "x", "done": False}).status_code == 404


def test_global_search_states_its_criteria_and_finds_real_records(client, real):
    r = client.get("/api/product/search?q=find+mathematics+research+programmes", headers=real).json()
    assert r["criteria"]["terms"] == ["mathematics", "research", "programmes"]
    assert "not semantic" in r["criteria"]["method"] or "no semantic" in r["criteria"]["method"]
    assert any("Mathematics" in o["title"] for o in r["opportunities"])
    ai = client.get("/api/product/search?q=AI+research", headers=real).json()
    assert ai["criteria"]["synonyms"]["ai"] and ai["counts"]["opportunities"] >= 0
    assert client.get("/api/product/search?q=", headers=real).json()["opportunities"] == []
    assert client.get("/api/product/search?q=zzzzqqqq", headers=real).json()["counts"]["opportunities"] == 0


def test_organisation_view_does_not_invent_research(client, real):
    orgs = client.get("/api/product/organisations", headers=real).json()["items"]
    mlh = next(o for o in orgs if o["name"] == "Major League Hacking")
    d = client.get(f"/api/product/organisations/{mlh['id']}", headers=real).json()
    assert d["verified_facts"] == [] and "No organisation research has been run" in d["coverage_note"]
    assert d["pages_from_opportunities"] and len(d["opportunities"]) == 2


def test_research_view_connects_topics_only_through_stored_pages(client, real):
    r = client.get("/api/product/research", headers=real).json()
    assert r["publications"] == [] and r["laboratories"] == [] and r["not_available"]
    for t in r["topics"]:
        assert all(c["matched_term"] and c["opportunity_id"] for c in t["connections"])


def test_capability_keeps_eligibility_separate_and_labels_evidence(client, real):
    c = client.get("/api/product/capability", headers=real).json()
    assert "separate from formal eligibility" in c["separation_note"] and set(c["evidence_scale"]) == {"tests_run", "inspected", "public_self_reported", "private_self_reported"}


def test_contributions_crud_and_validation(client, real):
    r = client.post("/api/product/contributions", headers=real, json={"title": "docs fix", "organisation": "Org", "kind": "pull_request", "url": "https://github.com/x/y/pull/1"})
    assert r.status_code == 201
    cid = r.json()["id"]
    assert client.post("/api/product/contributions", headers=real, json={"title": "bad", "kind": "nope"}).status_code == 422
    assert client.post("/api/product/contributions", headers=real, json={"title": "bad url", "url": "javascript:alert(1)"}).status_code == 422
    assert client.patch(f"/api/product/contributions/{cid}", headers=real, json={"status": "merged"}).json()["status"] == "merged"
    assert client.get("/api/product/contributions", headers=real).json()["routes"]
    assert client.delete(f"/api/product/contributions/{cid}", headers=real).status_code == 204


def test_import_page_is_labelled_imported_and_validates_input(client, real):
    body = {"url": "https://example.edu/summer-research", "organisation": "Example Institute", "title": "Summer Research Fellowship 2027", "website": "https://example.edu",
            "text": "Summer Research Fellowship 2027 for undergraduate students.\nApplication deadline: 20 March 2027.\nApplicants must be enrolled in a B.Tech programme."}
    r = client.post("/api/product/import", headers=real, json=body)
    assert r.status_code == 201 and r.json()["opportunity_ids"]
    p = client.get(f"/api/product/opportunities/{r.json()['opportunity_ids'][0]}", headers=real).json()
    assert p["evidence"]["snapshot"]["retrieval"] == "imported" and "not fetched by ATLAS" in p["evidence"]["snapshot"]["fetched_by"]
    assert p["deadline"]["date"] == "2027-03-20"
    assert client.post("/api/product/import", headers=real, json={**body, "url": "file:///etc/passwd"}).status_code == 422
    assert client.post("/api/product/import", headers=real, json={**body, "text": "short"}).status_code == 422


def test_system_health_reports_untested_live_discovery_honestly(client, real):
    s = client.get("/api/product/system", headers=real).json()
    assert s["live_discovery"]["status"] == "untested" and s["migration_revision"] == "0007"
    assert s["snapshot_origins"].get("browser_capture", 0) >= 7
    with session_scope() as db:
        u = db.scalar(select(m.User))
        db.add(m.FetchAttempt(user_id=u.id, url="https://x.example/jobs", host="x.example", outcome="blocked", http_status=403, detail="proxy denied", is_live=False))
    s = client.get("/api/product/system", headers=real).json()["live_discovery"]
    assert s["status"] == "unavailable" and "blocked" in s["detail"]


def test_overview_numbers_come_from_real_rows(client, real):
    oid = client.get("/api/product/opportunities?q=Summer+Research", headers=real).json()["items"][0]["id"]
    client.post(f"/api/product/opportunities/{oid}/save", headers=real)
    o = client.get("/api/product/overview", headers=real).json()
    assert o["totals"]["opportunities"] == 7 and o["totals"]["saved"] == 1
    assert sum(b["count"] for b in o["buckets"]) == 7
    assert o["deadlines"] and o["deadlines"][0]["deadline"]["days_left"] <= o["deadlines"][-1]["deadline"]["days_left"]
    assert o["pending_actions"] and o["pending_total"] >= len(o["pending_actions"])
    assert any(x["status"] == "discovered" or x["status"] == "researching" for x in o["pipeline"] if x["count"])
    assert client.get("/api/product/compare?ids=1", headers=real).status_code == 422


def test_password_change_requires_the_current_password(client, auth):
    assert client.post("/api/product/account/password", headers=auth, json={"current": "wrong-password", "new": "a-new-long-password"}).status_code == 403
    assert client.post("/api/product/account/password", headers=auth, json={"current": "correct-horse-1", "new": "short"}).status_code == 422
    assert client.post("/api/product/account/password", headers=auth, json={"current": "correct-horse-1", "new": "a-new-long-password"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "a-new-long-password"}).status_code == 200


def test_missing_mandatory_skill_moves_an_open_opportunity_to_build_towards_not_out_of_sight(client, auth):
    load_real(skills=False)                                                    # a student with no recorded projects or skills
    r = client.get("/api/product/opportunities", headers=auth).json()
    srfp = next(i for i in r["items"] if i["title"].startswith("Summer Research"))
    assert srfp["bucket"] == "build_towards" and "missing mandatory skill" in srfp["bucket_why"]
    assert r["total"] == 7                                                     # nothing disappears because of a skill gap
