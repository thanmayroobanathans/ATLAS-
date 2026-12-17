from datetime import timedelta

import pytest
from sqlalchemy import select

from atlas import models as m
from atlas import tasks
from atlas.config import settings
from atlas.db import session_scope
from atlas.security import decrypt
from conftest import register


def test_register_login_and_auth_required(client):
    assert client.get("/api/me").status_code == 401
    h = register(client)
    assert client.get("/api/me", headers=h).json()["email"] == "a@example.com"
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "correct-horse-1"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong-password-1"}).status_code == 401
    assert client.post("/api/auth/register", json={"email": "A@example.com", "password": "correct-horse-1"}).status_code == 409
    assert client.post("/api/auth/register", json={"email": "b@example.com", "password": "short"}).status_code == 422
    assert client.get("/api/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_password_is_hashed(client, auth):
    with session_scope() as db:
        u = db.scalar(select(m.User))
        assert "correct-horse" not in u.password_hash and u.password_hash.startswith("$2")


def test_profile_roundtrip_any_discipline(client, auth):
    body = {"full_name": "Amara", "degree": "BA Economics", "academic_year": 2, "country": "Kenya",
            "nontech_skills": ["negotiation", " writing "], "tech_skills": [], "work_modes": ["remote"],
            "preferred_industries": ["finance", "public policy"], "duration_weeks_min": 8, "duration_weeks_max": 12}
    assert client.put("/api/profile", json=body, headers=auth).status_code == 200
    p = client.get("/api/profile", headers=auth).json()
    assert p["degree"] == "BA Economics" and p["nontech_skills"] == ["negotiation", "writing"] and p["tech_skills"] == []
    assert client.put("/api/profile", json={"work_modes": ["teleport"]}, headers=auth).status_code == 422
    # partial update keeps other fields
    client.put("/api/profile", json={"university": "UoN"}, headers=auth)
    assert client.get("/api/profile", headers=auth).json()["degree"] == "BA Economics"


def test_multiple_resumes_single_default_and_isolation(client, auth):
    r1 = client.post("/api/resumes", json={"label": "Finance", "text": "x", "industries": ["finance"], "is_default": True}, headers=auth).json()
    r2 = client.post("/api/resumes", json={"label": "Research", "is_default": True}, headers=auth).json()
    rs = {r["label"]: r for r in client.get("/api/resumes", headers=auth).json()}
    assert rs["Finance"]["is_default"] is False and rs["Research"]["is_default"] is True
    assert client.post("/api/resumes", json={"label": "Finance"}, headers=auth).status_code == 409
    other = register(client, "b@example.com")
    assert client.get("/api/resumes", headers=other).json() == []
    assert client.delete(f"/api/resumes/{r1['id']}", headers=other).status_code == 404
    assert client.delete(f"/api/resumes/{r1['id']}", headers=auth).status_code == 204


def test_email_credentials_encrypted_and_never_returned(client, auth):
    es = {"address": "me@example.com", "smtp_host": "smtp.example.com", "smtp_user": "me", "smtp_password": "S3cretPW!"}
    r = client.put("/api/profile/email-settings", json=es, headers=auth)
    assert r.status_code == 200 and "S3cretPW" not in r.text
    assert "S3cretPW" not in client.get("/api/profile", headers=auth).text
    assert client.get("/api/profile", headers=auth).json()["email_configured"] is True
    assert "S3cretPW" not in client.get("/api/account/export", headers=auth).text
    assert "S3cretPW" not in client.get("/api/audit", headers=auth).text
    with session_scope() as db:
        stored = db.scalar(select(m.Profile)).email_settings["smtp_password"]
        assert stored != "S3cretPW!" and decrypt(stored) == "S3cretPW!"


def test_audit_trail_records_actions(client, auth):
    client.put("/api/profile", json={"university": "X"}, headers=auth)
    acts = [a["action"] for a in client.get("/api/audit", headers=auth).json()]
    assert "profile.update" in acts and "user.register" in acts


def test_login_rate_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "login_rate_per_minute", 3)
    codes = [client.post("/api/auth/login", json={"email": "x@example.com", "password": "wrong-password-1"}).status_code
             for _ in range(5)]
    assert codes[:3] == [401] * 3 and codes[3:] == [429] * 2


def test_export_and_delete_account(client, auth):
    client.post("/api/resumes", json={"label": "R"}, headers=auth)
    exp = client.get("/api/account/export", headers=auth).json()
    assert exp["resumes"][0]["label"] == "R"
    assert client.post("/api/account/delete", json={"password": "nope-nope-nope"}, headers=auth).status_code == 403
    assert client.post("/api/account/delete", json={"password": "correct-horse-1"}, headers=auth).status_code == 200
    with session_scope() as db:
        assert db.scalar(select(m.User)) is None and db.scalar(select(m.Resume)) is None
        assert db.scalar(select(m.AuditLog).where(m.AuditLog.action == "account.delete")) is not None  # audit survives


# ---------- task queue ----------
def test_task_runs_and_records_result():
    @tasks.handler("t.ok")
    def _ok(db, t):
        return {"n": t.payload["n"] * 2}

    with session_scope() as db:
        tasks.enqueue(db, "t.ok", {"n": 21})
    assert tasks.run_one() is True and tasks.run_one() is False
    with session_scope() as db:
        t = db.scalar(select(m.Task))
        assert t.status == "done" and t.result == {"n": 42}


def test_task_retries_then_fails(monkeypatch):
    calls = []

    @tasks.handler("t.bad")
    def _bad(db, t):
        calls.append(1)
        raise ValueError("boom")

    with session_scope() as db:
        tasks.enqueue(db, "t.bad")
    for _ in range(settings.task_max_attempts):
        assert tasks.run_one() is True
        with session_scope() as db:   # skip the backoff delay
            for t in db.scalars(select(m.Task).where(m.Task.status == "queued")):
                t.run_after = m.now() - timedelta(seconds=1)
    with session_scope() as db:
        t = db.scalar(select(m.Task))
        assert t.status == "failed" and t.attempts == settings.task_max_attempts and "boom" in t.last_error
    assert len(calls) == settings.task_max_attempts


def test_unknown_task_type_fails_cleanly():
    with session_scope() as db:
        tasks.enqueue(db, "nope")
    tasks.run_one()
    with session_scope() as db:
        assert "no handler" in db.scalar(select(m.Task)).last_error


def test_crash_recovery_requeues_stale_running_task():
    ran = []

    @tasks.handler("t.rec")
    def _rec(db, t):
        ran.append(t.id)

    with session_scope() as db:
        tasks.enqueue(db, "t.rec")
    tid = tasks._claim()           # claimed, then "process dies" before finishing
    assert tasks.run_one() is False and tasks.recover_stale() == 0   # fresh heartbeat: not recovered
    with session_scope() as db:
        db.get(m.Task, tid).heartbeat_at = m.now() - timedelta(seconds=settings.task_stale_seconds + 5)
    assert tasks.recover_stale() == 1
    assert tasks.run_one() is True and ran == [tid]


def test_future_tasks_wait():
    with session_scope() as db:
        tasks.enqueue(db, "t.ok", {"n": 1}, run_after=m.now() + timedelta(hours=1))
    assert tasks.run_one() is False
