"""Backup, restore, export/import and the SQLite fresh-install path, run the way the user runs them: as subprocesses against throwaway files."""
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "scripts" / "db_tool.py"


def run(db, *args, ok=True):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db}"}
    p = subprocess.run([sys.executable, str(TOOL), *map(str, args)], env=env, capture_output=True, text=True, cwd=ROOT)
    assert (p.returncode == 0) == ok, p.stdout + p.stderr
    return p.stdout + p.stderr


def fresh(db):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db}"}
    subprocess.run([sys.executable, "-c", "from atlas.migrate import run_migrations; run_migrations()"], env=env, check=True, cwd=ROOT)


def add_user(db, email):
    c = sqlite3.connect(db)
    c.execute("insert into users (email, password_hash, created_at) values (?, 'x', '2026-01-01 00:00:00')", (email,)); c.commit(); c.close()


def users(db):
    c = sqlite3.connect(db); r = [x[0] for x in c.execute("select email from users order by id")]; c.close(); return r


def test_fresh_sqlite_install_matches_models_and_is_stamped_at_head(tmp_path):
    from sqlalchemy import create_engine, inspect
    from atlas.db import Base
    from atlas import models  # noqa: F401
    db = tmp_path / "a.db"; fresh(db)
    insp = inspect(create_engine(f"sqlite:///{db}"))
    for t in Base.metadata.sorted_tables:
        assert {c["name"] for c in insp.get_columns(t.name)} == {c.name for c in t.columns}, t.name
    c = sqlite3.connect(db)
    assert c.execute("select version_num from alembic_version").fetchone()[0] == "0007"
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    c.close()
    fresh(db)    # running again is a no-op and loses nothing
    add_user(db, "keep@example.com"); fresh(db); assert users(db) == ["keep@example.com"]


def test_backup_then_restore_brings_back_the_old_data_and_keeps_the_replaced_file(tmp_path):
    db = tmp_path / "atlas.db"; fresh(db); add_user(db, "one@example.com")
    out = run(db, "backup", "--dir", tmp_path / "bk")
    bk = sorted((tmp_path / "bk").glob("atlas-*.db"))[-1]
    assert oct(bk.stat().st_mode)[-3:] == "600" and "backup ok" in out
    add_user(db, "two@example.com"); assert users(db) == ["one@example.com", "two@example.com"]
    assert "--yes" in run(db, "restore", bk, ok=False)                      # refuses without confirmation
    assert users(db) == ["one@example.com", "two@example.com"]
    run(db, "restore", bk, "--yes")
    assert users(db) == ["one@example.com"]
    kept = list(tmp_path.glob("atlas.db.before-restore-*"))
    assert len(kept) == 1 and users(kept[0]) == ["one@example.com", "two@example.com"]    # nothing was destroyed


def test_restore_refuses_garbage_and_a_database_in_use(tmp_path):
    db = tmp_path / "atlas.db"; fresh(db); add_user(db, "one@example.com")
    junk = tmp_path / "junk.db"; junk.write_text("not a database")
    assert "not a healthy ATLAS backup" in run(db, "restore", junk, "--yes", ok=False)
    run(db, "backup", "--dir", tmp_path / "bk"); bk = next((tmp_path / "bk").glob("atlas-*.db"))
    holder = sqlite3.connect(db); holder.execute("BEGIN EXCLUSIVE")       # stands in for a running app
    try:
        assert "in use" in run(db, "restore", bk, "--yes", ok=False)
    finally:
        holder.rollback(); holder.close()
    assert users(db) == ["one@example.com"]


def test_backup_keeps_only_the_newest_n(tmp_path):
    db = tmp_path / "atlas.db"; fresh(db)
    for i in range(4):
        (tmp_path / "bk").mkdir(exist_ok=True)
        (tmp_path / "bk" / f"atlas-2020010{i}T000000Z.db").write_bytes(b"old")
    run(db, "backup", "--dir", tmp_path / "bk", "--keep", "2")
    assert len(list((tmp_path / "bk").glob("atlas-*.db"))) == 2


def test_export_import_round_trip_preserves_every_row_and_refuses_a_non_empty_target(tmp_path):
    a, b = tmp_path / "a.db", tmp_path / "b.db"; fresh(a); add_user(a, "x@example.com"); add_user(a, "y@example.com")
    ex = tmp_path / "ex.json"; run(a, "export", ex)
    assert oct(ex.stat().st_mode)[-3:] == "600" and json.loads(ex.read_text())["counts"]["users"] == 2
    assert "matches the export" in run(b, "import", ex)
    assert users(b) == ["x@example.com", "y@example.com"]
    assert "already has users" in run(b, "import", ex, ok=False) and users(b) == ["x@example.com", "y@example.com"]
