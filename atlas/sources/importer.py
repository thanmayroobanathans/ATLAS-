"""Import a page the USER saved (or copied) as a snapshot. No network access. Never marked live.

A posting is recognised only from explicit structure: schema.org JobPosting JSON-LD, or an <h1>/<title> that itself names an
internship. Anything else returns no posting: ATLAS does not turn arbitrary pages into opportunities."""
from __future__ import annotations

from bs4 import BeautifulSoup

from ..discovery.signals import classify_category, is_internship
from ..discovery.sources import RawJob, _dt, _jsonld_jobs, _text
from .render import needs_javascript


def detect(html: str, url: str) -> tuple[list[RawJob], str]:
    """-> (postings, reason). reason is '' when a posting was found, otherwise why none was."""
    soup = BeautifulSoup(html or "", "html.parser")
    ld = _jsonld_jobs(soup)
    if needs_javascript(html, bool(ld)):
        return [], "unrenderable: the saved page has no job content (it is produced by JavaScript)"
    out = []
    for d in ld:
        title = d.get("title", "")
        if not is_internship(title, str(d.get("employmentType", ""))):
            continue
        loc = d.get("jobLocation")
        loc = (loc[0] if isinstance(loc, list) and loc else loc) or {}
        addr = loc.get("address", {}) if isinstance(loc, dict) else {}
        place = ", ".join(x for x in (addr.get("addressLocality"), addr.get("addressCountry") if isinstance(addr.get("addressCountry"), str) else "") if x) if isinstance(addr, dict) else ""
        if d.get("jobLocationType") == "TELECOMMUTE":
            place = (place + " (Remote)").strip()
        out.append(RawJob(title, d.get("url") or url, url, _text(d.get("description", "")), place, d.get("url") or url,
                          _dt(d.get("datePosted")), classify_category(title, "")))
    if out:
        return out, ""
    h1 = soup.find("h1")
    title = (h1.get_text(" ", strip=True) if h1 else "") or (soup.title.get_text(" ", strip=True) if soup.title else "")
    if title and is_internship(title):
        for t in soup(["script", "style", "noscript", "nav", "header", "footer"]):
            t.decompose()
        body = soup.find("main") or soup.body or soup
        return [RawJob(title[:300], url, url, _text(str(body)), "", url, None, classify_category(title, ""))], ""
    return [], "no_posting_detected: no JobPosting data and no internship-titled heading"
