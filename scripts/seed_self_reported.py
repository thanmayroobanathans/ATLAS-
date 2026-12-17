#!/usr/bin/env python3
"""Record the student's OWN stated projects and skills as self-reported evidence (idempotent).
Source: what the student told the assistant in conversation. ATLAS has not inspected any repository. Edit data/self_reported.json to correct it;
a project gets a URL only when the student supplies one (nothing is guessed)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sqlalchemy import select  # noqa: E402

from atlas import models as m  # noqa: E402
from atlas.db import session_scope  # noqa: E402

DATA = json.loads((ROOT / "data" / "self_reported.json").read_text(encoding="utf-8"))

with session_scope() as db:
    u = db.scalar(select(m.User))
    for p in DATA["projects"]:
        row = db.scalar(select(m.Project).where(m.Project.user_id == u.id, m.Project.title == p["title"]))
        if row is None:
            row = m.Project(user_id=u.id, title=p["title"])
            db.add(row)
        row.description, row.skills = (p["inspected"] + " Student description: " if p.get("inspected") else "SELF-REPORTED, not inspected by ATLAS. ") + p["description"], p["skills"]
        row.url = p.get("url", "") or row.url
    for s in DATA["skills"]:
        if db.scalar(select(m.Skill).where(m.Skill.user_id == u.id, m.Skill.name == s["name"])) is None:
            db.add(m.Skill(user_id=u.id, name=s["name"], level=s.get("level", "")))
    print("projects", len(DATA["projects"]), "skills", len(DATA["skills"]))
