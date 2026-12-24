"""What a stored record really is: opportunity type, whether it is open, who can take it, how good the evidence is.

Pure functions over stored facts (no network, no profile, no clock: `today` is passed in). `open` is claimed only with evidence of BOTH an actual
student opportunity and a live way to apply; everything weaker says so."""
from __future__ import annotations

import re
from datetime import date
from urllib.parse import urlparse

from ..eligibility import lexicon as lx
from ..scoring.evaluate import deadline_state
from .signals import INTERN_RE, STRICT_INTERN_RE, exclusion_reason

BOARDS = {"greenhouse", "lever", "ashby"}
STALE_DAYS = 3                    # sources are read daily; three misses means it is no longer listed or can no longer be read
OPENING = {
    "open": "Open: advertised on the official source with a way to apply",
    "upcoming": "Upcoming: the official page says applications are not open yet",
    "unconfirmed": "Programme found, but the page does not confirm that applications are open",
    "not_seen": "Not seen on the official source recently; it may have been removed",
    "closed": "Closed: the official page says so or the deadline has passed",
    "lead": "Lead only: no opening is advertised",
}
CLOSED_RE = re.compile(r"\bapplications?(?: \w+){0,4} (?:are |is |has |have )?(?:now |been )*closed\b|\b(?:registration|application|portal)s? (?:is |are |has |have )?(?:now |been )*closed\b|"
                       r"\bno longer accepting\b|\bposition (?:has been )?filled\b", re.I)
UPCOMING_RE = re.compile(r"\bapplications?(?: \w+){0,4} will (?:be )?(?:open|start|begin|invited|announced)|\b(?:opening|coming) soon\b|\bto be announced\b|\bwill be (?:announced|notified) (?:soon|shortly|later)\b", re.I)
TYPES = [("apprenticeship", r"apprentice"), ("research", r"\bresearch (?:intern|trainee|assistant|fellow)|summer (?:research|scholar)|dissertation|visiting student|undergraduate research"),
         ("fellowship", r"fellowship"), ("internship", r"\bintern(?:s|ships?)?\b|co-?op\b|praktik|werkstudent|stagiaire|working student|placement"),
         ("training", r"trainee|training")]
_TYPES = [(k, re.compile(v, re.I)) for k, v in TYPES]


def opportunity_type(title: str) -> str:
    # an explicit "intern" beats the looser words, except a research internship, which is worth telling apart
    if re.search(r"\bresearch\b", title, re.I) and STRICT_INTERN_RE.search(title):
        return "research"
    if STRICT_INTERN_RE.search(title):
        return "internship"
    return next((k for k, rx in _TYPES if rx.search(title)), "internship" if INTERN_RE.search(title) else "other")


def _opening(o: dict, reqs: list[dict], today: date) -> tuple[str, str]:
    if o["category"] != "confirmed":
        return "lead", "no specific vacancy is advertised"
    dl, text = deadline_state(reqs, today), o.get("description") or ""
    if dl["state"] == "closed":
        return "closed", f"{dl['note']} ({dl['date']})"
    if (today - o["last_seen"]).days > STALE_DAYS:
        return "not_seen", f"last seen on the official source on {o['last_seen'].isoformat()}"
    if dl["state"] == "open":
        return "open", f"stated deadline {dl['date']}"
    if o["source"] in BOARDS and text and (o.get("apply_url") or o.get("url")):
        return "open", "listed on the employer's own job board with an application link"
    if not text:
        return "unconfirmed", "only a link was seen; the posting itself could not be read"
    if m := CLOSED_RE.search(text):
        return "closed", f"the page says: “{m.group(0)}”"
    if m := UPCOMING_RE.search(text):
        return "upcoming", f"the page says: “{m.group(0)}”"
    if dl["state"] == "rolling":
        return "open", "the page says applications are accepted on a rolling basis"
    if dl["state"] == "unresolved_year":
        return "unconfirmed", dl["note"]
    return "unconfirmed", "no current deadline or opening date was found on the page"


def _country(o: dict) -> tuple[str | None, str]:
    if c := lx.country_of(o.get("location") or ""):
        return c, "location field"
    if o["source"] in BOARDS:
        return None, ""
    host = urlparse(o.get("url") or "").hostname or ""
    return ("india", "official .in domain") if host.endswith(".in") else (None, "")


def _india_access(country: str | None, reqs: list[dict]) -> tuple[str, str]:
    for r in reqs:
        if r["kind"] == "citizenship" and r["level"] == "mandatory" and r["value"].get("countries"):
            if not lx.place_covers("india", set(r["value"]["countries"]), set(r["value"].get("regions", []))):
                return "restricted", f"citizenship condition: “{r['excerpt'][:200]}”"
    if country == "india":
        return "in_india", "located in India"
    return "check", "outside India or location unknown; visa and work permission are not established"


def evidence_quality(o: dict, reqs: list[dict], today: date) -> dict:
    """0-100, every component visible. It rates the evidence, not the opportunity and not anyone's chances."""
    parts = {"read live from the official source": (25, bool(o.get("live"))),
             "seen in the last 3 days": (15, (today - o["last_seen"]).days <= STALE_DAYS),
             "the posting's own text was read": (20, len(o.get("description") or "") >= 200),
             "application link": (10, bool(o.get("apply_url")) and o["category"] == "confirmed"),
             "deadline stated": (15, any(r["kind"] == "deadline" and (r["value"].get("date") or r["value"].get("rolling")) for r in reqs)),
             "requirements verified against the stored page": (15, any(r["status"] == "verified" and r["level"] == "mandatory" for r in reqs))}
    return {"score": sum(w for w, ok in parts.values() if ok), "missing": [k for k, (_, ok) in parts.items() if not ok]}


def assess(o: dict, reqs: list[dict], today: date) -> dict:
    """`o` needs title, category, source, last_seen (date); optional description, location, url, apply_url, live."""
    why_not = exclusion_reason(o["title"]) if o["category"] == "confirmed" else None
    if why_not and o["source"] in ("lever", "ashby") and why_not.startswith("no internship"):
        why_not = None       # these boards have a separate "employment type" field, and discovery kept the posting because that field says internship
    opening, why = _opening(o, reqs, today)
    country, basis = _country(o)
    access, access_why = _india_access(country, reqs)
    levels = sorted({v for r in reqs if r["kind"] == "education_level" and r["level"] == "mandatory" for v in r["value"]["allowed"]})
    pay = next((r["value"].get("paid") for r in reqs if r["kind"] == "compensation"), None)
    return {"excluded": why_not, "type": opportunity_type(o["title"]), "opening": opening, "opening_reason": why, "country": country, "country_basis": basis,
            "india_access": access, "india_access_reason": access_why, "levels": levels, "disciplines": sorted(lx.disciplines_in(o["title"])),
            "paid": pay, "evidence": evidence_quality(o, reqs, today)}


_ORDER = {"open": 0, "upcoming": 1, "unconfirmed": 2, "lead": 3, "not_seen": 4, "closed": 5}
_ACCESS = {"in_india": 0, "check": 1, "restricted": 2}


def group(records: list[dict]) -> list[dict]:
    """One entry per real posting: the same role advertised in six cities is one opportunity with six locations. Nothing is dropped: every
    original record stays listed under `places` with its own link. Order: India first, then open, then one organisation at a time in turn."""
    by: dict[tuple, dict] = {}
    for r in sorted(records, key=lambda r: (_ORDER[r["quality"]["opening"]], -int(r["id"]))):
        k = (r["company"].lower(), re.sub(r"\W+", " ", r["title"].lower()).strip())
        place = {"id": r["id"], "location": r["location"], "url": r["url"], "apply_url": r["apply_url"], "opening": r["quality"]["opening"]}
        if k in by:
            g = by[k]
            g["places"].append(place)
            if _ACCESS[r["quality"]["india_access"]] < _ACCESS[g["quality"]["india_access"]]:      # one Indian location is enough to show it as such
                g["quality"] = {**g["quality"], **{f: r["quality"][f] for f in ("india_access", "india_access_reason", "country", "country_basis")}}
        else:
            by[k] = {**r, "places": [place]}
    seen: dict[str, int] = {}
    out = []
    for g in by.values():
        n = seen[g["company"]] = seen.get(g["company"], -1) + 1
        out.append((_ACCESS[g["quality"]["india_access"]], _ORDER[g["quality"]["opening"]], n, -int(g["id"]), g))
    return [g for *_, g in sorted(out, key=lambda t: t[:4])]
