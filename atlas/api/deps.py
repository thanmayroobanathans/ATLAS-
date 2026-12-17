from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import User
from ..security import read_token

bearer = HTTPBearer(auto_error=False)


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer),
                 db: Session = Depends(get_db)) -> User:
    uid = read_token(cred.credentials) if cred else None
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(401, "Not authenticated")
    return user


class RateLimiter:
    """Sliding-window limiter per (client ip, bucket). In-memory: fine for a single self-hosted process."""

    def __init__(self):
        self.hits: dict[tuple, deque] = defaultdict(deque)

    def check(self, key: tuple, limit: int, window: float = 60.0) -> bool:
        q, t = self.hits[key], time.monotonic()
        while q and q[0] < t - window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(t)
        return True


limiter = RateLimiter()


def rate_limit(bucket: str, limit_attr: str):
    def dep(request: Request):
        ip = request.client.host if request.client else "?"
        if not limiter.check((ip, bucket), getattr(settings, limit_attr)):
            raise HTTPException(429, "Too many requests")
    return dep
