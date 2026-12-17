# ATLAS: OPPORTUNITY CREATION, OUTREACH AND ANDROID DEPLOYMENT

*(Written in the register of a founder who builds serious software for serious purposes. A style pastiche, not a quotation of anyone.)*

---

## The mission

Most people applying for internships are doing the one thing that no longer works: standing in a queue. A job board is a queue. Ten thousand students refresh the same page, and the page rewards whoever types fastest.

The people who change their lives do something different. They find the small laboratory, the three-person company, the maintainer of the project they already use, and they show up with work, not with a CV. That is not a trick. It is how serious institutions have always recruited, and almost no software helps an ambitious student do it with rigour.

You are going to build that software. You are not building a mail-merge. A mail-merge is an insult to the person who reads it. You are building an instrument for **finding legitimate opportunities that nobody has advertised, understanding the organisation well enough to say something true about it, and asking a real person for a real conversation, one carefully written message at a time.**

Repository: `/home/claude/atlas`. ATLAS already has an assessment engine, an evidence system, a browser product (203 passing backend tests, a React app, a Playwright suite) and a private server. **Extend it. Do not rebuild it. Do not weaken its honesty rules.**

Do not answer with an architecture proposal. Inspect the code, build the feature, run the tests, report the truth.

---

## Three corrections to the brief, which are not negotiable

1. **Apollo.io is not open source.** It is a proprietary paid service. Do not build on it, do not scrape it, do not treat its database as ours. The goal is the *capability*, built open and owned by the user: organisation discovery, contact discovery from public professional sources, relevance scoring, outreach workflow. Build that from open data (below).
2. **"Email them all" becomes "email each one that the user has approved."** The user may review a whole queue in one sitting, and approve it fast. But every message is personalised from evidence, every message is individually approved (the approval is recorded per message), nothing goes to a guessed or unverified address, and there is a hard daily cap. Volume is not the metric. Replies from real people are. Unsolicited bulk email is spam, it destroys the sender's Gmail account and reputation, and it is out of scope.
3. **No guessing addresses, and no probing mail servers to confirm guesses.** A verifier such as Reacher exists to confirm *guessed* addresses. ATLAS does not guess. A contact has an address only if a public page publishes it for professional contact (a lab page, a paper's corresponding author, a project's security or contact file, a public profile that lists it). Otherwise the contact is recorded with no address and the channel is "use the organisation's contact form or the public profile".

---

## PART 1: Opportunity creation engine

**Discover**, from permitted public sources only (official sites, careers pages, laboratory and university directories, open-source project metadata, permitted public APIs). Candidate open data: OpenAlex (institutions, authors, works, topics), ROR (organisation registry), arXiv, Crossref, GitHub's REST API (repositories, maintainers, "good first issue", contributing files), Wikidata, official startup and accelerator directories that permit access. Check each source's terms and rate limits before use. Respect robots.txt. Never bypass a login, CAPTCHA or block. Record every attempt, including refusals.

Find: advertised internships and programmes, research laboratories, small technology companies and startups with no advertised vacancy, technical teams working on problems the user has actually studied, open-source projects seeking contributors, and plausible research collaborations.

**For each organisation record**: name, website, industry, technical focus, products or research, relevant projects, potential contribution areas, careers page, relevant public contacts, evidence URLs, last-checked date. Every field is tagged **verified** (with source URL, quote and retrieval date) or **assumption** (labelled, never presented as fact). Unknown stays unknown.

**Relevance** is ATLAS's own judgement: match the organisation's stated work against the user's real projects and skills (the existing capability and evidence layer). Explain every score. Do not outsource this judgement to a CRM.

**Contacts**: founders, research leads, laboratory heads, engineering managers, recruitment teams, programme coordinators. Record name, professional role, organisation, public professional channel, source URL, verification status, date checked. Deduplicate (same person across sources). Collect nothing personal or unrelated to professional purpose.

### Open-source tooling: evaluate, do not install everything
Candidates: Twenty CRM, Mautic, Reacher, Activepieces. Research alternatives (for example Listmonk, EspoCRM, SuiteCRM, n8n; and lightweight OSINT tooling only where it stays within public professional sources). **For each**, verify from the repository itself: the actual licence (including any commercial or enterprise directories), maintenance in the last months, API availability, deployment requirements (databases, Redis, Docker, RAM), paid dependencies, and whether it solves a problem ATLAS genuinely has. Several of these need Docker, Redis and PostgreSQL, which is unrealistic on a phone. Choose the **smallest reliable architecture**. The likely answer is that ATLAS's own tables and workflow are enough, with at most one small component adopted for a clear reason. A CRM is a place to keep relationships, not a source of contacts: say so plainly. Write the findings, with evidence, in `docs/OPEN_SOURCE_STACK_ASSESSMENT.md`.

### Personalised outreach
Generate each message from the actual research on that organisation and person. Each draft must say: why this organisation; what it really does; why this contact is the right person; what the user has genuinely built or studied (only from the user's recorded projects and evidence, inspected or tests-run level preferred); one specific contribution the user could make; and a modest, realistic request (a short conversation, a pointer, a small contribution). Short, humble, specific, no flattery, no invented achievements, no templates with a name swapped in. Show the evidence behind each sentence. If the evidence is too thin to write something true, ATLAS says "not enough to write to this person" and does not write.

### Outreach workspace (a new screen in the existing app)
Campaigns, organisation lists, contact lists, research profiles, individual drafts with editable subject and body, evidence panel, approval workflow, sending status, reply tracking, follow-up suggestions (reminders, never automatic sends), suppression list, opt-out management.

### Gmail
Official Gmail API with OAuth, least-privilege scopes. Create drafts. Send only individually approved messages. Record message and thread IDs. Track replies only in threads ATLAS created and only where authorised. Encrypt OAuth tokens at rest, keep them out of Git, logs and the browser. Safeguards enforced **in the backend, not only the UI**: explicit per-message approval; recipient must be a verified public professional address; suppression and opt-out checked at send time; default cap of a small number of sends per day and at most two messages per organisation; minimum gap between sends; every message offers a clear way to decline further contact; a global kill switch. No automated calls. No auto-send under any setting.

### Campaign intelligence
Count: organisations researched, contacts verified, drafts prepared, emails approved, sent, replies, positive replies, referrals, interview invitations, collaborations, opportunities created. A sent email is not a success. Report reply and outcome rates, not volume.

---

## PART 2: Android and Termux deployment

First determine what can be executed in the Claude environment and what only the user can run in Termux. Never claim to have deployed to the phone unless that happened.

Inspect before changing: Python and Node versions, native dependencies (bcrypt, cryptography, psycopg and friends may lack Android wheels), PostgreSQL availability in Termux, SQLite compatibility, migration assumptions (Postgres-specific types, JSONB, locks), file paths, startup scripts, frontend build needs, environment variables, background processes (the scheduler).

**Database decision, by evidence:** evaluate (A) PostgreSQL in Termux versus (B) SQLite for single-user private use. Audit models, migrations, transactions and queries before any switch. Preserve all existing data. Provide a **tested** backup and restore, and a verified data migration if the engine changes. Never silently recreate the database.

Deliver `termux_install.sh`, `termux_start.sh`, `termux_stop.sh`, `termux_status.sh`, `termux_backup.sh`, `termux_update.sh`. They check dependencies, create the virtual environment, build the frontend (or ship a prebuilt one if the phone cannot), run migrations safely, start the app, log errors, detect a running instance, avoid duplicate processes, and never touch the database files destructively. Use supported Termux packages; no `sudo`, no systemd, no Docker.

**Tailscale:** the official Android app. Bind so that tailnet devices can reach ATLAS and nothing else can; no public port forwarding; no disabled authentication; no database ports; no credentials in URLs. Test with the phone's Tailscale address from an authorised device if you can; otherwise give the exact steps. Use Tailscale Serve only if it genuinely helps.

**Reliability, stated honestly:** Android may kill background processes. Cover battery optimisation, `termux-wake-lock`, Termux:Boot for restarts, storage permissions, network changes, and safe database shutdown. Do not promise 24/7.

**Security before first run:** replace the temporary development password (there is one in `/home/claude/.atlas_dev_login`; the user must not keep it), registration off, strong secret key outside Git, database and backups not world-readable, cross-user access re-audited, OAuth tokens protected.

---

## PART 3: Proof

Keep every existing screen working. Run: the full backend suite, new backend tests, the frontend build, the browser tests, cross-user isolation, outreach approval, duplicate contacts, every send safeguard (cap, suppression, unverified address, missing approval, kill switch), backup and restore on a throwaway database. **Never send a real email in an automated test**; use Gmail drafts or a controlled test account, and mock the send call. Do not commit or push without explicit permission. Do not deploy publicly.

Write: `docs/OUTREACH_INTELLIGENCE.md`, `docs/OPEN_SOURCE_STACK_ASSESSMENT.md`, `docs/TERMUX_DEPLOYMENT.md`, `docs/TAILSCALE_SETUP.md`, `docs/ANDROID_LIMITATIONS.md`, with exact commands, in two clearly separated lists: **tested by Claude** and **to be run by the user on the phone**.

---

## Final report, honestly

What works. What was tested. What needs Android-side execution. What needs the user's Gmail authorisation. What remains blocked. If the phone is unreachable, deliver the complete bundle and the exact commands.

The measure of this work is not how many emails leave the building. It is whether a student on a phone, with no laptop, can find a door nobody advertised, understand what is behind it, and knock once, honestly, with something real in hand.

Build it.
