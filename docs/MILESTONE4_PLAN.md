# Milestone 4 plan: eligibility, scoring, prioritisation

## Findings from the audit (before any change)
- Reusable as-is: `intel.profile.build_profile/relevance/_terms` (company credibility + term overlap), `dedup.upsert_opportunity`, `tasks`, `audit`,
  the Milestone 3 pattern "evidence row tied to a source + deterministic extractor + rebuild()".
- Gaps: Profile lacks graduation_year / citizenship / cgpa / experience_years / work_authorisation; `Match` lacks classification/queue/pipeline;
  `Application` has no API and uses pre-spec statuses; no requirement storage; discovery's HTML->text flattens structure (headings, bullets), which
  is exactly what separates mandatory from preferred requirements.

## Design
1. **Requirements are evidence.** `opportunity_requirements` rows (kind, level mandatory|preferred|inferred, value, source_url, excerpt, confidence,
   status). *Unknown* = a kind with no row (computed, never stored as a requirement). The extractor is a pure function of the stored posting text
   so `rebuild` can prove reproducibility, as for company evidence.
2. **Eligibility is a hard gate, scoring is separate.** `assess()` evaluates only mandatory requirements. A violation makes the class C only if the
   requirement is `verified` AND `high` confidence; weaker evidence yields B ("possible disqualifier"). Unstated != mandatory. Skills never
   disqualify (they route to "build skills").
3. **Score /100 over the suggested weights, over known components only**, with `coverage` reported; unknown components are not zero-filled or
   guessed. priority_score = 0 for C; D is capped; E (speculative) is capped and scored on company relevance only.
4. **Two pipelines** (winter 2026-27, summer 2027) assigned from dates/season evidence; default windows are *assumed* constants and labelled so.
5. **Seven queues + one explicit non-actionable bucket ("closed")**, each with written inclusion criteria, evaluated in a fixed precedence.
   Company-level leads (no vacancy) come from Milestone 3 relevance and are read-only until the user explicitly turns one into a speculative record.
6. **Skill-gap** consolidated across strong opportunities, ranked by how many opportunities a skill unblocks.
7. **Tracker**: applications API with the spec statuses; ATLAS never sends anything; `applied` needs an explicit confirmation flag.
8. **Migration 0003** (Alembic only): new table + columns with server defaults + data mapping of old application statuses.

## Tests (real Postgres via migrations; fixture postings only)
year rules, graduation year, citizenship/work authorisation, remote vs location, missing info, conflicts, mandatory vs preferred skills,
expired deadlines, speculative, score consistency, provenance, reproducibility, plus adversarial "great match + one hard blocker" cases.
