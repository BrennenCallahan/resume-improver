"""The 10 scoring categories and the five simulated ATS weightings (see docs/SCORING.md)."""

from __future__ import annotations

import json
from collections import OrderedDict
from typing import Optional

from .models import ProfileSet

CATEGORIES = ["contact", "sections", "experience", "education", "skills",
              "bullets", "keywords", "formatting", "length", "dates"]

CATEGORY_LABELS = {
    "contact": "Contact info", "sections": "Section headings",
    "experience": "Work experience parse", "education": "Education parse",
    "skills": "Skills section", "bullets": "Bullet quality / impact",
    "keywords": "Keywords", "formatting": "Formatting / file safety",
    "length": "Length & density", "dates": "Dates",
}


# Each profile weights the categories differently (weights sum to 100).
PROFILES: ProfileSet = OrderedDict([
    ("Legacy strict parser (Taleo / iCIMS style)",
     {"contact": 15, "sections": 15, "experience": 15, "education": 8, "skills": 7, "bullets": 3,
      "keywords": 7, "formatting": 18, "length": 2, "dates": 10}),
    ("Structured-field parser (Workday / SuccessFactors style)",
     {"contact": 12, "sections": 12, "experience": 20, "education": 12, "skills": 6, "bullets": 4,
      "keywords": 6, "formatting": 10, "length": 3, "dates": 15}),
    ("Modern lenient parser (Greenhouse / Lever / Ashby style)",
     {"contact": 15, "sections": 8, "experience": 20, "education": 8, "skills": 12, "bullets": 10,
      "keywords": 10, "formatting": 7, "length": 5, "dates": 5}),
    ("Keyword matcher (Jobscan / SmartRecruiters style)",
     {"contact": 8, "sections": 10, "experience": 10, "education": 6, "skills": 18, "bullets": 6,
      "keywords": 30, "formatting": 6, "length": 2, "dates": 4}),
    ("LLM resume screener (GPT-style rankers)",
     {"contact": 5, "sections": 7, "experience": 15, "education": 5, "skills": 10, "bullets": 30,
      "keywords": 15, "formatting": 3, "length": 7, "dates": 3}),
])


def load_profiles(path: Optional[str]) -> ProfileSet:
    """Load custom ATS weightings from a JSON file, or return the built-in five."""
    if not path:
        return PROFILES
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as exc:
        raise SystemExit("Could not read profiles file: %s" % exc) from exc
    prof = OrderedDict()
    for name, w in data.items():
        bad = [k for k in w if k not in CATEGORIES]
        if bad:
            raise SystemExit("Unknown categories in profile '%s': %s. Valid: %s" % (name, bad, CATEGORIES))
        prof[name] = {c: float(w.get(c, 0)) for c in CATEGORIES}
    if not prof:
        raise SystemExit("Profiles file is empty.")
    return prof
