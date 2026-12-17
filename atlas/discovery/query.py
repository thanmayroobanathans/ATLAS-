"""Natural-language search instruction -> structured spec. Deterministic (no LLM required).

Example: "remote data science internships in Europe for summer 2027, 8-12 weeks"
"""
from __future__ import annotations

import re

FIELDS: dict[str, list[str]] = {
    "software": ["software", "developer", "backend", "frontend", "full stack", "web", "mobile", "devops"],
    "ai_data": ["data science", "data scientist", "machine learning", "ml", "ai", "artificial intelligence", "analytics", "data analyst", "nlp"],
    "engineering": ["mechanical", "civil", "electrical", "electronics", "chemical", "aerospace", "manufacturing", "robotics", "engineering"],
    "finance": ["finance", "banking", "investment", "accounting", "audit", "economics", "economist", "quant", "fintech"],
    "consulting": ["consulting", "consultant", "strategy", "management", "operations"],
    "research": ["research", "laboratory", "lab", "scientist", "physics", "chemistry", "materials", "phd"],
    "biotech": ["biotech", "biotechnology", "life sciences", "biology", "pharma", "genomics", "clinical", "bioinformatics"],
    "marketing": ["marketing", "sales", "growth", "seo", "content", "brand", "communications", "pr"],
    "design": ["design", "ux", "ui", "product", "product management", "graphic"],
    "policy": ["policy", "government", "public policy", "public sector", "development", "diplomacy", "law", "legal"],
    "energy": ["energy", "solar", "photovoltaic", "renewable", "battery", "wind", "hydrogen", "sustainability", "climate", "environmental"],
    "healthcare": ["healthcare", "medical", "medicine", "nursing", "hospital", "public health", "dentistry", "physiotherapy"],
    "education": ["education", "teaching", "school", "curriculum", "pedagogy", "edtech", "learning"],
    "agriculture": ["agriculture", "farming", "agritech", "crop", "food", "horticulture"],
    "arts": ["arts", "culture", "museum", "heritage", "music", "film", "theatre", "journalism", "media"],
    "nonprofit": ["ngo", "nonprofit", "non-profit", "charity", "humanitarian", "international organisation", "united nations", "un"],
}
REGIONS = ["europe", "asia", "africa", "north america", "south america", "latin america", "middle east", "oceania", "usa",
           "united states", "uk", "united kingdom", "india", "germany", "france", "canada", "australia", "singapore",
           "kenya", "nigeria", "brazil", "japan", "china", "spain", "italy", "netherlands", "switzerland", "uae", "ireland"]
SEASONS = ["summer", "winter", "spring", "autumn", "fall"]
NOISE = {"find", "me", "search", "for", "an", "a", "the", "in", "internship", "internships", "intern", "interns", "at", "and", "or",
         "with", "of", "to", "remote", "onsite", "hybrid", "on-site", "weeks", "months", "week", "month", "please", "any", "some", "new", "role", "roles", "opportunities", "opportunity", "apprenticeship", "apprenticeships", "trainee", "traineeship"}


def parse_instruction(text: str) -> dict:
    t = " " + re.sub(r"\s+", " ", text.lower()) + " "
    spec: dict = {"raw": text.strip(), "keywords": [], "fields": [], "locations": [], "work_modes": [],
                  "season": None, "year": None, "duration_weeks": None}
    for mode, pat in (("remote", r"\bremote(ly)?\b|work from home"), ("hybrid", r"\bhybrid\b"), ("onsite", r"\bon-?site\b|\bin[- ]person\b")):
        if re.search(pat, t):
            spec["work_modes"].append(mode)
    for region in REGIONS:
        if re.search(rf"\b{re.escape(region)}\b", t):
            spec["locations"].append(region)
    m = re.search(r"\b(" + "|".join(SEASONS) + r")\s+(20\d\d)\b", t)
    if m:
        spec["season"], spec["year"] = m.group(1), int(m.group(2))
    else:
        y = re.search(r"\b(20\d\d)\b", t)
        spec["year"] = int(y.group(1)) if y else None
    d = re.search(r"(\d+)\s*(?:-|to|–)\s*(\d+)\s*(weeks?|months?)", t)
    if d:
        k = 4 if d.group(3).startswith("month") else 1
        spec["duration_weeks"] = [int(d.group(1)) * k, int(d.group(2)) * k]
    else:
        d = re.search(r"(\d+)\s*(weeks?|months?)", t)
        if d:
            n = int(d.group(1)) * (4 if d.group(2).startswith("month") else 1)
            spec["duration_weeks"] = [n, n]
    for field, words in FIELDS.items():
        hit = [w for w in words if re.search(rf"\b{re.escape(w)}\b", t)]
        if hit:
            spec["fields"].append(field)
            spec["keywords"] += hit
    if not spec["keywords"]:  # fall back to residual meaningful words, so unusual disciplines still work
        words = re.findall(r"[a-z][a-z+#.-]{2,}", t)
        skip = NOISE | set(REGIONS) | set(SEASONS)
        spec["keywords"] = [w for w in dict.fromkeys(words) if w not in skip][:6]
    spec["keywords"] = list(dict.fromkeys(spec["keywords"]))
    return spec


def matches_spec(spec: dict, title: str, description: str, location: str, remote_mode: str) -> bool:
    """Loose filter for search results; precise ranking is the Matching Agent's job."""
    blob = f"{title} {description} {location}".lower()
    if spec["keywords"] and not any(re.search(rf"\b{re.escape(k)}\b", blob) for k in spec["keywords"]):
        return False
    if spec["work_modes"] and remote_mode and remote_mode not in spec["work_modes"]:
        return False
    return True
