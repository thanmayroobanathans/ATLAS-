#!/usr/bin/env python3
"""Print the source report for a user. Usage: python scripts/source_report.py <user-email> [--json]  (reads DATABASE_URL)"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sqlalchemy import select  # noqa: E402

from atlas import models as m  # noqa: E402
from atlas.db import session_scope  # noqa: E402
from atlas.reports import source_report  # noqa: E402

with session_scope() as db:
    u = db.scalar(select(m.User).where(m.User.email == sys.argv[1]))
    if not u:
        sys.exit(f"no such user {sys.argv[1]!r}")
    r = source_report.build(db, u)
    print(json.dumps(r, indent=2, default=str) if "--json" in sys.argv else source_report.to_markdown(r))
