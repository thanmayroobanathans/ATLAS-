"""Classify a set of FIXTURE postings for the Milestone-4 student and print/write the result.

Fixture postings only: nothing here comes from a live website. Run against a scratch database:
    DATABASE_URL=postgresql+psycopg://atlas:atlas_dev_pw@127.0.0.1:5433/atlas_mig python scripts/example_assessments.py
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sqlalchemy import text  # noqa: E402

from atlas.db import engine, session_scope  # noqa: E402
from atlas.dedup import upsert_company, upsert_opportunity  # noqa: E402
from atlas.migrate import run_migrations  # noqa: E402
from atlas.scoring import service  # noqa: E402

TODAY = date(2026, 12, 17)
service.today_utc = lambda: TODAY
BODY = ("We build forecasting and risk tools for banks. Interns work on real-world projects with a mentor, learn our stack, do research and present to the team. "
        "Training and onboarding are provided.\n")
POSTINGS = [
    ("Quant Research Intern (Winter)", "greenhouse", "Remote", "remote", "confirmed",
     BODY + "Eligibility\n- Open to first-year and second-year undergraduate students.\nRequirements\n- Python\n- Excel\nNice to have\n- Machine learning\n"
     "Winter 2026-27 internship, from 4 January 2027 to 26 March 2027 (12 weeks). Applications close on 31 December 2026. Paid internship. Please submit your resume."),
    ("Data Analyst Intern", "lever", "Remote", "remote", "confirmed", BODY + "Eligibility\n- Open to second-year students only.\nRequirements\n- SQL\n- Python"),
    ("Strategy Intern, New York", "ashby", "New York, NY", "onsite", "confirmed", BODY + "Eligibility\n- Open to US citizens only.\nRequirements\n- Excel"),
    ("Summer 2027 Research Intern", "greenhouse", "Remote", "remote", "confirmed",
     BODY + "Eligibility\n- Open to undergraduate students.\nRequirements\n- Python\n- Statistics\nSummer 2027 internship, from 1 June 2027 to 20 August 2027."),
    ("Economics Intern", "greenhouse", "Remote", "remote", "confirmed", BODY + "Eligibility\n- Open to first-year students.\nApplications close on 1 December 2026."),
    ("Open application: students welcome", "career_page", "", "", "interest", "We are always looking for curious students. Send your CV any time."),
    ("Intern", "greenhouse", "Remote", "remote", "confirmed", "Great team."),
    ("Operations Intern", "greenhouse", "Remote", "remote", "confirmed", BODY + "Eligibility\n- Open to first-year students.\n- Second-year students only."),
    ("Analyst Intern (third-party RSS feed)", "rss", "Remote", "remote", "confirmed", BODY + "Eligibility\n- Open to second-year students only.\nRequirements\n- Python"),
]
PROFILE = dict(full_name="(student)", university="VIT Vellore", degree="B.Tech Mechanical Engineering", academic_year=1, semester="2", graduation_year=2030,
               country="India", research_interests=["artificial intelligence", "software engineering", "economics", "finance", "mathematics",
                                                    "quantitative research", "data science", "business strategy", "interdisciplinary engineering"])


def run(skills: list[str]) -> list[dict]:
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE")); c.execute(text("CREATE SCHEMA public"))
    run_migrations()
    from fastapi.testclient import TestClient
    from atlas.main import app
    with TestClient(app) as cl:
        h = {"Authorization": "Bearer " + cl.post("/api/auth/register", json={"email": "example@example.com", "password": "correct-horse-1"}).json()["token"]}
        cl.put("/api/profile", json={**PROFILE, "tech_skills": skills}, headers=h)
        for title, src, loc, mode, cat, desc in POSTINGS:
            with session_scope() as db:
                co = upsert_company(db, "Fixture Analytics", "https://fixture.example")
                upsert_opportunity(db, co, title=title, url=("https://aggregator.example/x/" if src == "rss" else "https://fixture.example/jobs/") + str(abs(hash(title)) % 10**6), source=src,
                                   source_url="https://fixture.example/jobs", category=cat, description=desc, location=loc, remote_mode=mode)
        out = []
        for i in range(1, len(POSTINGS) + 1):
            a = cl.get(f"/api/opportunities/{i}/assessment", headers=h).json()
            out.append({"title": a["opportunity"]["title"], "source": a["opportunity"]["source"], "class": a["classification"]["code"],
                        "label": a["classification"]["label"], "priority": a["score"]["priority_score"], "raw": a["score"]["raw_score"],
                        "coverage": a["score"]["coverage"], "queue": a["queue"]["name"], "why": a["queue"]["why"], "pipeline": a["pipeline"]["pipeline"],
                        "deadline": a["deadline"]["state"], "reason": (a["classification"]["reasons"] or [""])[0],
                        "missing_mandatory": a["skill_gap"]["missing_mandatory"]})
        return out


if __name__ == "__main__":
    lines = ["# Milestone 4: example classified opportunities (FIXTURES, not live data)", "",
             f"Clock pinned to {TODAY}. Postings are invented fixtures for a fictional company; nothing was fetched from the web.",
             "Student: VIT Vellore, B.Tech Mechanical Engineering, year 1 sem 2, graduating 2030, India. Interests as given in the milestone brief.",
             "Citizenship, CGPA, work authorisation and experience are NOT set (never guessed), so requirements depending on them stay *unclear*.", ""]
    for name, skills in (("A. Profile exactly as stated (no skills listed: none were provided)", []),
                         ("B. Same profile + ILLUSTRATIVE skills Python, Excel (hypothetical, not the real student's)", ["Python", "Excel"])):
        rows = run(skills)
        lines += [f"## {name}", "", "| Posting | Source | Class | Priority | Raw | Coverage | Queue | Pipeline | Deadline | Why |", "|---|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            lines.append(f"| {r['title']} | {r['source']} | {r['class']} {r['label']} | {r['priority']} | {r['raw']} | {r['coverage']} | {r['queue']} | {r['pipeline']} | {r['deadline']} | {r['why']}; {r['reason'][:90]} |")
        lines.append("")
    Path("docs/MILESTONE4_EXAMPLES.md").write_text("\n".join(lines))
    print("\n".join(lines))
