"""Auth, profile, resumes, projects, audit, tasks, data export/deletion."""
from __future__ import annotations

import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models as m
from ..audit import audit
from ..config import settings
from ..db import get_db
from ..security import encrypt, hash_password, make_token, verify_password
from .deps import current_user, rate_limit

router = APIRouter()


# ---------- auth ----------
class Creds(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)


@router.post("/auth/register", dependencies=[Depends(rate_limit("auth", "login_rate_per_minute"))])
def register(c: Creds, db: Session = Depends(get_db)):
    if not settings.allow_registration:
        raise HTTPException(403, "Registration disabled")
    email = c.email.lower()
    if db.scalar(select(m.User).where(m.User.email == email)):
        raise HTTPException(409, "Email already registered")
    u = m.User(email=email, password_hash=hash_password(c.password))
    u.profile = m.Profile()
    db.add(u)
    db.flush()
    audit(db, "user.register", user_id=u.id, entity="user", entity_id=u.id)
    return {"token": make_token(u.id)}


@router.post("/auth/login", dependencies=[Depends(rate_limit("auth", "login_rate_per_minute"))])
def login(c: Creds, db: Session = Depends(get_db)):
    u = db.scalar(select(m.User).where(m.User.email == c.email.lower()))
    if not u or not verify_password(c.password, u.password_hash):
        audit(db, "user.login_failed", actor="system", email=c.email.lower())
        db.commit()
        raise HTTPException(401, "Invalid credentials")
    audit(db, "user.login", user_id=u.id)
    return {"token": make_token(u.id)}


@router.get("/me")
def me(u: m.User = Depends(current_user)):
    return {"id": u.id, "email": u.email}


# ---------- profile ----------
LIST_FIELDS = ["achievements", "tech_skills", "nontech_skills", "certifications", "research_interests", "career_goals",
               "preferred_industries", "preferred_locations", "work_modes", "work_authorisation"]


class ProfileIn(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    university: str | None = None
    degree: str | None = None
    academic_year: int | None = Field(None, ge=0, le=12)
    semester: str | None = None
    country: str | None = None
    graduation_year: int | None = Field(None, ge=1990, le=2100)
    citizenship: str | None = None
    work_authorisation: list[str] | None = None
    cgpa: float | None = Field(None, ge=0, le=100)
    cgpa_scale: float | None = Field(None, gt=0, le=100)
    experience_years: float | None = Field(None, ge=0, le=60)
    achievements: list[str] | None = None
    tech_skills: list[str] | None = None
    nontech_skills: list[str] | None = None
    certifications: list[str] | None = None
    research_interests: list[str] | None = None
    career_goals: list[str] | None = None
    preferred_industries: list[str] | None = None
    preferred_locations: list[str] | None = None
    work_modes: list[str] | None = None
    available_from: datetime | None = None
    available_to: datetime | None = None
    duration_weeks_min: int | None = Field(None, ge=1, le=104)
    duration_weeks_max: int | None = Field(None, ge=1, le=104)
    github_url: str | None = None
    linkedin_url: str | None = None
    portfolio_url: str | None = None


def profile_dict(p: m.Profile) -> dict:
    d = {c.name: getattr(p, c.name) for c in p.__table__.columns if c.name != "email_settings"}
    es = p.email_settings or {}
    d["email_configured"] = bool(es.get("smtp_host"))
    return d


@router.get("/profile")
def get_profile(u: m.User = Depends(current_user)):
    return profile_dict(u.profile)


@router.put("/profile")
def put_profile(body: ProfileIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    data = body.model_dump(exclude_unset=True)
    if "work_modes" in data:
        bad = set(data["work_modes"]) - {"remote", "onsite", "hybrid"}
        if bad:
            raise HTTPException(422, f"work_modes must be remote/onsite/hybrid, got {sorted(bad)}")
    for k, v in data.items():
        if k in LIST_FIELDS and v is not None:
            v = [s.strip() for s in v if s and s.strip()]
        setattr(u.profile, k, v)
    audit(db, "profile.update", user_id=u.id, entity="profile", fields=sorted(data))
    return profile_dict(u.profile)


class EmailSettings(BaseModel):
    address: EmailStr
    smtp_host: str
    smtp_port: int = 587
    smtp_user: str
    smtp_password: str
    smtp_security: str = Field("starttls", pattern="^(starttls|ssl|none)$")
    imap_host: str = ""
    imap_port: int = 993
    imap_user: str = ""
    imap_password: str = ""


@router.put("/profile/email-settings")
def put_email_settings(e: EmailSettings, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    d = e.model_dump()
    d["smtp_password"] = encrypt(d["smtp_password"])
    d["imap_password"] = encrypt(d["imap_password"]) if d["imap_password"] else ""
    u.profile.email_settings = d
    audit(db, "profile.email_settings", user_id=u.id, host=e.smtp_host)  # never log the password
    return {"configured": True, "address": e.address, "smtp_host": e.smtp_host, "imap_host": e.imap_host}


# ---------- resumes ----------
class ResumeIn(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    text: str = ""
    industries: list[str] = []
    is_default: bool = False


def resume_dict(r: m.Resume) -> dict:
    return {"id": r.id, "label": r.label, "industries": r.industries, "text": r.text, "is_default": r.is_default}


@router.get("/resumes")
def list_resumes(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    return [resume_dict(r) for r in db.scalars(select(m.Resume).where(m.Resume.user_id == u.id).order_by(m.Resume.id))]


@router.post("/resumes", status_code=201)
def add_resume(b: ResumeIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    if b.is_default:
        for r in db.scalars(select(m.Resume).where(m.Resume.user_id == u.id)):
            r.is_default = False
    r = m.Resume(user_id=u.id, **b.model_dump())
    db.add(r)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "A resume with this label already exists")
    audit(db, "resume.create", user_id=u.id, entity="resume", entity_id=r.id)
    return resume_dict(r)


@router.put("/resumes/{rid}")
def update_resume(rid: int, b: ResumeIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(m.Resume, rid)
    if not r or r.user_id != u.id:
        raise HTTPException(404)
    if b.is_default:
        for o in db.scalars(select(m.Resume).where(m.Resume.user_id == u.id)):
            o.is_default = False
    for k, v in b.model_dump().items():
        setattr(r, k, v)
    audit(db, "resume.update", user_id=u.id, entity="resume", entity_id=r.id)
    return resume_dict(r)


@router.delete("/resumes/{rid}", status_code=204)
def delete_resume(rid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(m.Resume, rid)
    if not r or r.user_id != u.id:
        raise HTTPException(404)
    db.delete(r)
    audit(db, "resume.delete", user_id=u.id, entity="resume", entity_id=rid)


# ---------- projects ----------
class ProjectIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    url: str = ""
    skills: list[str] = []


@router.get("/projects")
def list_projects(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": p.id, "title": p.title, "description": p.description, "url": p.url, "skills": p.skills}
            for p in db.scalars(select(m.Project).where(m.Project.user_id == u.id))]


@router.post("/projects", status_code=201)
def add_project(b: ProjectIn, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    p = m.Project(user_id=u.id, **b.model_dump())
    db.add(p)
    db.flush()
    audit(db, "project.create", user_id=u.id, entity="project", entity_id=p.id)
    return {"id": p.id, **b.model_dump()}


@router.delete("/projects/{pid}", status_code=204)
def delete_project(pid: int, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(m.Project, pid)
    if not p or p.user_id != u.id:
        raise HTTPException(404)
    db.delete(p)


# ---------- audit / tasks ----------
@router.get("/audit")
def audit_log(limit: int = 100, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(m.AuditLog).where(m.AuditLog.user_id == u.id).order_by(m.AuditLog.id.desc())
                      .limit(min(limit, 500)))
    return [{"id": a.id, "at": a.at, "actor": a.actor, "action": a.action, "entity": a.entity,
             "entity_id": a.entity_id, "detail": a.detail} for a in rows]


@router.get("/tasks")
def list_tasks(limit: int = 50, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(m.Task).where(m.Task.user_id == u.id).order_by(m.Task.id.desc()).limit(min(limit, 200)))
    return [{"id": t.id, "type": t.type, "status": t.status, "attempts": t.attempts,
             "last_error": t.last_error, "result": t.result, "created_at": t.created_at} for t in rows]


# ---------- export / delete my data ----------
USER_TABLES = [m.Resume, m.Skill, m.Project, m.Source, m.Match, m.Application, m.Conversation, m.Message,
               m.FollowUp, m.Interview, m.Offer, m.Rejection, m.OptOut]


def _row(r):
    return {c.name: (v.isoformat() if isinstance(v := getattr(r, c.name), datetime) else v)
            for c in r.__table__.columns}


@router.get("/account/export")
def export_account(u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    out = {"user": {"id": u.id, "email": u.email}, "profile": profile_dict(u.profile)}
    out["profile"] = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in out["profile"].items()}
    for T in USER_TABLES:
        out[T.__tablename__] = [_row(r) for r in db.scalars(select(T).where(T.user_id == u.id))]
    audit(db, "account.export", user_id=u.id)
    return out


class Confirm(BaseModel):
    password: str


@router.post("/account/delete")
def delete_account(c: Confirm, u: m.User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(c.password, u.password_hash):
        raise HTTPException(403, "Password incorrect")
    uid = u.id
    audit(db, "account.delete", user_id=uid, entity="user", entity_id=uid)
    db.execute(delete(m.Task).where(m.Task.user_id == uid))
    db.execute(delete(m.AgentExecution).where(m.AgentExecution.user_id == uid))
    db.delete(u)  # cascades to every user-owned table
    return {"deleted": True}
