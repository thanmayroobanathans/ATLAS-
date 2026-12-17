"""Source trust tiers and per-claim verification.

Tiers (of the page a posting was read from):
  A  official organisation   - an ATS board configured for that organisation, or a page on the organisation's own registrable domain
  B  official university / programme - .edu / .ac.* / .gov(.xx) hosts, or domains the user declared in ATLAS_PROGRAMME_DOMAINS
  C  reputable third-party   - ONLY hosts the user declared in ATLAS_REPUTABLE_DOMAINS (ATLAS never decides who is reputable)
  D  unverified external     - everything else

A tier is a CEILING, not a verdict. Even on a tier-A/B page a claim is `verified` only if it is also found in the stored snapshot
and is not merely inferred; tier C/D claims are never better than `partially_verified` and tier D confidence never exceeds `medium`.
"""
from __future__ import annotations

import json
import os
import re
from urllib.parse import urlparse

from ..discovery.sources import _text
from ..intel.extract import registrable

ATS_SOURCES = {"greenhouse", "lever", "ashby"}
TIER_NAMES = {"A": "official organisation", "B": "official university/programme", "C": "reputable third-party (user-declared)",
              "D": "unverified external"}
_PUBLIC_SUFFIX_B = re.compile(r"(\.edu(\.[a-z]{2})?|\.ac\.[a-z]{2}|\.gov(\.[a-z]{2})?|\.nic\.in)$")


def _declared(env: str) -> set[str]:
    return {registrable(x.strip().lower()) for x in os.getenv(env, "").split(",") if x.strip()}


def host_of(url: str) -> str:
    return (urlparse(url or "").hostname or "").lower()


def tier_of(url: str, source: str, company_domain: str) -> tuple[str, str]:
    """-> (tier, basis). Deterministic from the URL, the discovery module and the organisation's domain."""
    host = host_of(url)
    reg = registrable(host) if host else ""
    if source in ATS_SOURCES:
        return "A", f"posting read from the organisation's configured {source} board"
    if company_domain and reg and reg == registrable(company_domain):
        return "A", f"page is on the organisation's own domain ({reg})"
    if (reg and reg in _declared("ATLAS_PROGRAMME_DOMAINS")) or _PUBLIC_SUFFIX_B.search(host or ""):
        return "B", f"official university/government/programme host ({host})"
    if reg and reg in _declared("ATLAS_REPUTABLE_DOMAINS"):
        return "C", f"{reg} was declared reputable by the user"
    return "D", f"{host or 'unknown host'} is not the organisation's domain, not an academic/government host and not user-declared"


def claim_status(tier: str, level: str, claim_check: str) -> str:
    if level == "inferred":
        return "assumed"
    if tier in ("A", "B") and claim_check != "not_found":
        return "verified"
    return "partially_verified"


def cap_confidence(tier: str, confidence: str) -> str:
    return "medium" if tier == "D" and confidence == "high" else confidence


# ---------------------------------------------------------------- per-claim check against the stored snapshot
def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"^\s*-\s+", "", s, flags=re.M)).strip().lower()


def _strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)


def snapshot_text(body: str, content_type: str = "") -> str:
    """Visible text of a stored snapshot, normalised the same way as extraction input (JSON string fields are unescaped and flattened)."""
    b = (body or "").lstrip()
    if b[:1] in "{[" or "json" in (content_type or ""):
        try:
            return _norm("\n".join(_text(x) if "<" in x else x for x in _strings(json.loads(b))))
        except ValueError:
            pass
    return _norm(_text(body))


STRUCTURED = {"mode-field", "location-field"}


def check_claim(excerpt: str, method: str, snap_norm: str | None) -> str:
    if method in STRUCTURED:
        return "structured_field"
    if snap_norm is None:
        return "no_snapshot"
    return "supported" if _norm(excerpt) in snap_norm else "not_found"
