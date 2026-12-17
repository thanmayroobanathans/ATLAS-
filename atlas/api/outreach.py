"""Outreach Intelligence API (/api/outreach/*). Everything is scoped to the signed-in user.
Nothing is sent except by POST /drafts/{id}/send, which requires a per-message approval bound to the exact text and passes guard.send_blockers."""
from __future__ import annotations

import jwt
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..audit import audit
from ..config import settings as app_settings
from ..db import get_db
from ..http import Fetcher
from ..intel.pipeline import research_company
from ..outreach import contacts as C
from ..outreach import discovery as D
from ..outreach import gmail as G
from ..outreach import guard as GU
from ..outreach import hypotheses as H
from ..outreach.compose import CannotDraft, compose
from ..outreach.util import host, utcnow, valid_email
from ..security import encrypt
from .deps import current_user

router = APIRouter(prefix="/outreach")


# ---- injectable seams (tests override these; production uses the real thing) ----
def get_json_client() -> D.JsonClient:
    return D.HttpJsonClient()


def get_fetcher() -> Fetcher:
    return Fetcher()


def get_gmail_transport():
    return None


def _own(db: Session, model, id_: int, user: m.User):
    row = db.get(model, id_)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Not found")
    return row


def _org_out(db: Session, o: m.OutreachOrg, full: bool = False) -> dict:
    out = {"id": o.id, "name": o.company.name, "website": o.company.website, "kind": o.kind, "status": o.status, "campaign_id": o.campaign_id,
           "last_checked": o.last_checked, "live_sources": [v for v in o.discovered_via if v.get("live")] != [], "discovered_via": o.discovered_via,
           "contacts": db.scalar(select(func.count(m.OutreachContact.id)).where(m.OutreachContact.org_id == o.id)),
           "verified_contacts": db.scalar(select(func.count(m.OutreachContact.id)).where(m.OutreachContact.org_id == o.id, m.OutreachContact.verification == "verified_public")),
           "hypothesis": next(({"id": h.id, "strength": h.strength, "kind": h.kind} for h in db.scalars(select(m.OutreachHypothesis).where(m.OutreachHypothesis.org_id == o.id))), None)}
    if full:
        out["facts"] = o.facts
        out["contacts_list"] = [_contact_out(c) for c in db.scalars(select(m.OutreachContact).where(m.OutreachContact.org_id == o.id).order_by(m.OutreachContact.id))]
        out["hypotheses"] = [_hyp_out(h) for h in db.scalars(select(m.OutreachHypothesis).where(m.OutreachHypothesis.org_id == o.id))]
        out["drafts"] = [_draft_out(d) for d in db.scalars(select(m.OutreachDraft).where(m.OutreachDraft.org_id == o.id).order_by(m.OutreachDraft.id))]
    return out


def _contact_out(c: m.OutreachContact) -> dict:
    return {k: getattr(c, k) for k in ("id", "org_id", "name", "role", "role_kind", "email", "channel_type", "channel_url", "source_url", "quote",
                                       "verification", "checked_at", "suppressed")}


def _hyp_out(h: m.OutreachHypothesis) -> dict:
    return {k: getattr(h, k) for k in ("id", "org_id", "kind", "statement", "org_evidence", "user_evidence", "strength", "created_at")}


def _draft_out(d: m.OutreachDraft) -> dict:
    return {k: getattr(d, k) for k in ("id", "campaign_id", "org_id", "contact_id", "hypothesis_id", "channel", "to_addr", "subject", "body", "evidence",
                                       "follow_up_of", "status", "approved_at", "gmail_draft_id", "gmail_message_id", "gmail_thread_id", "sent_at", "send_error",
                                       "reply_state", "outcome", "reply_note", "replied_at", "created_at")}


# ---------------------------------------------------------------- settings, metrics
class SettingsIn(BaseModel):
    daily_cap: int | None = Field(None, ge=1, le=25)       # hard ceiling: this tool is not for volume
    per_org_cap: int | None = Field(None, ge=1, le=3)
    min_gap_seconds: int | None = Field(None, ge=30, le=3600)
    kill_switch: bool | None = None
    sender_name: str | None = Field(None, max_length=200)
    optout_line: str | None = Field(None, min_length=10, max_length=500)


def _settings_out(s: m.OutreachSettings) -> dict:
    g = s.gmail or {}
    return {"daily_cap": s.daily_cap, "per_org_cap": s.per_org_cap, "min_gap_seconds": s.min_gap_seconds, "kill_switch": s.kill_switch,
            "sender_name": s.sender_name, "optout_line": s.optout_line,
            "gmail": {"client_configured": bool(g.get("client_id") and g.get("client_secret_enc")), "connected": bool(g.get("refresh_token_enc")),
                      "email": g.get("email", ""), "scopes": g.get("scopes", []), "can_read_replies": G.SCOPE_READ in g.get("scopes", []),
                      "connected_at": g.get("connected_at", "")}}


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    return _settings_out(GU.get_settings(db, user.id))


@router.put("/settings")
def put_settings(body: SettingsIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    s = GU.get_settings(db, user.id)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(s, k, v)
    audit(db, "outreach.settings", user_id=user.id, actor="user", entity="outreach_settings", entity_id=user.id, **body.model_dump(exclude_none=True))
    db.commit()
    return _settings_out(s)


@router.get("/metrics")
def metrics(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    uid = user.id
    cnt = lambda q: db.scalar(q) or 0  # noqa: E731
    D_ = m.OutreachDraft
    by_outcome = {o: cnt(select(func.count(D_.id)).where(D_.user_id == uid, D_.outcome == o)) for o in ("referral", "interview", "collaboration", "opportunity_created")}
    return {
        "orgs_researched": cnt(select(func.count(m.OutreachOrg.id)).where(m.OutreachOrg.user_id == uid, m.OutreachOrg.status == "researched")),
        "orgs_discovered": cnt(select(func.count(m.OutreachOrg.id)).where(m.OutreachOrg.user_id == uid)),
        "contacts_verified": cnt(select(func.count(m.OutreachContact.id)).where(m.OutreachContact.user_id == uid, m.OutreachContact.verification == "verified_public")),
        "drafts": cnt(select(func.count(D_.id)).where(D_.user_id == uid)),
        "approved": cnt(select(func.count(D_.id)).where(D_.user_id == uid, D_.approved_at.is_not(None))),
        "sent": cnt(select(func.count(D_.id)).where(D_.user_id == uid, D_.status == "sent")),
        "replies": cnt(select(func.count(D_.id)).where(D_.user_id == uid, D_.reply_state.in_(("replied", "positive", "declined")))),
        "positive_replies": cnt(select(func.count(D_.id)).where(D_.user_id == uid, D_.reply_state == "positive")),
        "referrals": by_outcome["referral"], "interview_invitations": by_outcome["interview"], "collaborations": by_outcome["collaboration"],
        "opportunities_created": by_outcome["opportunity_created"],
        "note": "A sent email is not a result. Only the last four counts are outcomes, and only you record them.",
    }


# ---------------------------------------------------------------- campaigns and discovery
class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    goal: str = Field(min_length=3, max_length=500)


@router.post("/campaigns")
def create_campaign(body: CampaignIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    c = m.OutreachCampaign(user_id=user.id, name=body.name.strip(), goal=body.goal.strip(), spec={})
    db.add(c)
    db.commit()
    return {"id": c.id, "name": c.name, "goal": c.goal}


@router.get("/campaigns")
def campaigns(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    rows = db.scalars(select(m.OutreachCampaign).where(m.OutreachCampaign.user_id == user.id).order_by(m.OutreachCampaign.id.desc())).all()
    return [{"id": c.id, "name": c.name, "goal": c.goal, "spec": c.spec, "created_at": c.created_at,
             "orgs": db.scalar(select(func.count(m.OutreachOrg.id)).where(m.OutreachOrg.campaign_id == c.id)),
             "drafts": db.scalar(select(func.count(m.OutreachDraft.id)).where(m.OutreachDraft.campaign_id == c.id)),
             "sent": db.scalar(select(func.count(m.OutreachDraft.id)).where(m.OutreachDraft.campaign_id == c.id, m.OutreachDraft.status == "sent"))} for c in rows]


class DiscoverIn(BaseModel):
    adapters: list[str] = ["openalex", "github"]
    include_catalogue: bool = True


@router.post("/campaigns/{cid}/discover")
def discover(cid: int, body: DiscoverIn, db: Session = Depends(get_db), user: m.User = Depends(current_user),
             client: D.JsonClient = Depends(get_json_client)):
    camp = _own(db, m.OutreachCampaign, cid, user)
    stats = D.run_discovery(db, user.id, camp, client, adapters=tuple(body.adapters))
    stats["catalogue_added"] = len(D.catalogue_orgs(db, user.id, camp.id)) if body.include_catalogue else 0
    audit(db, "outreach.discover", user_id=user.id, actor="user", entity="outreach_campaign", entity_id=cid, **{k: v for k, v in stats.items() if k != "errors"}, errors=list(stats["errors"]))
    db.commit()
    stats["note"] = ("Results came from live public APIs." if stats["live"] else "Results came from a non-live client and are NOT live data.")
    if stats["errors"] and not stats["found"]:
        stats["note"] = "No source could be reached. Nothing was invented; see errors."
    return stats


@router.get("/orgs")
def orgs(campaign_id: int | None = None, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    q = select(m.OutreachOrg).where(m.OutreachOrg.user_id == user.id, m.OutreachOrg.status != "dismissed").order_by(m.OutreachOrg.id.desc())
    if campaign_id:
        q = q.where(m.OutreachOrg.campaign_id == campaign_id)
    return [_org_out(db, o) for o in db.scalars(q)]


@router.get("/orgs/{oid}")
def org_detail(oid: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    return _org_out(db, _own(db, m.OutreachOrg, oid, user), full=True)


@router.post("/orgs/{oid}/dismiss")
def dismiss(oid: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    _own(db, m.OutreachOrg, oid, user).status = "dismissed"
    db.commit()
    return {"ok": True}


@router.post("/orgs/{oid}/research")
def research(oid: int, db: Session = Depends(get_db), user: m.User = Depends(current_user), fetcher: Fetcher = Depends(get_fetcher)):
    o = _own(db, m.OutreachOrg, oid, user)
    if not o.company.website:
        raise HTTPException(409, "This organisation has no known website, so there is nothing official to read. Add the website first.")
    stats = research_company(db, o.company, fetcher, user_id=user.id)
    new = C.sync_from_research(db, user.id, o)
    if stats["pages_ok"]:
        o.status = "researched"
        o.last_checked = utcnow()
    audit(db, "outreach.research", user_id=user.id, actor="user", entity="outreach_org", entity_id=oid, pages_ok=stats["pages_ok"], pages_failed=stats["pages_failed"], contacts_new=new)
    db.commit()
    return {**stats, "outreach_contacts_new": new}


class WebsiteIn(BaseModel):
    website: str = Field(min_length=4, max_length=500)


@router.put("/orgs/{oid}/website")
def set_website(oid: int, body: WebsiteIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    from ..dedup import domain_of
    o = _own(db, m.OutreachOrg, oid, user)
    if not body.website.startswith(("http://", "https://")):
        raise HTTPException(422, "Website must start with http:// or https://")
    dom = domain_of(body.website)
    clash = db.scalar(select(m.Company.id).where(m.Company.domain == dom, m.Company.id != o.company_id))
    if clash:
        raise HTTPException(409, "Another organisation already uses that domain.")
    o.company.website, o.company.domain = body.website, dom
    f = dict(o.facts or {})
    f["website"] = {"value": body.website, "status": "assumption", "source_url": "", "quote": "entered by you", "live": False, "retrieved_at": utcnow().isoformat()}
    o.facts = f
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- contacts
class ContactIn(BaseModel):
    name: str = ""
    role: str = ""
    email: str = ""
    channel_url: str = ""
    source_url: str = Field(min_length=8)
    quote: str = Field(min_length=3, max_length=500)


@router.post("/orgs/{oid}/contacts")
def add_contact(oid: int, body: ContactIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Record a contact YOU found on a public page. It stays 'unverified' (and cannot be emailed) until /verify re-reads that page."""
    o = _own(db, m.OutreachOrg, oid, user)
    if body.email and not valid_email(body.email):
        raise HTTPException(422, "That is not a valid email address.")
    c, created = C.add_contact(db, user.id, o, name=body.name, role=body.role, email=body.email, channel_type="form" if body.channel_url and not body.email else "none",
                               channel_url=body.channel_url, source_url=body.source_url, quote=body.quote, verification="unverified")
    db.commit()
    return {**_contact_out(c), "created": created}


@router.post("/contacts/{cid}/verify")
def verify_contact(cid: int, db: Session = Depends(get_db), user: m.User = Depends(current_user), fetcher: Fetcher = Depends(get_fetcher)):
    c = _own(db, m.OutreachContact, cid, user)
    o = db.get(m.OutreachOrg, c.org_id)
    if not c.email:
        raise HTTPException(409, "Only email contacts need verifying.")
    try:
        r = fetcher.get(c.source_url)
    except Exception as e:
        raise HTTPException(502, f"Could not read the source page: {str(e)[:200]}")
    from ..intel.extract import is_official
    final = str(r.request.url)
    ok_page = c.email.lower() in r.text.lower()
    official = is_official(final, o.company.domain or "")
    if ok_page and official:
        c.verification, c.checked_at = "verified_public", utcnow()
    audit(db, "outreach.verify", user_id=user.id, actor="user", entity="outreach_contact", entity_id=cid, listed=ok_page, official=official)
    db.commit()
    return {"verified": ok_page and official, "address_found_on_page": ok_page, "page_is_official_domain": official,
            "reason": "" if ok_page and official else ("The address is not on that page." if not ok_page else "That page is not on the organisation's own domain.")}


# ---------------------------------------------------------------- hypotheses and drafts
@router.post("/orgs/{oid}/hypothesis")
def hypothesis(oid: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    h = H.build(db, user.id, _own(db, m.OutreachOrg, oid, user))
    db.commit()
    return _hyp_out(h)


class DraftIn(BaseModel):
    contact_id: int
    hypothesis_id: int


@router.post("/drafts")
def create_draft(body: DraftIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    c = _own(db, m.OutreachContact, body.contact_id, user)
    h = _own(db, m.OutreachHypothesis, body.hypothesis_id, user)
    if c.org_id != h.org_id:
        raise HTTPException(422, "Contact and hypothesis belong to different organisations.")
    o = db.get(m.OutreachOrg, c.org_id)
    try:
        out = compose(db, user, o, c, h, GU.get_settings(db, user.id))
    except CannotDraft as e:
        raise HTTPException(409, str(e))
    d = m.OutreachDraft(user_id=user.id, campaign_id=o.campaign_id, org_id=o.id, contact_id=c.id, hypothesis_id=h.id, **out)
    db.add(d)
    audit(db, "outreach.draft", user_id=user.id, actor="user", entity="outreach_org", entity_id=o.id)
    db.commit()
    return _draft_out(d)


@router.get("/drafts")
def drafts(status: str | None = None, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    q = select(m.OutreachDraft).where(m.OutreachDraft.user_id == user.id).order_by(m.OutreachDraft.id.desc())
    if status:
        q = q.where(m.OutreachDraft.status == status)
    rows = db.scalars(q).all()
    names = {o.id: o.company.name for o in db.scalars(select(m.OutreachOrg).where(m.OutreachOrg.user_id == user.id))}
    return [{**_draft_out(d), "org_name": names.get(d.org_id, "")} for d in rows]


@router.get("/drafts/{did}")
def draft(did: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    d = _own(db, m.OutreachDraft, did, user)
    s = GU.get_settings(db, user.id)
    return {**_draft_out(d), "blockers": GU.send_blockers(db, d) if d.status in ("draft", "approved") else [], "org_name": db.get(m.OutreachOrg, d.org_id).company.name,
            "contact": _contact_out(db.get(m.OutreachContact, d.contact_id)), "settings": {"daily_cap": s.daily_cap}}


class DraftEdit(BaseModel):
    subject: str | None = Field(None, max_length=300)
    body: str | None = None


@router.patch("/drafts/{did}")
def edit_draft(did: int, body: DraftEdit, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    d = _own(db, m.OutreachDraft, did, user)
    if d.status in ("sent",):
        raise HTTPException(409, "A sent message cannot be edited.")
    if body.subject is not None:
        d.subject = body.subject
    if body.body is not None:
        d.body = body.body
    if d.status == "approved" and d.approved_hash != GU.content_hash(d.to_addr, d.subject, d.body):
        d.status, d.approved_at, d.approved_hash = "draft", None, ""     # editing revokes approval
    db.commit()
    return _draft_out(d)


class ApproveIn(BaseModel):
    confirm: bool = False


@router.post("/drafts/{did}/approve")
def approve(did: int, body: ApproveIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    d = _own(db, m.OutreachDraft, did, user)
    if not body.confirm:
        raise HTTPException(422, "Approval needs confirm=true after you have read the message.")
    if d.status not in ("draft", "approved"):
        raise HTTPException(409, f"A {d.status} message cannot be approved.")
    if not d.body.strip() or not d.subject.strip():
        raise HTTPException(422, "Subject and body are required.")
    d.status, d.approved_at, d.approved_hash = "approved", utcnow(), GU.content_hash(d.to_addr, d.subject, d.body)
    audit(db, "outreach.approve", user_id=user.id, actor="user", entity="outreach_draft", entity_id=did)
    db.commit()
    return {**_draft_out(d), "blockers": GU.send_blockers(db, d)}


@router.post("/drafts/{did}/reject")
def reject(did: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    d = _own(db, m.OutreachDraft, did, user)
    if d.status == "sent":
        raise HTTPException(409, "Already sent.")
    d.status, d.approved_at, d.approved_hash = "rejected", None, ""
    db.commit()
    return _draft_out(d)


# ---------------------------------------------------------------- Gmail
class GmailClientIn(BaseModel):
    client_id: str = Field(min_length=10, max_length=300)
    client_secret: str = Field(min_length=6, max_length=300)


@router.put("/gmail/client")
def gmail_client(body: GmailClientIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    s = GU.get_settings(db, user.id)
    s.gmail = {"client_id": body.client_id.strip(), "client_secret_enc": encrypt(body.client_secret.strip())}   # replaces any old connection
    db.commit()
    return _settings_out(s)["gmail"]


def _state(user_id: int) -> str:
    return jwt.encode({"uid": user_id, "purpose": "gmail", "exp": utcnow() + timedelta(minutes=10)}, app_settings.secret_key, algorithm="HS256")


@router.get("/gmail/authorize")
def gmail_authorize(redirect_uri: str, read_replies: bool = False, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    g = GU.get_settings(db, user.id).gmail or {}
    if not g.get("client_id"):
        raise HTTPException(409, "Save your Google OAuth client id and secret first.")
    if not (redirect_uri.startswith("https://") or redirect_uri.startswith("http://localhost") or redirect_uri.startswith("http://127.0.0.1")):
        raise HTTPException(422, "Redirect URI must be https, or http://localhost.")
    return {"url": G.auth_url(g["client_id"], redirect_uri, _state(user.id), read_replies)}


class CallbackIn(BaseModel):
    code: str
    state: str
    redirect_uri: str


@router.post("/gmail/callback")
def gmail_callback(body: CallbackIn, db: Session = Depends(get_db), user: m.User = Depends(current_user), transport=Depends(get_gmail_transport)):
    try:
        st = jwt.decode(body.state, app_settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(400, "The authorisation state is invalid or expired. Start again.")
    if st.get("uid") != user.id or st.get("purpose") != "gmail":
        raise HTTPException(400, "The authorisation state belongs to another account.")
    s = GU.get_settings(db, user.id)
    try:
        add = G.Gmail(s.gmail, transport).exchange_code(body.code, body.redirect_uri)
        s.gmail = {**s.gmail, **add}
        s.gmail["email"] = G.Gmail(s.gmail, transport).profile_email()
    except G.GmailError as e:
        raise HTTPException(502, str(e))
    audit(db, "outreach.gmail_connected", user_id=user.id, actor="user", entity="outreach_settings", entity_id=user.id, scopes=s.gmail.get("scopes"))
    db.commit()
    return _settings_out(s)["gmail"]


@router.delete("/gmail")
def gmail_disconnect(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    s = GU.get_settings(db, user.id)
    s.gmail = {k: v for k, v in (s.gmail or {}).items() if k in ("client_id", "client_secret_enc")}
    db.commit()
    return _settings_out(s)["gmail"]


def _gmail(db, user, transport) -> G.Gmail:
    g = GU.get_settings(db, user.id).gmail or {}
    if not g.get("refresh_token_enc"):
        raise HTTPException(409, "Gmail is not connected.")
    return G.Gmail(g, transport)


def _raw(d: m.OutreachDraft, sender: str, db: Session) -> str:
    headers = {}
    if d.follow_up_of:
        prev = db.get(m.OutreachDraft, d.follow_up_of)
        if prev and prev.gmail_message_id:
            headers = {}   # threading is done by threadId; header ids are not stored
    return G.mime_raw(sender, d.to_addr, d.subject, d.body, headers)


@router.post("/drafts/{did}/gmail-draft")
def make_gmail_draft(did: int, db: Session = Depends(get_db), user: m.User = Depends(current_user), transport=Depends(get_gmail_transport)):
    """Creates a DRAFT in the user's Gmail. Sends nothing."""
    d = _own(db, m.OutreachDraft, did, user)
    if d.channel != "email" or not d.to_addr:
        raise HTTPException(409, "Only drafts with a verified email recipient can go to Gmail.")
    c = db.get(m.OutreachContact, d.contact_id)
    if c.verification != "verified_public" or c.suppressed:
        raise HTTPException(409, "Recipient is not verified or is suppressed.")
    gm = _gmail(db, user, transport)
    try:
        d.gmail_draft_id = gm.create_draft(_raw(d, GU.get_settings(db, user.id).gmail.get("email", ""), db))
    except G.GmailError as e:
        raise HTTPException(502, str(e))
    audit(db, "outreach.gmail_draft", user_id=user.id, actor="user", entity="outreach_draft", entity_id=did)
    db.commit()
    return {"gmail_draft_id": d.gmail_draft_id}


@router.post("/drafts/{did}/send")
def send(did: int, db: Session = Depends(get_db), user: m.User = Depends(current_user), transport=Depends(get_gmail_transport)):
    d = _own(db, m.OutreachDraft, did, user)
    blockers = GU.send_blockers(db, d)
    if blockers:
        audit(db, "outreach.send_blocked", user_id=user.id, actor="user", entity="outreach_draft", entity_id=did, reasons=blockers)
        db.commit()
        raise HTTPException(409, {"sent": False, "blockers": blockers})
    gm = _gmail(db, user, transport)
    try:
        did_g = d.gmail_draft_id or gm.create_draft(_raw(d, gm.cfg.get("email", ""), db))
        res = gm.send_draft(did_g)
    except G.GmailError as e:
        d.status, d.send_error = "failed", str(e)
        audit(db, "outreach.send_failed", user_id=user.id, actor="user", entity="outreach_draft", entity_id=did, error=str(e)[:200])
        db.commit()
        raise HTTPException(502, {"sent": False, "blockers": [str(e)]})
    d.status, d.sent_at, d.gmail_draft_id = "sent", utcnow(), did_g
    d.gmail_message_id, d.gmail_thread_id = res["message_id"], res["thread_id"]
    audit(db, "outreach.sent", user_id=user.id, actor="user", entity="outreach_draft", entity_id=did, message_id=res["message_id"], to=d.to_addr)
    db.commit()
    return {"sent": True, **_draft_out(d)}


class MarkSent(BaseModel):
    note: str = Field(min_length=3, max_length=500)


@router.post("/drafts/{did}/mark-sent")
def mark_sent(did: int, body: MarkSent, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """For messages YOU sent yourself (a web form, a profile message). ATLAS did not send it; this only records that you did."""
    d = _own(db, m.OutreachDraft, did, user)
    if d.status == "sent":
        raise HTTPException(409, "Already recorded as sent.")
    d.status, d.sent_at, d.reply_note = "sent", utcnow(), "Sent manually by you: " + body.note
    db.commit()
    return _draft_out(d)


# ---------------------------------------------------------------- replies and follow-ups
class ReplyIn(BaseModel):
    state: str = Field(pattern="^(none|replied|positive|declined|no_reply_needed)$")
    outcome: str = Field("", pattern="^(|referral|interview|collaboration|opportunity_created)$")
    note: str = Field("", max_length=1000)


@router.post("/drafts/{did}/reply")
def reply(did: int, body: ReplyIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    d = _own(db, m.OutreachDraft, did, user)
    if d.status != "sent":
        raise HTTPException(409, "Only a sent message can have a reply recorded.")
    d.reply_state, d.outcome, d.reply_note = body.state, body.outcome, body.note
    d.replied_at = utcnow() if body.state != "none" else None
    if body.state == "declined":      # a decline is an opt-out for this address
        c = db.get(m.OutreachContact, d.contact_id)
        if c and c.email and not db.scalar(select(m.OutreachSuppression.id).where(m.OutreachSuppression.user_id == user.id, m.OutreachSuppression.value == c.email)):
            db.add(m.OutreachSuppression(user_id=user.id, kind="email", value=c.email, reason="declined"))
            c.suppressed = True
    db.commit()
    return _draft_out(d)


@router.post("/drafts/{did}/check-reply")
def check_reply(did: int, db: Session = Depends(get_db), user: m.User = Depends(current_user), transport=Depends(get_gmail_transport)):
    d = _own(db, m.OutreachDraft, did, user)
    g = GU.get_settings(db, user.id).gmail or {}
    if G.SCOPE_READ not in g.get("scopes", []):
        raise HTTPException(409, "Reply tracking needs the optional read-only Gmail permission. Reconnect Gmail with it enabled, or record replies by hand.")
    if d.status != "sent" or not d.gmail_thread_id:
        raise HTTPException(409, "No Gmail thread to check.")
    try:
        got = _gmail(db, user, transport).thread_has_reply(d.gmail_thread_id, g.get("email", ""))
    except G.GmailError as e:
        raise HTTPException(502, str(e))
    if got and d.reply_state == "none":
        d.reply_state, d.replied_at = "replied", utcnow()
        db.commit()
    return {"replied": got, "reply_state": d.reply_state}


@router.get("/follow-ups")
def follow_ups(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    cutoff = utcnow() - timedelta(days=GU.FOLLOW_UP_AFTER_DAYS)
    rows = db.scalars(select(m.OutreachDraft).where(m.OutreachDraft.user_id == user.id, m.OutreachDraft.status == "sent", m.OutreachDraft.reply_state == "none",
                                                    m.OutreachDraft.sent_at <= cutoff, m.OutreachDraft.follow_up_of.is_(None))).all()
    done = {x for x in db.scalars(select(m.OutreachDraft.follow_up_of).where(m.OutreachDraft.user_id == user.id, m.OutreachDraft.follow_up_of.is_not(None)))}
    return [{"draft_id": d.id, "org": db.get(m.OutreachOrg, d.org_id).company.name, "sent_at": d.sent_at, "days": (utcnow() - d.sent_at).days,
             "suggestion": "Optional: one short follow-up. Suggested only; nothing is sent automatically."} for d in rows if d.id not in done]


@router.post("/drafts/{did}/follow-up")
def make_follow_up(did: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    prev = _own(db, m.OutreachDraft, did, user)
    if prev.status != "sent" or prev.reply_state != "none":
        raise HTTPException(409, "Follow-ups are for sent messages that have had no reply.")
    if (utcnow() - prev.sent_at).days < GU.FOLLOW_UP_AFTER_DAYS:
        raise HTTPException(409, f"Wait {GU.FOLLOW_UP_AFTER_DAYS} days before a follow-up.")
    s = GU.get_settings(db, user.id)
    sender = s.sender_name or (user.profile.full_name if user.profile else "")
    body = (f"Hello,\n\nI wrote on {prev.sent_at:%d %B %Y} about {prev.subject.lower()}. I know you are busy, so this is a single short reminder, "
            f"and I will not write again unless you reply.\n\n{s.optout_line}\n\nThank you,\n{sender}")
    d = m.OutreachDraft(user_id=user.id, campaign_id=prev.campaign_id, org_id=prev.org_id, contact_id=prev.contact_id, hypothesis_id=prev.hypothesis_id,
                        channel=prev.channel, to_addr=prev.to_addr, subject="Re: " + prev.subject, body=body, follow_up_of=prev.id,
                        evidence=[{"sentence": "follow-up to your own sent message", "basis": "follow_up", "draft_id": prev.id}])
    db.add(d)
    db.commit()
    return _draft_out(d)


# ---------------------------------------------------------------- suppression
class SuppressIn(BaseModel):
    kind: str = Field(pattern="^(email|domain)$")
    value: str = Field(min_length=3, max_length=320)
    reason: str = Field("", max_length=300)


@router.get("/suppressions")
def suppressions(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    return [{"id": s.id, "kind": s.kind, "value": s.value, "reason": s.reason, "created_at": s.created_at}
            for s in db.scalars(select(m.OutreachSuppression).where(m.OutreachSuppression.user_id == user.id).order_by(m.OutreachSuppression.id.desc()))]


@router.post("/suppressions")
def add_suppression(body: SuppressIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    val = body.value.strip().lower().lstrip("@")
    if not db.scalar(select(m.OutreachSuppression.id).where(m.OutreachSuppression.user_id == user.id, m.OutreachSuppression.kind == body.kind, m.OutreachSuppression.value == val)):
        db.add(m.OutreachSuppression(user_id=user.id, kind=body.kind, value=val, reason=body.reason))
    n = 0
    for c in db.scalars(select(m.OutreachContact).where(m.OutreachContact.user_id == user.id, m.OutreachContact.email != "")):
        if (body.kind == "email" and c.email == val) or (body.kind == "domain" and c.email.endswith("@" + val)):
            c.suppressed = True
            for d in db.scalars(select(m.OutreachDraft).where(m.OutreachDraft.contact_id == c.id, m.OutreachDraft.status.in_(("draft", "approved")))):
                d.status, d.approved_at, d.approved_hash = "rejected", None, ""
            n += 1
    db.commit()
    return {"ok": True, "contacts_suppressed": n}


@router.delete("/suppressions/{sid}")
def remove_suppression(sid: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    s = _own(db, m.OutreachSuppression, sid, user)
    db.delete(s)
    db.commit()
    return {"ok": True}
