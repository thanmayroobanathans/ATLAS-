# ATLAS Milestone 6: Application Execution and Discovery Expansion

Date: 2026-12-17. Nothing was committed, pushed, submitted or sent. No organisation was contacted.

## 1. Headline

- **Individually verified opportunities: 6, not 15.** The 15 target is **not supported by the sources I could read**, so the list is not padded. Reasons are in section 6.
- **Open and actionable now: 2** (JNCASR SRFP 2027, MLH Fellowship Spring 2027). **Preparable now: 1** (GSoC 2027, opens 15 Mar 2027).
- Three application briefs are in `docs/applications/`; ranked shortlist in `docs/applications/SHORTLIST.md`.
- Tests: **163 pass** (144 earlier + 19 new in tests/test_m6.py).

## 2. Part A: Milestone 5B defects, fixes and regression tests

| # | Defect | Fix | Regression test (tests/test_m6.py unless noted) |
|---|---|---|---|
| 1 | Closed/expired opportunities could rank as actionable | `deadline_state` closes on any passed dated deadline even if "rolling" is also stated; `choose_queue` needs `actionable is True` for apply_immediately | passed dated deadline closes even with rolling; ended programme closed; unknown deadline not actionable |
| 2 | Unknown eligibility counted as eligibility | an `unclear` mandatory condition earns 0 points (was 0.5); class B can never reach apply_immediately | unclear earns no eligibility points; class B never reaches apply_immediately |
| 3 | Source URL not preserved per requirement | multi-page postings carry `@@PAGE <url>` markers; each requirement keeps the URL of its own page and is claim-checked against that page's snapshot | per-requirement source URL on multi-page capture |
| 4 | Missing deadline year rolled forward | a year-less deadline is stored as `{date: None, month, day, year_unresolved: True}`; state `unresolved_year`, not actionable | yearless deadline unresolved; written-year deadline still resolved |
| 5 | Mandatory conditions missed | thresholds (65% and 60% previous-semester), workload (hours/week, full-time), age, language, time-zone commitments extracted as mandatory-capable kinds that evaluate only to "unclear / needs your confirmation" | both thresholds; workload; age; language; timezone; full-time |

Found while loading real official pages (each has a regression test): "Deadline:" text lost when after a sentence on the same line; "eighteen (18) years of age or older" not read as an age; "eligible to work in the country" not read; "Date: ... application deadline" label-after-date not read as a deadline; "Coding officially begins" not read as a start; "Jan 25 - Apr 16, 2027" start year; a discussion period (Feb 18 - Mar 14) was wrongly becoming a programme start/end; the word "Fluent" was matching the ANSYS Fluent skill.

**Disclosure on "preserve all existing tests":** two earlier tests asserted the roll-forward that defect 4 explicitly requires removing (`test_year_less_dates_are_flagged_as_assumed`, `test_open_deadline_rolling_and_year_less_deadline`). I changed their assertions deliberately; no other existing test was altered. The hard-constraint mutation tests are untouched.

## 3. Evidence routes and provenance

| Route | Result | Provenance label |
|---|---|---|
| Cloud remote browser (rendered public pages) | worked for JNCASR, srfp portal, MLH, Google GSoC timeline and rules, IAS announcement PDF (text), TIFR | `browser_capture`: text I copied from the rendered page, stored with `retrieval=browser_capture`, shown separately from fetched snapshots in the source report |
| ATLAS Fetcher / shell | blocked by the agent proxy (403); not retried, not bypassed | none |
| Lever | blocked in the cloud browser ("Your request was blocked."); not bypassed | none |
| WebFetch / WebSearch | summaries and aggregator pages | triage only; never used as evidence |

`captures/*.txt` hold the captured text and are loaded by `scripts/load_captures.py` (idempotent). **Caveat:** a browser capture is text transcribed by me from the rendered page, so it is evidence of what the page showed to my browser on 2026-12-17, not a byte-exact copy of the HTML.

## 4. Verified, partially verified, unverified

### Verified (official page read; stored as a snapshot)
| Opportunity | Status for you | Evidence |
|---|---|---|
| JNCASR SRFP 2027 (Bengaluru, Apr-Jul 2027) | **Open; deadline 15 Jan 2027** (portal page) | programme page + portal page, each requirement keeps its own URL |
| MLH Fellowship, Software Engineering, Spring 2027 (remote, 25 Jan - 16 Apr) | **Open, rolling** | MLH programme page |
| Google Summer of Code 2027 | **Not open until 15 Mar; closes 30 Mar 2027 18:00 UTC; coding from 24 May** | Google timeline + rules pages |
| Science Academies SRFP 2027 | **Closed 30 Nov 2026** | IAS announcement PDF |
| TIFR School of Mathematics VSRP | **No 2027 call yet** (page shows the 2026 cycle, closed 6 Mar 2026); a 2027 call is *not announced* | TIFR page |
| Anthropic Fellows (AI Safety & Security) | **Not actionable**: deadline "October 30" has no year, role requires US/UK/Canada work authorisation, no visa sponsorship | Greenhouse posting |

Source-tier note: ATLAS tiers GSoC as D, because `summerofcode.withgoogle.com` is not the registrable domain of the configured organisation. It is Google's own site and I read the Google pages directly, but I did not weaken the tier rule to raise it.

### Partially verified
- MLH Fellowship **Production Engineering (SRE)** and **Web3 Engineering** tracks: listed on the official homepage only; track pages not read.
- GSoC rules: "student or a beginner to open source" is read by ATLAS as an inferred education condition only; it is shown in the brief but not scored as a hard condition.

### Unverified leads (third-party aggregator results only; not counted)
IIT Madras Summer Fellowship (reported 3rd year and above), TIFR NCRA VSRP, TIFR Hyderabad, ICTS LTVSP (final year), IIIT-B SRIP (2nd year complete), IIT KGP GRISHMA (3rd year and above), Cohere Labs Scholars, Microsoft Explore (2nd year), AI4Bharat Summer of Code, IKDD Uplink. Most appear to exclude first-year students; none was confirmed on an official page.

## 5. Ranked shortlist (transparent scoring; heuristic, not a probability)
See `docs/applications/SHORTLIST.md` and the per-component table in each brief. Current order: SRFP 62.2, GSoC 37.7, MLH SWE 35.7, Anthropic Fellows 25.9, then Science Academies and TIFR VSRP at 0 priority (closed). Coverage is 40-90%; unknown components are excluded, not scored.

Pipelines: **Winter 2026-27**: MLH SWE (start 25 Jan). **Summer 2027**: GSoC (start 24 May). SRFP is **unscheduled** because the page gives months but no year; I treat it as Summer 2027 only as a human reading of the title "SRFP-2027", and say so in its brief.

## 6. Why 15 verified opportunities were not reached

1. **Few first-year-eligible programmes.** Most Indian research fellowships and big-tech internships I could find require 2nd or 3rd year or final year. Listing them as candidates would be padding.
2. **Cost and limits of reading official pages.** The cloud browser returns the whole page snapshot for every navigation, so each page consumed a large share of the working budget; I prioritised pages that could become applications.
3. **Shell and Fetcher are blocked** by the agent proxy; saved pages from you would remove this limit.
4. **Lever** is blocked in the cloud browser; **Indian startup careers pages** I tried were dead (Interview Kickstart board inactive; SuperKalam job 404) or unreadable.
5. **Areas not yet covered by any verified source:** quantitative research/fintech, economics/policy research, business strategy/consulting, data science/analytics. I did not find an official first-year-eligible page for these, and I did not fabricate one.

## 7. Remaining blockers and exact reasons

- **Your profile lacks:** CGPA and scale, the percentages SRFP asks for (aggregate, core subjects, Class X, Class XII, previous semesters), citizenship, work authorisation, experience, age, and skills (`tech_skills` is empty). Until you add them ATLAS cannot move SRFP/MLH/GSoC from class B to A.
- **MLH 20 h/week for 12 weeks overlaps your VIT Winter Semester;** only you can judge the trade-off against your A+ goal.
- **SRFP referee:** you need a faculty referee before 15 Jan 2027.
- **GSoC:** organisations and ideas are published on 18 Feb 2027.
- **TREG** remains a pending adapter. I need: its exact name, the official repository/package URL or registry name, how it is invoked (CLI/library/API) and its licence. I have not guessed or installed anything.
- **To expand discovery I need one of:** (a) network access for the shell to named hosts (Settings, Capabilities, network access), or (b) saved HTML/PDF pages you download, imported through `POST /api/snapshots/import`, or (c) a named Lever/Greenhouse board or Indian startup careers URL that loads.

## 8. Files
`atlas/eligibility/extract.py`, `atlas/scoring/{evaluate,score,service}.py`, `atlas/sources/{capture,importer}.py`, `atlas/api/sources.py`, `atlas/reports/source_report.py`, `scripts/{load_captures,application_packs}.py`, `captures/*.txt`, `tests/test_m6.py`, `docs/applications/*`, this report.
