"""Outreach intelligence: organisation discovery, public contact channels, evidence-backed hypotheses, drafts, guarded Gmail sending.

Rules this package enforces in code (not just in documentation):
  * a contact email exists only if an official page or published record lists it; nothing is guessed, patterned or probed;
  * a draft exists only if a hypothesis is 'supported' by quoted organisation evidence AND real user evidence;
  * nothing is sent without per-message approval bound to a content hash, and every send passes `guard.send_blockers`.
"""
