# ATLAS browser product: operation, deployment, limits

## Start it (this machine only)
```
scripts/dev_db.sh                       # development PostgreSQL (port 5433), if you use the dev database
python scripts/set_password.py you@example.com   # once; prompts, nothing echoed
scripts/run.sh                          # builds the app on first run, serves http://127.0.0.1:8000
```
Open `http://127.0.0.1:8000`, sign in. Migrations run automatically at start-up. `scripts/run.sh` binds `127.0.0.1` unless `ATLAS_HOST` says otherwise.
Development with hot reload: `cd frontend && npm run dev` (port 5173, proxies `/api` to 8000). Rebuild: `cd frontend && npm run build`.

## Private deployment (not done; needs your approval)
1. A small Linux host or VM you control; PostgreSQL 16; Python 3.13; Node 22 (build only).
2. Environment: `DATABASE_URL`, `ATLAS_SECRET_KEY` (long random; keep it out of Git), `ATLAS_ALLOW_REGISTRATION=false` **after** your account exists, `ATLAS_HOST=127.0.0.1`.
3. Run `scripts/run.sh` under systemd (or a container). Keep the app on loopback.
4. Reach it privately: Tailscale/WireGuard (nothing exposed), or a reverse proxy (Caddy/nginx) with HTTPS **and** an extra access layer (VPN or the proxy's own login). Never expose PostgreSQL or the shell.
5. Back up the database (`pg_dump`) and `data/.secret_key`; losing the key invalidates stored encrypted settings.
Built-in protections: bcrypt passwords, signed expiring tokens, per-IP rate limiting, strict security headers, every record scoped to its owner (tested), inputs validated, the browser never holds a provider key.

## What the browser product contains
Overview, Opportunity discovery (five buckets, filters, compare, track), Opportunity profile (deadline and programme dates with source quotes, mandatory/preferred requirements with evidence, verification, last-checked, skills, next action), Organisations, Research, Capability, Application workspace (brief, note-gated checklist, referees, interviews, outcomes, explicit "I submitted this"), Contributions, global search, Settings (your facts, discovery sources and run, import an official page, system status, password, data export).

## API added (`/api/product/*`, all authenticated)
`overview`, `opportunities`, `opportunities/{id}`, `compare`, `opportunities/{id}/save`, `import`, `search`, `organisations[/{id}]`, `research`, `capability`, `contributions` (CRUD), `workspace[/{id}]` with `item`, `status`, `applied`, `referees`, `interviews`, `outcome`, `notes`, `system`, `account/password`. Existing routes (`/sources`, `/search`, `/profile`, `/account/export`) are reused unchanged. One migration: `0006_contributions`.

## Real source integrations
- Stored evidence: 13 page snapshots from 7 official programme pages, each labelled `browser_capture` (transcribed from a rendered page by a person-operated browser; not fetched by ATLAS).
- Discovery adapters (existing, reusable): Greenhouse, Lever, Ashby, RSS, careers page. Added through Settings; they respect robots.txt, rate limits and SSRF rules and record every attempt including refusals.
- Import-from-official-page: stored as `imported`, never `live`.
- TREG: pending until its identity and interface are supplied.

## Tests
Backend: 203 passing (185 before this phase + 18 new in `tests/test_product.py`). Browser, real headless Chrome: `tests/e2e/browser_e2e.py` — 16/16 read-only steps on the real data, 13/13 mutating steps on a throwaway database clone (results in `docs/E2E_RESULTS_*.txt`, screenshots in `docs/screenshots`). Covered: login (wrong and right password), global search, discovery, profile and evidence, compare, organisations, research, capability, workspace, contributions, settings, tablet (820 px) and phone (390 px) overflow, API unreachable and 500 states with retry, expired token, empty states, cross-user isolation, persistence after reload, no console errors.

## Known limitations (stated, not hidden)
- **Live discovery has never succeeded from this server.** The sandbox's network policy blocks outbound requests to external sites, so every opportunity currently stored came from browser captures. The UI reports this from real attempt records. Run ATLAS on a machine with normal internet access to exercise the adapters.
- The URL `http://127.0.0.1:8000` is reachable only inside the sandbox it runs in. Using it from your own device needs the private deployment above.
- Search is keyword matching with a fixed synonym list, not semantic search or a knowledge graph.
- Organisation research is empty: only facts from opportunity pages are shown. No publications or laboratories are recorded.
- Extraction is not perfect. Example: on the SRFP page a mandatory "education level: undergraduate" condition is backed by a quote about the referee letter. Always compare against the official page before acting.
- Nothing is "Apply now" because your marks, citizenship and work authorisation are blank; fill them in Settings and assessments update.
- Browser-capture snapshots can go stale; re-check the official page before acting.
- Nothing was committed, pushed, deployed or sent.
