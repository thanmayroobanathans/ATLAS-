#!/usr/bin/env python3
"""Generate application packs (docs/applications/*.md) and the ranked shortlist for every stored, not-closed opportunity.
Evidence, eligibility, deadline and score come from the deterministic assessment; the 'tailoring' paragraphs are ATLAS advice,
labelled as such, and make no claim about the student beyond the stored profile. Nothing is sent or submitted."""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sqlalchemy import select  # noqa: E402

from atlas import models as m  # noqa: E402
from atlas.db import session_scope  # noqa: E402
from atlas.scoring import brief, service  # noqa: E402

TODAY = date(2026, 12, 17)
SLUG = {4: "jncasr_srfp_2027", 5: "mlh_fellowship_software_engineering", 6: "gsoc_2027"}   # the MLH Open Source track (#10) shares the SE brief: same batch, hours, eligibility and form

TAILOR = {
 4: {
  "pipeline_note": "Summer 2027 (programme runs April-July; the page gives no year, so ATLAS leaves the pipeline 'unscheduled' and this assignment is a human reading of the title 'SRFP-2027').",
  "cv": ["Lead with VIT B.Tech Mechanical Engineering (year 1, sem 2) and the marks the portal asks for: aggregate, core subjects, Class X, Class XII, previous semesters. Put percentages, not only CGPA.",
         "State Mathematics in Class X and XII explicitly: it is a mandatory condition.",
         "One 'research interest' line that names a materials topic you can defend (thin films, solar-cell carrier extraction) and nothing you have not done.",
         "Add the VIT Robotics Club role if it is current. Do not list skills you cannot demonstrate."],
  "portfolio": ["A one-page note on your solar-cell / thin-film reading: the question, the model you understand, what you could not resolve. Honest scope beats a long list.",
                "A small, reproducible Python notebook (e.g. a simple diode / I-V curve fit) pushed to GitHub, with a README. It is also useful for the MLH and GSoC applications.",
                "Course project or lab evidence in physics/mechanics if you have it."],
  "gaps": ["The portal asks for a referee: you need a VIT faculty member who knows your work (first-year, so choose early and ask politely well before 15 Jan).",
           "Percentages for each condition are not in your ATLAS profile: ATLAS cannot tell you whether you qualify until you enter them.",
           "Choosing research areas / host guides: read the programme's guide list on the portal before writing the statement."],
  "brief": "Strongest fit for you in this cycle: the page names first-, second- and third-year B.Tech students in Engineering, Materials and Physical Sciences, it is open now, and the portal states a dated deadline. Eligibility cannot be confirmed by ATLAS because four numeric thresholds (aggregate, core subjects, Class X/XII, previous semesters) are not in your profile. Check them against your mark sheets before paying the Rs. 500 fee. It is on-site in Bengaluru, April-July, so check against your VIT academic calendar first.",
 },
 5: {
  "pipeline_note": "Winter 2026-27 window: Spring 2027 batch runs 25 Jan - 16 Apr 2027 (stated start 2027-01-25; the end falls after ATLAS's assumed 31 Mar window edge).",
  "cv": ["One-page, project-first CV: two or three shipped GitHub projects above education.",
         "Say plainly that you are a first-year mechanical engineering student: MLH accepts any educational background.",
         "List one language you can code proficiently in, with a link to code that proves it."],
  "portfolio": ["Ship at least one small, working, deployed project (a CLI, API or web app) and a public repo with tests and a README before applying.",
                "Contribute one merged pull request to an open-source project if you can: it is also GSoC preparation.",
                "ATLAS itself (open source, tested, documented) is a legitimate portfolio item if you publish it and can explain every part."],
  "gaps": ["The commitment is 20 hours per week, Mon/Wed/Fri, for 12 weeks, in ET/PT/GMT/IST business hours. Your VIT Winter Semester 2026-27 overlaps most of that batch; ATLAS cannot judge whether you can carry both. This is the main decision.",
           "Application questions and any coding assessment are not on the programme page and have not been read.",
           "The programme page gives no closing date, but the application page reached from MLH's own apply link states: Deadline for Applicants from all regions: January 4th, 2027. Re-open it on the day you apply."],
  "brief": "Open until 4 Jan 2027 (stated on the application page, 18 days from 17 Dec 2026), remote, first-years and non-students allowed. Everything on the page that ATLAS cannot check from your profile (age over 18, 20 hours a week, English, time-zone availability) is marked 'needs your confirmation' rather than assumed. The real question is whether 20 hours a week during a full VIT semester is compatible with your goal of straight A+ grades; that is your decision, and ATLAS will not make it. If the answer is no, treat MLH as a Fall 2027 target and use this window to build the portfolio.",
 },
 6: {
  "pipeline_note": "Summer 2027: applications 15-30 Mar 2027 (18:00 UTC), coding from 24 May 2027 (stated start). The application window falls in winter; the programme in summer.",
  "cv": ["One-page open-source-oriented CV: links to merged PRs, issues you resolved, and your GitHub profile first.",
         "Name the organisation(s) you will apply to and one relevant skill each.",
         "Mention the VIT Robotics Club only for work you can show."],
  "portfolio": ["Pick two or three organisations by 18 Feb 2027 (when accepted organisations are announced) and contribute small fixes during Feb 18 - Mar 14, the official discussion period.",
                "Prepare a proposal draft (problem, plan by week, deliverables, your prior contributions) and ask the organisation's mentors for feedback before 15 Mar.",
                "Python or JavaScript first: most beginner-friendly organisations use them."],
  "gaps": ["Accepted organisations and their project ideas are not published until 18 Feb 2027: ATLAS cannot recommend specific projects now.",
           "The rules say you must be a student or a beginner to open source and eligible to work in your country of residence: you appear to qualify, but ATLAS marks both 'needs your confirmation'.",
           "Coding period (from 24 May) may overlap an SRFP placement (April-July): you cannot do both full-time; decide after SRFP results."],
  "brief": "Not open yet: the contributor application window is 15-30 March 2027. The useful work now is preparation: first contributions, choosing organisations, and a proposal. First-year students are accepted if they are students or beginners. The rules page confirms 18+ and eligibility to work in your country, both marked 'needs your confirmation'. Expect SRFP (decision due before GSoC results on 29 Apr) to constrain how you plan the summer.",
 },
}


def line(r):
    return f"- **{r['kind']}** ({r['level']}, {r['result']}): {r['reason']}"


def pack(db, u, o):
    b = brief.build(db, u, o)
    a = service.assess(db, u, o, today=TODAY)
    t = TAILOR[o.id]
    dl = a["deadline"]
    reqs = a["requirements"]
    out = [f"# Application brief: {o.title}", "",
           f"*Generated {TODAY.isoformat()} by ATLAS. Nothing has been submitted or sent; no organisation has been contacted.*", "",
           f"**Organisation:** {o.company.name}  ", f"**Official application URL:** {b['channel']['apply_url']}  ",
           f"**Official programme page:** {o.url}  ", f"**Source tier:** {b['channel']['source_tier']} ({b['channel']['tier_basis']})  ",
           f"**Evidence:** rendered cloud-browser capture (snapshot #{b['channel']['snapshot']['id']}, retrieval = `{b['channel']['snapshot']['retrieval']}`, not an ATLAS fetch)  ",
           f"**Pipeline:** {a['pipeline']['pipeline']} ({a['pipeline']['basis']}). {t['pipeline_note']}", "",
           "## 1. Summary", t["brief"], "",
           f"## 2. Eligibility assessment: class {a['classification']['code']} ({a['classification']['label']})"]
    out += [f"- {x}" for x in a["classification"]["reasons"]]
    out += ["", "| Condition | Level | Result | Why |", "|---|---|---|---|"]
    for c in a["checks"]:
        out.append(f"| {c['kind']} | {c['level']} | {c['result']} | {c['reason'][:140].replace('|','/')} |")
    out += ["", "## 3. Requirement checklist (each with the exact page it came from)", "", "| Requirement | Level | Status | Source page | Evidence |", "|---|---|---|---|---|"]
    for r in reqs:
        if r["kind"] in ("work_mode", "work_location"):
            continue
        out.append(f"| {r['kind']} {json.dumps(r['value'], ensure_ascii=False)[:70].replace('|','/')} | {r['level']} | {r['status']}/{r.get('claim_check')} | {r.get('source_url') or ''} | {r['excerpt'][:110].replace('|','/')} |")
    out += ["", "## 4. Missing-information checklist", "", "**About you (not in your ATLAS profile; ATLAS will not assume):**"]
    out += [f"- [ ] {x['item']}: {x['effect']}" for x in a["missing_information"] if x["side"] == "your profile"]
    out += ["", "**Not stated by the organisation on the page ATLAS read:**"]
    out += [f"- [ ] {x['item']}: {x['effect']}" for x in a["missing_information"] if x["side"] == "posting"]
    out += ["", "**Needs your confirmation (stated by the organisation, unknowable from your profile):**"]
    out += [f"- [ ] {c['kind']}: {c['reason']}" for c in a["checks"] if c["result"] == "unclear" and c["level"] == "mandatory"]
    out += ["", "## 5. Deadline and evidence",
            f"- State: **{dl['state']}**; date: **{dl.get('date')}**; actionable now: **{dl.get('actionable')}**",
            f"- Source page for the deadline: {next((r.get('source_url') for r in reqs if r['kind']=='deadline'), None)}",
            f"- Quoted evidence: \"{next((r['excerpt'] for r in reqs if r['kind']=='deadline'), 'none: no dated deadline stated; confirm on the official page')[:200]}\"", "",
            "## 6. Required skills and preparation gaps",
            f"- Mandatory skills missing: {b['skill_gaps']['missing_mandatory'] or 'none stated by the organisation'}",
            f"- Skills held per profile: {b['skill_gaps']['possessed'] or 'none recorded (tech_skills is empty: add real ones to the profile)'}"]
    out += [f"- {x}" for x in t["gaps"]]
    out += ["", "## 7. Tailored CV recommendations (ATLAS advice; adjust to what is true)"] + [f"- {x}" for x in t["cv"]]
    out += ["", "## 8. Project portfolio recommendations"] + [f"- {x}" for x in t["portfolio"]]
    sc = a["score"]
    out += ["", "## 9. Score (transparent; a prioritisation heuristic, not a probability of acceptance)", "",
            "| Component | Weight | Points | Why |", "|---|---|---|---|"]
    for k, v in sc["components"].items():
        out.append(f"| {k} | {v['weight']} | {v['points'] if v['known'] else 'excluded'} | {v['why'][:120].replace('|','/')} |")
    out += ["", f"Score {sc['raw_score']}/100 over {int(sc['coverage']*100)}% of the weight that could be assessed.", "",
            "## 10. Next action", b["next_action"], "", "ATLAS never submits. Apply yourself on the official URL above after you have checked the page."]
    return "\n".join(out) + "\n", a


def main():
    d = ROOT / "docs" / "applications"
    d.mkdir(parents=True, exist_ok=True)
    rows = []
    with session_scope() as db:
        u = db.scalar(select(m.User))
        for o in db.scalars(select(m.Opportunity).order_by(m.Opportunity.id)).all():
            a = service.assess(db, u, o, today=TODAY)
            sc = a["score"]
            rows.append((o, a, sc))
            if o.id in SLUG:
                text, _ = pack(db, u, o)
                (d / f"{SLUG[o.id]}.md").write_text(text, encoding="utf-8")
                print("wrote", SLUG[o.id])
    rows.sort(key=lambda r: (-r[2]["priority_score"], r[0].title))
    sl = ["# Ranked shortlist", f"*{TODAY.isoformat()}. Scores are a transparent prioritisation heuristic over stated evidence, not a chance of acceptance. Closed or ineligible items score 0 priority.*", "",
          "| Rank | Opportunity | Class | Queue | Pipeline | Deadline | Raw | Priority | Coverage |", "|---|---|---|---|---|---|---|---|---|"]
    for i, (o, a, sc) in enumerate(rows, 1):
        sl.append(f"| {i} | {o.title[:48].replace('|','\\|')} | {a['classification']['code']} | {a['queue']['name']} | {a['pipeline']['pipeline']} | {a['deadline']['state']} {a['deadline'].get('date') or ''} | {sc['raw_score']} | {sc['priority_score']} | {int(sc['coverage']*100)}% |")
    (d / "SHORTLIST.md").write_text("\n".join(sl) + "\n", encoding="utf-8")
    print("\n".join(sl))


if __name__ == "__main__":
    main()
