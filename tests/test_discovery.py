import pytest
from sqlalchemy import func, select

from atlas import models as m
from atlas import tasks
from atlas.config import settings
from atlas.db import session_scope
from atlas.dedup import canonical_url, domain_of, norm_name, upsert_company, upsert_contact
from atlas.discovery.query import parse_instruction
from atlas.discovery.runner import run_discovery
from atlas.http import Fetcher, FetchError, check_host_public
from conftest import register
from fixture_server import make_server


@pytest.fixture
def srv(monkeypatch):
    monkeypatch.setenv("ATLAS_ALLOW_PRIVATE_HOSTS", "true")
    monkeypatch.setattr(settings, "crawl_delay_seconds", 0)
    s, hits = make_server()
    s.base = f"http://127.0.0.1:{s.server_port}"
    s.hits = hits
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


def run(uid):
    with session_scope() as db:
        return run_discovery(db, uid)


def opps():
    with session_scope() as db:
        return [(o.title, o.category, o.location, o.remote_mode, o.source, len(o.requirements["seen_in"]), o.company.name)
                for o in db.scalars(select(m.Opportunity).order_by(m.Opportunity.id))]


def test_greenhouse_filters_non_internships_and_stores_provenance(srv):
    uid = mk_user()
    add_src(uid, "greenhouse", "acme-gh", {"board": "acme", "api_base": srv.base, "company_name": "Acme Inc."})
    r = run(uid)
    assert r["found"] == 2 and r["new"] == 2 and not r["errors"]
    titles = {o[0] for o in opps()}
    assert titles == {"Software Engineering Intern", "Marketing Internship"}   # "Senior Backend Engineer" excluded
    with session_scope() as db:
        o = db.scalar(select(m.Opportunity).where(m.Opportunity.title.like("Software%")))
        assert o.source == "greenhouse" and o.source_url.startswith(srv.base) and o.first_seen_at and o.posted_at
        assert o.remote_mode == "remote" and "Python" in o.description and "<p>" not in o.description
        assert o.category == "confirmed" and o.requirements["seen_in"][0]["source"] == "greenhouse"


def test_same_job_from_two_sources_is_one_record(srv):
    uid = mk_user()
    add_src(uid, "greenhouse", "gh", {"board": "acme", "api_base": srv.base, "company_name": "Acme Inc."})
    add_src(uid, "lever", "lv", {"company": "acme", "api_base": srv.base, "company_name": "ACME"})
    r = run(uid)
    assert r["new"] == 2 and r["found"] == 3          # lever's duplicate sighting is merged, not added
    o = {x[0]: x for x in opps()}
    assert o["Software Engineering Intern"][5] == 2     # provenance lists both sources
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(m.Company)) == 1   # "Acme Inc." == "ACME"


def test_rerun_is_idempotent(srv):
    uid = mk_user()
    add_src(uid, "greenhouse", "gh", {"board": "acme", "api_base": srv.base, "company_name": "Acme"})
    assert run(uid)["new"] == 2
    before = opps()
    r = run(uid)
    assert r["new"] == 0 and r["updated"] == 2
    assert opps() == before


def test_robots_and_403_are_respected_and_reported(srv):
    uid = mk_user()
    add_src(uid, "career_page", "priv", {"url": srv.base + "/private/jobs", "company_name": "Priv"})
    add_src(uid, "career_page", "locked", {"url": srv.base + "/locked", "company_name": "Locked"})
    add_src(uid, "career_page", "boom", {"url": srv.base + "/boom", "company_name": "Boom"})
    add_src(uid, "greenhouse", "ok", {"board": "acme", "api_base": srv.base, "company_name": "Acme"})
    r = run(uid)
    assert "robots" in r["errors"]["priv"] and "/private/jobs" not in srv.hits
    assert "blocked" in r["errors"]["locked"] and "500" in r["errors"]["boom"]
    assert r["new"] == 2                                  # the healthy source still ran
    with session_scope() as db:
        assert db.scalar(select(m.Source).where(m.Source.name == "priv")).last_status.startswith("robots")


def test_ssrf_guard_blocks_private_addresses(monkeypatch):
    monkeypatch.setenv("ATLAS_ALLOW_PRIVATE_HOSTS", "false")
    for u in ("http://127.0.0.1/x", "http://169.254.169.254/latest/meta-data", "http://10.0.0.5/", "file:///etc/passwd"):
        with pytest.raises(FetchError) as e:
            check_host_public(u)
        assert e.value.kind in ("ssrf", "network")


def test_redirects_are_followed_with_checks(srv):
    uid = mk_user()
    add_src(uid, "career_page", "r", {"url": srv.base + "/redir", "company_name": "Redir Co"})
    assert run(uid)["new"] == 1


def test_career_page_variants(srv):
    uid = mk_user()
    add_src(uid, "career_page", "jsonld", {"url": srv.base + "/careers", "company_name": "Materials Lab Ltd", "website": "https://matlab.example"})
    add_src(uid, "career_page", "links", {"url": srv.base + "/links", "company_name": "Linky"})
    add_src(uid, "career_page", "interest", {"url": srv.base + "/interest", "company_name": "Openco"})
    add_src(uid, "career_page", "lab", {"url": srv.base + "/lab", "company_name": "Perovskite Group", "research_group": True})
    add_src(uid, "career_page", "plain-unflagged", {"url": srv.base + "/plain", "company_name": "Widgets"})
    add_src(uid, "career_page", "plain-flagged", {"url": srv.base + "/plain", "company_name": "Widgets Two", "speculative": True})
    r = run(uid)
    o = {x[6]: x for x in opps()}
    assert o["Materials Lab Ltd"][:3] == ("Lab Intern - Materials", "confirmed", "Vellore, IN")   # "Director of Sales" excluded
    assert o["Linky"][1] == "confirmed" and o["Linky"][0].startswith("Summer Internship")
    assert o["Openco"][1] == "interest" and o["Perovskite Group"][1] == "research"
    assert o["Widgets Two"][1] == "speculative"
    assert "Widgets" not in o                              # nothing found -> nothing invented
    with session_scope() as db:
        assert db.scalar(select(m.Company).where(m.Company.domain == "matlab.example")) is not None


def test_rss_source(srv):
    uid = mk_user()
    add_src(uid, "rss", "feed", {"url": srv.base + "/feed.xml", "company_name": "Policy Inst"})
    run(uid)
    (title, cat, *_), = opps()
    assert title == "Policy Research Intern" and cat == "confirmed"


def test_one_bad_source_does_not_break_others(srv):
    uid = mk_user()
    add_src(uid, "greenhouse", "missing-board", {"board": "nope", "api_base": srv.base, "company_name": "Ghost"})
    add_src(uid, "lever", "ok", {"company": "acme", "api_base": srv.base, "company_name": "Acme"})
    r = run(uid)
    assert "404" in r["errors"]["missing-board"] and r["new"] == 1


# ---- API end to end ----
def test_search_api_end_to_end(client, srv):
    h = register(client)
    assert client.post("/api/sources", json={"kind": "greenhouse", "name": "x", "config": {"board": "acme"}}, headers=h).status_code == 422
    assert client.post("/api/sources", json={"kind": "linkedin", "name": "x", "config": {}}, headers=h).status_code == 422
    for kind, name, cfg in (("greenhouse", "gh", {"board": "acme"}), ("lever", "lv", {"company": "acme"})):
        cfg.update(api_base=srv.base, company_name="Acme Inc.")
        assert client.post("/api/sources", json={"kind": kind, "name": name, "config": cfg}, headers=h).status_code == 201
    assert client.post("/api/sources", json={"kind": "lever", "name": "lv", "config": cfg}, headers=h).status_code == 409
    r = client.post("/api/search", json={"instruction": "remote software internships"}, headers=h)
    assert r.status_code == 202 and r.json()["spec"]["work_modes"] == ["remote"] and r.json()["sources_queued"] == 2
    tid = r.json()["task_id"]
    assert client.get(f"/api/search/{tid}", headers=h).json()["status"] == "queued"
    tasks.drain()
    res = client.get(f"/api/search/{tid}", headers=h).json()
    assert res["status"] == "done" and res["stats"]["new"] == 2
    assert [x["title"] for x in res["results"]] == ["Software Engineering Intern"]    # marketing role filtered out of THIS search
    assert len(res["results"][0]["seen_in"]) == 2
    allr = client.get("/api/opportunities", headers=h).json()
    assert allr["total"] == 2
    assert client.get("/api/opportunities?q=market", headers=h).json()["total"] == 1
    assert client.get("/api/opportunities?remote=remote", headers=h).json()["total"] == 1
    csv = client.get("/api/opportunities/export.csv", headers=h).text
    assert csv.splitlines()[0].startswith("id,company") and "Marketing Internship" in csv
    cos = client.get("/api/companies", headers=h).json()
    assert len(cos) == 1 and cos[0]["opportunities"] == 2
    other = register(client, "o@example.com")
    assert client.get(f"/api/search/{tid}", headers=other).status_code == 404
    assert client.get("/api/sources", headers=other).json()["sources"] == []


def test_search_with_every_source_disabled_says_so(client):
    h = register(client)
    with session_scope() as db:
        uid = db.scalar(select(m.User.id))
        db.add(m.Source(user_id=uid, kind="rss", name="off", config={"url": "http://x.invalid/f", "company_name": "X"}, enabled=False))
    r = client.post("/api/search", json={"instruction": "biology internship in Kenya"}, headers=h).json()
    assert r["sources_queued"] == 0 and "no sources are enabled" in r["note"].lower()


# ---- units ----
def test_instruction_parser():
    s = parse_instruction("Find remote data science internships in Europe for summer 2027, 8-12 weeks")
    assert s["work_modes"] == ["remote"] and s["locations"] == ["europe"] and (s["season"], s["year"]) == ("summer", 2027)
    assert s["duration_weeks"] == [8, 12] and "data science" in s["keywords"] and "ai_data" in s["fields"]
    assert parse_instruction("3 month marine biology internship")["duration_weeks"] == [12, 12]
    assert "ceramics" in parse_instruction("ceramics studio apprenticeship")["keywords"]   # unknown discipline still works


def test_normalisation_and_company_upsert():
    assert norm_name("The Acme Corp., Inc.") == "acme" and domain_of("https://www.X.com/a") == "x.com"
    assert canonical_url("https://X.com/a/?utm=1#f") == "https://x.com/a"
    with session_scope() as db:
        a = upsert_company(db, "Foo Ltd")
        b = upsert_company(db, "FOO", "https://www.foo.io")     # same org, now with a domain -> merged, domain filled
        c = upsert_company(db, "Foo Limited", "foo.io")
        assert a.id == b.id == c.id and a.domain == "foo.io"
        k1, new1 = upsert_contact(db, a, "Jobs@Foo.io", "https://foo.io/contact")
        k2, new2 = upsert_contact(db, a, "jobs@foo.io", "https://foo.io/team")
        assert new1 and not new2 and k1.id == k2.id


def test_discovery_records_every_attempt_snapshot_and_requirements(srv):
    """Regression: on SQLite the retrieval recorder (own connection) deadlocked against the run's open transaction and silently
    lost attempts/snapshots. After a run every fetch must be on record, bodies stored, and requirements carry evidence."""
    uid = mk_user()
    add_src(uid, "greenhouse", "gh", {"board": "acme", "api_base": srv.base, "company_name": "Acme"})
    add_src(uid, "lever", "lv", {"company": "acme", "api_base": srv.base, "company_name": "Acme"})
    add_src(uid, "career_page", "gone", {"url": srv.base + "/missing-page", "company_name": "Ghost"})
    r = run(uid)
    assert set(r["errors"]) == {"gone"}
    with session_scope() as db:
        att = db.scalars(select(m.FetchAttempt).order_by(m.FetchAttempt.id)).all()
        assert [a.outcome for a in att].count("ok") == 2 and [a.outcome for a in att].count("http") == 1   # 404 recorded, not dropped
        assert db.scalar(select(func.count()).select_from(m.OpportunitySnapshot)) == 2
        assert all(a.is_live is False for a in att)                      # loopback fixtures are never labelled live
        reqs = db.scalars(select(m.OpportunityRequirement)).all()
        assert reqs and all(q.excerpt and q.source_url for q in reqs)    # every extracted requirement quotes its source


def test_unreachable_host_is_recorded_as_network_not_robots(monkeypatch):
    """A host that cannot be reached must be reported as a network failure, not mislabelled as a robots.txt refusal."""
    monkeypatch.setenv("ATLAS_ALLOW_PRIVATE_HOSTS", "true")
    monkeypatch.setattr(settings, "crawl_delay_seconds", 0)
    monkeypatch.setattr(settings, "http_retries", 0)
    uid = mk_user()
    add_src(uid, "greenhouse", "dead", {"board": "x", "api_base": "http://127.0.0.1:9", "company_name": "Dead"})
    r = run(uid)
    assert r["found"] == 0 and r["errors"]["dead"].startswith("network:")
    with session_scope() as db:
        a = db.scalar(select(m.FetchAttempt))
        assert a.outcome == "network" and "robots.txt" in a.detail and a.is_live is False


def test_starter_sources_seed_once_and_search_uses_them(client):
    from atlas.discovery.starter import STARTER
    h = register(client)
    r = client.post("/api/search", json={"instruction": "research internship"}, headers=h)
    assert r.status_code == 202 and "starter sources" in r.json()["note"] and r.json()["sources_queued"] == len(STARTER)
    assert client.post("/api/sources/starter", headers=h).json()["added"] == 0           # idempotent
    names = [s["name"] for s in client.get("/api/sources", headers=h).json()["sources"]]
    assert len(names) == len(set(names)) == len(STARTER)


class FakeJson:
    live = False
    def __init__(self, site): self.site, self.calls = site, []
    def get_json(self, url, params=None):
        self.calls.append(url)
        if "openalex" in url:
            return {"results": [{"title": "Perovskite solar cell stability", "doi": "https://doi.org/10.1/x", "authorships": [
                {"institutions": [{"display_name": "Test Institute of Materials", "ror": "https://ror.org/abc", "type": "facility", "country_code": "IN"}],
                 "author": {"id": "https://openalex.org/A1", "display_name": "A Author"}}]}]}
        if "ror.org" in url:
            return {"links": [{"type": "website", "value": self.site}]}
        raise AssertionError(url)


def _no_starter(client, h):
    """Give the user one disabled source so the run does not auto-seed the starter boards (which would touch the real network)."""
    with session_scope() as db:
        db.add(m.Source(user_id=db.scalar(select(m.User.id)), kind="rss", name="off", config={"url": "http://x.invalid/f", "company_name": "X"}, enabled=False))


def test_topic_search_finds_orgs_then_their_official_careers_pages(client, srv, monkeypatch):
    """Typed topic -> OpenAlex institutions -> ROR website -> homepage link 'Careers' -> career_page source -> discovery -> posting.
    Every external call is a local fake (clearly not live); the point is the chain and that nothing off-domain or invented is used."""
    from atlas.discovery import topic
    srv.pages["/home"] = ('<html><body><a href="/careers">Careers and internships</a><a href="https://evil.example/careers">Careers</a>'
                          '<a href="/about">About</a></body></html>')
    fake = FakeJson(srv.base + "/home")
    monkeypatch.setattr(topic, "make_client", lambda: fake)
    monkeypatch.setattr(topic, "make_fetcher", lambda: Fetcher())
    monkeypatch.setattr(settings, "topic_expansion", True)
    monkeypatch.setattr(settings, "crawl_delay_seconds", 0)
    h = register(client)
    _no_starter(client, h)
    r = client.post("/api/search", json={"instruction": "perovskite solar cell internship"}, headers=h).json()
    tasks.drain()
    res = client.get(f"/api/search/{r['task_id']}", headers=h).json()
    assert res["status"] == "done", res
    ex = res["stats"]["topic_expansion"]
    assert ex["orgs_found"] == 1 and ex["sources_added"] == 1 and not ex["errors"]      # the off-domain link was NOT used
    srcs = client.get("/api/sources", headers=h).json()["sources"]
    topic_src = [s for s in srcs if s["name"].startswith("Topic: Test Institute")]
    assert len(topic_src) == 1 and topic_src[0]["config"]["url"] == srv.base + "/careers"
    assert "perovskite" in ex["topic"] and "solar" in ex["topic"]            # the whole topic was searched, not just "solar"
    stored = client.get("/api/opportunities", headers=h).json()["items"]
    lab = [o for o in stored if o["title"] == "Lab Intern - Materials"]
    assert len(lab) == 1 and lab[0]["source"] == "career_page" and lab[0]["source_url"] == srv.base + "/careers"
    # running the same topic again adds nothing new (idempotent)
    r2 = client.post("/api/search", json={"instruction": "perovskite solar cell internship"}, headers=h).json()
    tasks.drain()
    assert client.get(f"/api/search/{r2['task_id']}", headers=h).json()["stats"]["topic_expansion"]["sources_added"] == 0


def test_topic_search_reports_api_failure_instead_of_hiding_it(client, monkeypatch):
    from atlas.discovery import topic
    class Boom:
        live = True
        def get_json(self, *a, **k): raise RuntimeError("no network")
    monkeypatch.setattr(topic, "make_client", lambda: Boom())
    monkeypatch.setattr(settings, "topic_expansion", True)
    h = register(client)
    _no_starter(client, h)
    r = client.post("/api/search", json={"instruction": "quantum materials internship"}, headers=h).json()
    tasks.drain()
    ex = client.get(f"/api/search/{r['task_id']}", headers=h).json()["stats"]["topic_expansion"]
    assert ex["sources_added"] == 0 and ex["errors"] and "openalex" in ex["errors"][0]


def test_multi_megabyte_board_is_read_and_only_internship_postings_are_stored_as_evidence(srv, monkeypatch):
    """Real boards are 3.7-4 MB (Anthropic/Palantir/OpenAI, checked against the public APIs). The old 3 MB cap made every one fail as 'toolarge'."""
    import json as _json
    filler = [{"id": i, "title": f"Engineer {i}", "absolute_url": f"http://x/{i}", "location": {"name": "Remote"}, "content": "x" * 3000} for i in range(1300)]
    filler.append({"id": 99999, "title": "Materials Research Intern", "absolute_url": "http://x/99999", "location": {"name": "Pune"},
                   "content": "&lt;p&gt;Thin film deposition work. Python required.&lt;/p&gt;"})
    body = _json.dumps({"jobs": filler})
    assert len(body) > 3_900_000
    srv.pages["/v1/boards/big/jobs"] = body
    uid = mk_user()
    add_src(uid, "greenhouse", "big", {"board": "big", "api_base": srv.base, "company_name": "BigCo"})
    r = run(uid)
    assert r["found"] == 1 and not r["errors"], r
    with session_scope() as db:
        snap = db.scalar(select(m.OpportunitySnapshot).where(m.OpportunitySnapshot.url.like("%/boards/big/jobs%")))
        assert len(snap.body) < 5000 and "Materials Research Intern" in snap.body and '"board_total": 1301' in snap.body
        att = db.scalar(select(m.FetchAttempt).where(m.FetchAttempt.url.like("%/boards/big/jobs%")))
        assert att.outcome == "ok" and "1301 postings" in att.detail and att.snapshot_id == snap.id
        assert db.scalar(select(func.count()).select_from(m.OpportunityRequirement)) > 0


def test_gzip_compressed_board_is_read(srv):
    """Regression from the first real GitHub Actions run: every real board answers gzip, and ATLAS decoded it twice ('incorrect header check')."""
    uid = mk_user()
    add_src(uid, "greenhouse", "gz", {"board": "gz", "api_base": srv.base + "/gz", "company_name": "Gz"})
    r = run(uid)
    assert not r["errors"] and r["found"] == 2, r
