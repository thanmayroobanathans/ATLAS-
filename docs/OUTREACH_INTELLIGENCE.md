# Outreach Intelligence

What it is: a workspace inside ATLAS (Outreach in the left menu) for finding organisations whose work overlaps with what you have really built, using only contact channels they publish themselves, and writing messages from evidence. **Every message needs your approval, one at a time. Nothing is sent automatically, ever.**

## Status at a glance

| Part | State | Evidence |
|---|---|---|
| Organisation discovery (OpenAlex, ROR, GitHub, catalogue) | Built. **Never run live**: this sandbox cannot reach those hosts. Response shapes follow each API's public documentation. | `tests/test_outreach.py` with test doubles that are labelled not live |
| Contact channels from official pages | Built, tested with a fake fetcher. Reuses ATLAS's robots.txt-respecting fetcher. | tests + browser test |
| Hypotheses, drafts with per-sentence evidence | Built and tested | tests + browser test |
| Approval bound to the exact text and recipient | Built and tested | tests |
| Gmail OAuth, drafts, send | Built against Google's documented REST API; tested **only against a mocked Gmail**. Never connected to a real Google account. | `FakeGoogle` in tests |
| Reply tracking, follow-up suggestions, suppression, opt-out, metrics | Built and tested | tests |

## How the workflow runs

1. **Campaign**: describe what you want in your own words ("reinforcement learning research internship in robotics").
2. **Discover**: OpenAlex (published research by topic, giving institutions and authors), ROR (an institution's website), GitHub (projects with beginner-friendly issues, with their licence) and organisations ATLAS has already researched. If a source cannot be reached, the error is shown and nothing is invented. Results from a non-live source are marked "not live-checked".
3. **Research the official site**: ATLAS reads the organisation's own pages (robots.txt respected, rate limited, SSRF-protected) and stores what it finds with the quote and URL.
4. **Contacts**: only what a page publishes. An email is recorded only if an official-domain page lists it. Last authors of papers and open-source maintainers get a *channel* (profile or issue tracker) and **no email**. ATLAS never guesses an address, never derives one from a pattern such as first.last@, and never probes mail servers. You can add a contact you found yourself; it stays *unverified* and cannot be emailed until "Re-read the source page" confirms the address is actually on an official page.
5. **Hypothesis**: *supported* only if a quote from the organisation shares a technical term with something you recorded (a Project or Skill). Otherwise *weak*, and **no draft can be written**. The reason is shown ("no recorded project", "no literal overlap").
6. **Draft**: built sentence by sentence from that evidence: why this organisation (their own words, quoted), why this channel, what you built (your project's title, link and description), the overlap, a modest ask. No LLM and no name-swapped template. Every sentence lists its source. You edit freely. An opt-out line is always included.
7. **Approve**: tick "I have read this exact message and the recipient", then approve. Approval is bound to a hash of recipient, subject and body; **any edit withdraws it**.
8. **Gmail**: "Save as a draft in my Gmail" (sends nothing), or "Send", which asks you to confirm the address in a dialog. Only the send guard (below) can allow it.
9. **After**: record replies and outcomes yourself (or let ATLAS check a Gmail thread if you opted in to read access). A decline suppresses the address. After 7 days without a reply ATLAS suggests *one* follow-up, as a draft you must approve like any other.

## The send guard (`atlas/outreach/guard.py`)

A message leaves only if all of these hold: kill switch off; status approved; approval hash matches the current recipient, subject and body; recipient is the verified public address of its contact; not on the suppression list (address or domain); opt-out line present; Gmail connected; daily cap (default 10, API maximum 25); per-organisation cap (default 2, maximum 3); minimum gap between sends (default 120 s, minimum 30 s); no earlier send to the same address in 30 days; a follow-up only 7+ days after a sent first message with no reply, and at most one. Each blocked attempt is audited with its reasons.

## Metrics: sent is not success

Researched organisations, verified contacts, drafts, approved, sent, replies, positive replies, referrals, interview invitations, collaborations, opportunities created. Only you record the last four. Nothing optimises for volume; the caps are ceilings on purpose.

## Connect Gmail (you must do this; Claude cannot)

1. In your own Google Cloud project: enable the Gmail API; configure the OAuth consent screen and add your own address as a test user.
2. Create an OAuth client of type **Web application**. Add the redirect URI that Outreach shows on *Safety and Gmail* (it is `http://localhost:<your ATLAS port>/oauth-return`).
3. Paste the client id and secret into *Safety and Gmail* (the secret is stored encrypted with ATLAS's key).
4. Authorise in Google (default permission: create drafts and send only; reading replies is a separate opt-in tick). Google then lands on a page that tells you to copy the address bar; paste that address into ATLAS and press *Finish connecting*.
5. Unverified: Google may limit how long refresh tokens last for apps left in "Testing" mode. If sending later says to reconnect, repeat step 4. Check Google's current documentation; this could not be verified from here.

## Rules this workspace will not break

No Apollo or any other proprietary data source. No guessed or pattern-derived addresses. No mass or unsolicited email. No robocalls. No CAPTCHA or login bypass. Respect for robots.txt and terms. Compliance with privacy law and Gmail's rules, and with opt-outs, is your responsibility as the sender; ATLAS provides the caps, the opt-out line and the suppression list but is not legal advice.
