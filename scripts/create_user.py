#!/usr/bin/env python3
"""Create the first ATLAS account from the server (registration can stay disabled). Prompts; nothing is echoed or stored in plain text.
   python scripts/create_user.py            ATLAS_NEW_PASSWORD=... ATLAS_NEW_EMAIL=... python scripts/create_user.py   (non-interactive)"""
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sqlalchemy import select  # noqa: E402

from atlas import models as m  # noqa: E402
from atlas.audit import audit  # noqa: E402
from atlas.db import session_scope  # noqa: E402
from atlas.migrate import run_migrations  # noqa: E402
from atlas.security import hash_password  # noqa: E402

run_migrations()   # a brand-new database has no tables yet; this is idempotent and never resets data
email = (os.environ.get("ATLAS_NEW_EMAIL") or input("Email: ")).strip().lower()
pw = os.environ.get("ATLAS_NEW_PASSWORD")
if not pw:
    pw = getpass.getpass("Password (12+ characters): ")
    if pw != getpass.getpass("Repeat: "):
        sys.exit("passwords differ")
if "@" not in email or len(pw) < 12:
    sys.exit("need a valid email and at least 12 characters")
with session_scope() as db:
    if db.scalar(select(m.User).where(m.User.email == email)):
        sys.exit("that account already exists")
    u = m.User(email=email, password_hash=hash_password(pw)); u.profile = m.Profile()
    db.add(u); db.flush(); audit(db, "user.created_cli", user_id=u.id)
print("account created:", email)
