# ATLAS India

ATLAS finds internships, research programmes and fellowships on official sources, India first, and shows the evidence for each one.
It never invents an opening, never predicts acceptance, and never applies or sends anything for you.

**Website:** https://thanmayroobanathans.github.io/ATLAS-/ (updated daily by GitHub Actions)

## What the labels mean

| Label | Meaning |
|---|---|
| Open | The official source shows a current deadline or a live listing with a way to apply |
| Upcoming | The official page says applications are not open yet |
| Not confirmed open | The programme exists, but the page gives no current dates |
| Lead only | No opening is advertised |
| Not seen recently / Closed | Gone from the source for more than 3 days / closed or past its deadline |

"Evidence n/100" rates how complete and recent the evidence is. It says nothing about your chances.

## Two parts

- **Public website:** `scripts/gh_discover.py` runs in GitHub Actions, stores results in `public-data/atlas.db` and publishes `site/`. Public data only.
- **Private app:** FastAPI and React, on your own computer or phone. Holds your profile, eligibility checks, applications and outreach drafts.

## Run it

Private app (needs Python 3.12+, Node 22 and a database set in `DATABASE_URL`; see [docs/BROWSER_PRODUCT.md](docs/BROWSER_PRODUCT.md)):

```bash
pip install -r requirements.txt
```

```bash
scripts/run.sh
```

On an Android phone: [docs/TERMUX_DEPLOYMENT.md](docs/TERMUX_DEPLOYMENT.md). Website set-up and topic searches: [docs/GITHUB_WEBSITE.md](docs/GITHUB_WEBSITE.md).

Tests, on SQLite:

```bash
ATLAS_TEST_DATABASE_URL=sqlite:////tmp/atlas_test.db python -m pytest -q --ignore=tests/e2e
```

Sixteen tests need `data/self_reported.json`, a private file that is not in the repository, and fail without it.

## Add an Indian source

Edit `atlas/discovery/india_sources.json`. Each entry has an organisation, category, official page, fields and `url_basis` (how the address was checked).
Set `programme` when the page itself describes one programme; leave it out when the page is a list of links.
ATLAS obeys robots.txt, stays on the official domain, and logs every attempt.

## Known limits

- PDF adverts and pages built with JavaScript are not read.
- Company names in the registry are organisations to look at. ATLAS does not check them yet.
- Extraction can be wrong. Check the official page before you act.

Design decisions: [docs/DECISIONS.md](docs/DECISIONS.md).
