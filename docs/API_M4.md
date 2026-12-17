# API additions in Milestone 4 (all under `/api`, all require a bearer token, all per-user)

Existing endpoints are unchanged. `PUT /profile` now also accepts `graduation_year`, `citizenship`, `work_authorisation` (list),
`cgpa`, `cgpa_scale`, `experience_years`. Leave a fact unset rather than guessing: unset facts make requirements *unclear*.

| Method & path | Purpose |
|---|---|
| `GET /student/readiness` | Profile facts that are missing and what each one stops ATLAS evaluating; the student's year of study today. |
| `GET /opportunities/{id}/assessment` | Full live assessment (below). Extracts/stores requirements first if needed. |
| `POST /opportunities/{id}/rebuild-requirements?apply=false` | Reproducibility check: recompute from the stored posting and report added/removed/changed. `apply=true` reconciles. |
| `POST /matches/refresh` | Assess every opportunity for you and upsert `matches` (classification, queue, pipeline, priority, inputs_hash, breakdown). Idempotent. |
| `GET /queues[?include_leads=false]` | The queues 1-7 plus `closed`, each with `criteria`, `count`, `items`. Company-level leads appear with `kind: "company_lead"`, `vacancy: false`. |
| `GET /queues/{name}` | One queue: `apply_immediately`, `strong_match`, `potential_match`, `build_skills`, `future_cycle`, `speculative_outreach`, `ineligible`, `closed`. |
| `GET /pipelines/winter` / `summer` | Pipeline items with `fits` flags (open now, accepting, short-term, accessible, first-year suitable). Summer adds `expected_windows` (estimates, only from earlier summer-cycle evidence). |
| `GET /skill-gaps` | Consolidated skill gaps over A/B opportunities, ranked by unlock count (+ `only_missing_skill_for`). |
| `POST /companies/{id}/speculative-lead` | Create a trackable *speculative* (class E) record. Never a vacancy. |
| `GET /applications/statuses` | The ten statuses. |
| `GET/POST /applications`, `GET/PATCH/DELETE /applications/{id}`, `POST /applications/{id}/refresh` | Tracker. Fields: organisation, position, application_url, deadline, eligibility, priority_score, status, resume_id, cover_letter_status, contact_id, follow_up_at, notes. |

## Assessment payload (abridged)
```
classification {code A-E, label, meaning, reasons[], is_vacancy}
score          {raw_score, priority_score, coverage, components{name:{weight,value,points,known,why}}, notes[], note}
queue          {name, n, title, why}            pipeline {pipeline, basis, windows_are_assumed, windows}
deadline       {state open|rolling|closed|possibly_closed|unknown, date, estimated, ...}
location_access{accessible true|false|null, mode, note}
checks[]       {kind, level, result satisfied|violated|unclear|gap, reason, req_id, excerpt, source_url, confidence, status, conflict}
requirements[] {id, kind, level, value, source_url, excerpt, confidence, status, method}
skill_gap      {possessed, partially_demonstrated, missing, missing_mandatory, relevant_projects, suggested_open_source, preparation_tasks}
missing_information[]  company{programme_state, relevance, credibility, conflicts, assumptions}  inputs_hash  as_of
```
Tracker rules: `409` when tracking an ineligible posting without `override_ineligible`, or a duplicate; `422` for `status: applied`
without `confirm_applied: true` (ATLAS never submits for you); `409` for `interview`/`accepted` before `applied`.
