"""Organisation discovery from permitted public APIs and the ATLAS catalogue.

Adapters take an injectable JSON client so tests never touch the network, and every record carries `live`: True only when the
client really fetched it. Fixtures are never labelled live. Apollo is a proprietary service and is not used here.
Sources (documented public APIs): OpenAlex (published research by topic -> institutions/authors), ROR (institution website),
GitHub REST (open-source projects with beginner-friendly issues). Response shapes follow the public documentation; none has been
exercised live from this environment (outbound network is blocked here)."""
from __future__ import annotations

import time
from datetime import datetime
from typing import Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..dedup import upsert_company
from ..discovery.query import parse_instruction
from ..http import check_host_public
from .contacts import add_contact
from .util import fact, host, utcnow

ALLOWED = {"api.openalex.org", "api.ror.org", "api.github.com"}
UA = "ATLAS-student-research/1.0 (personal, non-commercial; contact: the account owner)"


class JsonClient(Protocol):
    live: bool
    def get_json(self, url: str, params: dict | None = None) -> dict: ...


class HttpJsonClient:
    """Real client: allow-listed API hosts only, SSRF-checked, throttled, no redirects, small timeout."""
    live = True

    def __init__(self, gap: float = 1.0, github_token: str = ""):
        self._last, self.gap, self.token = 0.0, gap, github_token

    def get_json(self, url: str, params: dict | None = None) -> dict:
        h = host(url)
        if h not in ALLOWED:
            raise ValueError(f"host not allowed: {h}")
        check_host_public(url)
        wait = self.gap - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        headers = {"User-Agent": UA, "Accept": "application/json"}
        if self.token and h == "api.github.com":
            headers["Authorization"] = f"Bearer {self.token}"
        r = httpx.get(url, params=params, headers=headers, timeout=15, follow_redirects=False)
        self._last = time.monotonic()
        r.raise_for_status()
        return r.json()


class Found(dict):
    """name, website, kind, facts{}, contacts[], via{adapter,url}"""


def openalex(client: JsonClient, topic: str, limit: int = 25) -> list[Found]:
    d = client.get_json("https://api.openalex.org/works", {"search": topic, "per-page": limit, "sort": "publication_date:desc"})
    out: dict[str, Found] = {}
    for w in d.get("results", []):
        title, wid = (w.get("title") or "").strip(), w.get("doi") or w.get("id") or ""
        auths = w.get("authorships") or []
        for i, a in enumerate(auths):
            for inst in a.get("institutions") or []:
                nm = (inst.get("display_name") or "").strip()
                if not nm or not title:
                    continue
                f = out.setdefault(nm, Found(name=nm, website="", ror=inst.get("ror", ""), country=inst.get("country_code", ""),
                                             kind="lab" if inst.get("type") in ("education", "facility", "government", "nonprofit") else "organisation",
                                             works=[], contacts=[], via={"adapter": "openalex", "url": "https://api.openalex.org/works?search=" + topic}))
                if len(f["works"]) < 3 and wid not in [x["url"] for x in f["works"]]:
                    f["works"].append({"title": title, "url": wid})
                if i == len(auths) - 1 and a.get("author", {}).get("id") and len(auths) > 1:
                    f["contacts"].append({"name": a["author"].get("display_name", ""), "role": f"last author of: {title}"[:190],
                                          "channel_url": a["author"]["id"], "source_url": wid, "quote": title})
    return list(out.values())


def ror_website(client: JsonClient, ror_id: str) -> str:
    if not ror_id:
        return ""
    rid = ror_id.rstrip("/").rsplit("/", 1)[-1]
    d = client.get_json(f"https://api.ror.org/v2/organizations/{rid}")
    for link in d.get("links") or []:
        if link.get("type") == "website" and link.get("value", "").startswith("http"):
            return link["value"]
    return ""


def github_projects(client: JsonClient, topic: str, limit: int = 15) -> list[Found]:
    d = client.get_json("https://api.github.com/search/repositories",
                        {"q": f"{topic} good-first-issues:>1 archived:false", "sort": "updated", "per_page": limit})
    out = []
    for r in d.get("items", []):
        lic = (r.get("license") or {}).get("spdx_id") or ""
        out.append(Found(name=r["full_name"], website=r.get("homepage") or "", kind="open_source", works=[], contacts=[],
                         repo={"url": r["html_url"], "description": r.get("description") or "", "license": lic, "topics": r.get("topics", []),
                               "pushed_at": r.get("pushed_at", ""), "stars": r.get("stargazers_count", 0), "owner": (r.get("owner") or {}).get("login", "")},
                         via={"adapter": "github", "url": r["html_url"]}))
    return out


def save_found(db: Session, user_id: int, campaign_id: int | None, found: list[Found], *, live: bool) -> list[m.OutreachOrg]:
    saved = []
    for f in found:
        homepage = f.get("website") or ""
        c = upsert_company(db, f["name"], homepage)
        org = db.scalar(select(m.OutreachOrg).where(m.OutreachOrg.user_id == user_id, m.OutreachOrg.company_id == c.id))
        if org is None:
            org = m.OutreachOrg(user_id=user_id, campaign_id=campaign_id, company_id=c.id, kind=f["kind"], facts={}, relevance={}, discovered_via=[])
            db.add(org)
            db.flush()
        facts = dict(org.facts or {})
        at = utcnow()
        via = f["via"]
        for i, w in enumerate(f.get("works", [])):
            facts[f"work_{i}"] = fact(w["title"], "verified", w["url"], w["title"], live, at)
        if f.get("repo"):
            r = f["repo"]
            facts["repo"] = fact(r["url"], "verified", r["url"], r["description"], live, at)
            facts["licence"] = fact(r["license"] or "unknown", "verified" if r["license"] else "assumption", r["url"], r["license"], live, at)
            facts["last_push"] = fact(r["pushed_at"], "verified", r["url"], r["pushed_at"], live, at)
            facts["topics"] = fact(r["topics"], "verified", r["url"], ", ".join(r["topics"]), live, at)
            add_contact(db, user_id, org, name=f"{r['owner']} maintainers", role="maintainers (contribution via issue tracker)",
                        channel_type="issue_tracker", channel_url=r["url"] + "/issues", source_url=r["url"], quote=r["description"],
                        verification="verified_public")
        for ct in f.get("contacts", []):
            add_contact(db, user_id, org, name=ct["name"], role=ct["role"], channel_type="profile", channel_url=ct["channel_url"],
                        source_url=ct["source_url"], quote=ct["quote"], verification="verified_public")
        if homepage:
            facts["website"] = fact(homepage, "verified", via["url"], homepage, live, at)
        else:
            facts["website"] = fact("", "assumption")
        org.facts = facts
        org.discovered_via = [*(org.discovered_via or []), {**via, "live": live, "retrieved_at": at.isoformat()}]
        org.last_checked = at
        saved.append(org)
    db.flush()
    return saved


def catalogue_orgs(db: Session, user_id: int, campaign_id: int | None, limit: int = 30) -> list[m.OutreachOrg]:
    """Companies ATLAS already researched with a public internship signal become 'advertised' organisations."""
    out = []
    for c in db.scalars(select(m.Company).where(m.Company.researched_at.is_not(None)).limit(limit)):
        org = db.scalar(select(m.OutreachOrg).where(m.OutreachOrg.user_id == user_id, m.OutreachOrg.company_id == c.id))
        if org is None:
            org = m.OutreachOrg(user_id=user_id, campaign_id=campaign_id, company_id=c.id, kind="advertised", facts={}, relevance={},
                                discovered_via=[{"adapter": "catalogue", "url": c.website or "", "live": False, "retrieved_at": utcnow().isoformat()}],
                                last_checked=c.researched_at, status="researched")
            db.add(org)
            out.append(org)
    db.flush()
    return out


def run_discovery(db: Session, user_id: int, campaign: m.OutreachCampaign, client: JsonClient, *, adapters=("openalex", "github")) -> dict:
    spec = parse_instruction(campaign.goal)
    campaign.spec = spec
    topic = " ".join(spec["keywords"][:4]) or campaign.goal
    stats = {"topic": topic, "live": client.live, "found": 0, "errors": {}}
    found: list[Found] = []
    for name, fn in (("openalex", openalex), ("github", github_projects)):
        if name not in adapters:
            continue
        try:
            found += fn(client, topic)
        except Exception as e:   # one source failing must not hide the others, and must be visible
            stats["errors"][name] = f"{type(e).__name__}: {str(e)[:160]}"
    for f in found:
        if f.get("ror") and not f.get("website"):
            try:
                f["website"] = ror_website(client, f["ror"])
            except Exception as e:
                stats["errors"].setdefault("ror", f"{type(e).__name__}: {str(e)[:160]}")
    orgs = save_found(db, user_id, campaign.id, found, live=client.live)
    stats["found"] = len(orgs)
    return stats
