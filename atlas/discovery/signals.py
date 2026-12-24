"""Deterministic text signals. No LLM needed; every classification is explainable from the matched pattern."""
from __future__ import annotations

import re

INTERN_RE = re.compile(
    r"\b(interns?|internships?|trainee(ship)?s?|apprentice(ship)?s?|co-?ops?|work placement|industrial placement|"
    r"placement year|summer (student|analyst|associate|scholar|research|training)|working student|werkstudent|praktikum|"
    r"praktikant(in)?|stagiaire|offre de stage|stage (?:de|d['’]|en|chez)|graduate programme|"
    r"in-?plant training|industrial training|vocational training|project training|dissertation (?:program(?:me)?|training)|research assistant|student assistant|"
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


# "intern" is the ordinary adjective "internal" in Romanian, German, Dutch, Danish...: "Regulament Intern", "Interne Mitteilung"
FOREIGN_INTERN_RE = re.compile(r"\b(?:regulament\w*|regulile|ordin\w*|cod(?:ul)?|comunicat\w*|controlul|auditul|act(?:ul|e)?|nur|rein)\s+interne?\b|"
                               r"\bintern(?:e|er|es)\s+(?=[A-ZÄÖÜ])", re.I)
# In India these are permanent entry-level JOBS, not student traineeships
JOB_TRAINEE_RE = re.compile(r"\b(?:graduate|post\s?graduate|diploma)\s+(?:engineer(?:ing)?|executive|apprentice\s+engineer)\s+trainees?\b|"
                            r"\b(?:management|executive|officer|probationary)\s+trainees?\b|"
                            r"\btrainee\s+(?:engineer|officer|scientific officer|executive|manager)s?\b|\b(?:GET|DET|PGET)\s+trainees?\b", re.I)
STRICT_INTERN_RE = re.compile(r"\b(interns?|internships?|co-?ops?)\b", re.I)
# pages ABOUT internships (offices, listings), never one opportunity
NAV_RE = re.compile(r"\bcareers?\b.*\bcent(?:er|re)\b|\bcent(?:er|re)\b.*\bcareers?\b|\binternship (?:cent(?:er|re)|cell|office|portal)\b|"
                    r"^(?:featured|find|search|browse|view all|all|explore|student life)\b.*\b(?:jobs|internships?)\b|"
                    r"\b(?:internships?|trainees?|fellowships?) (?:policy|rules|faqs?|report|results?|certificate|statistics|testimonials)\b|"
                    r"\b(?:list of|selected) (?:selected )?(?:interns|candidates|trainees|fellows)\b|\bresults? of\b", re.I)


def exclusion_reason(title: str) -> str | None:
    """Why a title that contains an internship-looking word is still NOT an opportunity. None = nothing against it."""
    t = title or ""
    if not INTERN_RE.search(FOREIGN_INTERN_RE.sub(" ", t)):
        return "the word 'intern' here means 'internal'" if INTERN_RE.search(t) else "no internship, traineeship or student-programme wording in the title"
    if JOB_TRAINEE_RE.search(t) and not STRICT_INTERN_RE.search(t):
        return "a permanent entry-level job (graduate/management trainee), not a student opportunity"
    if NAV_RE.search(t):
        return "a page about internships (office, listing, policy or results), not one opportunity"
    return None


def is_internship(*texts: str) -> bool:
    """texts[0] is the title; the others are structured fields such as the board's own 'commitment'."""
    title, *rest = texts or ("",)
    if exclusion_reason(title) is None:
        return True
    if NAV_RE.search(title or "") or (JOB_TRAINEE_RE.search(title or "") and not STRICT_INTERN_RE.search(title or "")):
        return False
    return any(INTERN_RE.search(FOREIGN_INTERN_RE.sub(" ", t or "")) for t in rest)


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
