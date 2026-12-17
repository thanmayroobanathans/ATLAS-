# Milestone 5 plan: live discovery, real-world validation, source intelligence

## Preconditions found (checked, not assumed)
1. **TREG is not available here.** No package, binary, repo file or past chat mentions it (searched the repo, pip/pipx/npm, PATH, filesystem, past chats).
   Its capabilities are therefore unknown and nothing has been integrated or claimed about it.
2. **This workspace cannot fetch the live web.** The sandbox proxy refuses (HTTP 403 "network settings don't allow this host") every site tried:
   boards-api.greenhouse.io, github.com, a university, an Indian university and an Indian startup. ATLAS's own polite fetcher therefore cannot
   produce snapshot-grade evidence. Not retried, per the standing directive.
3. The only web path is the WebFetch tool, which returns a model-written summary of a (possibly cached) copy, not the original HTML. It cannot
   be stored as a reproducible page snapshot and will not be used as evidence.

Consequence: the completion criterion ("examined real permitted sources, stored reproducible evidence") cannot be met until (a) TREG is identified
and (b) hosts are allowed. No live results, counts or "real" opportunities are reported, and none will be fabricated.

## Work that does not depend on either (starts once unblocked, ~1 session)
- Migration `0004`: per-claim verification on requirements (source tier A-D, `claim_check` = supported / not_found_in_snapshot), `fetch_attempts`
  (url, status, failure kind, robots decision, timestamp) so failures are recorded rather than dropped, `opportunity_snapshots` (raw body hash + stored body).
- Source registry with trust tiers: A official organisation, B official university/programme, C reputable third-party, D unverified.
  Tier caps claim status (C/D never `verified`); an official page still has each claim checked against its own excerpt.
- Extraction-validation harness: gold annotations per snapshot -> precision/recall per field (year, graduation, citizenship, CGPA, work auth, remote, deadline, duration).
- Source adapters: JS-rendered pages recorded as `unrenderable` (never guessed), JSON-LD `JobPosting`, GitHub repo tables, and a TREG adapter once its interface is known.
- Report generator (sources examined / fetched / failed, organisations, postings, research, A-E counts, missing info, accuracy issues) and per-opportunity
  application briefs (relevance, eligibility, gaps, requirements, preparation, official channel, deadline, next action; nothing sent).
- Profile-completeness report from `/student/readiness` (unknown stays unknown).
- Tests on sanitised snapshots, labelled fixtures, never described as live validation. All 118 existing tests and the gate mutation checks stay.


---
## Status after the offline work (this session)
Implemented and tested without any live network access: migration 0004; trust tiers A-D; per-claim snapshot verification; recorded fetch attempts and
snapshots; `unrenderable` detection; snapshot import (user-supplied pages, never live); TREG as a pending adapter; labelled-snapshot harness
(`scripts/validate_snapshots.py`, 15 synthetic cases, report in `MILESTONE5_SNAPSHOT_EVALUATION.md`); application briefs; profile-completeness report;
source report (`GET /api/reports/opportunities`, `scripts/source_report.py`). Details: `API_M5.md`, `DECISIONS.md` 26-33.

## Remaining blockers (unchanged by this work)
1. TREG: name, official source and interface are unknown. It stays a pending adapter.
2. Network: the sandbox still refuses public hosts. No live page has been fetched, so there are zero live snapshots, zero real opportunities and
   `live_validated` is false everywhere. Allow hosts in Settings > Capabilities (network access) or import saved pages with `POST /api/snapshots/import`.
3. Once reachable: test a SMALL number of official sources first (one ATS board, one university programme page, one company careers page), check
   `GET /api/fetch-attempts?live=true`, then read the source report. Do not move to automated outreach until that validation is done.
4. The Greenhouse/Lever/Ashby parsers have only been tested against fixtures shaped like their documented formats, not the real services.
