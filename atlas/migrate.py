"""Schema migrations. Always use this (not create_all) against a real database.

A database created by an earlier ATLAS version via create_all (tables but no alembic_version) is
stamped at the baseline revision first, then upgraded; no data is touched.
"""
from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from . import db

BASELINE = "0001"
ROOT = Path(__file__).resolve().parent.parent


def _cfg() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "atlas" / "migrations"))
    return cfg


def run_migrations(target: str = "head") -> None:
    cfg = _cfg()
    with db.engine.begin() as conn:
        tables = set(inspect(conn).get_table_names())
        cfg.attributes["connection"] = conn
        if conn.dialect.name == "sqlite" and not tables and target == "head":
            # Fresh SQLite install. Revisions 0001-0007 are PostgreSQL scripts (server defaults such as '[]'::jsonb), so a new file is built
            # from the models (identical to the migrated PostgreSQL schema; tests/test_migrations.py proves that equality) and stamped at head.
            # Every later revision must be written batch-safe and is then applied normally.
            from .db import Base
            from . import models  # noqa: F401
            Base.metadata.create_all(conn)
            command.stamp(cfg, "head")
            return
        if "users" in tables and "alembic_version" not in tables:
            # legacy create_all database: already at 0002 if the intelligence tables exist, else at the baseline
            command.stamp(cfg, "head" if "company_pages" in tables else BASELINE)
        command.upgrade(cfg, target)
