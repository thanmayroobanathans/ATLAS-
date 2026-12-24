"""Topic -> organisations -> their OFFICIAL careers/internship pages -> discovery sources.

A typed topic ("solar cell research internship") is searched in OpenAlex (published research; documented public API) to find the
institutions actually working on it. Each institution's official website comes from OpenAlex/ROR. ATLAS reads that homepage (robots.txt,
rate limits, every attempt recorded) and keeps only the links on the SAME official domain whose own text or address says careers /
internships / students / opportunities. Each becomes a career_page source, which the normal discovery run then reads and from which it
keeps only explicit internship postings. Nothing is guessed: no URL is invented, and an institution with no such link adds nothing.

The network seams (`make_client`, `make_fetcher`) are replaceable so tests never touch the internet. Not exercised live from the build
sandbox (no network there); the first run on a connected device is what shows it working."""
from __future__ import annotations

import logging
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..http import Fetcher, FetchError
from .query import NOISE, REGIONS, SEASONS
from ..outreach.discovery import HttpJsonClient, openalex, ror_website
from ..sources.recorder import DbRecorder

log = logging.getLogger("atlas.discovery.topic")
# "intern" must be the whole word: as a prefix it matched "International" and "Internal Complaints Committee", which used up both links per organisation
INTERN_WORD = r"(?<![a-z])intern(?:s|ships?|ship[-_ ]?\w*)?(?![a-z])"
CAREER_RE = re.compile(INTERN_WORD + r"|career|summer[-_ ]?(?:research|programme|program|fellow)|student[-_ ]?(?:project|opportunit|research)|research[-_ ]?trainee|opportunit|vacanc|recruit|fellowship|training|visiting|join[- ]us|work[- ]with[- ]us|jobs?\b", re.I)
NOT_CAREER_RE = re.compile(r"international|internal\b|admission|conference|workshop|alumni|complaint|grievance|tender|visiting (?:hours|faculty)|online[-_ ]?(?:mba|degree)|faculty training", re.I)
SKIP_RE = re.compile(r"\.(pdf|jpg|png|zip)$|mailto:|tel:|javascript:|#$|login|signin|privacy|cookie", re.I)


def make_client():
    return HttpJsonClient()


def make_fetcher():
    return Fetcher()


def _base_domain(host: str) -> str:
    parts = (host or "").lower().split(".")
    if len(parts) >= 3 and parts[-2] in ("ac", "co", "edu", "gov", "org", "com", "res", "nic") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])          # e.g. jncasr.ac.in, ox.ac.uk
    return ".".join(parts[-2:])


def career_links(html: str, page_url: str, limit: int = 2) -> list[tuple[str, str]]:
    """(label, absolute url) for links on the same official domain whose text or path says careers/internships. Order: best signal first."""
    soup = BeautifulSoup(html or "", "html.parser")
    site = _base_domain(urlparse(page_url).hostname or "")
    scored: dict[str, tuple[int, str]] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if SKIP_RE.search(href):
            continue
        url = urljoin(page_url, href).split("#")[0]
        pu = urlparse(url)
        if pu.scheme not in ("http", "https") or _base_domain(pu.hostname or "") != site:
            continue                                         # official domain only
        label = a.get_text(" ", strip=True)[:120]
        text_hit, path_hit = bool(CAREER_RE.search(label)), bool(CAREER_RE.search(pu.path))
        if not (text_hit or path_hit):
            continue
        intern_hit = bool(re.search(INTERN_WORD, f"{label} {pu.path}", re.I))
        if NOT_CAREER_RE.search(f"{label} {pu.path}") and not intern_hit:
            continue
        score = (3 if intern_hit else 0) + (2 if text_hit else 0) + (1 if path_hit else 0)
        if url not in scored or score > scored[url][0]:
            scored[url] = (score, label or pu.path)
    ranked = sorted(scored.items(), key=lambda kv: -kv[1][0])
    return [(lbl, url) for url, (_, lbl) in ranked[:limit]]


def expand(db: Session, user_id: int, spec: dict, max_orgs: int = 8, links_per_org: int = 2) -> dict:
    """Add career_page sources for organisations working on the topic. Idempotent. Returns what happened, including failures."""
    # search with the person's own topic words (minus filler, places and seasons), not only the recognised field words:
    # "perovskite solar cell" must not shrink to "solar"
    skip = NOISE | set(REGIONS) | set(SEASONS)
    words = [w for w in re.findall(r"[a-z][a-z+#.-]{1,}", (spec.get("raw") or "").lower()) if w not in skip]
    topic = " ".join(dict.fromkeys(words)) or " ".join(spec.get("keywords") or [])
    stats = {"topic": topic, "orgs_found": 0, "sources_added": 0, "no_website": 0, "no_careers_link": 0, "errors": []}
    if not topic.strip():
        stats["errors"].append("no topic words to search for")
        return stats
    client, fetcher = make_client(), make_fetcher()
    fetcher.recorder = DbRecorder(user_id)
    try:
        try:
            found = openalex(client, topic)
        except Exception as e:  # noqa: BLE001 - network/API trouble is reported, never hidden
            stats["errors"].append(f"openalex: {type(e).__name__}: {e}"[:300])
            return stats
        found.sort(key=lambda f: -len(f.get("works", [])))
        found = found[:max_orgs]
        stats["orgs_found"] = len(found)
        have = set(db.scalars(select(m.Source.name).where(m.Source.user_id == user_id)))
        db.commit()    # SQLite has one writer: nothing of ours may be pending while the recorder writes during a fetch
        for f in found:
            try:
                site = f.get("website") or ror_website(client, f.get("ror", ""))
            except Exception as e:  # noqa: BLE001
                stats["errors"].append(f"{f['name']}: ror: {type(e).__name__}: {e}"[:300])
                continue
            if not site:
                stats["no_website"] += 1
                continue
            try:
                home = fetcher.get(site, defer_record=True)
                fetcher.record_ok(site, home, "", "homepage read only to find careers links; body not kept")   # a navigation step, not evidence
            except FetchError as e:
                stats["errors"].append(f"{f['name']}: {e}"[:300])
                continue
            links = career_links(home.text, str(home.url), links_per_org)
            if not links:
                stats["no_careers_link"] += 1
                continue
            for label, url in links:
                name = f"Topic: {f['name']} - {label}"[:200]
                if name in have:
                    continue
                db.add(m.Source(user_id=user_id, kind="career_page", name=name,
                                config={"url": url, "company_name": f["name"], "website": site, "follow": 4, "found_via": f"openalex topic search: {topic}"}))
                have.add(name)
                stats["sources_added"] += 1
            db.commit()
    finally:
        fetcher.close()
    return stats


def retire_mislinked(db: Session, user_id: int) -> int:
    """Switch off (never delete) topic sources that were only added because 'intern' matched 'International'/'Internal'."""
    n = 0
    for src in db.scalars(select(m.Source).where(m.Source.user_id == user_id, m.Source.kind == "career_page", m.Source.enabled.is_(True),
                                                 m.Source.name.like("Topic: %"))):
        text = f"{src.name.split(' - ', 1)[-1]} {urlparse(src.config.get('url', '')).path}"
        hit = re.search(INTERN_WORD, text, re.I)
        if not hit and (NOT_CAREER_RE.search(text) or not CAREER_RE.search(text)):
            src.enabled = False
            src.last_status = "switched off: the link is not a careers or internship page (matched 'International'/'Internal' by mistake)"
            n += 1
    db.flush()
    return n
