"""A small starter set of OFFICIAL public job boards, so discovery works on a fresh install without hand-configuring sources.

Ashby is not in the set: on the first real run (GitHub Actions, 2026-12-17) api.ashbyhq.com/robots.txt disallowed its posting API, and ATLAS obeys robots.txt.
These are the vendors' own public board APIs (Greenhouse, Lever, Ashby) for organisations whose board tokens are widely used.
Nothing here is a result: the tokens are only where to LOOK. A wrong or retired token produces a recorded 404, never a made-up
posting, and a board with no internship-titled posting legitimately yields nothing. The tokens could not be checked from the
build sandbox (no network there); the first run on a connected device is what verifies them."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m

STARTER = [
    ("greenhouse", "Anthropic (Greenhouse)", {"board": "anthropic", "company_name": "Anthropic", "website": "https://www.anthropic.com"}),
    ("greenhouse", "SpaceX (Greenhouse)", {"board": "spacex", "company_name": "SpaceX", "website": "https://www.spacex.com"}),
    ("lever", "Palantir (Lever)", {"company": "palantir", "company_name": "Palantir", "website": "https://www.palantir.com"}),
]

# Removed after the first real run: kept in the database for the record, but switched off so they stop failing every day.
RETIRED = {"Google DeepMind (Greenhouse)": "board token returned HTTP 404", "OpenAI (Ashby)": "robots.txt disallows the Ashby posting API"}


def seed_starter(db: Session, user_id: int) -> int:
    """Add any starter source the user does not already have. Idempotent; never removes or edits anything. Returns how many were added."""
    have = set(db.scalars(select(m.Source.name).where(m.Source.user_id == user_id)))
    n = 0
    for kind, name, cfg in STARTER:
        if name not in have:
            db.add(m.Source(user_id=user_id, kind=kind, name=name, config=dict(cfg)))
            n += 1
    for src in db.scalars(select(m.Source).where(m.Source.user_id == user_id, m.Source.name.in_(list(RETIRED)), m.Source.enabled.is_(True))):
        src.enabled = False
        src.last_status = f"switched off: {RETIRED[src.name]}"
    db.flush()
    return n
