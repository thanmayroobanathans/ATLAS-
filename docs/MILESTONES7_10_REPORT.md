# ATLAS Milestones 7-10: execution report (2026-12-17)

Nothing was committed, pushed, published, submitted or sent. No organisation was contacted. Strategy and its revisions: `docs/STRATEGIC_REASSESSMENT.md`.

## 1. Result in one paragraph
ATLAS now tells the student, with source evidence, which applications are open, when each closes, exactly which items block each one, which existing project closes each capability gap, and which entry routes are legitimate. Real-world finding of this run: **MLH Spring 2027 closes 4 Jan 2027**, a date Milestone 6 reported as "rolling". Open and actionable today: JNCASR SRFP (15 Jan 2027) and the MLH Fellowship (4 Jan 2027; two tracks, one application). GSoC opens 15 Mar 2027. The number of real opportunities did not grow: first-year-eligible programmes are scarce, and I did not pad the list.

## 2. Architecture (what exists and how the parts connect)
```
captures/*.txt  (text of official pages, one file per page set, retrieval = browser_capture)
      |  scripts/load_captures.py  -> atlas/sources/capture.py -> snapshots (+ per-page @@PAGE provenance)
      v
atlas/eligibility/extract.py  -> requirements (kind, level, status, source_url, quote)
atlas/scoring/{evaluate,score,service}.py -> eligibility class A-E, deadline state, queue, transparent score, pipeline
      v
atlas/readiness/ (migration 0005: applications.readiness JSON)
   service.py     checklist per application seeded from the assessment + programmes.json (each task cites page + verbatim quote)
   capability.py  requirement vs the student's recorded evidence (none / private / public self-reported / inspected / tests run); never "verified"
   routes.json    entry routes with evidence level: official | student_stated | pattern
scripts/readiness.py {seed,show,done,undo,applied}   scripts/application_packs.py -> docs/applications/*.md
data/self_reported.json -> scripts/seed_self_reported.py (projects and skills, labelled self-reported or inspected)
```
Safeguards: ATLAS cannot set `applied` (only `readiness.py applied`, run by the student after submitting on the official site); a checklist item cannot be marked done without a note; items already done survive re-seeding.

## 3. Completed capabilities (new in M6-M10, each tested)
1. Corrected deadline and eligibility logic (M6 defects 1-5) plus nine further extraction defects found on real pages.
2. Per-requirement source URL; browser captures stored and reported separately from fetched snapshots.
3. Application readiness tracker with deadline-relative due dates, overdue counts and a "ready" gate (migration 0005, reversible).
4. Capability evidence vs requirement, kept separate from formal eligibility; tasks improve an existing project first.
5. Preparation steps labelled "ATLAS advice: not stated by the organisation", each built on a project the student already has (enforced by a test).
6. Entry-route list with an evidence level on every route; student statements are never presented as sources (enforced by a test).
7. One status command and three application briefs (SRFP, MLH, GSoC; the MLH Open Source track shares the MLH brief).
8. Priority cap for deadlines with no year, so an unactionable posting cannot outrank open ones.

## 4. Deliberately rejected or deferred
| Feature | Decision and reason |
|---|---|
| Organisation / company intelligence database (M8) | Rejected: the three actionable programmes each have one operator whose pages are already captured; no decision depended on more. Revisit only if a source for new routes appears. |
| ML ranking, neural networks | Rejected: 7 records, zero outcomes. The heuristic's components are visible. |
| Learning from outcomes (M10 item 9) | Deferred: no application has been submitted, so there is nothing to learn from. The `applications` table records status and notes for when there is. |
| TREG | Deferred: still unidentified (name, official URL or registry name, invocation, licence needed). Nothing installed. |
| Outreach / email automation | Rejected: no approval, low value against three real routes. |
| Broader crawling (Lever, Indian startups, quant, economics, consulting) | Deferred: source access, not code, is the limit (shell and fetcher blocked; Lever blocked in the cloud browser). |
| Universal multi-user features | Frozen, not removed: working, tested and reversible. |
| Publishing ATLAS as a public repository | Deferred: needs your approval (no new repository was authorised). |
| Installing pitwall-f1's optional extras (torch etc.) to turn its skips into passes | Skipped: it would add large downloads for little extra evidence. |

## 5. Test results and migrations
- Full suite: **185 passed** (171 at the start of this run; 163 at the end of M6).
- New this run: real-capture extraction tests (9), readiness/capability/route integrity tests, full migration chain test, and regression tests for the defects below.
- **Migrations:** dev DB at revision **0005**. Tested: schema equals models after upgrade; upgrade preserves data; legacy DB adoption; 0003 both ways; 0005 down and up with an application row preserved; full chain downgrade to 0001 and upgrade to 0005 with data preserved.
- **Mutation tests** on the critical logic, five deliberate breaks, all caught: unknown eligibility earning points; a passed deadline treated as open; a year-less deadline made actionable; apply_immediately without an actionable deadline; a closed deadline reported open.
- Defects found this run and fixed with tests: labelled "Application deadline: <date>" lines (with and without a final full stop) read as headings; "Applications close: <date>" not read; year-less ranges; discussion periods read as programme dates; "Coding begins" not read as a start; the word "Fluent" matched as the ANSYS Fluent skill; spelled-out "eighteen (18) years of age" not read; "eligible to work in the country" not read; unresolved-year postings ranked above open ones.

## 6. Real-world validation (what was and was not validated)
| Item | Evidence | Date read |
|---|---|---|
| JNCASR SRFP 2027 (open, 15 Jan 2027) | official programme page + portal page, browser transcription | 2026-12-17 (during M6; **not re-read in this run**) |
| MLH Software Engineering and Open Source tracks (open, **4 Jan 2027**) | official programme pages + application page, browser transcription | 2026-12-17, re-read in this run |
| GSoC 2027 (15-30 Mar; coding from 24 May) | Google timeline + rules pages | 2026-12-17 (M6; not re-read) |
| Science Academies SRFP (closed 30 Nov 2026); TIFR VSRP (2026 cycle shown; **2027 call not announced**); Anthropic Fellows (deadline year unstated; US/UK/Canada work authorisation) | official pages | 2026-12-17 (M6) |
| pitwall-f1 repository | files read and its tests run by ATLAS: 403 passed, 2 failed, 23 skipped (missing optional extras) | 2026-12-17 |
| PFMS (Finance-Tracker) | files read; no LICENSE file; **tests not run** (needs Django and a database) | 2026-12-17 |
| Other projects (chess bot, market terminal, vit-sim, tyre TCAD, exam trainers, ATLAS, solar-cell research) | **self-reported only** | n/a |

None of this is live validation by ATLAS's own fetcher, which is blocked by the network proxy. Browser captures are text I transcribed from rendered pages.

## 7. Application and contribution readiness (from `docs/DEMO_STATUS.txt`)
- **MLH (two tracks, one form), closes 4 Jan 2027, 18 days:** 7 open items each. Decision first: 20 hours a week against your VIT Winter Semester. Then confirm age, English, time zone and workload, and have a public repository you can explain line by line (the interview "talk[s] through some code with one of our mentors").
- **SRFP, closes 15 Jan 2027, 29 days:** 9 open items. Your marks (aggregate, core subjects, Class X, Class XII, previous semesters) and referee are the blockers. ATLAS cannot decide eligibility until the marks are in your profile.
- **GSoC, 15-30 Mar 2027:** 7 items, first due 18 Feb. Contribution period 18 Feb - 14 Mar.
- **Capability:** pitwall-f1 covers "code proficiently" and open-source expectations at the strongest level ATLAS can record (tests run). No evidence yet for the SRFP research interest (your solar-cell research is self-reported and has no written artefact) or a GSoC proposal.
- **Highest-leverage preparation, all on existing projects:** the one-to-two page solar-cell note and a runnable notebook; making pitwall-f1's core test command obvious in its README; a LICENSE decision for Finance-Tracker.

## 8. Known limitations
- Two real applications; breadth is limited by source access and by first-year eligibility.
- Captures are transcriptions; SRFP, GSoC and the closed items were not re-read in this run, so re-read the official page on the day you apply (the checklist says so).
- MLH's two tracks appear as two opportunities but are one application; do not count them twice.
- Profile gaps keep every real item at class B: marks, CGPA and scale, citizenship, work authorisation, age, experience.
- The solar-cell route depends on your own statement; ATLAS has no document about the facility.
- The score is a heuristic with 40-90% coverage; it is not a probability of acceptance.
- The date logic is regex-based; new page styles will expose new gaps, which is why every real capture now runs in a test.

## 9. Security and permission review
- No secrets committed or exposed. The only credential-like string is the local development database password in `config.py`, `conftest.py` and one script docstring; it is pre-existing, local-only and should be set through `DATABASE_URL` anywhere else.
- `data/self_reported.json` holds your project descriptions and GitHub account name. There is no git repository here; do not publish this directory unreviewed.
- robots.txt, terms and access limits respected; Lever block and proxy denials not bypassed or retried; no CAPTCHA or authentication touched.
- Nothing submitted or sent. ATLAS cannot record "applied"; only you can. No installs: pitwall-f1's tests ran with `PYTHONPATH` and the packages already present.

## 10. Does ATLAS accomplish the mission better than at Milestone 6?
Yes, in a narrow but real way. At M6 it said "potential match" and gave MLH no deadline. Now it gives dated, source-cited blockers per application, found a deadline M6 got wrong, measures one project's reproducibility, separates formal eligibility from capability, and refuses to claim more than the evidence supports. It has not found more opportunities, and it cannot until the profile is filled in, more pages become readable, or you supply them.

## 11. What I need from you
1. **Decision:** whether you can give MLH 20 hours a week during the Winter Semester. If not, skip it and say so; the checklist will carry that decision.
2. **Data:** marks (aggregate, core subjects, Class X, Class XII, previous semesters), CGPA and scale. This moves SRFP from class B to a clear answer.
3. **Approval, only if you want it:** publishing ATLAS or any repository, or contacting anyone.
