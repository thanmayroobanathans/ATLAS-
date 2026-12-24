"""Controlled vocabularies for eligibility extraction. Deterministic: every hit is a regex match on the posting text.

Skills, disciplines and geography are deliberately broad (not engineering-only): ATLAS serves any student.
"""
from __future__ import annotations

import re

# canonical skill -> regex alternatives (matched case-insensitively unless the pattern starts with (?-i:))
SKILLS: dict[str, str] = {
    "python": r"python", "r": r"(?-i:(?<![\w.&])(?<![A-Z] )R(?![\w+#&\-])(?!\.\w)(?! [A-Z][a-z]))|\br programming\b|\br language\b|rstudio",
    "matlab": r"matlab", "c++": r"c\+\+", "c": r"c programming|c language|embedded c", "java": r"java(?!script)",
    "javascript": r"javascript|\bjs\b|node\.?js|react(?:\.js)?", "typescript": r"typescript",
    "sql": r"\bsql\b|postgres(?:ql)?|mysql", "rust": r"\brust\b",
    "machine learning": r"machine[- ]learning|\bml\b", "deep learning": r"deep[- ]learning|neural networks?",
    "nlp": r"\bnlp\b|natural language processing|\bllms?\b|large language models?", "computer vision": r"computer vision|image processing|opencv",
    "pytorch": r"pytorch", "tensorflow": r"tensorflow|keras", "scikit-learn": r"scikit-?learn|sklearn",
    "pandas": r"pandas", "numpy": r"numpy", "data analysis": r"data analy(?:sis|tics)|analy[sz]ing data",
    "data visualization": r"data visuali[sz]ation|tableau|power ?bi|matplotlib", "excel": r"\bexcel\b|spreadsheets?",
    "statistics": r"statistic(?:s|al)|hypothesis testing|regression", "probability": r"probability|stochastic",
    "linear algebra": r"linear algebra", "calculus": r"calculus|differential equations?", "mathematics": r"\bmathematics\b|\bmaths?\b|mathematical",
    "econometrics": r"econometrics?", "economics": r"\beconomics\b|economic (?:modelling|analysis)",
    "financial modelling": r"financial model+ing|\bvaluation|\bdcf\b", "quantitative research": r"quantitative (?:research|analysis|finance|methods)|\bquant\b",
    "accounting": r"accounting|bookkeeping", "derivatives": r"derivatives|options pricing|stochastic calculus",
    "git": r"\bgit\b|github", "linux": r"linux|unix|bash scripting", "docker": r"docker|kubernetes",
    "cad": r"solidworks|autocad|catia|fusion ?360|\bcad\b|creo|siemens nx", "fea": r"\bfea\b|finite element|ansys|abaqus",
    "cfd": r"\bcfd\b|computational fluid|openfoam|ansys fluent|fluent (?:solver|meshing|cfd)", "simulink": r"simulink|control systems?|\bpid\b",
    "robotics": r"robotics?|\bros2?\b", "embedded systems": r"embedded|arduino|microcontrollers?|raspberry pi|firmware",
    "3d printing": r"3d[- ]print(?:ing)?|additive manufacturing", "manufacturing": r"manufacturing|machining|\bcnc\b|lean|six sigma",
    "thermodynamics": r"thermodynamics?|heat transfer", "latex": r"\blatex\b", "research": r"research (?:experience|methods?|skills?)|literature review",
    "scientific writing": r"scientific writing|technical writing|academic writing", "communication": r"communication skills?|written and verbal communication",
    "project management": r"project management|agile|scrum", "business analysis": r"business (?:analysis|strategy)|market research|consulting",
    "web development": r"web development|html|css|full[- ]stack|front[- ]?end|back[- ]?end|rest apis?", "cloud": r"\baws\b|\bazure\b|\bgcp\b|cloud computing",
    "cybersecurity": r"cyber ?security|information security|penetration testing",
}
_SKILL_RE = {k: re.compile(v, re.I) for k, v in SKILLS.items()}

# related-skill families: holding a sibling counts as *partial* evidence for a missing skill. Deliberately narrow: knowing one
# programming language is NOT partial evidence of another, and Git is not partial evidence of Docker.
FAMILIES = {
    "ml": ["machine learning", "deep learning", "nlp", "computer vision", "pytorch", "tensorflow", "scikit-learn"],
    "data": ["pandas", "numpy", "data analysis", "data visualization", "excel", "statistics", "sql"],
    "quant": ["statistics", "probability", "linear algebra", "calculus", "mathematics", "econometrics", "quantitative research", "derivatives"],
    "finance": ["financial modelling", "accounting", "economics", "econometrics", "derivatives", "excel"],
    "mechanical": ["cad", "fea", "cfd", "manufacturing", "thermodynamics", "3d printing", "simulink"],
    "embedded": ["embedded systems", "robotics", "c", "c++", "simulink"],
    "devops": ["linux", "docker", "cloud"],
}

# suggestions for closing a gap. These are SUGGESTIONS, never evidence about the student or the posting.
SKILL_PLAYBOOK = {
    "python": ("Build a small data-analysis or simulation project in Python and publish it", "Contribute docs/tests to a Python scientific library"),
    "sql": ("Analyse a public dataset with SQL (e.g. an open government dataset) and write up the queries", "Fix documentation issues in an open-source database tool"),
    "machine learning": ("Train and evaluate a model on an open dataset with a clear baseline and write-up", "Contribute tests/examples to scikit-learn-style libraries"),
    "statistics": ("Reproduce the analysis of a published paper with its open data", "Contribute to open statistics teaching material"),
    "excel": ("Build a model with documented assumptions (e.g. a budget or valuation sheet)", "n/a"),
    "financial modelling": ("Build a DCF for a listed company from public filings and document every assumption", "n/a"),
    "quantitative research": ("Backtest a simple, honestly-evaluated strategy on open price data; report failures too", "Contribute to an open-source quant/backtesting library"),
    "cad": ("Model and simulate one mechanical assembly; publish drawings and the design rationale", "Contribute parts/models to open hardware projects"),
    "matlab": ("Re-implement a textbook numerical method in MATLAB or Octave", "Contribute to GNU Octave packages"),
    "git": ("Put every project under version control with a README", "Make a first small pull request to any open-source project"),
    "robotics": ("Build a small ROS-based simulation (e.g. line follower) and document it", "Contribute to an open-source robotics package"),
}

# discipline groups (student degree text and posting text are both mapped onto these)
DISCIPLINES: dict[str, str] = {
    "computer science": r"computer science|\bcse?\b|software engineering|information technology|computing|informatics",
    "data science": r"data science|analytics|artificial intelligence|machine learning",
    "mathematics": r"mathematics|\bmaths?\b|statistics|applied math",
    "physics": r"physics|astronomy|astrophysics", "chemistry": r"chemistry|chemical sciences?",
    "life sciences": r"biology|biotechnology|life sciences?|biomedical|bioinformatics|neuroscience",
    "mechanical engineering": r"mechanical|manufacturing engineering|mechatronics|automotive|production engineering",
    "electrical engineering": r"electrical|electronics?|\becee?\b|communication engineering|\bvlsi\b",
    "civil engineering": r"civil|structural|construction|architecture",
    "chemical engineering": r"chemical engineering|process engineering|materials (?:science|engineering)|metallurgy",
    "aerospace engineering": r"aerospace|aeronautical|aviation",
    "engineering": r"engineering|\bb\.?tech\b|\bb\.e\b|\b(?-i:BE)\b",
    "economics": r"economics|econometrics", "finance": r"finance|financial|accounting|banking|actuarial",
    "business": r"business|management|commerce|\bmba\b|marketing|entrepreneurship|operations",
    "humanities": r"humanities|social sciences?|psychology|sociology|political science|history|literature|law",
    "design": r"design|fine arts?|visual arts?",
    "stem": r"\bstem\b|science,? technology",
}
_DISC_RE = {k: re.compile(v, re.I) for k, v in DISCIPLINES.items()}
# a discipline implies broader groups
IMPLIES = {
    "mechanical engineering": {"engineering", "stem"}, "electrical engineering": {"engineering", "stem"}, "civil engineering": {"engineering", "stem"},
    "chemical engineering": {"engineering", "stem"}, "aerospace engineering": {"engineering", "stem"}, "engineering": {"stem"},
    "computer science": {"stem"}, "data science": {"stem"}, "mathematics": {"stem"}, "physics": {"stem"}, "chemistry": {"stem"}, "life sciences": {"stem"},
    "economics": set(), "finance": set(), "business": set(),
}

COUNTRIES = {
    "india": r"india(?:n)?", "united states": r"\bu\.?s\.?a?\.?\b|united states|american", "united kingdom": r"\bu\.?k\.?\b|united kingdom|britain|british|england",
    "canada": r"canad(?:a|ian)", "germany": r"german(?:y)?", "france": r"france|french", "singapore": r"singapore(?:an)?",
    "australia": r"australia(?:n)?", "japan": r"japan(?:ese)?", "china": r"china|chinese", "uae": r"\buae\b|dubai|emirates", "switzerland": r"switzerland|swiss",
    "netherlands": r"netherlands|dutch", "ireland": r"ireland|irish", "israel": r"israel(?:i)?",
}
_COUNTRY_RE = {k: re.compile(v, re.I) for k, v in COUNTRIES.items()}
REGIONS = {
    "europe": r"\beu\b|europe(?:an)?(?: union)?|\beea\b", "asia": r"\basia(?:n)?\b|south asia|southeast asia", "apac": r"apac|asia[- ]pacific",
    "north america": r"north america", "global": r"worldwide|globally|global|anywhere|international candidates|all countries|any country",
}
_REGION_RE = {k: re.compile(v, re.I) for k, v in REGIONS.items()}
# which regions contain which country (for residency/citizenship checks)
IN_REGION = {"india": {"asia", "apac", "global"}, "united states": {"north america", "global"}, "canada": {"north america", "global"},
             "united kingdom": {"europe", "global"}, "germany": {"europe", "global"}, "france": {"europe", "global"}, "ireland": {"europe", "global"},
             "netherlands": {"europe", "global"}, "switzerland": {"europe", "global"}, "singapore": {"asia", "apac", "global"},
             "japan": {"asia", "apac", "global"}, "china": {"asia", "apac", "global"}, "australia": {"apac", "global"}, "uae": {"asia", "global"},
             "israel": {"asia", "global"}}

CITY_COUNTRY = {"bangalore": "india", "bengaluru": "india", "mumbai": "india", "delhi": "india", "chennai": "india", "hyderabad": "india",
                "pune": "india", "vellore": "india", "coimbatore": "india", "new york": "united states", "san francisco": "united states",
                "seattle": "united states", "boston": "united states", "austin": "united states", "london": "united kingdom",
                "cambridge": "united kingdom", "berlin": "germany", "munich": "germany", "paris": "france", "toronto": "canada",
                "vancouver": "canada", "zurich": "switzerland", "tokyo": "japan", "dubai": "uae", "sydney": "australia", "dublin": "ireland"}


def skills_in(text: str) -> list[str]:
    return [k for k, rx in _SKILL_RE.items() if rx.search(text or "")]


def disciplines_in(text: str) -> set[str]:
    return {k for k, rx in _DISC_RE.items() if rx.search(text or "")}


def expand_disciplines(groups: set[str]) -> set[str]:
    out = set(groups)
    for g in groups:
        out |= IMPLIES.get(g, set())
    return out


def country_of(text: str) -> str | None:
    t = (text or "").lower()
    for city, c in CITY_COUNTRY.items():
        if re.search(rf"\b{city}\b", t):
            return c
    for c, rx in _COUNTRY_RE.items():
        if rx.search(text or ""):
            return c
    return None


def places_in(text: str) -> tuple[set[str], set[str]]:
    """(countries, regions) mentioned in text."""
    t = text or ""
    countries = {c for c, rx in _COUNTRY_RE.items() if rx.search(t)} | {c for city, c in CITY_COUNTRY.items() if re.search(rf"\b{city}\b", t, re.I)}
    return countries, {r for r, rx in _REGION_RE.items() if rx.search(t)}


def place_covers(country: str, countries: set[str], regions: set[str]) -> bool:
    """Does the stated place set include `country`?"""
    return country in countries or bool(IN_REGION.get(country, {"global"}) & regions)
