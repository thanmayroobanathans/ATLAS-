"""Database schema. One module on purpose: the entities are tightly related and small.

Design notes (see docs/DECISIONS.md):
- Companies and opportunities are global (shared), matches/applications are per user.
- Dedup is enforced by DB unique constraints, not only by application code.
- Every opportunity keeps source + source_url + first/last seen timestamps (provenance).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint, Index, TypeDecorator, text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

J = JSON().with_variant(JSONB, "postgresql")


def now() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """timestamptz on PostgreSQL (unchanged). SQLite stores no zone, so values come back naive; every stored value is UTC, so re-attach it."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc) if value is not None else None

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def ts(**kw):
    return mapped_column(UTCDateTime(), **kw)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = ts(default=now)
    profile: Mapped["Profile"] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")


class Profile(Base):
    __tablename__ = "profiles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    university: Mapped[str] = mapped_column(String(200), default="")
    degree: Mapped[str] = mapped_column(String(200), default="")
    academic_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    semester: Mapped[str] = mapped_column(String(50), default="")
    country: Mapped[str] = mapped_column(String(100), default="")
    achievements: Mapped[list] = mapped_column(J, default=list)
    tech_skills: Mapped[list] = mapped_column(J, default=list)
    nontech_skills: Mapped[list] = mapped_column(J, default=list)
    certifications: Mapped[list] = mapped_column(J, default=list)
    research_interests: Mapped[list] = mapped_column(J, default=list)
    career_goals: Mapped[list] = mapped_column(J, default=list)
    preferred_industries: Mapped[list] = mapped_column(J, default=list)
    preferred_locations: Mapped[list] = mapped_column(J, default=list)
    work_modes: Mapped[list] = mapped_column(J, default=list)  # remote/onsite/hybrid
    graduation_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    citizenship: Mapped[str] = mapped_column(String(100), default="")          # never assumed from location
    work_authorisation: Mapped[list] = mapped_column(J, default=list)          # countries the student may legally work in
    cgpa: Mapped[float | None] = mapped_column(Float, nullable=True)
    cgpa_scale: Mapped[float | None] = mapped_column(Float, nullable=True)      # e.g. 10 or 4; needed to compare with a posting's minimum
    experience_years: Mapped[float | None] = mapped_column(Float, nullable=True)  # professional experience; None = not stated
    available_from: Mapped[datetime | None] = ts(nullable=True)
    available_to: Mapped[datetime | None] = ts(nullable=True)
    duration_weeks_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_weeks_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    github_url: Mapped[str] = mapped_column(String(300), default="")
    linkedin_url: Mapped[str] = mapped_column(String(300), default="")
    portfolio_url: Mapped[str] = mapped_column(String(300), default="")
    email_settings: Mapped[dict] = mapped_column(J, default=dict)  # SMTP/IMAP; password stored encrypted
    updated_at: Mapped[datetime] = ts(default=now, onupdate=now)
    user: Mapped[User] = relationship(back_populates="profile")


class Resume(Base):
    __tablename__ = "resumes"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(200))
    industries: Mapped[list] = mapped_column(J, default=list)
    text: Mapped[str] = mapped_column(Text, default="")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = ts(default=now)
    __table_args__ = (UniqueConstraint("user_id", "label"),)


class Skill(Base):
    __tablename__ = "skills"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20), default="technical")
    level: Mapped[str] = mapped_column(String(20), default="")
    __table_args__ = (UniqueConstraint("user_id", "name"),)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(String(500), default="")
    skills: Mapped[list] = mapped_column(J, default=list)


class Source(Base):
    """A configured discovery source (e.g. a Greenhouse board token, an RSS feed, a careers page)."""
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    config: Mapped[dict] = mapped_column(J, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_at: Mapped[datetime | None] = ts(nullable=True)
    last_status: Mapped[str] = mapped_column(String(500), default="")
    __table_args__ = (UniqueConstraint("user_id", "kind", "name"),)


class Company(Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(300))
    norm_name: Mapped[str] = mapped_column(String(300), index=True)
    domain: Mapped[str | None] = mapped_column(String(300), unique=True, nullable=True)
    website: Mapped[str] = mapped_column(String(500), default="")
    industry: Mapped[str] = mapped_column(String(200), default="")
    location: Mapped[str] = mapped_column(String(300), default="")
    size: Mapped[str] = mapped_column(String(100), default="")
    careers_url: Mapped[str] = mapped_column(String(500), default="")
    # research = {"verified": {field: {"value":..,"source_url":..,"fetched_at":..}}, "assumptions": {...}}
    research: Mapped[dict] = mapped_column(J, default=dict)
    researched_at: Mapped[datetime | None] = ts(nullable=True)
    created_at: Mapped[datetime] = ts(default=now)
    opportunities: Mapped[list["Opportunity"]] = relationship(back_populates="company")
    # name-only companies (no domain) are unique by normalised name
    __table_args__ = (Index("uq_company_name_nodomain", "norm_name", unique=True,
                            postgresql_where="domain IS NULL", sqlite_where=text("domain IS NULL")),)


class Contact(Base):
    __tablename__ = "contacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(320))
    source_url: Mapped[str] = mapped_column(String(500))  # where it was publicly listed
    created_at: Mapped[datetime] = ts(default=now)
    __table_args__ = (UniqueConstraint("company_id", "email"),)


class Opportunity(Base):
    __tablename__ = "opportunities"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="")
    location: Mapped[str] = mapped_column(String(300), default="")
    remote_mode: Mapped[str] = mapped_column(String(20), default="")
    url: Mapped[str] = mapped_column(String(1000))
    apply_url: Mapped[str] = mapped_column(String(1000), default="")
    source: Mapped[str] = mapped_column(String(50))       # module name
    source_url: Mapped[str] = mapped_column(String(1000))  # page/API it was read from
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    # confirmed | speculative | interest | research
    category: Mapped[str] = mapped_column(String(20), default="confirmed", index=True)
    posted_at: Mapped[datetime | None] = ts(nullable=True)
    first_seen_at: Mapped[datetime] = ts(default=now)
    last_seen_at: Mapped[datetime] = ts(default=now)
    requirements: Mapped[dict] = mapped_column(J, default=dict)
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("opportunity_snapshots.id", ondelete="SET NULL"), nullable=True)
    company: Mapped[Company] = relationship(back_populates="opportunities")


class Match(Base):
    __tablename__ = "matches"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    score: Mapped[float] = mapped_column(Float, default=0)
    qualified: Mapped[bool] = mapped_column(Boolean, default=False)
    breakdown: Mapped[dict] = mapped_column(J, default=dict)
    strengths: Mapped[list] = mapped_column(J, default=list)
    gaps: Mapped[list] = mapped_column(J, default=list)
    classification: Mapped[str] = mapped_column(String(20), default="")        # eligible|potentially_eligible|ineligible|unverified|speculative
    queue: Mapped[str] = mapped_column(String(30), default="", index=True)
    pipeline: Mapped[str] = mapped_column(String(20), default="")              # winter_2026_27 | summer_2027 | unscheduled
    priority_score: Mapped[float] = mapped_column(Float, default=0)            # 0 when ineligible; capped when unverified/speculative
    inputs_hash: Mapped[str] = mapped_column(String(64), default="")           # hash of every input -> detects stale matches
    computed_at: Mapped[datetime] = ts(default=now)
    __table_args__ = (UniqueConstraint("user_id", "opportunity_id"),)


class Application(Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"))
    resume_id: Mapped[int | None] = mapped_column(ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True)
    # discovered|researching|shortlisted|preparing|ready_to_apply|applied|interview|rejected|accepted|withdrawn
    status: Mapped[str] = mapped_column(String(20), default="discovered", index=True)
    priority_score: Mapped[float] = mapped_column(Float, default=0)
    eligibility: Mapped[str] = mapped_column(String(20), default="")
    deadline: Mapped[datetime | None] = ts(nullable=True)
    application_url: Mapped[str] = mapped_column(String(1000), default="")
    cover_letter_status: Mapped[str] = mapped_column(String(20), default="none")   # none | drafted | approved
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    follow_up_at: Mapped[datetime | None] = ts(nullable=True)
    cover_letter: Mapped[str] = mapped_column(Text, default="")
    answers: Mapped[dict] = mapped_column(J, default=dict)
    channel: Mapped[str] = mapped_column(String(20), default="")      # email | web_form
    channel_target: Mapped[str] = mapped_column(String(1000), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    readiness: Mapped[dict] = mapped_column(J, default=dict, server_default="{}")   # M7: checklist items (atlas.readiness)
    created_at: Mapped[datetime] = ts(default=now)
    approved_at: Mapped[datetime | None] = ts(nullable=True)
    submitted_at: Mapped[datetime | None] = ts(nullable=True)
    __table_args__ = (UniqueConstraint("user_id", "opportunity_id"),)  # no duplicate applications


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), nullable=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="SET NULL"), nullable=True)
    subject: Mapped[str] = mapped_column(String(500), default="")
    last_message_at: Mapped[datetime | None] = ts(nullable=True)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    direction: Mapped[str] = mapped_column(String(10))  # out | in
    from_addr: Mapped[str] = mapped_column(String(320), default="")
    to_addr: Mapped[str] = mapped_column(String(320), default="")
    subject: Mapped[str] = mapped_column(String(500), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    message_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    in_reply_to: Mapped[str] = mapped_column(String(500), default="")
    # draft | pending_approval | approved | sent | failed | received
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    # interview | rejection | info_request | positive | auto_reply | other
    classification: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[datetime] = ts(default=now)
    sent_at: Mapped[datetime | None] = ts(nullable=True)
    received_at: Mapped[datetime | None] = ts(nullable=True)
    approved_at: Mapped[datetime | None] = ts(nullable=True)
    __table_args__ = (UniqueConstraint("user_id", "message_id"),)


class FollowUp(Base):
    __tablename__ = "follow_ups"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), nullable=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), nullable=True)
    due_at: Mapped[datetime] = ts()
    reason: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | done | dismissed
    draft: Mapped[str] = mapped_column(Text, default="")


class Interview(Base):
    __tablename__ = "interviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    scheduled_at: Mapped[datetime | None] = ts(nullable=True)
    format: Mapped[str] = mapped_column(String(50), default="")
    prep: Mapped[dict] = mapped_column(J, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="scheduled")


class Offer(Base):
    __tablename__ = "offers"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), unique=True)
    details: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime] = ts(default=now)


class Rejection(Base):
    __tablename__ = "rejections"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), unique=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime] = ts(default=now)


class OptOut(Base):
    """Suppression list: never email these addresses/domains."""
    __tablename__ = "opt_outs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    value: Mapped[str] = mapped_column(String(320))  # email or domain
    __table_args__ = (UniqueConstraint("user_id", "value"),)


class Task(Base):
    """Durable work queue. Survives restarts; stale 'running' tasks are re-queued on boot."""
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    type: Mapped[str] = mapped_column(String(50))
    payload: Mapped[dict] = mapped_column(J, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|running|done|failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[dict] = mapped_column(J, default=dict)
    run_after: Mapped[datetime] = ts(default=now)
    heartbeat_at: Mapped[datetime | None] = ts(nullable=True)
    created_at: Mapped[datetime] = ts(default=now)
    finished_at: Mapped[datetime | None] = ts(nullable=True)


class AgentExecution(Base):
    __tablename__ = "agent_executions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    agent: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="running")
    input: Mapped[dict] = mapped_column(J, default=dict)
    output: Mapped[dict] = mapped_column(J, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = ts(default=now)
    finished_at: Mapped[datetime | None] = ts(nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = ts(default=now, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)  # no FK: survives user deletion
    actor: Mapped[str] = mapped_column(String(50))  # user | agent:<name> | system
    action: Mapped[str] = mapped_column(String(100))
    entity: Mapped[str] = mapped_column(String(50), default="")
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[dict] = mapped_column(J, default=dict)


class CompanyPage(Base):
    """Snapshot of one public page as fetched. Evidence is derived from snapshots, so a company
    profile can be rebuilt offline from these rows (deterministic extractors)."""
    __tablename__ = "company_pages"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(1000))
    final_url: Mapped[str] = mapped_column(String(1000), default="")
    kind: Mapped[str] = mapped_column(String(20), default="")     # home|about|careers|internships|products|research|news|contact|team
    official: Mapped[bool] = mapped_column(Boolean, default=True)  # host belongs to the company's own domain
    content_hash: Mapped[str] = mapped_column(String(64))          # sha256 of html, or "error:<kind>"
    html: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(String(500), default="")
    fetched_at: Mapped[datetime] = ts(default=now)
    __table_args__ = (UniqueConstraint("company_id", "url", "content_hash"),)


class CompanyEvidence(Base):
    """One claim about a company, tied to the exact page snapshot it came from. Conflicting claims
    are kept as separate rows; nothing is overwritten."""
    __tablename__ = "company_evidence"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("company_pages.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(40), index=True)
    value: Mapped[Any] = mapped_column(J)
    value_hash: Mapped[str] = mapped_column(String(40))
    source_url: Mapped[str] = mapped_column(String(1000))
    retrieved_at: Mapped[datetime] = ts()                          # when the page snapshot was fetched
    status: Mapped[str] = mapped_column(String(20))                # verified | partially_verified | assumed
    confidence: Mapped[str] = mapped_column(String(10))            # high | medium | low
    method: Mapped[str] = mapped_column(String(30))                # jsonld | meta | heading_list | mailto | keyword_score | ...
    excerpt: Mapped[str] = mapped_column(Text, default="")         # the text the claim was read from
    __table_args__ = (UniqueConstraint("page_id", "field", "value_hash"),)


class OpportunityRequirement(Base):
    """One extracted requirement of one posting, with its provenance. Absence of a kind means 'unknown'."""
    __tablename__ = "opportunity_requirements"
    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    level: Mapped[str] = mapped_column(String(10))                 # mandatory | preferred | inferred
    value: Mapped[Any] = mapped_column(J)
    value_hash: Mapped[str] = mapped_column(String(40))
    source_url: Mapped[str] = mapped_column(String(1000))
    excerpt: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[str] = mapped_column(String(10))            # high | medium | low
    status: Mapped[str] = mapped_column(String(20))                # verified | partially_verified | assumed
    method: Mapped[str] = mapped_column(String(30), default="")
    extractor_version: Mapped[int] = mapped_column(Integer, default=1)
    extracted_at: Mapped[datetime] = ts(default=now)
    source_tier: Mapped[str] = mapped_column(String(1), default="")             # A official org | B official university/programme | C reputable 3rd party | D unverified
    claim_check: Mapped[str] = mapped_column(String(20), default="unchecked")   # supported | not_found | no_snapshot | structured_field | unchecked
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("opportunity_snapshots.id", ondelete="SET NULL"), nullable=True)
    __table_args__ = (UniqueConstraint("opportunity_id", "kind", "level", "value_hash"),)


class OpportunitySnapshot(Base):
    """The page/API body a posting was read from. Never overwritten: a changed body is a new row (new content_hash)."""
    __tablename__ = "opportunity_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(1000), index=True)
    final_url: Mapped[str] = mapped_column(String(1000), default="")
    fetched_at: Mapped[datetime] = ts(default=now)
    content_hash: Mapped[str] = mapped_column(String(64))
    content_type: Mapped[str] = mapped_column(String(100), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    retrieval: Mapped[str] = mapped_column(String(20), default="fetcher")   # fetcher | imported | fixture
    is_live: Mapped[bool] = mapped_column(Boolean, default=False)           # True only for ATLAS's own fetch of a public host
    __table_args__ = (UniqueConstraint("url", "content_hash"),)


class FetchAttempt(Base):
    """Every retrieval attempt, successful or not. Failures are evidence too: they are recorded, never silently dropped."""
    __tablename__ = "fetch_attempts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"), nullable=True)
    url: Mapped[str] = mapped_column(String(1000))
    host: Mapped[str] = mapped_column(String(300), default="", index=True)
    outcome: Mapped[str] = mapped_column(String(20), index=True)    # ok | robots | blocked | http | network | ssrf | toolarge | unrenderable | empty
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[str] = mapped_column(Text, default="")
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("opportunity_snapshots.id", ondelete="SET NULL"), nullable=True)
    is_live: Mapped[bool] = mapped_column(Boolean, default=False)
    attempted_at: Mapped[datetime] = ts(default=now)


class Contribution(Base):
    """A contribution the student plans or has made: a pull request, an issue, a proposal, a research note. Recorded by the student; ATLAS never claims one."""
    __tablename__ = "contributions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    organisation: Mapped[str] = mapped_column(String(300), default="")
    kind: Mapped[str] = mapped_column(String(20), default="pull_request")    # pull_request | issue | proposal | research_note | other
    status: Mapped[str] = mapped_column(String(20), default="planned")       # planned | in_progress | submitted | merged | closed
    url: Mapped[str] = mapped_column(String(1000), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = ts(default=now)
    updated_at: Mapped[datetime] = ts(default=now, onupdate=now)


# ---------------------------------------------------------------- Outreach intelligence (migration 0007)
class OutreachCampaign(Base):
    __tablename__ = "outreach_campaigns"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    goal: Mapped[str] = mapped_column(Text, default="")            # the user's own words, e.g. "AI research internship"
    spec: Mapped[dict] = mapped_column(J, default=dict)            # parsed criteria actually used for discovery
    created_at: Mapped[datetime] = ts(default=now)


class OutreachOrg(Base):
    """An organisation the user is considering approaching. Facts live in `facts` as {field: {value, status: verified|assumption, source_url, quote, retrieved_at, live}}."""
    __tablename__ = "outreach_orgs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("outreach_campaigns.id", ondelete="SET NULL"), nullable=True, index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="organisation")   # advertised | lab | startup | small_tech | open_source | organisation
    status: Mapped[str] = mapped_column(String(20), default="discovered")   # discovered | researched | dismissed
    facts: Mapped[dict] = mapped_column(J, default=dict)
    relevance: Mapped[dict] = mapped_column(J, default=dict)
    discovered_via: Mapped[list] = mapped_column(J, default=list)           # [{adapter, url, live, retrieved_at}]
    last_checked: Mapped[datetime | None] = ts(nullable=True)
    created_at: Mapped[datetime] = ts(default=now)
    company: Mapped["Company"] = relationship()
    __table_args__ = (UniqueConstraint("user_id", "company_id"),)


class OutreachContact(Base):
    """A publicly listed professional contact channel. `email` is set ONLY when an official or author-published page lists it."""
    __tablename__ = "outreach_contacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("outreach_orgs.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(200), default="")
    role_kind: Mapped[str] = mapped_column(String(30), default="")          # founder | research_lead | lab_head | engineering_manager | recruiter | programme_coordinator | general
    email: Mapped[str] = mapped_column(String(320), default="")
    channel_type: Mapped[str] = mapped_column(String(20), default="none")   # email | form | profile | issue_tracker | none
    channel_url: Mapped[str] = mapped_column(String(1000), default="")
    source_url: Mapped[str] = mapped_column(String(1000), default="")
    quote: Mapped[str] = mapped_column(Text, default="")
    verification: Mapped[str] = mapped_column(String(20), default="unverified")   # verified_public | unverified
    checked_at: Mapped[datetime] = ts(default=now)
    suppressed: Mapped[bool] = mapped_column(Boolean, default=False)
    dedupe_key: Mapped[str] = mapped_column(String(400))
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key"),)


class OutreachHypothesis(Base):
    __tablename__ = "outreach_hypotheses"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("outreach_orgs.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))               # open_source_contribution | research_collaboration | unadvertised_enquiry
    statement: Mapped[str] = mapped_column(Text)
    org_evidence: Mapped[list] = mapped_column(J, default=list)     # [{quote, source_url}]
    user_evidence: Mapped[list] = mapped_column(J, default=list)    # [{project_id, title, evidence_level, url}]
    strength: Mapped[str] = mapped_column(String(10), default="weak")   # supported | weak
    created_at: Mapped[datetime] = ts(default=now)
    __table_args__ = (UniqueConstraint("user_id", "org_id", "kind"),)


class OutreachDraft(Base):
    __tablename__ = "outreach_drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("outreach_campaigns.id", ondelete="SET NULL"), nullable=True, index=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("outreach_orgs.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("outreach_contacts.id", ondelete="CASCADE"), index=True)
    hypothesis_id: Mapped[int | None] = mapped_column(ForeignKey("outreach_hypotheses.id", ondelete="SET NULL"), nullable=True)
    channel: Mapped[str] = mapped_column(String(10), default="manual")        # email | manual (copy to a form or profile)
    to_addr: Mapped[str] = mapped_column(String(320), default="")
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[list] = mapped_column(J, default=list)                   # [{sentence, basis, source_url|project}]
    follow_up_of: Mapped[int | None] = mapped_column(ForeignKey("outreach_drafts.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)   # draft | approved | sent | failed | rejected
    approved_at: Mapped[datetime | None] = ts(nullable=True)
    approved_hash: Mapped[str] = mapped_column(String(64), default="")        # sha256(to|subject|body) at approval time
    gmail_draft_id: Mapped[str] = mapped_column(String(200), default="")
    gmail_message_id: Mapped[str] = mapped_column(String(200), default="")
    gmail_thread_id: Mapped[str] = mapped_column(String(200), default="")
    sent_at: Mapped[datetime | None] = ts(nullable=True)
    send_error: Mapped[str] = mapped_column(Text, default="")
    reply_state: Mapped[str] = mapped_column(String(20), default="none")      # none | replied | positive | declined | no_reply_needed
    outcome: Mapped[str] = mapped_column(String(30), default="")              # referral | interview | collaboration | opportunity_created
    reply_note: Mapped[str] = mapped_column(Text, default="")
    replied_at: Mapped[datetime | None] = ts(nullable=True)
    created_at: Mapped[datetime] = ts(default=now)
    updated_at: Mapped[datetime] = ts(default=now, onupdate=now)


class OutreachSuppression(Base):
    __tablename__ = "outreach_suppressions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))               # email | domain
    value: Mapped[str] = mapped_column(String(320))
    reason: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = ts(default=now)
    __table_args__ = (UniqueConstraint("user_id", "kind", "value"),)


class OutreachSettings(Base):
    __tablename__ = "outreach_settings"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    daily_cap: Mapped[int] = mapped_column(Integer, default=10)
    per_org_cap: Mapped[int] = mapped_column(Integer, default=2)
    min_gap_seconds: Mapped[int] = mapped_column(Integer, default=120)
    kill_switch: Mapped[bool] = mapped_column(Boolean, default=False)
    sender_name: Mapped[str] = mapped_column(String(200), default="")
    optout_line: Mapped[str] = mapped_column(Text, default="If you would rather not hear from me, just say so and I will not write again.")
    gmail: Mapped[dict] = mapped_column(J, default=dict)       # {client_id, client_secret_enc, refresh_token_enc, email, scopes, connected_at}
