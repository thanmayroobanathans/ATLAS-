"""Independent discovery modules. Each takes (config, fetcher) and returns a list of RawJob.

Only postings with an explicit internship-type signal are returned: ATLAS never invents or infers vacancies.
The greenhouse/lever/ashby parsers follow those vendors' public job-board JSON formats as documented;
they are exercised in tests against a local fixture server, NOT (yet) against the live services.
"""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urljoin

import feedparser
from bs4 import BeautifulSoup

from ..http import FetchError
from ..sources.render import needs_javascript
from ..config import settings
from ..http import Fetcher
from .signals import INTEREST_RE, RESEARCH_RE, classify_category, is_internship, remote_mode


@dataclass
class RawJob:
    title: str
    url: str
    source_url: str
    description: str = ""
    location: str = ""
    apply_url: str = ""
    posted_at: datetime | None = None
    category: str = "confirmed"


_BLOCKS = ["p", "div", "li", "ul", "ol", "br", "tr", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6"]


def _text(markup: str) -> str:
    """HTML -> text that KEEPS line structure (one block per line, bullets as '- ').

    Requirement sections ('Requirements' vs 'Nice to have') are only recognisable if headings and list items stay on their own lines."""
    soup = BeautifulSoup(html.unescape(markup or ""), "html.parser")
    for li in soup.find_all("li"):
        li.insert(0, "- ")
    for t in soup.find_all(_BLOCKS):
        t.insert_before("\n")
        t.insert_after("\n")
    lines = (re.sub(r"[ \t\u00a0]+", " ", ln).strip() for ln in soup.get_text("").split("\n"))
    return "\n".join(ln for ln in lines if ln)


def _dt(v) -> datetime | None:
    if not v:
        return None
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, tz=timezone.utc)
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def _keep(title: str, *extra: str) -> bool:
    return is_internship(title, *extra)


def _board(f: Fetcher, url: str):
    """Fetch a whole company board (can be several MB), return (response, parsed json). The snapshot is stored later, trimmed."""
    r = f.get(url, max_bytes=settings.max_board_bytes, defer_record=True)
    try:
        return r, r.json()
    except ValueError as e:
        f.note(url, "http", f"response was not JSON: {e}")
        raise FetchError("http", f"{url} did not return JSON") from e


def _store_used(f: Fetcher, url: str, r, kept: list[dict], total: int, wrap: str | None) -> None:
    """Snapshot = only the postings that were kept (vendor JSON, unchanged) plus how many the board held, so evidence stays small and exact."""
    body = json.dumps({wrap: kept, "board_total": total} if wrap else kept, ensure_ascii=False)
    f.record_ok(url, r, body, f"{total} postings on the board; {len(kept)} internship-titled kept")


def greenhouse(cfg: dict, f: Fetcher) -> list[RawJob]:
    base = cfg.get("api_base", "https://boards-api.greenhouse.io").rstrip("/")
    url = f"{base}/v1/boards/{cfg['board']}/jobs?content=true"
    out, kept = [], []
    r, data = _board(f, url)
    jobs = data.get("jobs", [])
    for j in jobs:
        title, desc = j.get("title", ""), _text(j.get("content", ""))
        if _keep(title):
            kept.append(j)
            loc = (j.get("location") or {}).get("name", "")
            out.append(RawJob(title, j.get("absolute_url", ""), url, desc, loc, j.get("absolute_url", ""),
                              _dt(j.get("updated_at")), classify_category(title, desc)))
    _store_used(f, url, r, kept, len(jobs), "jobs")
    return out


def lever(cfg: dict, f: Fetcher) -> list[RawJob]:
    base = cfg.get("api_base", "https://api.lever.co").rstrip("/")
    url = f"{base}/v0/postings/{cfg['company']}?mode=json"
    out, kept = [], []
    r, postings = _board(f, url)
    for j in postings:
        cats = j.get("categories") or {}
        title = j.get("text", "")
        if _keep(title, cats.get("commitment", "")):
            kept.append(j)
            desc = j.get("descriptionPlain") or _text(j.get("description", ""))
            out.append(RawJob(title, j.get("hostedUrl", ""), url, desc, cats.get("location", ""),
                              j.get("applyUrl", ""), _dt(j.get("createdAt")), classify_category(title, desc)))
    _store_used(f, url, r, kept, len(postings), "postings")
    return out


def ashby(cfg: dict, f: Fetcher) -> list[RawJob]:
    base = cfg.get("api_base", "https://api.ashbyhq.com").rstrip("/")
    url = f"{base}/posting-api/job-board/{cfg['board']}"
    out, kept = [], []
    r, data = _board(f, url)
    jobs = data.get("jobs", [])
    for j in jobs:
        title = j.get("title", "")
        if _keep(title, j.get("employmentType", "")):
            kept.append(j)
            desc = j.get("descriptionPlain") or _text(j.get("descriptionHtml", ""))
            loc = ("Remote" if j.get("isRemote") else "") if not j.get("location") else j["location"]
            out.append(RawJob(title, j.get("jobUrl", ""), url, desc, loc, j.get("applyUrl", ""),
                              _dt(j.get("publishedAt")), classify_category(title, desc)))
    _store_used(f, url, r, kept, len(jobs), "jobs")
    return out


def rss(cfg: dict, f: Fetcher) -> list[RawJob]:
    url = cfg["url"]
    feed = feedparser.parse(f.get(url).content)
    out = []
    for e in feed.entries:
        title, desc = e.get("title", ""), _text(e.get("summary", ""))
        if _keep(title) and e.get("link"):
            posted = datetime(*e.published_parsed[:6], tzinfo=timezone.utc) if e.get("published_parsed") else None
            out.append(RawJob(title, e["link"], url, desc, "", e["link"], posted, classify_category(title, desc)))
    return out


def _jsonld_jobs(soup: BeautifulSoup) -> list[dict]:
    found = []
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(s.string or "")
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            d = stack.pop()
            if isinstance(d, dict):
                if d.get("@type") == "JobPosting":
                    found.append(d)
                stack.extend(v for v in d.values() if isinstance(v, (dict, list)))
            elif isinstance(d, list):
                stack.extend(d)
    return found


def career_page(cfg: dict, f: Fetcher) -> list[RawJob]:
    """Official careers/labs page: structured JobPosting data first, then intern-looking links.
    No guessing: a page without an explicit internship posting yields at most one honest 'interest'/'research'
    lead (or a speculative lead only if the user flagged the organisation as relevant)."""
    page_url = cfg["url"]
    page_html = f.get(page_url).text
    soup = BeautifulSoup(page_html, "html.parser")
    out: list[RawJob] = []
    jobs_ld = list(_jsonld_jobs(soup))
    if needs_javascript(page_html, bool(jobs_ld)):
        f.note(page_url, "unrenderable", "page content is produced by JavaScript; ATLAS does not execute scripts, so nothing was read")
        return []
    for d in jobs_ld:
        title = d.get("title", "")
        if not _keep(title, str(d.get("employmentType", ""))):
            continue
        loc = d.get("jobLocation")
        loc = (loc[0] if isinstance(loc, list) and loc else loc) or {}
        addr = loc.get("address", {}) if isinstance(loc, dict) else {}
        place = ", ".join(x for x in (addr.get("addressLocality"), addr.get("addressCountry") if isinstance(addr.get("addressCountry"), str) else "") if x) if isinstance(addr, dict) else ""
        if d.get("jobLocationType") == "TELECOMMUTE":
            place = (place + " (Remote)").strip()
        out.append(RawJob(title, d.get("url") or page_url, page_url, _text(d.get("description", "")), place,
                          d.get("url") or page_url, _dt(d.get("datePosted")), classify_category(title, "")))
    if not out:
        seen = set()
        for a in soup.find_all("a", href=True):
            label = a.get_text(" ", strip=True)
            if label and _keep(label) and len(label) < 200:
                link = urljoin(page_url, a["href"])
                if link not in seen:
                    seen.add(link)
                    out.append(RawJob(label, link, page_url, "", "", link, None, classify_category(label, "")))
    if not out:
        body = soup.get_text(" ", strip=True)
        if INTEREST_RE.search(body) and is_internship(body):
            out.append(RawJob("General expression of interest (no specific vacancy)", page_url, page_url,
                              "The organisation's page invites open applications mentioning internships/students. "
                              "No specific vacancy was found.", "", page_url, None, "interest"))
        elif cfg.get("research_group") and RESEARCH_RE.search(body):
            out.append(RawJob("Research collaboration / prospective student enquiry", page_url, page_url,
                              "Research group page. No advertised internship was verified; this is an invitation "
                              "to enquire, not a vacancy.", "", page_url, None, "research"))
        elif cfg.get("speculative"):
            out.append(RawJob("Speculative approach (no public internship listed)", page_url, page_url,
                              "No internship is advertised. You flagged this organisation as relevant; "
                              "approaching it is speculative, not a vacancy.", "", page_url, None, "speculative"))
    return out


SOURCES = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "rss": rss, "career_page": career_page}
REQUIRED = {"greenhouse": ["board"], "lever": ["company"], "ashby": ["board"], "rss": ["url"], "career_page": ["url"]}
