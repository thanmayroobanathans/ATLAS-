#!/usr/bin/env python3
"""ATLAS database tool: backup, restore, export, import, check. Works on SQLite (the phone) and PostgreSQL (export/import/check only for PG).

  db_tool.py backup  [--dir DIR] [--keep N]      consistent copy of the SQLite file (online-safe), integrity-checked, mode 0600
  db_tool.py restore FILE [--yes]                replaces the live SQLite file; keeps the old one as <db>.before-restore-<time>; refuses if the app holds the DB
  db_tool.py export  FILE                        dialect-neutral JSON of every table (moves data PostgreSQL -> SQLite, or between machines)
  db_tool.py import  FILE                        loads that JSON into an EMPTY database (refuses otherwise), then verifies row counts
  db_tool.py check                               integrity check + row counts

The database is chosen by DATABASE_URL, exactly like the app. Nothing here ever drops or recreates a database that holds data.
Encrypted values (email password, Gmail tokens) are only readable with the same data/.secret_key; copy that file with any backup."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import DateTime, insert, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from atlas import db, models  # noqa: E402,F401
from atlas.db import Base  # noqa: E402


def sqlite_path() -> Path:
    url = make_url(db.engine.url.render_as_string(hide_password=False))
    if url.get_backend_name() != "sqlite":
        sys.exit("This command needs a SQLite DATABASE_URL.")
    return Path(url.database)


def counts(conn) -> dict[str, int]:
    return {t.name: conn.execute(text(f'select count(*) from "{t.name}"')).scalar() for t in Base.metadata.sorted_tables}


def cmd_backup(a) -> Path:
    src = sqlite_path()
    out = Path(a.dir or src.parent / "backups"); out.mkdir(parents=True, exist_ok=True, mode=0o700)
    dst = out / f"atlas-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.db"
    s = sqlite3.connect(src, timeout=30); d = sqlite3.connect(dst)
    with d:
        s.backup(d)                       # SQLite online backup API: consistent even while the app is writing
    ok = d.execute("PRAGMA integrity_check").fetchone()[0]
    d.close(); s.close()
    if ok != "ok":
        dst.unlink(missing_ok=True); sys.exit(f"Backup failed its integrity check ({ok}); it was deleted.")
    os.chmod(dst, 0o600)
    kept = sorted(out.glob("atlas-*.db"))
    for old in kept[:-a.keep]:
        old.unlink()
    print(f"backup ok: {dst} ({dst.stat().st_size} bytes); keeping the newest {a.keep}")
    return dst


def cmd_restore(a) -> None:
    live, bak = sqlite_path(), Path(a.file)
    c = sqlite3.connect(bak)
    try:
        healthy = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and bool(c.execute("select 1 from sqlite_master where name='users'").fetchone())
    except sqlite3.DatabaseError:
        healthy = False
    finally:
        c.close()
    if not healthy:
        sys.exit("That file is not a healthy ATLAS backup. Nothing was changed.")
    if live.exists():
        probe = sqlite3.connect(live, timeout=1)
        try:
            probe.execute("BEGIN EXCLUSIVE"); probe.rollback()
        except sqlite3.OperationalError:
            sys.exit("The database is in use. Stop ATLAS first (termux_stop.sh), then restore.")
        finally:
            probe.close()
        if not a.yes:
            sys.exit(f"This replaces {live}. Re-run with --yes. The current file is kept as a .before-restore copy.")
        keep = live.with_name(live.name + f".before-restore-{time.strftime('%Y%m%dT%H%M%S')}")
        live.replace(keep)
        for sfx in ("-wal", "-shm"):
            Path(str(live) + sfx).unlink(missing_ok=True)
        print(f"previous database kept at {keep}")
    live.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(bak); d = sqlite3.connect(live)
    with d:
        s.backup(d)
    d.close(); s.close(); os.chmod(live, 0o600)
    print(f"restored {bak} -> {live}")


def _enc(v):
    if isinstance(v, datetime):
        return {"$dt": v.astimezone(timezone.utc).isoformat()}
    return v


def cmd_export(a) -> None:
    out = {"format": "atlas-export-1", "exported_at": datetime.now(timezone.utc).isoformat(), "tables": {}}
    with db.engine.connect() as conn:
        out["counts"] = counts(conn)
        for t in Base.metadata.sorted_tables:
            out["tables"][t.name] = [{k: _enc(v) for k, v in r._mapping.items()} for r in conn.execute(select(t))]
    p = Path(a.file)
    p.write_text(json.dumps(out, ensure_ascii=False, default=str)); os.chmod(p, 0o600)
    print(f"exported {sum(out['counts'].values())} rows from {len(out['counts'])} tables to {p} (mode 0600; contains password hashes)")


def cmd_import(a) -> None:
    data = json.loads(Path(a.file).read_text())
    if data.get("format") != "atlas-export-1":
        sys.exit("Not an ATLAS export.")
    from atlas.migrate import run_migrations
    run_migrations()
    with db.engine.begin() as conn:
        if conn.execute(text("select count(*) from users")).scalar():
            sys.exit("The target database already has users. Import only loads an empty database; nothing was changed.")
        for t in Base.metadata.sorted_tables:
            rows = data["tables"].get(t.name, [])
            if not rows:
                continue
            fixed = []
            for r in rows:
                fixed.append({k: (datetime.fromisoformat(v["$dt"]) if isinstance(v, dict) and "$dt" in v else v) for k, v in r.items() if k in t.c})
            for i in range(0, len(fixed), 200):
                conn.execute(insert(t), fixed[i:i + 200])
        if conn.dialect.name == "postgresql":     # keep serial sequences ahead of imported ids
            for t in Base.metadata.sorted_tables:
                if "id" in t.c and t.c.id.primary_key:
                    conn.execute(text(f"select setval(pg_get_serial_sequence('{t.name}', 'id'), coalesce((select max(id) from \"{t.name}\"), 1))"))
        got = counts(conn)
    bad = {k: (v, got.get(k)) for k, v in data["counts"].items() if got.get(k) != v}
    if bad:
        sys.exit(f"Row counts differ after import (expected, got): {bad}")
    print(f"imported {sum(got.values())} rows; every table's count matches the export")


def cmd_check(a) -> None:
    with db.engine.connect() as conn:
        if conn.dialect.name == "sqlite":
            print("integrity_check:", conn.execute(text("PRAGMA integrity_check")).scalar(), "| journal_mode:", conn.execute(text("PRAGMA journal_mode")).scalar())
        rev = conn.execute(text("select version_num from alembic_version")).scalar()
        c = counts(conn)
    print("migration revision:", rev)
    print({k: v for k, v in c.items() if v})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup"); b.add_argument("--dir"); b.add_argument("--keep", type=int, default=14); b.set_defaults(fn=cmd_backup)
    r = sub.add_parser("restore"); r.add_argument("file"); r.add_argument("--yes", action="store_true"); r.set_defaults(fn=cmd_restore)
    e = sub.add_parser("export"); e.add_argument("file"); e.set_defaults(fn=cmd_export)
    i = sub.add_parser("import"); i.add_argument("file"); i.set_defaults(fn=cmd_import)
    c = sub.add_parser("check"); c.set_defaults(fn=cmd_check)
    args = ap.parse_args()
    args.fn(args)
