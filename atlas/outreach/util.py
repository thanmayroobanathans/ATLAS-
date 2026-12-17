from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urlparse


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def email_domain(addr: str) -> str:
    return addr.rsplit("@", 1)[-1].lower() if "@" in addr else ""


EMAIL_OK = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def valid_email(addr: str) -> bool:
    return bool(EMAIL_OK.match(addr or ""))


def fact(value, status: str, source_url: str = "", quote: str = "", live: bool = False, retrieved_at: datetime | None = None) -> dict:
    """status is 'verified' only when `quote` comes from `source_url`; everything else is an 'assumption'."""
    assert status in ("verified", "assumption")
    return {"value": value, "status": status, "source_url": source_url, "quote": quote, "live": live,
            "retrieved_at": (retrieved_at or utcnow()).isoformat()}
