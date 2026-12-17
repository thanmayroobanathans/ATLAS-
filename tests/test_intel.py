import pytest
from sqlalchemy import func, select

from atlas import models as m
from atlas import tasks
from atlas.config import settings
from atlas.db import session_scope
from atlas.http import Fetcher
from atlas.intel import pipeline
from atlas.intel.extract import Ctx, extract_page, registrable
from atlas.intel.profile import build_profile, relevance
from conftest import register
from fixture_server import make_server


@pytest.fixture
def srv(monkeypatch):
    monkeypatch.setenv("ATLAS_ALLOW_PRIVATE_HOSTS", "true")
    monkeypatch.setattr(settings, "crawl_delay_seconds", 0)
    s, hits = make_server()
    s.base, s.hits = f"http://127.0.0.1:{s.server_port}", hits
    yield s
    s.shutdown()


def mk_company(name, website):
    from atlas.dedup import upsert_company
    with session_scope() as db:
        return upsert_company(db, name, website).id


def research(cid, **kw):
    with session_scope() as db:
        f = Fetcher()
        try:
            return pipeline.research_company(db, db.get(m.Company, cid), f, **kw)
        finally:
            f.close()


def profile(cid):
    with session_scope() as db:
        return build_profile(db, db.get(m.Company, cid))


def counts():
    with session_scope() as db:
        return {t.__tablename__: db.scalar(select(func.count()).select_from(t)) for t in (m.CompanyPage, m.CompanyEvidence, m.Contact)}


@pytest.fixture
def helios(srv):
    cid = mk_company("Helios Solar Research Ltd", srv.url("helios"))
    stats = research(cid)
    return cid, stats, srv


# ---------------- verification model ----------------
def test_helios_profile_distinguishes_verified_partial_assumed_and_conflict(helios):
    cid, stats, srv = helios
    p = profile(cid)
    f = p["fields"]
    assert stats["pages_ok"] >= 7 and "/site/private/team" not in srv.hits and "/elsewhere/news" not in srv.hits
    # verified structured data
    assert f["founded"]["state"] == "verified" and f["founded"]["value"] == "2011"
    assert f["size"]["state"] == "verified" and f["size"]["value"] == "45 employees"
    assert [x["value"] for x in p["locations"]] == ["Coimbatore, Tamil Nadu, IN"] and p["locations"][0]["status"] == "verified"
    # lower-ranked contradicting claim is kept as an alternative, never chosen
    assert any(a["value"] == "2012" for a in f["founded"]["alternatives"])
    # two equally strong, different names -> conflict, no value chosen
    assert f["name"]["state"] == "conflict" and f["name"]["value"] is None
    assert {c["value"] for c in f["name"]["candidates"]} == {"Helios Solar Research", "Helios Energy Labs"}
    assert "name" in p["conflicts"] and "description" in p["conflicts"]
    # inferred fields are labelled as assumptions with low/medium confidence and an excerpt that explains why
    assert f["industry"]["state"] == "assumed" and f["industry"]["value"] == "Energy & Environment" and f["industry"]["confidence"] in ("low", "medium")
    assert f["industry"]["excerpt"] and "industry" in p["assumptions"]
    # heading-parsed lists are only partially verified
    deps = {x["value"]: x["status"] for x in p["departments"]}
    assert set(deps) == {"Materials Science", "Device Engineering", "Policy & Outreach", "Finance and Operations"} and set(deps.values()) == {"partially_verified"}
    assert {x["value"] for x in p["products_services"]} == {"Perovskite modules", "Solar trackers", "Energy storage systems"}
    assert {x["value"]["title"] for x in p["announcements"]} == {"Helios opens Chennai lab", "New storage partnership announced"}
    assert all(x["status"] == "verified" for x in p["announcements"])
    # every item carries its source url and retrieval date
    for it in p["departments"] + p["announcements"]:
        assert it["sources"][0]["url"].startswith(srv.base) and it["sources"][0]["retrieved_at"]
    assert f["website"]["state"] == "verified" and f["website"]["value"]["name_match"] is True


def test_missing_information_is_reported_not_invented(srv):
    cid = mk_company("Quasar Biotech", srv.url("sparse"))
    research(cid)
    p = profile(cid)
    assert p["fields"]["website"]["state"] == "assumed" and p["fields"]["website"]["value"]["name_match"] is False   # page says "Zed Industries"
    assert {"description", "industry", "products_services", "locations", "departments", "careers_page", "contact", "size", "founded"} <= set(p["missing"])
    assert p["internship_programme"]["state"] == "unknown"
    with session_scope() as db:
        evid = db.scalars(select(m.CompanyEvidence)).all()
        assert {e.field for e in evid} == {"website"}             # nothing else was made up
    assert counts()["contacts"] == 0


def test_no_website_means_no_research_and_no_fabrication():
    cid = mk_company("Mystery Org", "")
    r = research(cid)
    assert r["status"] == "needs_website" and counts()["company_pages"] == 0
    assert "website" in profile(cid)["missing"]


# ---------------- internship programme detection ----------------
def test_programme_states(srv):
    ids = {n: mk_company(n, srv.url(k)) for n, k in (("Helios", "helios"), ("Open Door Foundation", "open"),
                                                   ("Plain Widgets Ltd", "none"), ("Aurora Perovskite Lab", "spec"))}
    for cid in ids.values():
        research(cid)
    prog = {n: profile(c)["internship_programme"] for n, c in ids.items()}
    assert prog["Helios"]["state"] == "confirmed_programme" and prog["Helios"]["status"] == "verified" and prog["Helios"]["confidence"] == "high"
    assert any(b["url"].endswith("/site/internships") for b in prog["Helios"]["basis"])
    assert prog["Open Door Foundation"]["state"] == "open_applications_only"
    assert prog["Plain Widgets Ltd"]["state"] == "none_found" and prog["Plain Widgets Ltd"]["confidence"] == "low"   # "no current openings" is not an invitation
    assert prog["Aurora Perovskite Lab"]["state"] == "none_found"


def test_confirmed_opening_from_discovery_counts_as_confirmed(srv):
    from atlas.dedup import upsert_opportunity
    cid = mk_company("Plain Widgets Ltd", srv.url("none"))
    research(cid)
    with session_scope() as db:
        upsert_opportunity(db, db.get(m.Company, cid), title="Widget Intern", url="http://x/1", source="greenhouse", source_url="http://x/api")
    p = profile(cid)["internship_programme"]
    assert p["state"] == "confirmed_opening" and p["confirmed_openings"][0]["title"] == "Widget Intern"


# ---------------- contacts & privacy ----------------
def test_contacts_are_official_public_and_role_based(helios):
    cid, *_ = helios
    with session_scope() as db:
        rows = {k.email: k for k in db.scalars(select(m.Contact))}
    assert set(rows) == {"info@helios.test", "careers@helios.test", "priya.nair@helios.test"}     # the chef's address is NOT harvested
    assert rows["priya.nair@helios.test"].name == "Priya Nair" and "University Relations" in rows["priya.nair@helios.test"].role
    assert all(k.source_url.startswith("http://127.0.0.1") for k in rows.values())
    assert {c["value"]["kind"] for c in profile(cid)["contact"]} == {"general_channel", "hiring_channel", "professional_contact"}


def test_offsite_redirect_downgrades_evidence_and_harvests_nothing(srv):
    cid = mk_company("Offsite Co", srv.url("offsite"))
    research(cid)
    with session_scope() as db:
        pages = db.scalars(select(m.CompanyPage)).all()
        assert pages and not any(p.official for p in pages)
        ev = db.scalars(select(m.CompanyEvidence)).all()
        assert ev and "verified" not in {e.status for e in ev}              # third-party page can never be 'verified'
    assert counts()["contacts"] == 0 and "/site/contact" not in srv.hits


def test_emails_on_third_party_pages_are_never_harvested(srv):
    cid = mk_company("Redirected Org", srv.url("offcontact"))      # its homepage redirects to a third-party page full of mailto links
    research(cid)
    with session_scope() as db:
        assert db.scalars(select(m.CompanyPage)).all() and not any(p.official for p in db.scalars(select(m.CompanyPage)))
        assert db.scalar(select(func.count()).select_from(m.CompanyEvidence).where(m.CompanyEvidence.field == "contact")) == 0
    assert counts()["contacts"] == 0


# ---------------- robots / failures ----------------
def test_robots_disallowed_page_is_recorded_not_fetched(helios):
    cid, stats, srv = helios
    assert "/site/private/team" not in srv.hits
    assert any("robots" in e and "private/team" in u for u, e in stats["errors"].items())
    p = profile(cid)
    assert any(s["kind"] == "team" and s["error"].startswith("robots") for s in p["sources"])


def test_failed_page_does_not_stop_research(srv):
    cid = mk_company("Helios Solar Research Ltd", srv.url("helios"))
    with session_scope() as db:
        db.get(m.Company, cid).careers_url = srv.base + "/boom"        # HTTP 500
    stats = research(cid)
    assert any("500" in e for e in stats["errors"].values()) and stats["pages_ok"] >= 6
    assert profile(cid)["fields"]["founded"]["state"] == "verified"


def test_crash_midway_then_retry_leaves_no_duplicates(srv, monkeypatch):
    cid = mk_company("Helios Solar Research Ltd", srv.url("helios"))
    with session_scope() as db:
        tasks.enqueue(db, "research_company", {"company_id": cid}, user_id=None)
    calls = {"n": 0}
    real = tasks.heartbeat

    def flaky(tid):
        calls["n"] += 1
        if calls["n"] == 3:
            raise RuntimeError("simulated crash")
        real(tid)
    monkeypatch.setattr(tasks, "heartbeat", flaky)
    tasks.run_one()                                                    # attempt 1 dies after page 3 -> transaction rolled back
    assert counts()["company_pages"] == 0
    with session_scope() as db:
        t = db.scalar(select(m.Task))
        assert t.status == "queued" and "simulated crash" in t.last_error
        t.run_after = m.now()
    tasks.run_one()                                                    # attempt 2 completes
    after_retry = counts()
    research_clean = mk_company("Reference Co", srv.url("helios2"))   # same site researched in a single clean run
    assert after_retry["company_evidence"] > 0
    research(research_clean)
    # same site, same evidence volume as a clean run: the retry added nothing twice
    with session_scope() as db:
        n1 = db.scalar(select(func.count()).select_from(m.CompanyEvidence).where(m.CompanyEvidence.company_id == cid))
        n2 = db.scalar(select(func.count()).select_from(m.CompanyEvidence).where(m.CompanyEvidence.company_id == research_clean))
    assert n1 == n2 > 0


# ---------------- deduplication / history ----------------
def test_rerun_is_idempotent_and_updates_retrieval_time(helios):
    cid, _, srv = helios
    before = counts()
    with session_scope() as db:
        t0 = db.scalar(select(func.min(m.CompanyPage.fetched_at)))
    r = research(cid)
    assert counts() == before and r["evidence_new"] == 0 and r["contacts_new"] == 0
    with session_scope() as db:
        assert db.scalar(select(func.min(m.CompanyPage.fetched_at))) > t0


def test_changed_page_keeps_history_and_marks_old_evidence_not_current(helios):
    cid, _, srv = helios
    srv.pages["/site/products"] = srv.pages["/site/products"].replace("Solar trackers", "Wind turbines")
    research(cid)
    p = profile(cid)
    assert {x["value"] for x in p["products_services"]} == {"Perovskite modules", "Wind turbines", "Energy storage systems"}
    with session_scope() as db:
        old = db.scalar(select(m.CompanyEvidence).where(m.CompanyEvidence.field == "products_services",
                                                         m.CompanyEvidence.value_hash == pipeline.value_hash("Solar trackers")))
        assert old is not None                                          # history preserved, just no longer current
        assert db.scalar(select(func.count()).select_from(m.CompanyPage).where(m.CompanyPage.kind == "products")) == 2


# ---------------- reproducibility ----------------
def test_profile_is_reproducible_from_stored_snapshots_without_network(helios):
    cid, _, srv = helios
    def sig(p):
        return {k: (v["state"], repr(v["value"])) for k, v in p["fields"].items()}, \
               sorted(repr(x["value"]) for k in ("departments", "products_services", "announcements", "contact", "careers_page") for x in p[k]), \
               p["internship_programme"]["state"]
    before = sig(profile(cid))
    srv.shutdown()                                                      # the internet is gone: rebuild may only use stored pages
    with session_scope() as db:
        assert pipeline.rebuild(db, db.get(m.Company, cid)) == {"reproducible": True, "missing": 0, "extra": 0}
        db.delete(db.scalars(select(m.CompanyEvidence).where(m.CompanyEvidence.field == "departments")).first())
        db.add(m.CompanyEvidence(company_id=cid, page_id=db.scalars(select(m.CompanyPage)).first().id, field="size", value="9999 employees",
                                 value_hash="x" * 40, source_url="http://forged", retrieved_at=m.now(), status="verified",
                                 confidence="high", method="forged"))   # a claim no extractor can reproduce
    with session_scope() as db:
        r = pipeline.rebuild(db, db.get(m.Company, cid))
        assert r == {"reproducible": False, "missing": 1, "extra": 1}
        pipeline.rebuild(db, db.get(m.Company, cid), apply=True)
    with session_scope() as db:
        assert pipeline.rebuild(db, db.get(m.Company, cid))["reproducible"] is True
    assert sig(profile(cid)) == before


def test_extractor_is_deterministic_and_official_flag_downgrades():
    html = '<html><head><script type="application/ld+json">{"@type":"Organization","name":"Acme","foundingDate":"1999"}</script></head></html>'
    ctx = lambda off: Ctx("acme.com", "Acme", "home", off)  # noqa: E731
    a, b = extract_page("https://acme.com/", html, ctx(True)), extract_page("https://acme.com/", html, ctx(True))
    assert a == b and {i.status for i in a if i.field == "founded"} == {"verified"}
    assert {i.status for i in extract_page("https://other.org/", html, ctx(False)) if i.field == "founded"} == {"partially_verified"}
    assert registrable("jobs.careers.example.co.uk") == "example.co.uk" and registrable("127.0.0.1") == "127.0.0.1"


# ---------------- relevance (any discipline) ----------------
def put(client, h, **p):
    assert client.put("/api/profile", json=p, headers=h).status_code == 200


def test_relevance_is_personal_and_not_limited_to_engineering(client, helios):
    cid, _, srv = helios
    a, b = register(client, "solar@example.com"), register(client, "law@example.com")
    put(client, a, degree="BTech Materials Science", tech_skills=["perovskite", "thin-film"], research_interests=["carrier extraction"],
        preferred_industries=["renewable energy"], preferred_locations=["Coimbatore"], career_goals=["solar cell research"])
    put(client, b, degree="LLB Law", nontech_skills=["legal research", "negotiation"], career_goals=["public policy"], preferred_industries=["public policy"])
    ra, rb = (client.get(f"/api/companies/{cid}", headers=h).json()["relevance"] for h in (a, b))
    assert ra["score"] > rb["score"] and ra["score"] >= 0.5
    assert {t["term"] for t in ra["matched_terms"]} >= {"perovskite", "carrier extraction"}
    assert any(d["name"] == "Materials Science" for d in ra["suggested_departments"])
    assert any(d["name"] == "Policy & Outreach" for d in rb["suggested_departments"])        # a law/policy student still gets a sensible team
    assert ra["programme_state"] == "confirmed_programme" and ra["speculative"] is False
    assert all(t["status"] in ("verified", "partially_verified", "assumed") for t in ra["matched_terms"])
    empty = register(client, "blank@example.com")
    rc = client.get(f"/api/companies/{cid}", headers=empty).json()["relevance"]
    assert rc["score"] is None and "skills" in rc["profile_gaps_that_limit_this_analysis"]   # no profile -> honest "can't tell", not a made-up score


def test_speculative_only_when_relevant_and_no_confirmed_channel(client, srv):
    aurora = mk_company("Aurora Perovskite Lab", srv.url("spec"))
    widgets = mk_company("Plain Widgets Ltd", srv.url("none"))
    research(aurora), research(widgets)
    h = register(client)
    put(client, h, degree="BTech Materials Science", tech_skills=["perovskite", "solar cells"], research_interests=["carrier extraction"],
        preferred_industries=["renewable energy"])
    ra = client.get(f"/api/companies/{aurora}", headers=h).json()["relevance"]
    rw = client.get(f"/api/companies/{widgets}", headers=h).json()["relevance"]
    assert ra["speculative"] is True and ra["programme_state"] == "none_found" and "SPECULATIVE" in ra["approach"] and "vacancy" in ra["approach"]
    assert rw["speculative"] is False and rw["approach"].startswith("Low priority")


# ---------------- API, isolation, safety ----------------
def test_api_flow_and_isolation(client, srv):
    h, other = register(client), register(client, "other@example.com")
    cid = mk_company("Helios Solar Research Ltd", "")
    assert client.post(f"/api/companies/{cid}/research", headers=h).status_code == 422          # no website yet
    assert client.put(f"/api/companies/{cid}/website", json={"website": srv.url("helios")}, headers=h).status_code == 200
    assert client.put(f"/api/companies/{cid}/website", json={"website": "https://evil.example"}, headers=h).status_code == 409   # cannot overwrite
    tid = client.post(f"/api/companies/{cid}/research", headers=h).json()["task_id"]
    assert client.get(f"/api/tasks/{tid}", headers=other).status_code == 404                     # not your task
    assert client.get(f"/api/tasks/{tid}", headers=h).json()["status"] == "queued"
    tasks.drain()
    t = client.get(f"/api/tasks/{tid}", headers=h).json()
    assert t["status"] == "done" and t["result"]["pages_ok"] >= 7
    body = client.get(f"/api/companies/{cid}", headers=h).json()
    assert body["profile"]["internship_programme"]["state"] == "confirmed_programme"
    ev = client.get(f"/api/companies/{cid}/evidence?field=founded&current_only=true", headers=h).json()
    assert {e["value"] for e in ev} == {"2011", "2012"} and all(e["source_url"] and e["retrieved_at"] for e in ev)
    assert len(client.get(f"/api/companies/{cid}/contacts", headers=h).json()) == 3
    assert client.post(f"/api/companies/{cid}/rebuild", headers=h).json()["reproducible"] is True
    assert client.get(f"/api/companies/{cid}").status_code == 401
    assert client.get("/api/companies/999999", headers=h).status_code == 404
    acts = [a["action"] for a in client.get("/api/audit", headers=h).json()]
    assert {"company.website_set", "research.start", "intel.researched"} <= set(acts)
    # a user's audit log never shows another user's entries
    assert "research.start" not in [a["action"] for a in client.get("/api/audit", headers=other).json()]


def test_batch_research_queues_only_unresearched(client, srv):
    h = register(client)
    a, b = mk_company("Helios Solar Research Ltd", srv.url("helios")), mk_company("Plain Widgets Ltd", srv.url("none"))
    mk_company("No Site Inc", "")
    assert client.post("/api/companies/research", json={}, headers=h).json()["queued"] == 2
    tasks.drain()
    assert client.post("/api/companies/research", json={}, headers=h).json()["queued"] == 0


def test_set_website_rejects_private_hosts_in_production_mode(client, monkeypatch):
    monkeypatch.setenv("ATLAS_ALLOW_PRIVATE_HOSTS", "false")
    h = register(client)
    cid = mk_company("Sneaky Ltd", "")
    for url in ("http://127.0.0.1:8080/", "http://169.254.169.254/", "file:///etc/passwd"):
        assert client.put(f"/api/companies/{cid}/website", json={"website": url}, headers=h).status_code == 422
