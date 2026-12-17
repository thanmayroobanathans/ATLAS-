"""Milestone 5 (offline): source trust tiers, per-claim verification, recorded fetch failures, snapshots, import, pending adapters.

Everything here uses loopback fixtures. Nothing in this file is live-web validation and nothing may be reported as such."""
import pytest
from sqlalchemy import select

from atlas import models as m
from atlas.config import settings
from atlas.db import session_scope
from atlas.discovery.runner import run_discovery, validate_source
from atlas.sources import trust
from atlas.sources.render import needs_javascript
from fixture_server import make_server
from conftest import register


@pytest.fixture
def srv(monkeypatch):
    monkeypatch.setenv("ATLAS_ALLOW_PRIVATE_HOSTS", "true")
    monkeypatch.setattr(settings, "crawl_delay_seconds", 0)
    s, hits = make_server()
    s.base = f"http://127.0.0.1:{s.server_port}"
    yield s
    s.shutdown()


def mk_user():
    with session_scope() as db:
        u = m.User(email="u@example.com", password_hash="x")
        u.profile = m.Profile()
        db.add(u)
        db.flush()
        return u.id


def add_src(uid, kind, name, cfg):
    with session_scope() as db:
        s = m.Source(user_id=uid, kind=kind, name=name, config=cfg)
        db.add(s)
        db.flush()
        return s.id


# ------------------------------------------------------------------ tiers
def test_tier_rules(monkeypatch):
    t = trust.tier_of
    assert t("https://boards.greenhouse.io/x/1", "greenhouse", "")[0] == "A"                  # configured ATS board
    assert t("https://careers.acme.example/job/1", "career_page", "acme.example")[0] == "A"   # org's own registrable domain
    assert t("https://www.iitb.ac.in/intern", "career_page", "other.example")[0] == "B"
    assert t("https://cs.example.edu/intern", "rss", "other.example")[0] == "B"
    assert t("https://jobs.agg.example/1", "rss", "acme.example")[0] == "D"                   # third party, not declared -> D
    assert t("https://evil-acme.example/1", "rss", "acme.example")[0] == "D"                  # look-alike domain is NOT the org
    monkeypatch.setenv("ATLAS_REPUTABLE_DOMAINS", "agg.example")
    assert t("https://jobs.agg.example/1", "rss", "acme.example")[0] == "C"                   # only when the user declares it
    monkeypatch.setenv("ATLAS_PROGRAMME_DOMAINS", "gsoc.example")
    assert t("https://www.gsoc.example/p", "rss", "")[0] == "B"


def test_claim_status_never_exceeds_tier():
    cs = trust.claim_status
    assert cs("A", "mandatory", "supported") == "verified" and cs("B", "mandatory", "no_snapshot") == "verified"
    assert cs("A", "mandatory", "not_found") == "partially_verified"       # official page, but the claim is not in the stored body
    assert cs("C", "mandatory", "supported") == "partially_verified" and cs("D", "mandatory", "supported") == "partially_verified"
    assert cs("A", "inferred", "supported") == "assumed"
    assert trust.cap_confidence("D", "high") == "medium" and trust.cap_confidence("A", "high") == "high"


def test_claim_check_against_snapshot():
    body = "<html><body><h1>Intern</h1><ul><li>Open to second-year students only.</li></ul></body></html>"
    sn = trust.snapshot_text(body)
    assert trust.check_claim("- Open to second-year students only.", "pattern", sn) == "supported"
    assert trust.check_claim("Open to third-year students only.", "pattern", sn) == "not_found"
    assert trust.check_claim("anything", "pattern", None) == "no_snapshot"
    assert trust.check_claim("location field: Remote", "location-field", sn) == "structured_field"
    js = '{"jobs":[{"content":"&lt;p&gt;Open to second-year students only.&lt;/p&gt;"}]}'
    assert trust.check_claim("Open to second-year students only.", "pattern", trust.snapshot_text(js, "application/json")) == "supported"


def test_render_detection():
    spa = '<html><body><div id="root"></div><script src="/app.js"></script></body></html>'
    assert needs_javascript(spa, False) and not needs_javascript(spa, True)
    assert not needs_javascript("<html><body><p>" + "Real visible text. " * 30 + "</p></body></html>", False)


# ------------------------------------------------------------------ recorded retrieval
def test_every_attempt_is_recorded_including_failures(srv):
    uid = mk_user()
    add_src(uid, "career_page", "priv", {"url": srv.base + "/private/jobs", "company_name": "Priv"})
    add_src(uid, "career_page", "locked", {"url": srv.base + "/locked", "company_name": "Locked"})
    add_src(uid, "career_page", "boom", {"url": srv.base + "/boom", "company_name": "Boom"})
    add_src(uid, "greenhouse", "ok", {"board": "acme", "api_base": srv.base, "company_name": "Acme"})
    with session_scope() as db:
        run_discovery(db, uid)
    with session_scope() as db:
        rows = db.scalars(select(m.FetchAttempt).order_by(m.FetchAttempt.id)).all()
        by = {}
        for r in rows:
            by.setdefault(r.outcome, []).append(r)
        assert {"robots", "blocked", "http", "ok"} <= set(by)
        assert by["blocked"][0].http_status == 403 and by["http"][0].http_status == 500
        assert all(r.is_live is False for r in rows)               # loopback fixtures are never "live"
        assert all(r.user_id == uid for r in rows)


def test_failure_record_survives_task_rollback(srv):
    uid = mk_user()
    add_src(uid, "career_page", "locked", {"url": srv.base + "/locked", "company_name": "Locked"})
    with pytest.raises(RuntimeError):
        with session_scope() as db:
            run_discovery(db, uid)
            raise RuntimeError("task failed afterwards")
    with session_scope() as db:
        assert db.scalar(select(m.FetchAttempt).where(m.FetchAttempt.outcome == "blocked")) is not None


def test_snapshot_stored_linked_and_changed_content_is_a_new_row(srv):
    uid = mk_user()
    add_src(uid, "greenhouse", "ok", {"board": "acme", "api_base": srv.base, "company_name": "Acme"})
    with session_scope() as db:
        run_discovery(db, uid)
    with session_scope() as db:
        o = db.scalar(select(m.Opportunity).where(m.Opportunity.title == "Software Engineering Intern"))
        s = db.get(m.OpportunitySnapshot, o.snapshot_id)
        assert s.retrieval == "fetcher" and s.is_live is False and "Software Engineering Intern" in s.body and len(s.content_hash) == 64
        n = len(db.scalars(select(m.OpportunitySnapshot)).all())
    with session_scope() as db:
        run_discovery(db, uid)                                      # identical body: reused, not duplicated
    with session_scope() as db:
        assert len(db.scalars(select(m.OpportunitySnapshot)).all()) == n


def test_javascript_page_is_recorded_unrenderable_and_yields_nothing(srv):
    srv.pages["/spa"] = '<html><head><title>Careers</title></head><body><div id="root"></div><script src="/bundle.js"></script></body></html>'
    uid = mk_user()
    add_src(uid, "career_page", "spa", {"url": srv.base + "/spa", "company_name": "Spa Co", "speculative": True})
    with session_scope() as db:
        r = run_discovery(db, uid)
    assert r["found"] == 0                                           # not even the speculative lead: the page was never read
    with session_scope() as db:
        a = db.scalar(select(m.FetchAttempt).where(m.FetchAttempt.outcome == "unrenderable"))
        assert a and "JavaScript" in a.detail


# ------------------------------------------------------------------ tiers flow into stored requirements
def test_requirements_carry_tier_and_claim_check(client, srv):
    h = register(client)
    uid = mk_user()
    add_src(uid, "greenhouse", "ok", {"board": "acme", "api_base": srv.base, "company_name": "Acme", "website": "https://acme.example"})
    with session_scope() as db:
        run_discovery(db, uid)
    with session_scope() as db:
        o = db.scalar(select(m.Opportunity).where(m.Opportunity.title == "Software Engineering Intern"))
        rows = db.scalars(select(m.OpportunityRequirement).where(m.OpportunityRequirement.opportunity_id == o.id)).all()
        from atlas.scoring import service
        service.rebuild_requirements(db, o, apply=True)
        rows = db.scalars(select(m.OpportunityRequirement).where(m.OpportunityRequirement.opportunity_id == o.id)).all()
        assert rows and all(r.source_tier == "A" and r.snapshot_id == o.snapshot_id for r in rows)
        assert {r.claim_check for r in rows} <= {"supported", "not_found", "structured_field"}
        assert any(r.claim_check == "supported" for r in rows)


def test_third_party_claims_are_never_verified(client):
    from atlas.dedup import upsert_company, upsert_opportunity
    from atlas.scoring import service
    with session_scope() as db:
        c = upsert_company(db, "Acme", "https://acme.example")
        o, _ = upsert_opportunity(db, c, title="Data Intern", url="https://board.other.example/1", source="rss", source_url="https://board.other.example/feed",
                                  description="Requirements\n- Python\nOpen to second-year students only.\n" + "Work with mentors on real projects. " * 12,
                                  location="Remote", remote_mode="remote")
        service.rebuild_requirements(db, o, apply=True)
        rows = db.scalars(select(m.OpportunityRequirement).where(m.OpportunityRequirement.opportunity_id == o.id)).all()
        assert rows and {r.source_tier for r in rows} == {"D"}
        assert not [r for r in rows if r.status == "verified"]
        assert not [r for r in rows if r.confidence == "high"]


# ------------------------------------------------------------------ import
JSONLD_PAGE = """<html><head><script type="application/ld+json">{"@type":"JobPosting","title":"Research Intern","description":"<p>Requirements</p><ul><li>Python</li></ul><p>Open to second-year students only.</p>",
"employmentType":"INTERN","jobLocation":{"address":{"addressLocality":"Pune","addressCountry":"IN"}}}</script></head><body>x</body></html>"""


def test_import_snapshot_registers_posting_never_live(client):
    h = register(client)
    r = client.post("/api/snapshots/import", headers=h, json={"url": "https://careers.acme.example/job/9", "html": JSONLD_PAGE,
                                                               "company_name": "Acme", "website": "https://acme.example"})
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["live"] is False and len(j["opportunities"]) == 1 and j["opportunities"][0]["tier"] == "A"
    s = client.get(f"/api/snapshots/{j['snapshot_id']}", headers=h).json()
    assert s["retrieval"] == "imported" and s["is_live"] is False
    fa = client.get("/api/fetch-attempts?live=true", headers=h).json()
    assert fa["attempts"] == []                                      # an import is not a live retrieval


def test_import_of_non_posting_returns_reason_and_creates_nothing(client):
    h = register(client)
    r = client.post("/api/snapshots/import", headers=h, json={"url": "https://x.example/about", "html": "<html><body><h1>About us</h1>" + "<p>We make widgets.</p>" * 20 + "</body></html>", "company_name": "X"})
    assert r.status_code == 201 and r.json()["opportunities"] == [] and r.json()["reason"].startswith("no_posting_detected")
    spa = client.post("/api/snapshots/import", headers=h, json={"url": "https://y.example/c", "html": '<html><body><div id="root"></div><script src="a.js"></script></body></html>', "company_name": "Y"})
    assert spa.json()["reason"].startswith("unrenderable") and spa.json()["opportunities"] == []
    with session_scope() as db:
        assert db.scalar(select(m.Opportunity)) is None


# ------------------------------------------------------------------ TREG
def test_treg_is_a_pending_adapter_and_nothing_is_installed(client):
    h = register(client)
    with pytest.raises(ValueError, match="pending adapter"):
        validate_source("treg", {"company_name": "x"})
    r = client.post("/api/sources", headers=h, json={"kind": "treg", "name": "t", "config": {"company_name": "x"}})
    assert r.status_code == 422 and "pending" in r.text
    a = client.get("/api/sources/adapters", headers=h).json()
    assert "treg" in a["pending"] and "treg" not in a["available"]
    import importlib.util
    assert importlib.util.find_spec("treg") is None


# ================================================================== harness, briefs, completeness, report
from datetime import date  # noqa: E402
from pathlib import Path  # noqa: E402

from atlas.dedup import upsert_company, upsert_opportunity  # noqa: E402
from atlas.scoring import service  # noqa: E402
from atlas.validation import harness  # noqa: E402

SNAP_DIR = Path(__file__).parent / "snapshots"
TODAY = date(2026, 12, 17)


@pytest.fixture
def pin(monkeypatch):
    monkeypatch.setattr(service, "today_utc", lambda: TODAY)


def test_harness_covers_the_required_page_shapes_and_is_never_live():
    rep = harness.evaluate(SNAP_DIR)
    kinds = {r["type"] for r in rep["results"]}
    for needed in ("jsonld-structured", "different-structure-headings", "poorly-structured-prose", "js-rendered", "conflicting-eligibility", "expired",
                   "third-party", "missing-deadline-and-eligibility", "failed-retrieval", "changed-content-before", "changed-content-after"):
        assert needed in kinds, needed
    assert rep["live_validated"] is False and rep["live_cases"] == 0 and rep["provenance"] == {"synthetic-fixture": rep["cases"]}
    assert "NO" in harness.to_markdown(rep)


def test_harness_safety_properties():
    rep = harness.evaluate(SNAP_DIR)
    f = rep["fields"]
    # nothing invented on any eligibility field except the one documented discrepancy below
    assert all(f[k]["fp"] == 0 for k in ("academic_year", "graduation_year", "citizenship", "cgpa"))
    assert all(f[k]["fn"] == 0 for k in ("academic_year", "graduation_year", "citizenship", "cgpa", "deadline", "duration"))
    d = rep["posting_detection"]
    assert d["missed_postings"] == 0 and d["false_positive_postings"] == 0 and d["failed_retrievals"] == 1
    # numeric distractors ('3.5 million users', '2028 roadmap') and a missing-everything page produce no claims
    quiet = {r["name"]: r for r in rep["results"]}
    assert quiet["10_numeric_distractors"]["items"] == [] and quiet["08_missing_everything"]["items"] == []
    assert quiet["04_js_rendered"]["detected"] is False and quiet["11_not_a_posting"]["detected"] is False


def test_harness_known_discrepancy_is_exactly_one_and_visible():
    """work_authorisation: 'unable to sponsor visas' picks up the posting's location country. Documented, harmless for an India-located role, pinned
    here so any change in behaviour is noticed rather than silently absorbed."""
    rep = harness.evaluate(SNAP_DIR)
    assert [(x["case"], x["field"]) for x in rep["false_positives"]] == [("12_no_sponsorship", "work_authorisation")]
    assert [(x["case"], x["field"]) for x in rep["false_negatives"]] == [("12_no_sponsorship", "work_authorisation")]


def test_harness_detects_a_planted_error(tmp_path):
    """The harness must actually be able to fail: a wrong gold label shows up as FP + FN."""
    import json
    import shutil
    shutil.copy(SNAP_DIR / "01_jsonld_standard.html", tmp_path / "x.html")
    g = json.loads((SNAP_DIR / "01_jsonld_standard.json").read_text())
    g["fields"]["academic_year"] = [{"value": {"allowed": [1]}, "level": "mandatory"}]
    g["fields"]["citizenship"] = [{"value": {"countries": ["india"], "regions": []}, "level": "mandatory"}]
    (tmp_path / "x.json").write_text(json.dumps(g))
    rep = harness.evaluate(tmp_path)
    assert rep["fields"]["academic_year"]["fp"] == 1 and rep["fields"]["academic_year"]["fn"] == 1 and rep["fields"]["citizenship"]["fn"] == 1


def test_harness_flags_live_only_for_live_provenance(tmp_path):
    import json
    (tmp_path / "a.json").write_text(json.dumps({"provenance": "live-fetch", "type": "x", "expect_posting": False, "fields": {}}))
    (tmp_path / "a.html").write_text("<html><body><p>nothing</p></body></html>")
    assert harness.evaluate(tmp_path)["live_validated"] is True


def test_changed_content_creates_new_snapshot_and_requirements_follow(client, pin):
    h = register(client)
    v1 = (SNAP_DIR / "14_changed_content_v1.html").read_text()
    v2 = (SNAP_DIR / "14_changed_content_v2.html").read_text()
    url = "https://careers.acme.example/data-intern"
    a = client.post("/api/snapshots/import", headers=h, json={"url": url, "html": v1, "company_name": "Acme", "website": "https://acme.example"}).json()
    b = client.post("/api/snapshots/import", headers=h, json={"url": url, "html": v2, "company_name": "Acme", "website": "https://acme.example"}).json()
    assert a["snapshot_id"] != b["snapshot_id"]                                # old evidence kept, new body is a new row
    assert a["opportunities"][0]["opportunity_id"] == b["opportunities"][0]["opportunity_id"]   # duplicates collapse to one opportunity
    with session_scope() as db:
        assert len(db.scalars(select(m.Opportunity)).all()) == 1
        assert db.get(m.OpportunitySnapshot, a["snapshot_id"]).body == v1
        rows = db.scalars(select(m.OpportunityRequirement).where(m.OpportunityRequirement.kind == "academic_year")).all()
        assert [r.value.get("allowed") for r in rows if r.snapshot_id == b["snapshot_id"]] == [[2, 3]]


def test_duplicate_identical_import_is_one_snapshot_one_opportunity(client):
    h = register(client)
    body = {"url": "https://careers.acme.example/x", "html": (SNAP_DIR / "01_jsonld_standard.html").read_text(), "company_name": "Acme", "website": "https://acme.example"}
    a = client.post("/api/snapshots/import", headers=h, json=body).json()
    b = client.post("/api/snapshots/import", headers=h, json=body).json()
    assert a["snapshot_id"] == b["snapshot_id"] and b["opportunities"][0]["created"] is False


STUDENT = dict(full_name="T", university="VIT", degree="B.Tech Mechanical Engineering", academic_year=1, semester="2", graduation_year=2030, country="India",
               tech_skills=["Python"], research_interests=["data science"], career_goals=["data science"], preferred_industries=["technology"])


def _import(client, h, name, company="Acme", host="careers.acme.example"):
    r = client.post("/api/snapshots/import", headers=h, json={"url": f"https://{host}/{name}", "html": (SNAP_DIR / f"{name}.html").read_text(),
                                                              "company_name": company,
                                                              "website": "https://acme.example" if host.endswith("acme.example") or "board" in host else "https://" + host.split(".", 1)[1]})
    assert r.status_code == 201, r.text
    return r.json()["opportunities"][0]["opportunity_id"]


def test_application_brief_contents_and_nothing_sent(client, pin):
    h = register(client)
    client.put("/api/profile", json=STUDENT, headers=h)
    oid = _import(client, h, "01_jsonld_standard")
    b = client.get(f"/api/opportunities/{oid}/brief", headers=h).json()
    assert b["kind"] == "application_brief" and b["sent_anything"] is False and b["is_confirmed_vacancy"] is True
    assert b["channel"]["source_tier"] == "A" and b["channel"]["snapshot"]["is_live"] is False
    assert b["eligibility"]["class"] in ("A", "B")
    assert any(c["kind"] == "cgpa" and c["result"] == "unclear" for c in b["eligibility"]["checks"])      # no CGPA on the profile -> unknown, not assumed
    assert any(x["item"] == "cgpa" for x in b["evidence_gaps"]["missing_information"])
    assert "missing_mandatory" in b["skill_gaps"] and b["deadline"]["date"] == "2027-01-15" and b["next_action"]


def test_brief_for_ineligible_and_speculative(client, pin):
    h = register(client)
    client.put("/api/profile", json=STUDENT, headers=h)
    oid = _import(client, h, "07_third_party_aggregator", "Acme", host="jobs.board.example")   # on an aggregator, not the organisation's domain -> tier D
    b = client.get(f"/api/opportunities/{oid}/brief", headers=h).json()
    assert b["channel"]["source_tier"] == "D" and b["eligibility"]["class"] != "C"   # a tier-D claim is never 'verified', so it cannot hard-exclude
    own = _import(client, h, "07_third_party_aggregator", "Acme2", host="careers.acme2.example")
    assert client.get(f"/api/opportunities/{own}/brief", headers=h).json()["eligibility"]["class"] == "C"   # same text on the organisation's own domain: hard exclusion
    with session_scope() as db:
        c = upsert_company(db, "Lab Co", "https://lab.example")
        o, _ = upsert_opportunity(db, c, title="Speculative approach", url="https://lab.example/c", source="career_page", source_url="https://lab.example/c",
                                  category="speculative", description="No internship is advertised.", location="", remote_mode="")
        sid = o.id
    s = client.get(f"/api/opportunities/{sid}/brief", headers=h).json()
    assert s["kind"] == "outreach_note" and s["is_confirmed_vacancy"] is False and "not an application" in s["next_action"]


def test_top_briefs_exclude_speculative_leads(client, pin):
    h = register(client)
    client.put("/api/profile", json=STUDENT, headers=h)
    _import(client, h, "01_jsonld_standard")
    with session_scope() as db:
        c = upsert_company(db, "Lab Co", "https://lab.example")
        upsert_opportunity(db, c, title="Speculative approach", url="https://lab.example/c", source="career_page", source_url="https://lab.example/c",
                           category="speculative", description="x", location="", remote_mode="")
    client.post("/api/matches/refresh", headers=h)
    r = client.get("/api/briefs?limit=5", headers=h).json()
    assert r["count"] >= 1 and all(b["is_confirmed_vacancy"] for b in r["briefs"])


def test_profile_completeness_lists_missing_facts_and_affected_requirements(client, pin):
    h = register(client)
    client.put("/api/profile", json=STUDENT, headers=h)
    _import(client, h, "01_jsonld_standard")                                # has a CGPA requirement
    _import(client, h, "02_headings_and_lists")                             # graduation-year and citizenship requirement
    c = client.get("/api/student/completeness", headers=h).json()
    miss = {x["field"]: x for x in c["eligibility_facts"]["missing"]}
    assert {"cgpa", "citizenship", "experience_years"} <= set(miss)
    assert miss["cgpa"]["stored_requirements_left_unclear"] >= 1 and miss["citizenship"]["stored_requirements_left_unclear"] >= 1
    assert "graduation_year" not in miss and c["eligibility_facts"]["known"] + len(miss) == c["eligibility_facts"]["total"]
    client.put("/api/profile", json={"cgpa": 8.4, "cgpa_scale": 10, "citizenship": "India"}, headers=h)
    c2 = client.get("/api/student/completeness", headers=h).json()
    assert c2["eligibility_facts"]["percent"] > c["eligibility_facts"]["percent"]


def test_source_report_is_honest_with_no_live_evidence(client, pin, srv):
    h = register(client)
    client.put("/api/profile", json=STUDENT, headers=h)
    empty = client.get("/api/reports/opportunities", headers=h).json()
    assert empty["live_validated"] is False and empty["confirmed_postings"] == 0 and empty["organisations"] == 0   # zero stays zero
    _import(client, h, "01_jsonld_standard")
    with session_scope() as db:
        uid = db.scalar(select(m.User.id))
        db.add(m.Source(user_id=uid, kind="career_page", name="locked", config={"url": srv.base + "/locked", "company_name": "Locked"}))
    client.post("/api/discover", headers=h) if False else None
    with session_scope() as db:
        run_discovery(db, uid)
    r = client.get("/api/reports/opportunities", headers=h).json()
    assert r["live_validated"] is False and r["live_snapshots"] == 0 and "NOT live-validated" in r["validation_statement"]
    assert r["confirmed_postings"] == 1 and r["evidence_origin_counts"] == {"imported": 1}
    assert r["failed_retrievals"].get("blocked") == 1 and r["tier_counts"]["A"] == 1
    assert not r["speculative_organisations"]
    md = client.get("/api/reports/opportunities?format=md", headers=h).text
    assert "NOT live-validated" in md and "Confirmed vacancies" in md and "none found" not in md


def test_source_report_marks_live_only_when_snapshot_is_live(client, pin):
    h = register(client)
    sid = _import(client, h, "01_jsonld_standard")
    with session_scope() as db:
        o = db.get(m.Opportunity, sid)
        s = db.get(m.OpportunitySnapshot, o.snapshot_id)
        s.retrieval, s.is_live = "fetcher", True            # simulates a real live fetch having been recorded
    r = client.get("/api/reports/opportunities", headers=h).json()
    assert r["live_validated"] is True and r["evidence_origin_counts"] == {"live": 1}


def test_deadline_after_a_sentence_on_the_same_line_is_read():
    from datetime import date
    from atlas.eligibility import extract as x
    rs = x.extract("Application for SRFP 2027 open. Deadline: 15 Jan 2027.", title="t", reference=date(2026, 12, 17))
    assert [r.value["date"] for r in rs if r.kind == "deadline"] == ["2027-01-15"]

