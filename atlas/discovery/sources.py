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
from urllib.parse import urljoin, urlparse

import feedparser
from bs4 import BeautifulSoup

from ..http import FetchError
from ..sources.render import needs_javascript
from ..config import settings
from ..http import Fetcher
from .signals import INTERN_RE, INTEREST_RE, RESEARCH_RE, classify_category, is_internship, remote_mode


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
    evidence_url: str = ""          # page whose snapshot backs this record, when it is not source_url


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


MAX_PAGE_TEXT = 12000


def _main_text(markup: str) -> str:
    """Visible text of a page without its menus, so a sidebar link cannot be read as a requirement."""
    soup = BeautifulSoup(markup or "", "html.parser")
    for t in soup(["script", "style", "noscript", "nav", "header", "footer", "form", "aside"]):
        t.decompose()
    return _text(str(soup.find("main") or soup.body or soup))[:MAX_PAGE_TEXT]


def _site(url: str) -> str:
    from .topic import _base_domain
    return _base_domain(urlparse(url).hostname or "")


def _follow(jobs: list[RawJob], page_url: str, f: Fetcher, limit: int) -> None:
    """Read the official page behind each internship link, so the record holds the posting's own text, dates and requirements rather than
    a bare link. Same official domain only, at most `limit` pages; a page that cannot be read leaves the record as a link, never a guess."""
    for j in [j for j in jobs if not j.description and j.url != page_url and _site(j.url) == _site(page_url)][:limit]:
        if re.search(r"\.(pdf|docx?|xlsx?|zip|jpe?g|png)$", urlparse(j.url).path, re.I):
            f.note(j.url, "unrenderable", "linked document (not a web page); not read")
            continue
        try:
            r = f.get(j.url, defer_record=True)
        except FetchError:
            continue                                   # already recorded by the fetcher
        ctype = r.headers.get("content-type", "")
        text = _main_text(r.text) if "html" in ctype or not ctype else ""
        if len(text) < 80 or needs_javascript(r.text, False):
            f.record_ok(j.url, r, "", "no readable posting text on the linked page")
            continue
        f.record_ok(j.url, r, r.text, "posting page read")
        j.description, j.evidence_url = text, j.url


def career_page(cfg: dict, f: Fetcher) -> list[RawJob]:
    """Read an official page (see _career_page) and keep its body as evidence only if it produced a record: storing every unused page
    daily grew the published database by 5 MB a day."""
    url = cfg["url"]
    r = f.get(url, defer_record=True)
    out = _career_page(cfg, f, r.text)
    f.record_ok(url, r, r.text if out else "", "" if out else "no student opportunity found on the page; body not kept")
    _follow(out, url, f, int(cfg.get("follow", 0)))
    return out


def _career_page(cfg: dict, f: Fetcher, page_html: str) -> list[RawJob]:
    """Official careers/labs page: structured JobPosting data first, then intern-looking links.
    No guessing: a page without an explicit internship posting yields at most one honest 'interest'/'research'
    lead (or a speculative lead only if the user flagged the organisation as relevant)."""
    page_url = cfg["url"]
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
    if cfg.get("programme"):      # a registered official programme page: the page itself is the posting (title from the registry, text from the page)
        text = _main_text(page_html)
        if INTERN_RE.search(text):
            out.append(RawJob(cfg["programme"], page_url, page_url, text, "", page_url, None, "confirmed"))
    if not jobs_ld or not out:
        seen = {j.url for j in out}
        for a in soup.find_all("a", href=True):
            if a.find_parent(["nav", "header", "footer"]):
                continue                               # site menus repeat on every page; they are not postings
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
