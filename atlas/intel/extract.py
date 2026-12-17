"""Deterministic extractors: (url, html, context) -> evidence items. No network, no LLM, no randomness,
so a company profile can always be rebuilt from stored page snapshots.

Status vocabulary
  verified            explicitly stated on an official page of the organisation or in its structured data,
                      extracted without inference.
  partially_verified  explicitly present but heuristically parsed (heading + list), or found on a non-official page.
  assumed             inferred by ATLAS (keyword scoring). Never to be presented as fact.
"""
from __future__ import annotations

import ipaddress
import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from ..discovery.signals import EMAIL_RE, INTERN_RE
from .taxonomy import BUSINESS_MODELS, INDUSTRIES


@dataclass
class Item:
    field: str
    value: object
    status: str
    confidence: str
    method: str
    excerpt: str = ""


@dataclass
class Link:
    kind: str
    url: str
    text: str
    official: bool


@dataclass
class Ctx:
    domain: str          # company's registrable domain
    company_name: str
    kind: str            # page kind
    official: bool


# ---------- domains ----------
_TWO_LEVEL = {"co.uk", "ac.uk", "org.uk", "gov.uk", "co.in", "ac.in", "edu.in", "org.in", "gov.in", "nic.in", "com.au", "edu.au",
              "org.au", "gov.au", "co.za", "ac.za", "com.br", "co.jp", "ac.jp", "co.nz", "com.sg", "edu.sg", "com.cn", "edu.cn", "co.ke", "ac.ke"}


def registrable(host: str) -> str:
    host = (host or "").lower().strip(".")
    try:
        ipaddress.ip_address(host)
        return host            # IPs have no registrable domain
    except ValueError:
        pass
    parts = host.split(".")
    if len(parts) <= 2:
        return ".".join(parts)
    return ".".join(parts[-3:]) if ".".join(parts[-2:]) in _TWO_LEVEL else ".".join(parts[-2:])


def is_official(url: str, domain: str) -> bool:
    return bool(domain) and registrable(urlparse(url).hostname or "") == registrable(domain)


ATS_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "smartrecruiters.com", "recruitee.com",
             "bamboohr.com", "myworkdayjobs.com", "jobvite.com", "teamtailor.com", "personio.de", "personio.com", "icims.com")

# ---------- helpers ----------
def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html or "", "html.parser")


def visible_text(soup: BeautifulSoup) -> str:
    s = BeautifulSoup(str(soup), "html.parser")
    for t in s(["script", "style", "noscript", "template"]):
        t.decompose()
    return re.sub(r"\s+", " ", s.get_text(" ", strip=True))


def jsonld_nodes(soup: BeautifulSoup) -> list[dict]:
    out, stack = [], []
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            stack.append(json.loads(s.string or ""))
        except ValueError:
            continue
    while stack:
        d = stack.pop()
        if isinstance(d, list):
            stack.extend(d)
        elif isinstance(d, dict):
            out.append(d)
            stack.extend(v for v in d.values() if isinstance(v, (dict, list)))
    return out


def _types(n: dict) -> list[str]:
    t = n.get("@type", [])
    return [t] if isinstance(t, str) else [x for x in t if isinstance(x, str)]


def _is_org(n: dict) -> bool:
    return any(t.endswith(("Organization", "Corporation", "Business", "University", "School", "NGO")) or t in ("Store", "Hospital", "Library", "Museum")
               for t in _types(n))


def _clip(s: str, n: int = 500) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _st(ctx: Ctx, status: str) -> str:
    """Claims from non-official pages can never be better than partially verified."""
    return status if ctx.official or status != "verified" else "partially_verified"


# ---------- link classification ----------
LINK_KINDS = [
    ("careers", r"\b(careers?|jobs?|work with us|join (us|our team)|vacanc\w+|opportunities|hiring|recruit\w*)\b"),
    ("internships", r"\b(intern(ship)?s?|students?|graduates?|early careers?|apprentice\w*|trainee\w*|placements?|campus|fellowships?|summer (school|research)|co-?op)\b"),
    ("about", r"\b(about( us)?|who we are|our story|our mission|company)\b"),
    ("products", r"\b(products?|services|solutions|what we (do|offer)|offerings|capabilities)\b"),
    ("research", r"\b(research|projects|publications|our work|initiatives|science|labs?)\b"),
    ("news", r"\b(news|press|media|announcements?|newsroom|updates)\b"),
    ("contact", r"\b(contact( us)?|get in touch|reach us)\b"),
    ("team", r"\b(team|people|leadership|staff|faculty|members|departments?|divisions?)\b"),
]
PRIORITY = [k for k, _ in LINK_KINDS]
_SKIP_HREF = re.compile(r"^(mailto:|tel:|javascript:|#|data:)", re.I)
_SKIP_EXT = re.compile(r"\.(pdf|png|jpe?g|gif|svg|zip|docx?|xlsx?|pptx?|mp4|mp3)(\?|$)", re.I)


def classify_links(base_url: str, html: str, domain: str) -> list[Link]:
    soup, seen, out = soup_of(html), set(), []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if _SKIP_HREF.match(href):
            continue
        url = urljoin(base_url, href).split("#")[0]
        text = re.sub(r"\s+", " ", a.get_text(" ", strip=True))[:150]
        if not text or url in seen or not url.startswith("http") or _SKIP_EXT.search(url):
            continue
        label = f"{text} {urlparse(url).path.replace('-', ' ').replace('_', ' ')}"
        for kind, pat in LINK_KINDS:
            if re.search(pat, label, re.I):
                seen.add(url)
                out.append(Link(kind, url, text, is_official(url, domain)))
                break
    return out


def plan_pages(links: list[Link], max_pages: int, per_kind: int = 2) -> list[Link]:
    """Official links only, ordered by usefulness; at most per_kind pages of each kind."""
    chosen, count = [], {}
    for kind in PRIORITY:
        for l in links:
            if l.kind == kind and l.official and count.get(kind, 0) < per_kind:
                chosen.append(l)
                count[kind] = count.get(kind, 0) + 1
    return chosen[:max_pages]


# ---------- section parsing ----------
SECTIONS = {
    "departments": r"\b(our )?(teams?|departments?|divisions?|business units?|groups|functions)\b",
    "products_services": r"\b(products?|services|solutions|what we (do|offer|make)|offerings|capabilities)\b",
    "research_projects": r"\b(research|projects?|publications|case studies|our work|current work|initiatives)\b",
    "locations": r"\b(offices?|locations?|where we (are|work)|find us|visit us|campus(es)?|our sites?)\b",
    "announcements": r"\b(news|press|announcements?|latest|newsroom|updates)\b",
}
_H = re.compile(r"h[1-6]")


def _first_link(el, base: str) -> str:
    a = el.find("a", href=True) if hasattr(el, "find") else None
    if not a or _SKIP_HREF.match(a["href"]):
        return ""
    return urljoin(base, a["href"]).split("#")[0]


def _date_near(el) -> str:
    t = el.find("time") if hasattr(el, "find") else None
    return (t.get("datetime") or t.get_text(strip=True)) if t else ""


def _section_items(h, base: str) -> list[tuple[str, str, str]]:
    """Items under a heading: the lists/articles directly beneath it. Only if there are none are its sub-headings
    treated as items (e.g. one h3 per team). A page-level h1 never turns sub-sections into items."""
    level, direct, subs = int(h.name[1]), [], []
    for sib in h.find_next_siblings():
        if sib.name and _H.fullmatch(sib.name):
            if int(sib.name[1]) <= level or direct or level == 1:
                break
            subs.append((sib.get_text(" ", strip=True), _first_link(sib, base), ""))
            continue
        if not getattr(sib, "name", None) or subs:
            continue    # content after a sub-heading belongs to that sub-heading
        blocks = sib.find_all("li") or sib.find_all("article") or ([sib] if sib.name == "li" else [])
        for b in blocks:
            title_el = b.find(_H) or b
            direct.append((title_el.get_text(" ", strip=True), _first_link(b, base), _date_near(b)))
    cleaned, seen = [], set()
    for t, u, d in (direct or subs):
        t = _clip(t, 120)
        if 3 <= len(t) <= 120 and t.lower() not in seen:
            seen.add(t.lower())
            cleaned.append((t, u, d))
    return cleaned[:25]


# ---------- contacts ----------
HIRING_LOCAL = re.compile(r"^(careers?|jobs?|recruit\w*|hr|talent|people|internships?|campus|students?|graduates?|apply|hiring|work|join)", re.I)
GENERIC_LOCAL = re.compile(r"^(info|contact|hello|hi|office|enquir\w+|inquir\w+|admin|support|press|media|team|general|mail|reception)", re.I)
ROLE_CTX = re.compile(r"(recruit\w*|talent|human resources|\bhr\b|people (operations|partner|team)|university relations|campus|careers?|"
                      r"internship\w*|hiring|admissions|programme (manager|coordinator|lead)|student (affairs|programmes?))", re.I)
_BAD_EMAIL = re.compile(r"\.(png|jpe?g|gif|svg|webp|css|js)$|@(example\.|sentry|wixpress|domain\.)", re.I)
_NAME = re.compile(r"\b([A-Z][a-z]+(?:[ -][A-Z][a-z'-]+){1,2})\b")


def _contacts(soup: BeautifulSoup, url: str, ctx: Ctx) -> list[Item]:
    if not ctx.official:
        return []   # never harvest contacts from third-party pages
    found: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        if a["href"].lower().startswith("mailto:"):
            e = a["href"][7:].split("?")[0].strip().lower()
            if EMAIL_RE.fullmatch(e):
                found[e] = a
    text = visible_text(soup)
    for e in EMAIL_RE.findall(text):
        found.setdefault(e.lower(), None)
    items = []
    for email, a in sorted(found.items()):
        if _BAD_EMAIL.search(email):
            continue
        local = email.split("@")[0]
        name = role = ""
        if HIRING_LOCAL.match(local):
            kind = "hiring_channel"
        elif GENERIC_LOCAL.match(local):
            kind = "general_channel"
        else:  # personal address: only when the page itself ties it to a hiring-related role
            block = (a.find_parent(["li", "p", "tr", "div", "article"]) if a is not None else None)
            ctxt = visible_text(block) if block is not None else ""
            m = ROLE_CTX.search(ctxt)
            if not m:
                continue
            kind, role = "professional_contact", _clip(ctxt[max(0, m.start() - 20): m.end() + 40], 80)
            n = _NAME.search(ctxt)
            name = n.group(1) if n else ""
        items.append(Item("contact", {"email": email, "kind": kind, "name": name, "role": role}, "verified", "high",
                          "mailto" if a is not None else "email_text", f"{email} listed on {url}"))
    return items


# ---------- internship signals ----------
# deliberately narrower than discovery's INTEREST_RE: "no current openings" is NOT an invitation to apply
OPEN_APP_RE = re.compile(r"(open|spontaneous|speculative|general) applications?|talent (pool|community|network)|"
                         r"send (us )?your (cv|resume|r[ée]sum[ée])|always looking for (interns|students)", re.I)
FEATURES = {
    "eligibility": r"eligib\w+|who can apply|currently enrolled|pursuing a|you should be|requirements",
    "duration": r"\b\d+\s*(?:-|–|to)?\s*\d*\s*(?:weeks?|months?)\b|duration",
    "apply": r"how to apply|apply (?:now|here|online|today)|application (?:process|form)|submit your application",
    "deadline": r"deadline|applications? (?:open|close)|closing date|apply (?:by|before)",
    "programme": r"(?:internship|graduate|trainee|summer|apprentice\w*|placement|fellowship|early careers?) (?:programme|program|scheme|cohort)s?",
}


def internship_signal(text: str) -> dict:
    return {"terms": len(INTERN_RE.findall(text)), "features": sorted(k for k, p in FEATURES.items() if re.search(p, text, re.I))}


# ---------- main entry ----------
def extract_page(url: str, html: str, ctx: Ctx) -> list[Item]:
    soup = soup_of(html)
    text = visible_text(soup)
    items: list[Item] = []
    add = lambda f, v, s, c, m, e="": items.append(Item(f, v, _st(ctx, s), c, m, _clip(e, 300)))  # noqa: E731

    # structured data
    for n in jsonld_nodes(soup):
        if _is_org(n):
            if n.get("name"):
                add("name", _clip(str(n["name"]), 200), "verified", "high", "jsonld", f"JSON-LD name: {n['name']}")
            if n.get("description"):
                add("description", _clip(str(n["description"])), "verified", "high", "jsonld", str(n["description"]))
            if n.get("foundingDate"):
                y = re.search(r"\d{4}", str(n["foundingDate"]))
                if y:
                    add("founded", y.group(0), "verified", "high", "jsonld", f"foundingDate: {n['foundingDate']}")
            ne = n.get("numberOfEmployees")
            if ne:
                v = ne.get("value") if isinstance(ne, dict) else ne
                if isinstance(ne, dict) and ne.get("minValue"):
                    v = f"{ne['minValue']}–{ne.get('maxValue', '')}".rstrip("–")
                add("size", f"{v} employees", "verified", "high", "jsonld", f"numberOfEmployees: {ne}")
            for key in ("address", "location"):
                for a in (n.get(key) if isinstance(n.get(key), list) else [n.get(key)]):
                    if isinstance(a, dict) and isinstance(a.get("address", a), dict):
                        a = a.get("address", a)
                        loc = ", ".join(str(a[k]) for k in ("addressLocality", "addressRegion", "addressCountry") if isinstance(a.get(k), str) and a.get(k))
                        if loc:
                            add("locations", loc, "verified", "high", "jsonld", f"PostalAddress: {loc}")
            for key, fld in (("department", "departments"), ("subOrganization", "departments")):
                for d in (n.get(key) if isinstance(n.get(key), list) else [n.get(key)]):
                    if isinstance(d, dict) and d.get("name"):
                        add(fld, _clip(str(d["name"]), 120), "verified", "medium", "jsonld", f"{key}: {d['name']}")
            offers = n.get("makesOffer") or []
            for o in offers if isinstance(offers, list) else [offers]:
                nm = (o.get("itemOffered") or {}).get("name") if isinstance(o, dict) and isinstance(o.get("itemOffered"), dict) else None
                if nm:
                    add("products_services", _clip(str(nm), 120), "verified", "medium", "jsonld", f"makesOffer: {nm}")
        if "JobPosting" in _types(n):
            title, etype = str(n.get("title", "")), str(n.get("employmentType", ""))
            if INTERN_RE.search(title) or "INTERN" in etype.upper():
                add("internship_posting", {"title": _clip(title, 200), "url": n.get("url") or url}, "verified", "high", "jsonld",
                    f"JobPosting: {title}")

    # meta tags
    for attrs, fld in (({"name": "description"}, "description"), ({"property": "og:description"}, "description"),
                       ({"property": "og:site_name"}, "name")):
        t = soup.find("meta", attrs=attrs)
        if t and t.get("content", "").strip():
            add(fld, _clip(t["content"], 500 if fld == "description" else 200), "verified", "medium", "meta", t["content"])

    # headings with item lists
    for h in soup.find_all(re.compile(r"h[1-6]")):
        label = h.get_text(" ", strip=True)
        for fld, pat in SECTIONS.items():
            if not re.search(pat, label, re.I) or len(label) > 60:
                continue
            for title, link, date in _section_items(h, url):
                if fld in ("announcements", "research_projects"):
                    val = {"title": title, "url": link, "date": date}
                    st, conf = ("verified", "high") if fld == "announcements" and link else ("partially_verified", "medium")
                else:
                    val, st, conf = title, "partially_verified", "medium"
                add(fld, val, st, conf, "heading_list", f"under heading '{label}': {title}")
            break

    # news pages: <article> blocks
    if ctx.kind == "news":
        for art in soup.find_all("article")[:15]:
            h = art.find(re.compile(r"h[1-6]"))
            if h and _clip(h.get_text(" ", strip=True), 120):
                add("announcements", {"title": _clip(h.get_text(" ", strip=True), 120), "url": _first_link(art, url), "date": _date_near(art)},
                    "verified", "high", "article", h.get_text(" ", strip=True))

    # plain-text facts (heuristic => partially verified)
    m = re.search(r"\b(?:founded|established|since)\s+(?:in\s+)?((?:18|19|20)\d\d)\b", text, re.I)
    if m:
        add("founded", m.group(1), "partially_verified", "medium", "text_pattern", m.group(0))
    m = re.search(r"\b(\d[\d,]*\+?)\s+(employees|team members|staff|people worldwide)\b", text, re.I)
    if m:
        add("size", f"{m.group(1)} {m.group(2)}", "partially_verified", "medium", "text_pattern", m.group(0))

    # industry / business model: inference => always 'assumed'
    if ctx.kind in ("home", "about", "products", "research"):
        low = text.lower()
        scores = {i: {s: sum(1 for k in kws if re.search(rf"\b{re.escape(k)}\b", low)) for s, kws in subs.items()} for i, subs in INDUSTRIES.items()}
        totals = {i: sum(v.values()) for i, v in scores.items()}
        best = max(totals, key=totals.get)
        if totals[best] >= 2:
            sub = max(scores[best], key=scores[best].get)
            hits = [k for k in INDUSTRIES[best][sub] if re.search(rf"\b{re.escape(k)}\b", low)]
            conf = "medium" if totals[best] >= 6 else "low"
            add("industry", best, "assumed", conf, "keyword_score", f"{totals[best]} keyword hits for {best}")
            if scores[best][sub]:
                add("sub_industry", sub, "assumed", conf, "keyword_score", f"matched: {', '.join(hits)}")
        for model, kws in BUSINESS_MODELS.items():
            hits = [k for k in kws if k in low]
            if len(hits) >= 2:
                add("business_model", model, "assumed", "low", "keyword_score", f"matched: {', '.join(hits)}")

    # internship programme signals
    if ctx.kind in ("careers", "internships"):
        sig = internship_signal(text)
        if sig["terms"]:
            add("internship_signal", {**sig, "page_kind": ctx.kind, "url": url}, "verified", "high" if sig["terms"] >= 3 else "medium",
                "term_count", f"{sig['terms']} internship terms; features: {', '.join(sig['features']) or 'none'}")
        m = OPEN_APP_RE.search(text) if sig["terms"] else None
        if m:
            add("open_applications", {"url": url}, "verified", "medium", "text_pattern", text[max(0, m.start() - 60): m.end() + 80])

    # official links to careers / application channels (evidence that the official site points there)
    if ctx.kind in ("home", "careers", "internships", "about", "contact"):
        for l in classify_links(url, html, ctx.domain):
            ats = any(registrable(urlparse(l.url).hostname or "") == h or (urlparse(l.url).hostname or "").endswith("." + h) for h in ATS_HOSTS)
            if l.kind in ("careers", "internships") and (l.official or ats):
                fld = "internship_page" if l.kind == "internships" else "careers_page"
                add(fld, {"url": l.url, "text": l.text, "ats": ats and not l.official}, "verified", "high" if l.official else "medium",
                    "official_link", f"link '{l.text}' → {l.url}")
    items += _contacts(soup, url, ctx)

    # does this homepage really belong to the organisation we think it does?
    if ctx.kind == "home":
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        cands = [str(i.value) for i in items if i.field == "name"] + ([title] if title else [])
        ok = any(name_matches(ctx.company_name, c) for c in cands)
        add("website", {"url": url, "name_match": ok}, "verified" if ok else "assumed", "high" if ok else "low", "name_match",
            f"page name/title matches '{ctx.company_name}'" if ok else f"no name or title on this page matched '{ctx.company_name}'")
    return items


def name_matches(company: str, candidate: str) -> bool:
    from ..dedup import norm_name
    a, b = set(norm_name(company).split()), set(norm_name(candidate).split())
    return bool(a) and bool(b) and (a <= b or len(a & b) / len(a) >= 0.6)
