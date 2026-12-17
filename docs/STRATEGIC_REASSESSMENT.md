# Strategic reassessment (start of Milestones 7-10), 2026-12-17

## What I inspected
Repository (about 8,900 lines of Python, 163 tests), four Alembic migrations (0001-0004), milestone reports 4-6, the dev database, the six stored official-page captures, the three application briefs, and the real network routes (cloud browser works on public pages; shell and ATLAS fetcher are blocked by the agent proxy; Lever is blocked).

## Facts that decide the strategy
1. **Real output of six milestones: two open opportunities** (JNCASR SRFP 2027, MLH Fellowship Spring 2027) and one that opens in March (GSoC 2027). Only these matter to the student's next 90 days.
2. **The scoring/eligibility engine is not the bottleneck.** It is already stricter than the evidence supports (unknown never counts as eligible; hard gates are mutation-tested). More work there has low return.
3. **The bottleneck is (a) source access, (b) the student's own missing data, (c) packaging of existing capability.**
   - The profile has no marks, CGPA, citizenship, work authorisation, age or skills, so every real opportunity is stuck at class B.
   - `applications`, `projects` and `skills` tables exist and hold **0 rows**. The tracking and capability layers were designed but never used; no code reads the Project/Skill tables for readiness.
   - The student has told the assistant about substantial existing work (pitwall-f1 prediction engine, PFMS finance app, market terminal, vit-sim, tyre-temperature TCAD project, exam trainers, ATLAS itself). It is self-reported and not yet verified by ATLAS, but it means **competence evidence mostly exists; what is missing is public, documented, reproducible packaging**.
4. **Formal eligibility and capability readiness were being conflated.** SRFP asks for percentages; GSoC and MLH ask for demonstrable code. These are different questions and need different evidence.
5. **Deadlines are the real risk.** SRFP closes 15 Jan 2027 (portal). MLH closes "a few weeks before" a 25 Jan start, so its true close could already be near, and its page states no date.

## Challenges to the previous plan
| Assumption | Verdict |
|---|---|
| ATLAS is a universal internship platform | Rejected. The mission is one person entering technical/research work. Multi-user features are not extended. Existing ones are kept (reversible, tested), not rewritten. |
| More discovery breadth = progress | Rejected. First-year-eligible programmes are scarce; the count is not a goal. |
| Rich company database | Deferred. No demonstrated use case beyond three programme operators; the existing `companies` table is enough. |
| Machine learning for ranking | Rejected. There are 6 records and no outcomes; a heuristic with visible components is the right tool. |
| TREG | Deferred. Identity still unknown. |
| Automated outreach | Rejected for now; unapproved and low value against 3 real routes. |

## What to build (each: problem, expected improvement, simplest implementation, alternatives, cost, acceptance)
1. **Readiness tracker** (M7). *Problem:* nothing records what the student still has to do before 15 Jan. *Improvement:* a per-application checklist with owner, due date and evidence, auto-seeded from the stored requirements and the "needs your confirmation" items. *Simplest:* reuse the `applications` table plus one reversible migration adding a `readiness` JSON column; a service plus CLI. *Alternatives:* a new table (heavier), a markdown file (not queryable). *Cost:* about 200 lines. *Acceptance:* seeding is idempotent, completed items persist across re-seeding, an item cannot be marked done without a note, `submitted` is never set by ATLAS, migration up and down tested.
2. **Capability evidence vs requirement** (M9). *Problem:* skill gaps cannot be computed from an empty profile. *Improvement:* record the student's real projects and skills as **self-reported** evidence, compute per-opportunity capability readiness (separate from eligibility), and output "improve this existing project" tasks. *Simplest:* a small module over the existing `projects`/`skills` tables plus a curated, source-cited capability profile for each of the three actionable programmes. *Alternatives:* LLM skill inference (rejected: unverifiable). *Acceptance:* readiness never treats a self-reported claim as verified; tasks reference existing projects first.
3. **Contribution pathways** (M8, minimal). *Problem:* a vacancy list is the wrong abstraction for first-years. *Improvement:* name legitimate entry routes (GSoC contribution period, open-source programmes, a faculty research route) with their evidence and dates. *Simplest:* a pathways section in the status report, fed only from stored official captures. *Rejected:* an organisation intelligence crawler.
4. **One status command** (M10): a single report of deadlines, readiness, gaps and next actions, using real data.

## Success test against Milestone 6
At M6 the system said "potential match". At the end it must say, with evidence, exactly which items block each application, by when, and which existing project closes each capability gap. If it cannot, the milestones failed regardless of test count.

## Addendum after execution (2026-12-17)
- **The strategy held, and the first real recheck proved why it matters.** Reading MLH's application page (reached from MLH's own apply link) found a closing date, **4 January 2027**, that the programme page does not state. Milestone 6 had it as "rolling, no deadline", which would have cost the student 18 days of warning. Verification against primary pages found a real error; more scoring would not have.
- **Tests were not the evidence.** Two further extraction defects (labelled "Application deadline: <date>" lines read as headings; an unresolved-year deadline outranking open opportunities) were invisible to the existing 163 tests and found only by running real captures through the pipeline. They now have regression tests and a real-capture test file.
- **Capability evidence moved from claim to measurement.** The student's pitwall-f1 repository was inspected and its own test suite was run here: 403 passed, 2 failed, 23 skipped, all failures and skips from optional extras that are not installed. That is stronger evidence than "built phases 1-16" and it is stored as `TESTS RUN`, not as verified competence.
- **Rejected after investigation:** an organisation-intelligence database (no use case beyond three programme operators), machine learning (7 records, zero outcomes), outcome learning (zero submitted applications to learn from), TREG (identity unknown), outreach automation (no approval, three real routes), more discovery crawling (source access, not code, is the limit).
