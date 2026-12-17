"""Persist every retrieval attempt and the exact bodies fetched.

Uses its OWN short session: a failed task rolls back its transaction, but the record that a host refused us must survive.
`is_live` is True only for ATLAS's own fetch of a public host. Loopback fixtures (ATLAS_ALLOW_PRIVATE_HOSTS) are never live.
"""
from __future__ import annotations

import hashlib
import os
from urllib.parse import urlparse

from sqlalchemy import select

from .. import db as dbm
from .. import models as m

MAX_BODY = 2_000_000


def is_live_fetch() -> bool:
    return os.getenv("ATLAS_ALLOW_PRIVATE_HOSTS", "false").lower() != "true"


class DbRecorder:
    def __init__(self, user_id: int | None = None, source_id: int | None = None, retrieval: str = "fetcher"):
        self.user_id, self.source_id, self.retrieval = user_id, source_id, retrieval
        self.snapshots: dict[str, int] = {}     # requested url -> snapshot id (latest this run)

    def __call__(self, url, outcome, status=None, detail="", response=None):
        live = is_live_fetch() and self.retrieval == "fetcher"
        with dbm.SessionLocal() as s:
            snap_id = None
            if response is not None:
                snap_id = store_snapshot(s, url, str(getattr(response, "url", "") or url), response.text, response.headers.get("content-type", ""),
                                         self.retrieval, live).id
                self.snapshots[url] = snap_id
            s.add(m.FetchAttempt(user_id=self.user_id, source_id=self.source_id, url=url[:1000], host=(urlparse(url).hostname or "")[:300],
                                 outcome=outcome, http_status=status, detail=(detail or "")[:2000], snapshot_id=snap_id, is_live=live))
            s.commit()


def store_snapshot(s, url: str, final_url: str, body: str, content_type: str, retrieval: str, is_live: bool) -> m.OpportunitySnapshot:
    """Insert-or-reuse by (url, content hash). A page that changed becomes a NEW row; old evidence is never rewritten."""
    body = (body or "")[:MAX_BODY]
    h = hashlib.sha256(body.encode("utf-8", "replace")).hexdigest()
    row = s.scalar(select(m.OpportunitySnapshot).where(m.OpportunitySnapshot.url == url[:1000], m.OpportunitySnapshot.content_hash == h))
    if row:
        return row
    row = m.OpportunitySnapshot(url=url[:1000], final_url=final_url[:1000], content_hash=h, content_type=content_type[:100], body=body,
                                retrieval=retrieval, is_live=is_live)
    s.add(row)
    s.flush()
    return row
