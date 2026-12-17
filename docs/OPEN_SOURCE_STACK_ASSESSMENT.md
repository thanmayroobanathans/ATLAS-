# Open-source stack assessment

Question: which genuinely open-source components, if any, should ATLAS adopt for prospecting and outreach? Rule applied: do not install every project; choose the smallest reliable architecture; "a CRM is not a contact database".

**Method and limits.** Facts below come from each project's GitHub page as fetched through the WebFetch tool (the sandbox shell has no outbound access). Those pages were served from stored copies dated 25 Oct to 27 Nov 2026, so release numbers and dates were mostly *not shown*. Where a page did not name a licence or version, this document says so; read each project's LICENSE yourself before relying on it. **Nothing here was installed or run.**

## Findings

| Project | What the fetched page showed | Fit for ATLAS |
|---|---|---|
| **Twenty CRM** | Self-hosted via Docker Compose; NestJS, BullMQ, PostgreSQL, Redis, React; GraphQL/SDK. Licence type **not named** on the page; no releases listed. | It stores records you enter. It does not discover organisations or find contacts. Adds Node, Redis and a second Postgres to a phone. ATLAS already holds organisations, contacts, drafts and status. **Not adopted.** |
| **Mautic** | Composer install; GitHub installs "not recommended for production"; links to a requirements page; API docs exist. Licence type **not named**. | A marketing-automation system built for bulk campaigns to opted-in audiences (PHP stack). The opposite of this workspace's constraints. **Rejected.** |
| **Reacher (check-if-email-exists)** | MIT source; checks include SMTP validation and deliverability; backend note says **outbound port 25 must be open**; recommends proxies for volume. | Its job is to probe mail servers to test addresses. That is exactly the "guess an address, then test it" behaviour this project forbids, and it would not work from a phone network anyway. **Rejected.** |
| **Activepieces** | MIT Community Edition; enterprise features under a separate commercial licence (`packages/ee/LICENSE`); Docker files; requirements not stated. | A general automation engine. Nothing in this workflow needs a second orchestrator; a scheduler already exists in ATLAS and sending must stay behind per-message approval. **Not adopted.** |
| **Apollo.io** | Proprietary SaaS. | Used only as a *reference* for what such tools do. Not a dependency. (An Apollo connector appears in some Claude sessions; ATLAS does not use it.) |

## What was built instead

Public, documented, free sources that need no account: **OpenAlex** (research works, institutions, authors), **ROR** (institution websites), **GitHub REST** (projects, licences, issue trackers), plus the organisations' own sites read with ATLAS's existing polite fetcher. Everything else (relevance, evidence, hypotheses, drafts, approval, guard, metrics) is ATLAS's own code, so there is no extra server to run on the phone. New runtime dependencies added by this phase: none.

## Not verified

The three public APIs' live behaviour and rate limits from your network; the licence texts of Twenty and Mautic; any project's latest release. If you later want a CRM view, export from ATLAS (the data is plain SQL) rather than running a second system.
