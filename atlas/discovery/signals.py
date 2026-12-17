"""Deterministic text signals. No LLM needed; every classification is explainable from the matched pattern."""
from __future__ import annotations

import re

INTERN_RE = re.compile(
    r"\b(interns?|internships?|trainee(ship)?s?|apprentice(ship)?s?|co-?ops?|work placement|industrial placement|"
    r"placement year|summer (student|analyst|associate|scholar|research)|working student|werkstudent|praktikum|"
    r"praktikant(in)?|stagiaire|stage|graduate programme|research assistant|student assistant|"
    r"fellowship|visiting student|summer research)\b", re.I)
TITLE_INTERN_RE = INTERN_RE
INTEREST_RE = re.compile(r"(open|spontaneous|speculative|general) application|talent (pool|community|network)|"
                         r"always looking for|send (us )?your (cv|resume|r[ée]sum[ée])|get in touch if you|"
                         r"future opportunities|no (current )?openings", re.I)
RESEARCH_RE = re.compile(r"\b(prospective (students?|interns?)|research group|our lab|laborator(y|ies)|phd|"
                         r"postdoc|visiting (student|researcher)|supervis(or|ion)|principal investigator)\b", re.I)
REMOTE_RE = re.compile(r"\b(fully remote|remote[- ]first|remote|work from home|wfh)\b", re.I)
HYBRID_RE = re.compile(r"\bhybrid\b", re.I)
ONSITE_RE = re.compile(r"\b(on-?site|in[- ]office|in person)\b", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def is_internship(*texts: str) -> bool:
    return any(INTERN_RE.search(t or "") for t in texts)


def remote_mode(*texts: str) -> str:
    blob = " ".join(t or "" for t in texts)
    if HYBRID_RE.search(blob):
        return "hybrid"
    if REMOTE_RE.search(blob):
        return "remote"
    if ONSITE_RE.search(blob):
        return "onsite"
    return ""


def classify_category(title: str, text: str, default: str = "confirmed") -> str:
    """A concrete posting with a title stays 'confirmed'. Research-lab flavoured postings become 'research'."""
    if INTEREST_RE.search(title or ""):
        return "interest"
    if default == "confirmed" and RESEARCH_RE.search(title or "") and not INTERN_RE.search(title or ""):
        return "research"
    return default
