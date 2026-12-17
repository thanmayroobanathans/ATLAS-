# ATLAS browser product: implementation plan

**Finding from inspection:** the backend already holds everything the product needs (assessment engine, evidence capture, readiness/applications, brief builder, auth, rate limiting). `frontend/` was empty. So the work is (1) one thin product API layer, (2) the browser app, (3) honest end-to-end verification. No backend module was rewritten.

## Decisions (and why)
| Decision | Reason |
|---|---|
| New `atlas/api/product.py` only; reuses `service.assess`, `brief.build`, `readiness`, `capability`, `capture.register` | The existing 185 tests cover those; the new layer only shapes, filters and groups their output. |
| One migration, `0006_contributions` (new `contributions` table) | The only screen with no storage was Contribution tracking. Referees are stored inside the existing `Application.readiness` JSON; interviews/offers/rejections use existing tables. |
| Five discovery buckets are computed, not stored | They are a pure function of the assessment (`product.bucket`), so they can never drift from the eligibility engine. Nothing is discarded for a skill or year gap. |
| React + TypeScript + Vite, hand-written dark CSS, HashRouter | No UI existed to reuse; Tailwind adds a build dependency without need; HashRouter lets FastAPI serve the built app with no SPA fallback. |
| The same FastAPI process serves the API and `frontend/dist` | One private service to deploy; credentials and the database stay server-side. |
| Live discovery: state its status from real `fetch_attempts`, and only ATLAS's own fetches count | Browser captures and pasted pages are labelled as such and never counted as live access. |
| Global search is keyword + a fixed synonym list, and the response says so | No semantic or graph claims are made. |

## Build order
1. Product API + tests (done: 18 tests, full suite 203 passing).
2. Frontend: shell, auth, global search, screens A–G, Settings.
3. Run it, drive it in headless Chrome through the real flow, capture screenshots, test failure/empty/responsive states.
4. Docs: operation, private deployment, limitations.

## Out of scope (per the freeze)
New ML, company databases, TREG, outreach automation, payments, scoring changes.
