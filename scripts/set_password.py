#!/usr/bin/env python3
"""Set (or reset) an ATLAS account password from the server, without going through the browser.
Interactive:      python scripts/set_password.py you@example.com          (prompts twice, nothing is echoed or stored)
Non-interactive:  ATLAS_NEW_PASSWORD=... python scripts/set_password.py you@example.com
The password is hashed with bcrypt; the plain text is never written anywhere by this script."""
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sqlalchemy import select  # noqa: E402

from atlas import models as m  # noqa: E402
from atlas.audit import audit  # noqa: E402
from atlas.db import session_scope  # noqa: E402
from atlas.security import hash_password  # noqa: E402

if len(sys.argv) != 2:
    sys.exit("usage: set_password.py EMAIL")
pw = os.environ.get("ATLAS_NEW_PASSWORD")
if not pw:
    pw = getpass.getpass("New password (10+ characters): ")
    if pw != getpass.getpass("Repeat: "):
        sys.exit("passwords differ")
if len(pw) < 10:
    sys.exit("use at least 10 characters")
with session_scope() as db:
    u = db.scalar(select(m.User).where(m.User.email == sys.argv[1].lower()))
    if not u:
        sys.exit("no such account")
    u.password_hash = hash_password(pw)
    audit(db, "user.password_reset_cli", user_id=u.id)
print("password updated for", sys.argv[1].lower())
