"""Durable task queue on PostgreSQL.

- enqueue() writes a row; the worker claims it with FOR UPDATE SKIP LOCKED (safe with several workers).
- A running task refreshes heartbeat_at; tasks whose heartbeat is stale (process died) are re-queued by
  recover_stale() on boot and on every tick.
- Failures retry with exponential backoff up to settings.task_max_attempts, then become 'failed'.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .audit import audit
from .config import settings
from .db import session_scope
from .models import Task, now

log = logging.getLogger("atlas.tasks")
HANDLERS: dict[str, Callable[[Session, Task], dict | None]] = {}


def handler(name: str):
    def deco(fn):
        HANDLERS[name] = fn
        return fn
    return deco


def enqueue(db: Session, type: str, payload: dict | None = None, user_id: int | None = None,
            run_after: datetime | None = None) -> Task:
    t = Task(type=type, payload=payload or {}, user_id=user_id, run_after=run_after or now())
    db.add(t)
    db.flush()
    return t


def heartbeat(task_id: int) -> None:
    """Long tasks call this so recover_stale() does not mistake them for dead ones (own short transaction).
    SQLite allows one writer: a second connection writing while the task's own transaction is open would deadlock ('database is locked').
    There the worker is a single thread that never runs recover_stale() while a task executes, so the heartbeat is unnecessary and skipped."""
    from . import db as _db
    if _db.engine.dialect.name == "sqlite":
        return
    with session_scope() as db:
        db.execute(update(Task).where(Task.id == task_id, Task.status == "running").values(heartbeat_at=now()))


def recover_stale() -> int:
    """Re-queue tasks left 'running' by a dead process. Returns how many were recovered."""
    cutoff = now() - timedelta(seconds=settings.task_stale_seconds)
    with session_scope() as db:
        res = db.execute(update(Task).where(Task.status == "running", Task.heartbeat_at < cutoff)
                         .values(status="queued", last_error="recovered after worker death"))
        if res.rowcount:
            audit(db, "tasks.recovered", actor="system", count=res.rowcount)
        return res.rowcount


def _claim() -> int | None:
    with session_scope() as db:
        t = db.execute(select(Task).where(Task.status == "queued", Task.run_after <= now())
                       .order_by(Task.id).limit(1).with_for_update(skip_locked=True)).scalar_one_or_none()
        if not t:
            return None
        t.status, t.heartbeat_at, t.attempts = "running", now(), t.attempts + 1
        return t.id


def run_one() -> bool:
    """Run a single queued task. Returns False if the queue was empty."""
    tid = _claim()
    if tid is None:
        return False
    with session_scope() as db:
        t = db.get(Task, tid)
        fn = HANDLERS.get(t.type)
        try:
            if fn is None:
                raise RuntimeError(f"no handler for task type {t.type!r}")
            t.result = fn(db, t) or {}
            t.status, t.finished_at = "done", now()
        except Exception as e:  # noqa: BLE001 - task boundary: record and retry
            log.exception("task %s failed", tid)
            db.rollback()
            t = db.get(Task, tid)
            t.last_error = f"{type(e).__name__}: {e}"[:2000]
            if t.attempts >= settings.task_max_attempts:
                t.status, t.finished_at = "failed", now()
            else:
                t.status = "queued"
                t.run_after = now() + timedelta(seconds=30 * 2 ** (t.attempts - 1))
        audit(db, f"task.{t.status}", actor="system", user_id=t.user_id, entity="task", entity_id=t.id,
              type=t.type, attempts=t.attempts, error=t.last_error[:200])
    return True


def drain(limit: int = 100) -> int:
    n = 0
    while n < limit and run_one():
        n += 1
    return n


class Worker:
    def __init__(self):
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self):
        recover_stale()
        self._thread = threading.Thread(target=self._loop, name="atlas-worker", daemon=True)
        self._thread.start()

    def _loop(self):
        ticks = 0
        while not self._stop.is_set():
            try:
                if not run_one():
                    ticks += 1
                    if ticks % 12 == 0:
                        recover_stale()
                    self._stop.wait(settings.worker_poll_seconds)
            except Exception:  # noqa: BLE001
                log.exception("worker loop error")
                self._stop.wait(settings.worker_poll_seconds)

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
