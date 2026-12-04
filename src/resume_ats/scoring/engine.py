"""Combine category scores into the five simulated ATS scores and the overall average."""

from __future__ import annotations

from collections import OrderedDict
from typing import Optional

from ..models import Analysis, Doc, ProfileSet
from ..parsing.resume import parse_resume
from ..profiles import CATEGORIES, PROFILES
from .categories import (
    score_bullets,
    score_contact,
    score_dates,
    score_education,
    score_experience,
    score_formatting,
    score_length,
    score_sections,
    score_skills,
)
from .keywords import score_keywords


def run_analysis(doc: Doc, jd_text: str = "", profiles: Optional[ProfileSet] = None,
                 extra_text: str = "") -> Analysis:
    """Parse and score a document; returns category scores, the five ATS scores and the average."""
    profiles = profiles or PROFILES
    P = parse_resume(doc)
    cats = OrderedDict()
    cats["contact"] = score_contact(P, doc)
    cats["sections"] = score_sections(P)
    cats["experience"] = score_experience(P)
    cats["education"] = score_education(P)
    cats["skills"] = score_skills(P)
    cats["bullets"] = score_bullets(P)
    cats["keywords"] = score_keywords(P, doc, jd_text, extra_text)
    cats["formatting"] = score_formatting(P, doc)
    cats["length"] = score_length(P, doc)
    cats["dates"] = score_dates(P)
    ps = OrderedDict()
    for name, w in profiles.items():
        tot = sum(w.get(c, 0) for c in CATEGORIES) or 1
        ps[name] = sum(cats[c].score * w.get(c, 0) for c in CATEGORIES) / tot
    overall = sum(ps.values()) / len(ps)
    avgw = {c: sum(w.get(c, 0) / (sum(w.get(k, 0) for k in CATEGORIES) or 1) for w in profiles.values()) / len(profiles)
            for c in CATEGORIES}
    gains = {c: (100 - cats[c].score) * avgw[c] for c in CATEGORIES}
    return Analysis(doc, P, cats, ps, overall, gains)


def grade(x: float) -> str:
    """Letter grade for a 0-100 score."""
    return "A" if x >= 90 else "B" if x >= 80 else "C" if x >= 70 else "D" if x >= 60 else "F"
