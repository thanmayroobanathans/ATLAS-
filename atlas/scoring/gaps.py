"""Skill-gap analysis. Suggestions come from a curated playbook and are labelled as suggestions, never as evidence."""
from __future__ import annotations

import re
from collections import defaultdict

from ..eligibility import lexicon as lx
from . import student as S


def per_opportunity(st: S.Student, checks, deadline: dict, class_reasons: list[str], cls: str) -> dict:
    sk = [c for c in checks if c.kind == "skill"]
    groups = {"possessed": [], "partial": [], "missing": []}
    detail = []
    for c in sk:
        name = "/".join(c.value.get("any_of") or [c.value["skill"]])
        status = c.value["status"]
        if name not in [d["skill"] for d in detail]:
            detail.append({"skill": name, "level": c.level, "status": status, "excerpt": c.excerpt, "source_url": c.source_url})
            groups[status].append(name)
    req_terms = {x for c in sk for x in (c.value.get("any_of") or [c.value["skill"]])}
    projects = [{"id": p["id"], "title": p["title"], "demonstrates": sorted(set(p["skills"]) & req_terms)}
                for p in st.projects if set(p["skills"]) & req_terms]
    missing_m = [d["skill"] for d in detail if d["status"] == "missing" and d["level"] == "mandatory"]
    tasks = []
    for s in missing_m:
        play = lx.SKILL_PLAYBOOK.get(s.split("/")[0])
        tasks.append(f"Learn {s}: " + (play[0] if play else "complete a focused tutorial, then build one small project that uses it"))
    for d in detail:
        if d["status"] == "partial":
            tasks.append(f"Make {d['skill']} explicit: add a concrete project or result to your resume")
    if cls == "B":
        tasks += [f"Confirm with the organisation: {r}" for r in class_reasons[:3]]
    if deadline.get("date") and deadline["state"] in ("open", "possibly_closed"):
        tasks.append(f"Submit before {deadline['date']}")
    oss = [{"skill": s, "suggestion": lx.SKILL_PLAYBOOK[s.split('/')[0]][1], "kind": "suggestion"}
           for s in missing_m if s.split("/")[0] in lx.SKILL_PLAYBOOK and lx.SKILL_PLAYBOOK[s.split("/")[0]][1] != "n/a"]
    return {"possessed": groups["possessed"], "partially_demonstrated": groups["partial"], "missing": groups["missing"],
            "missing_mandatory": missing_m, "detail": detail, "relevant_projects": projects, "suggested_open_source": oss,
            "preparation_tasks": tasks, "note": "Suggestions are generic and are not evidence about you or the posting."}


def consolidate(items: list[dict]) -> list[dict]:
    """items: [{opportunity_id, title, company, queue, gap}] -> skills ranked by how many opportunities they unlock."""
    unlocks, improves, partial, sole = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    for it in items:
        ref = {"opportunity_id": it["opportunity_id"], "title": it["title"], "company": it["company"], "queue": it["queue"]}
        mm = it["gap"]["missing_mandatory"]
        for s in mm:
            unlocks[s].append(ref)
            if len(mm) == 1:
                sole[s].append(ref)
        for d in it["gap"]["detail"]:
            if d["status"] == "missing" and d["level"] != "mandatory":
                improves[d["skill"]].append(ref)
            if d["status"] == "partial":
                partial[d["skill"]].append(ref)
    out = []
    for s in sorted(set(unlocks) | set(improves) | set(partial)):
        play = lx.SKILL_PLAYBOOK.get(s.split("/")[0])
        out.append({"skill": s, "unlocks": unlocks[s], "unlock_count": len(unlocks[s]), "only_missing_skill_for": len(sole[s]),
                    "preferred_in": improves[s], "partially_demonstrated_in": partial[s],
                    "suggested_project": play[0] if play else None, "suggested_open_source": play[1] if play and play[1] != "n/a" else None,
                    "note": "suggestions only"})
    out.sort(key=lambda x: (-x["unlock_count"], -x["only_missing_skill_for"], -len(x["preferred_in"]), x["skill"]))
    return out
