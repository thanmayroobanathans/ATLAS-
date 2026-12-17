# Milestone 5B — discovery report (2026-12-17)

## 1. Network routes
| Route | Result |
|---|---|
| Shell / curl / ATLAS Fetcher (agent proxy) | Blocked (HTTP 403, host not allowed). Not retried, per the proxy README. GitHub API and ATS JSON APIs are therefore unavailable from the shell. |
| Cloud browser | Works on public pages (Anthropic Greenhouse, JNCASR, SRFP portal, MLH). Returns rendered text, not raw HTML. Blocked by Lever ("Your request was blocked."). |
| WebFetch | Works; a model summary of a stored copy. Used for triage only, never as evidence. |
| WebSearch | Works; results are aggregators (tier D pointers). |
| Connectors | Gmail, Drive, Apollo, Vercel and similar are present; none provides public opportunity data. Not used. |
| Saved HTML import | Works (`POST /api/snapshots/import`, never live). |

Added `atlas/sources/capture.py` (`browser_capture` retrieval, live, labelled as rendered text and not ATLAS's fetcher) and `scripts/register_capture.py`. The import endpoint now uses the same code. Text captures are in `captures/`.
Caveat: `captures/srfp_2027.txt` combines the JNCASR page with the "Deadline: 15 Jan 2027" line from the separate official portal page (srfp.aitchnu.tech, a vendor domain). The snapshot URL is the JNCASR page only.

## 2. TREG
Not identified, not installed. Needed: its exact name, the official repository or package registry URL, how it is invoked (CLI, library or API), and its licence. The adapter stays pending.

## 3. Live validation (5 required source types)
| Type | Status |
|---|---|
| Greenhouse board | Done: Anthropic board and Fellows posting read. (Interview Kickstart board: "no longer active", an aggregator lead that was stale.) |
| Lever board | **Not done**: Lever blocked the cloud browser. Needs saved HTML from the user, or Lever hosts allowed for the shell. |
| University research programme | Done: JNCASR SRFP 2027. |
| Indian startup careers page | **Not done**: the SuperKalam YC URL returned 404 and no other startup page was read. |
| Official AI research programme | Done: Anthropic Fellows; MLH Fellowship also read. |

Extraction compared with the page text:
- SRFP: right on education level, enrolment, discipline, 65% marks, mathematics, years 1–3. Missed: the 60% previous-semester threshold, Class X/XII marks as separate rows, stipend, and the April–July term. The 15 Jan 2027 deadline was missed until two extractor fixes (below).
- MLH: right on 12 weeks, end date, term, rolling, remote. Missed: the 25 Jan start date and the 20 h/week and age conditions.
- Anthropic: work authorisation and rolling were read. Known fault: "apply by October 30" has no year, so it was rolled forward to 2027-10-30 (flagged `year_assumed`, low confidence), but the page's January cohort deadline has passed.
- Tier of the Anthropic posting is D because its Greenhouse board is not a configured ATLAS source, even though the page is Anthropic's own.

Fixes made, with 1 new regression test (145 tests pass): a `Label: ...` mid-line was treated as a heading and dropped the sentence's text; date facts in promotional ("about") text were skipped; "apply here by" was not a deadline cue.

## 4. Verified shortlist
The assessed profile is only what you gave: VIT Vellore, B.Tech Mechanical, year 1, graduating 2030, India. CGPA, citizenship and work authorisation are not recorded, so those checks stay "unclear". I wrote this profile into the dev database user, which held a test placeholder (BSc Biology, PCR).

| # | Organisation / opportunity | URL | Location | Class | Deadline | Fit | Evidence |
|---|---|---|---|---|---|---|---|
| 1 | JNCASR Summer Research Fellowship Programme 2027 | https://www.jncasr.ac.in/academic/fandeprogrammes/srfp/ | Bengaluru, April–July, ₹12,500/month | B (CGPA unclear) | 15 Jan 2027 | 68.4 | "First, second or third year of B.S./B.E./B.Tech." under Engineering Sciences; "at least 65% marks in aggregate"; "Only students who have studied Mathematics in both Class X and Class XII" |
| 2 | MLH Fellowship, Software Engineering, Spring 2027 | https://fellowship.mlh.com/programs/software-engineering | Remote, 25 Jan–16 Apr 2027, 20 h/week | B (no verifiable restrictions) | Rolling; closes "a few weeks before the start of each batch" | 35.1 | "open to both current and non-students with any educational background" |

Next actions: (1) check you meet the 65%/60% marks and Class X/XII mathematics conditions, then apply on the SRFP portal (₹500 fee) before 15 Jan; (2) review MLH's apply page. ATLAS does not submit.

Not actionable: Anthropic Fellows (AI Safety and Security): the January deadline has passed and it requires US/UK/Canada work authorisation with no visa sponsorship. It shows as class B only because work authorisation is not in your profile; treat it as ineligible.

Unverified leads (aggregator pointers, tier D, not read on official pages): Microsoft Explore (India, second-year students), Google Summer 2027 intern/Student Researcher roles, ICTS-TIFR (reported closed 15 Dec). GSoC and Outreachy are closed now per WebFetch triage, not original-page evidence. No Summer 2027 fintech, quantitative research, economics or startup postings were verified. **Speculative outreach: none produced.**

## 5. Permission needed
To reach the raw-HTML, hashed snapshots the architecture wants: allow the relevant hosts (Greenhouse, Lever, GitHub, target sites) for the shell under Settings → Capabilities network access, or give me saved HTML files. For Lever and an Indian startup validation I also need one named Lever board and one startup careers URL that load.
