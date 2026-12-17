# Milestone 5 API (all under /api, bearer token required)

| Method / path | Purpose |
|---|---|
| `GET /sources/adapters` | `available` source kinds and `pending` adapters (TREG) with the reason |
| `GET /fetch-attempts?outcome=&live=` | every retrieval attempt incl. failures; `summary` counts by outcome |
| `GET /snapshots/{id}?include_body=` | snapshot metadata (hash, retrieval = fetcher / imported, `is_live`) |
| `POST /snapshots/import` `{url, html, company_name, website}` | store a page you saved yourself; registers a posting only from JobPosting JSON-LD or an internship-titled heading; otherwise returns `reason` (`no_posting_detected` / `unrenderable`). Never live |
| `GET /opportunities/{id}/brief` | application brief: relevance, eligibility, skill gaps, requirements, preparation, official channel + tier, deadline, evidence gaps, next action. `sent_anything` is always false |
| `GET /briefs?limit=5` | briefs for the top-priority CONFIRMED vacancies (refresh matches first); speculative leads excluded |
| `GET /student/completeness` | known/missing eligibility facts, percentage, and how many stored mandatory requirements each missing fact leaves unclear |
| `GET /reports/opportunities?format=md` | source report: sources, fetches, failures by outcome, organisations, confirmed postings vs speculative targets, class and tier counts, evidence origin, missing information, extraction issues. `live_validated` is true only with a live snapshot |

Requirement rows (`/opportunities/{id}/assessment` -> `requirements`) now include `source_tier`, `claim_check`, `snapshot_id`.
Config: `ATLAS_PROGRAMME_DOMAINS`, `ATLAS_REPUTABLE_DOMAINS` (comma-separated registrable domains; both default to empty).
