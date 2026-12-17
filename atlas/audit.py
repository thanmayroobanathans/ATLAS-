from __future__ import annotations

from sqlalchemy.orm import Session

from .models import AuditLog

_SECRET_KEYS = {"password", "smtp_password", "imap_password", "token", "api_key"}


def _scrub(d):
    if isinstance(d, dict):
        return {k: ("***" if k.lower() in _SECRET_KEYS else _scrub(v)) for k, v in d.items()}
    if isinstance(d, list):
        return [_scrub(x) for x in d]
    return d


def audit(db: Session, action: str, *, user_id: int | None = None, actor: str = "user",
          entity: str = "", entity_id: int | None = None, **detail) -> None:
    db.add(AuditLog(user_id=user_id, actor=actor, action=action, entity=entity,
                    entity_id=entity_id, detail=_scrub(detail)))
