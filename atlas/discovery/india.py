"""The India source registry (india_sources.json): official programme pages to read daily, and organisations that are known but NOT crawled.

Two separate things, never merged: an ORGANISATION exists and works in a field; an OPPORTUNITY is something its official page advertises."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m

_FILE = Path(__file__).with_name("india_sources.json")
PREFIX = "India: "


@lru_cache(maxsize=1)
def registry() -> dict:
    return json.loads(_FILE.read_text(encoding="utf-8"))


def source_config(e: dict) -> dict:
    cfg = {"url": e["url"], "company_name": e["organisation"], "website": e["website"], "company_location": ", ".join(x for x in (e["city"], "India") if x),
           "follow": e["follow"], "registry_id": e["id"], "found_via": f"India registry ({e['category'].replace('_', ' ')})"}
    if e.get("programme"):
        cfg["programme"] = e["programme"]
    return cfg


def seed_india(db: Session, user_id: int) -> int:
    """Add registry sources the user does not have. A page already being read under another name is upgraded, not read twice. Never deletes."""
    mine = list(db.scalars(select(m.Source).where(m.Source.user_id == user_id, m.Source.kind == "career_page")))
    by_name, by_url = {s.name: s for s in mine}, {s.config.get("url", "").rstrip("/"): s for s in mine}
    n = 0
    for e in registry()["sources"]:
        cfg = source_config(e)
        have = by_name.get(PREFIX + e["name"]) or by_url.get(e["url"].rstrip("/"))
        if have is None:
            db.add(m.Source(user_id=user_id, kind="career_page", name=PREFIX + e["name"], config=cfg))
            n += 1
        elif have.config != cfg:
            have.config = cfg          # a corrected address in the registry reaches existing installs; `enabled` stays the user's choice
    db.flush()
    return n


def organisations() -> list[dict]:
    """One row per organisation. `watched` says whether ATLAS reads a page of theirs."""
    out: dict[str, dict] = {}
    for e in registry()["sources"]:
        o = out.setdefault(e["organisation"], {"organisation": e["organisation"], "category": e["category"], "sector": "", "website": e["website"],
                                               "city": e["city"], "fields": [], "pages": [], "watched": True})
        o["fields"] = sorted({*o["fields"], *e["fields"]})
        o["pages"].append({"name": e["name"], "url": e["url"], "note": e["note"], "url_basis": e["url_basis"]})
    for e in registry()["organisations"]:
        out.setdefault(e["organisation"], {**e, "fields": [e["sector"]], "pages": [], "watched": False})
    return list(out.values())
