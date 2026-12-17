"""Outreach intelligence. Every external system is a test double and is NEVER labelled live: discovery clients, the page fetcher, and Gmail
(an httpx MockTransport). No real network call and no real email occurs anywhere in this file."""
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select

from atlas import models as m
from atlas.api import outreach as API
from atlas.db import session_scope
from atlas.http import FetchError
from atlas.main import app
from atlas.outreach import guard
from atlas.outreach.util import utcnow
from tests.conftest import register

HOME = """<html><head><title>North Lab</title><meta name="description" content="North Lab studies reinforcement learning for robot manipulation."></head>
<body><h1>North Lab</h1><p>We study reinforcement learning for robot manipulation.</p>
<h2>Contact</h2><p>Students: write to <a href="mailto:students@northlab.org">students@northlab.org</a>.</p></body></html>"""


class FakeJson:
    live = False   # a fixture is never live

    def __init__(self, fail=()):
        self.fail, self.calls = set(fail), []

    def get_json(self, url, params=None):
        self.calls.append(url)
        if "openalex" in url and "openalex" in self.fail:
            raise RuntimeError("blocked")
        if "openalex" in url:
            return {"results": [{"title": "Robust reinforcement learning for robot manipulation", "doi": "https://doi.org/10.1/abc",
                                 "authorships": [{"author": {"id": "https://openalex.org/A1", "display_name": "Ann First"}, "institutions": []},
                                                 {"author": {"id": "https://openalex.org/A2", "display_name": "Lee Last"},
                                                  "institutions": [{"display_name": "North Lab", "ror": "https://ror.org/0abc", "country_code": "IN", "type": "education"}]}]}]}
        if "ror.org" in url:
            return {"links": [{"type": "website", "value": "https://northlab.org"}]}
        if "github" in url:
            return {"items": [{"full_name": "acme/robot-rl", "html_url": "https://github.com/acme/robot-rl", "homepage": "", "description": "Reinforcement learning toolkit for robots",
                               "license": {"spdx_id": "Apache-2.0"}, "topics": ["robotics", "reinforcement-learning"], "pushed_at": "2026-12-01T00:00:00Z",
                               "stargazers_count": 10, "owner": {"login": "acme"}}]}
        raise AssertionError(url)


class FakeFetcher:
    def __init__(self, pages=None):
        self.pages = pages if pages is not None else {"https://northlab.org": HOME, "https://northlab.org/": HOME}

    def get(self, url):
        if url not in self.pages:
            raise FetchError("http", f"{url} returned HTTP 404", 404)
        return httpx.Response(200, text=self.pages[url], headers={"content-type": "text/html"}, request=httpx.Request("GET", url))

    def close(self):
        pass


class FakeGoogle:
    def __init__(self):
        self.calls = []

    def __call__(self, req: httpx.Request):
        self.calls.append((req.method, req.url.path))
        p = req.url.path
        if p == "/token":
            body = req.content.decode()
            out = {"access_token": "at", "expires_in": 3600}
            if "authorization_code" in body:
                out |= {"refresh_token": "rt-secret", "scope": "https://www.googleapis.com/auth/gmail.compose"}
            return httpx.Response(200, json=out)
        if p.endswith("/profile"):
            return httpx.Response(200, json={"emailAddress": "me@gmail.test"})
        if p.endswith("/drafts/send"):
            return httpx.Response(200, json={"id": "msg1", "threadId": "th1"})
        if p.endswith("/drafts"):
            return httpx.Response(200, json={"id": "dr1"})
        return httpx.Response(404, json={})

    def sends(self):
        return [c for c in self.calls if c[1].endswith("/drafts/send")]


@pytest.fixture
def env(client):
    fake, fetch, google = FakeJson(), FakeFetcher(), FakeGoogle()
    app.dependency_overrides[API.get_json_client] = lambda: fake
    app.dependency_overrides[API.get_fetcher] = lambda: fetch
    app.dependency_overrides[API.get_gmail_transport] = lambda: httpx.MockTransport(google)
    yield type("E", (), {"json": fake, "fetch": fetch, "google": google})
    app.dependency_overrides.clear()


def H(client, email="a@example.com"):
    try:
        return register(client, email)
    except AssertionError:
        r = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-1"})
        return {"Authorization": f"Bearer {r.json()['token']}"}


def add_user_evidence(email="a@example.com", project=True):
    with session_scope() as db:
        u = db.scalar(select(m.User).where(m.User.email == email))
        u.profile.full_name, u.profile.university, u.profile.degree = "Asha Test", "VIT Vellore", "B.Tech Mechanical Engineering"
        if project:
            db.add(m.Project(user_id=u.id, title="Robot arm RL controller", url="https://example.org/rl",
                             description="Trained a reinforcement learning policy to control a simulated robot arm.", skills=["reinforcement learning", "python"]))


def ready(client, env, h, project=True):
    """campaign -> discover -> website -> research -> hypothesis. Returns (org, contact_id, hypothesis)."""
    add_user_evidence(project=project)
    cid = client.post("/api/outreach/campaigns", json={"name": "RL robotics", "goal": "reinforcement learning robot manipulation research internship"}, headers=h).json()["id"]
    d = client.post(f"/api/outreach/campaigns/{cid}/discover", json={"adapters": ["openalex"], "include_catalogue": False}, headers=h).json()
    assert d["found"] == 1
    org = next(o for o in client.get("/api/outreach/orgs", headers=h).json() if o["name"] == "North Lab")
    r = client.post(f"/api/outreach/orgs/{org['id']}/research", headers=h)
    assert r.status_code == 200, r.text
    hyp = client.post(f"/api/outreach/orgs/{org['id']}/hypothesis", headers=h).json()
    detail = client.get(f"/api/outreach/orgs/{org['id']}", headers=h).json()
    email_c = next(c for c in detail["contacts_list"] if c["email"])
    return detail, email_c["id"], hyp


def connect_gmail(client, h):
    client.put("/api/outreach/gmail/client", json={"client_id": "client-id-123456", "client_secret": "secret-xyz"}, headers=h)
    url = client.get("/api/outreach/gmail/authorize", params={"redirect_uri": "http://localhost:8000/cb"}, headers=h).json()["url"]
    q = parse_qs(urlparse(url).query)
    assert q["scope"] == ["https://www.googleapis.com/auth/gmail.compose"]          # minimal scope by default
    r = client.post("/api/outreach/gmail/callback", json={"code": "c", "state": q["state"][0], "redirect_uri": "http://localhost:8000/cb"}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def fast_limits(**kw):
    with session_scope() as db:
        for s in db.scalars(select(m.OutreachSettings)):
            s.min_gap_seconds = kw.get("gap", 0)


def verified_draft(client, env, h):
    detail, contact_id, hyp = ready(client, env, h)
    assert hyp["strength"] == "supported", hyp
    return client.post("/api/outreach/drafts", json={"contact_id": contact_id, "hypothesis_id": hyp["id"]}, headers=h).json(), detail


def approve(client, h, did):
    return client.post(f"/api/outreach/drafts/{did}/approve", json={"confirm": True}, headers=h)


# --------------------------------------------------------------------------- tests
def test_every_endpoint_requires_auth(client):
    for path in ("/metrics", "/settings", "/orgs", "/drafts", "/campaigns", "/suppressions", "/follow-ups"):
        assert client.get("/api/outreach" + path).status_code in (401, 403), path
    assert client.post("/api/outreach/drafts/1/send").status_code in (401, 403)


def test_discovery_records_fixture_as_not_live_and_resolves_website(client, env):
    h = H(client)
    cid = client.post("/api/outreach/campaigns", json={"name": "c", "goal": "reinforcement learning robot manipulation"}, headers=h).json()["id"]
    d = client.post(f"/api/outreach/campaigns/{cid}/discover", json={"adapters": ["openalex", "github"]}, headers=h).json()
    assert d["live"] is False and "NOT live" in d["note"]
    orgs = client.get("/api/outreach/orgs", headers=h).json()
    assert {o["name"] for o in orgs} == {"North Lab", "acme/robot-rl"}
    assert all(o["live_sources"] is False for o in orgs)
    nl = next(o for o in orgs if o["name"] == "North Lab")
    assert nl["website"] == "https://northlab.org"            # from ROR
    detail = client.get(f"/api/outreach/orgs/{nl['id']}", headers=h).json()
    assert detail["facts"]["work_0"]["status"] == "verified" and detail["facts"]["work_0"]["live"] is False
    assert detail["facts"]["work_0"]["source_url"] == "https://doi.org/10.1/abc"


def test_failing_source_is_reported_and_nothing_is_invented(client, env):
    env.json.fail = {"openalex"}
    h = H(client)
    cid = client.post("/api/outreach/campaigns", json={"name": "c", "goal": "reinforcement learning"}, headers=h).json()["id"]
    d = client.post(f"/api/outreach/campaigns/{cid}/discover", json={"adapters": ["openalex"], "include_catalogue": False}, headers=h).json()
    assert d["found"] == 0 and "openalex" in d["errors"] and "invented" in d["note"]
    assert client.get("/api/outreach/orgs", headers=h).json() == []


def test_open_source_project_gets_issue_tracker_channel_and_no_email(client, env):
    h = H(client)
    cid = client.post("/api/outreach/campaigns", json={"name": "c", "goal": "reinforcement learning robots"}, headers=h).json()["id"]
    client.post(f"/api/outreach/campaigns/{cid}/discover", json={"adapters": ["github"], "include_catalogue": False}, headers=h)
    o = client.get("/api/outreach/orgs", headers=h).json()[0]
    detail = client.get(f"/api/outreach/orgs/{o['id']}", headers=h).json()
    c = detail["contacts_list"][0]
    assert c["channel_type"] == "issue_tracker" and c["email"] == "" and c["verification"] == "verified_public"
    assert detail["facts"]["licence"]["value"] == "Apache-2.0"


def test_contacts_come_only_from_the_official_page_and_are_deduplicated(client, env):
    h = H(client)
    detail, cid, hyp = ready(client, env, h)
    emails = [c["email"] for c in detail["contacts_list"] if c["email"]]
    assert emails == ["students@northlab.org"]
    c = next(c for c in detail["contacts_list"] if c["email"])
    assert c["verification"] == "verified_public" and c["source_url"].startswith("https://northlab.org")
    # researching again must not duplicate
    client.post(f"/api/outreach/orgs/{detail['id']}/research", headers=h)
    again = client.get(f"/api/outreach/orgs/{detail['id']}", headers=h).json()
    assert [c["email"] for c in again["contacts_list"] if c["email"]] == emails
    # the last author has a profile channel but NO guessed email
    author = next(c for c in again["contacts_list"] if c["channel_type"] == "profile")
    assert author["email"] == "" and "last author" in author["role"]


def test_manual_contact_stays_unverified_until_the_page_is_reread(client, env):
    h = H(client)
    detail, _, _ = ready(client, env, h)
    r = client.post(f"/api/outreach/orgs/{detail['id']}/contacts", json={"email": "pi@northlab.org", "source_url": "https://northlab.org/people", "quote": "PI: pi@northlab.org"}, headers=h).json()
    assert r["verification"] == "unverified"
    v = client.post(f"/api/outreach/contacts/{r['id']}/verify", headers=h).json()      # page does not exist in the fake
    assert client.post(f"/api/outreach/contacts/{r['id']}/verify", headers=h).status_code == 502
    env.fetch.pages["https://northlab.org/people"] = "<html><body>Our PI: pi@northlab.org</body></html>"
    assert client.post(f"/api/outreach/contacts/{r['id']}/verify", headers=h).json()["verified"] is True
    env.fetch.pages["https://northlab.org/people"] = "<html><body>nothing</body></html>"
    r2 = client.post(f"/api/outreach/orgs/{detail['id']}/contacts", json={"email": "x@northlab.org", "source_url": "https://northlab.org/people", "quote": "x@northlab.org"}, headers=h).json()
    out = client.post(f"/api/outreach/contacts/{r2['id']}/verify", headers=h).json()
    assert out["verified"] is False and "not on that page" in out["reason"]


def test_hypothesis_is_weak_without_user_evidence_and_blocks_drafting(client, env):
    h = H(client)
    detail, cid, hyp = ready(client, env, h, project=False)
    assert hyp["strength"] == "weak" and "no recorded project" in hyp["statement"]
    r = client.post("/api/outreach/drafts", json={"contact_id": cid, "hypothesis_id": hyp["id"]}, headers=h)
    assert r.status_code == 409 and "Not enough to write" in r.json()["detail"]


def test_hypothesis_is_weak_when_nothing_overlaps(client, env):
    h = H(client)
    add_user_evidence(project=False)
    with session_scope() as db:
        u = db.scalar(select(m.User))
        db.add(m.Project(user_id=u.id, title="Bakery inventory spreadsheet", description="Tracks flour orders", skills=["excel"]))
    detail, cid, hyp = ready(client, env, h, project=False)
    assert hyp["strength"] == "weak" and "no literal overlap" in hyp["statement"]


def test_draft_is_built_from_evidence_and_every_sentence_is_traceable(client, env):
    h = H(client)
    d, detail = verified_draft(client, env, h)
    assert d["channel"] == "email" and d["to_addr"] == "students@northlab.org"
    assert "Robust reinforcement learning for robot manipulation" in d["body"] or "reinforcement learning" in d["body"]
    assert "Robot arm RL controller" in d["body"] and "https://example.org/rl" in d["body"]
    assert d["subject"] == "A student's question about your work on reinforcement learning, robot"[:120]
    assert "overlap I see with your published work is reinforcement learning, robot." in d["body"]
    assert d["subject"].startswith("A student's question about your work") and "short conversation" in d["body"]   # a lab -> research collaboration
    bases = {e["basis"] for e in d["evidence"]}
    assert {"org_evidence", "contact", "user_evidence", "hypothesis", "ask", "optout"} <= bases
    assert all(e["sentence"] in d["body"] for e in d["evidence"])
    assert "If you would rather not hear from me" in d["body"] and d["body"].rstrip().endswith("Asha Test")
    assert d["status"] == "draft"


def test_two_different_orgs_get_different_drafts_not_a_name_swap(client, env):
    h = H(client)
    d1, _ = verified_draft(client, env, h)
    env.json.get_json = lambda url, params=None: ({"items": [{"full_name": "acme/robot-rl", "html_url": "https://github.com/acme/robot-rl", "homepage": "",
        "description": "Reinforcement learning toolkit for robots", "license": {"spdx_id": "MIT"}, "topics": ["python"], "pushed_at": "2026-12-01", "owner": {"login": "acme"}}]}
        if "github" in url else {"results": []})
    cid = client.post("/api/outreach/campaigns", json={"name": "oss", "goal": "reinforcement learning toolkit"}, headers=h).json()["id"]
    client.post(f"/api/outreach/campaigns/{cid}/discover", json={"adapters": ["github"], "include_catalogue": False}, headers=h)
    o = next(o for o in client.get("/api/outreach/orgs", headers=h).json() if o["name"] == "acme/robot-rl")
    hyp = client.post(f"/api/outreach/orgs/{o['id']}/hypothesis", headers=h).json()
    c = client.get(f"/api/outreach/orgs/{o['id']}", headers=h).json()["contacts_list"][0]
    d2 = client.post("/api/outreach/drafts", json={"contact_id": c["id"], "hypothesis_id": hyp["id"]}, headers=h).json()
    assert hyp["kind"] == "open_source_contribution" and d2["channel"] == "manual" and d2["to_addr"] == ""
    assert "contributing guide" in d2["body"] and "contributing guide" not in d1["body"]


def test_approval_needs_confirmation_and_editing_revokes_it(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    assert client.post(f"/api/outreach/drafts/{d['id']}/approve", json={}, headers=h).status_code == 422
    a = approve(client, h, d["id"]).json()
    assert a["status"] == "approved"
    e = client.patch(f"/api/outreach/drafts/{d['id']}", json={"body": a["body"] + "\nP.S. hello"}, headers=h).json()
    assert e["status"] == "draft" and e["approved_at"] is None


def test_send_is_blocked_without_gmail_and_without_approval(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    r = client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h)
    assert r.status_code == 409 and any("not approved" in b for b in r.json()["detail"]["blockers"])
    approve(client, h, d["id"])
    r = client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h)
    assert r.status_code == 409 and any("Gmail is not connected" in b for b in r.json()["detail"]["blockers"])
    assert env.google.sends() == []


def test_gmail_draft_creation_sends_nothing_and_token_is_stored_encrypted(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    g = connect_gmail(client, h)
    assert g["connected"] and g["email"] == "me@gmail.test" and g["can_read_replies"] is False
    with session_scope() as db:
        raw = db.scalar(select(m.OutreachSettings)).gmail
        assert "rt-secret" not in str(raw) and "secret-xyz" not in str(raw)
    r = client.post(f"/api/outreach/drafts/{d['id']}/gmail-draft", headers=h)
    assert r.status_code == 200 and r.json()["gmail_draft_id"] == "dr1"
    assert env.google.sends() == []


def test_approved_message_is_sent_once_and_ids_are_recorded(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    connect_gmail(client, h)
    fast_limits()
    approve(client, h, d["id"])
    r = client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["sent"] and j["gmail_message_id"] == "msg1" and j["gmail_thread_id"] == "th1" and j["status"] == "sent"
    assert len(env.google.sends()) == 1
    again = client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h)
    assert again.status_code == 409 and len(env.google.sends()) == 1                      # no double send
    with session_scope() as db:
        assert db.scalar(select(m.AuditLog).where(m.AuditLog.action == "outreach.sent")) is not None


def test_sent_is_not_success_metrics_separate_them(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    connect_gmail(client, h); fast_limits(); approve(client, h, d["id"])
    client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h)
    mt = client.get("/api/outreach/metrics", headers=h).json()
    assert mt["sent"] == 1 and mt["replies"] == 0 and mt["interview_invitations"] == 0 and mt["opportunities_created"] == 0
    client.post(f"/api/outreach/drafts/{d['id']}/reply", json={"state": "positive", "outcome": "interview", "note": "call on Monday"}, headers=h)
    mt = client.get("/api/outreach/metrics", headers=h).json()
    assert mt["replies"] == 1 and mt["positive_replies"] == 1 and mt["interview_invitations"] == 1 and mt["contacts_verified"] >= 1


def test_suppression_blocks_and_withdraws_approved_drafts(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    connect_gmail(client, h); fast_limits(); approve(client, h, d["id"])
    r = client.post("/api/outreach/suppressions", json={"kind": "domain", "value": "@northlab.org", "reason": "asked not to be contacted"}, headers=h).json()
    assert r["contacts_suppressed"] == 1
    assert client.get(f"/api/outreach/drafts/{d['id']}", headers=h).json()["status"] == "rejected"
    assert client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h).status_code == 409
    assert env.google.sends() == []
    # a new draft to a suppressed contact cannot even be written
    detail = client.get(f"/api/outreach/orgs/{d['org_id']}", headers=h).json()
    hyp = detail["hypotheses"][0]
    cid = next(c for c in detail["contacts_list"] if c["email"])["id"]
    assert client.post("/api/outreach/drafts", json={"contact_id": cid, "hypothesis_id": hyp["id"]}, headers=h).status_code == 409


def test_a_decline_suppresses_the_address(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    connect_gmail(client, h); fast_limits(); approve(client, h, d["id"])
    client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h)
    client.post(f"/api/outreach/drafts/{d['id']}/reply", json={"state": "declined"}, headers=h)
    sup = client.get("/api/outreach/suppressions", headers=h).json()
    assert [s["value"] for s in sup] == ["students@northlab.org"]


def test_kill_switch_cap_gap_and_per_org_limits(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    connect_gmail(client, h); fast_limits(); approve(client, h, d["id"])
    client.put("/api/outreach/settings", json={"kill_switch": True}, headers=h)
    assert any("kill switch" in b for b in client.get(f"/api/outreach/drafts/{d['id']}", headers=h).json()["blockers"])
    client.put("/api/outreach/settings", json={"kill_switch": False}, headers=h)
    # volume ceilings are enforced at the API
    assert client.put("/api/outreach/settings", json={"daily_cap": 500}, headers=h).status_code == 422
    assert client.put("/api/outreach/settings", json={"min_gap_seconds": 1}, headers=h).status_code == 422
    # minimum gap after a previous send
    with session_scope() as db:
        u = db.scalar(select(m.User)); o = db.scalar(select(m.OutreachOrg)); c = db.scalar(select(m.OutreachContact))
        db.add(m.OutreachDraft(user_id=u.id, org_id=o.id, contact_id=c.id, channel="email", to_addr="other@example.org", subject="s", body="b", status="sent", sent_at=utcnow()))
        s = db.scalar(select(m.OutreachSettings)); s.min_gap_seconds = 600
    assert any("minimum gap" in b for b in client.get(f"/api/outreach/drafts/{d['id']}", headers=h).json()["blockers"])
    with session_scope() as db:
        s = db.scalar(select(m.OutreachSettings)); s.min_gap_seconds = 0; s.daily_cap = 1
    assert any("Daily cap" in b for b in client.get(f"/api/outreach/drafts/{d['id']}", headers=h).json()["blockers"])
    with session_scope() as db:
        s = db.scalar(select(m.OutreachSettings)); s.daily_cap = 10; s.per_org_cap = 1
    assert any("Per-organisation cap" in b for b in client.get(f"/api/outreach/drafts/{d['id']}", headers=h).json()["blockers"])
    assert client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h).status_code == 409
    assert env.google.sends() == []


def test_duplicate_address_within_30_days_is_blocked(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    connect_gmail(client, h); fast_limits(); approve(client, h, d["id"])
    with session_scope() as db:
        x = db.get(m.OutreachDraft, d["id"])
        db.add(m.OutreachDraft(user_id=x.user_id, org_id=x.org_id, contact_id=x.contact_id, channel="email", to_addr=x.to_addr, subject="earlier", body="b",
                               status="sent", sent_at=utcnow() - timedelta(days=3)))
        db.scalar(select(m.OutreachSettings)).per_org_cap = 3
    assert any("Already sent to this address" in b for b in client.get(f"/api/outreach/drafts/{d['id']}", headers=h).json()["blockers"])


def test_unverified_contact_and_tampered_recipient_cannot_be_sent_to(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    connect_gmail(client, h); fast_limits(); approve(client, h, d["id"])
    with session_scope() as db:
        x = db.get(m.OutreachDraft, d["id"]); x.to_addr = "someone.else@northlab.org"      # recipient changed behind the API's back
    b = client.get(f"/api/outreach/drafts/{d['id']}", headers=h).json()["blockers"]
    assert any("does not match the current text or recipient" in x for x in b) and any("differs from the verified contact" in x for x in b)
    with session_scope() as db:
        x = db.get(m.OutreachDraft, d["id"]); x.to_addr = "students@northlab.org"
        db.get(m.OutreachContact, x.contact_id).verification = "unverified"
    b = client.get(f"/api/outreach/drafts/{d['id']}", headers=h).json()["blockers"]
    assert any("not a verified public email" in x for x in b)
    assert client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h).status_code == 409 and env.google.sends() == []


def test_missing_optout_line_blocks(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    connect_gmail(client, h); fast_limits()
    client.patch(f"/api/outreach/drafts/{d['id']}", json={"body": "Hello,\n\nShort note.\n\nAsha"}, headers=h)
    approve(client, h, d["id"])
    assert any("opt-out line is missing" in b for b in client.get(f"/api/outreach/drafts/{d['id']}", headers=h).json()["blockers"])


def test_follow_up_rules(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    connect_gmail(client, h); fast_limits(); approve(client, h, d["id"])
    client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h)
    assert client.post(f"/api/outreach/drafts/{d['id']}/follow-up", headers=h).status_code == 409       # too soon
    assert client.get("/api/outreach/follow-ups", headers=h).json() == []
    with session_scope() as db:
        db.get(m.OutreachDraft, d["id"]).sent_at = utcnow() - timedelta(days=8)
    assert len(client.get("/api/outreach/follow-ups", headers=h).json()) == 1
    f = client.post(f"/api/outreach/drafts/{d['id']}/follow-up", headers=h).json()
    assert f["follow_up_of"] == d["id"] and f["status"] == "draft" and f["subject"].startswith("Re:")
    assert "will not write again" in f["body"] and "If you would rather not hear from me" in f["body"]
    approve(client, h, f["id"])
    r = client.post(f"/api/outreach/drafts/{f['id']}/send", headers=h)
    assert r.status_code == 200, r.text
    again = client.post(f"/api/outreach/drafts/{d['id']}/follow-up", headers=h).json()
    approve(client, h, again["id"])
    assert any("follow-up has already been sent" in b for b in client.get(f"/api/outreach/drafts/{again['id']}", headers=h).json()["blockers"])
    # nothing is ever auto-sent: only the two explicit sends happened
    assert len(env.google.sends()) == 2


def test_no_follow_up_after_a_reply(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    connect_gmail(client, h); fast_limits(); approve(client, h, d["id"])
    client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h)
    client.post(f"/api/outreach/drafts/{d['id']}/reply", json={"state": "replied"}, headers=h)
    with session_scope() as db:
        db.get(m.OutreachDraft, d["id"]).sent_at = utcnow() - timedelta(days=9)
    assert client.post(f"/api/outreach/drafts/{d['id']}/follow-up", headers=h).status_code == 409


def test_reply_tracking_needs_opt_in_scope(client, env):
    h = H(client)
    d, _ = verified_draft(client, env, h)
    connect_gmail(client, h); fast_limits(); approve(client, h, d["id"])
    client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h)
    r = client.post(f"/api/outreach/drafts/{d['id']}/check-reply", headers=h)
    assert r.status_code == 409 and "optional read-only" in r.json()["detail"]


def test_oauth_state_cannot_be_forged_or_borrowed(client, env):
    h = H(client)
    client.put("/api/outreach/gmail/client", json={"client_id": "client-id-123456", "client_secret": "secret-xyz"}, headers=h)
    bad = client.post("/api/outreach/gmail/callback", json={"code": "c", "state": "forged", "redirect_uri": "http://localhost/cb"}, headers=h)
    assert bad.status_code == 400
    url = client.get("/api/outreach/gmail/authorize", params={"redirect_uri": "http://localhost/cb"}, headers=h).json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    h2 = H(client, "b@example.com")
    client.put("/api/outreach/gmail/client", json={"client_id": "client-id-123456", "client_secret": "secret-xyz"}, headers=h2)
    assert client.post("/api/outreach/gmail/callback", json={"code": "c", "state": state, "redirect_uri": "http://localhost/cb"}, headers=h2).status_code == 400
    assert client.get("/api/outreach/gmail/authorize", params={"redirect_uri": "http://evil.example/cb"}, headers=h).status_code == 422


def test_cross_user_isolation(client, env):
    h = H(client)
    d, detail = verified_draft(client, env, h)
    h2 = H(client, "b@example.com")
    for method, path in (("get", f"/orgs/{detail['id']}"), ("get", f"/drafts/{d['id']}"), ("post", f"/drafts/{d['id']}/approve"), ("post", f"/drafts/{d['id']}/send"),
                         ("post", f"/orgs/{detail['id']}/research"), ("post", f"/orgs/{detail['id']}/hypothesis"), ("post", f"/drafts/{d['id']}/reply"),
                         ("patch", f"/drafts/{d['id']}"), ("post", f"/drafts/{d['id']}/gmail-draft")):
        r = getattr(client, method)("/api/outreach" + path, headers=h2, **({"json": {"confirm": True, "state": "replied", "body": "x"}} if method != "get" else {}))
        assert r.status_code == 404, (path, r.status_code)
    assert client.get("/api/outreach/orgs", headers=h2).json() == [] and client.get("/api/outreach/drafts", headers=h2).json() == []
    assert client.get("/api/outreach/metrics", headers=h2).json()["drafts"] == 0
    assert env.google.sends() == []


def test_existing_user_data_and_product_api_untouched(client, env):
    h = H(client)
    add_user_evidence()
    assert client.get("/api/product/overview", headers=h).status_code == 200
    assert client.get("/api/me", headers=h).status_code == 200
