"""Full Markdown report written next to the improved resume."""

from __future__ import annotations

import os
from typing import Optional

from ..models import Analysis, Improved, ProfileSet
from ..profiles import CATEGORIES, CATEGORY_LABELS
from ..scoring.engine import grade
from .common import extracted_lines, ranked_tips


def render_markdown(an: Analysis, imp: Optional[Improved], an2: Optional[Analysis],
                    profiles: ProfileSet, jd_used: bool) -> str:
    """Render the full Markdown report."""
    L = []
    L.append("# ATS Resume Report: %s\n" % os.path.basename(an.doc.path))
    L.append("**Overall ATS score: %.1f / 100 (grade %s)**" % (an.overall, grade(an.overall)))
    if an2:
        L.append("\n**After rewrite: %.1f / 100 (grade %s), a change of %+.1f**" % (
            an2.overall, grade(an2.overall), an2.overall - an.overall))
    L.append("\n> Scores come from five heuristic ATS models built from publicly documented parser behaviour. "
             "They are not the vendors' real algorithms. Treat them as a strong checklist, not a guarantee.\n")
    L.append("## Simulated ATS systems\n\n| System | Before | After |\n|---|---:|---:|")
    for name in an.profile_scores:
        L.append("| %s | %.1f | %s |" % (name, an.profile_scores[name],
                                        "%.1f" % an2.profile_scores[name] if an2 else "-"))
    L.append("\n## Category breakdown\n\n| Category | Before | After | Findings |\n|---|---:|---:|---|")
    for c in CATEGORIES:
        L.append("| %s | %.1f | %s | %s |" % (CATEGORY_LABELS[c], an.cats[c].score,
                                              "%.1f" % an2.cats[c].score if an2 else "-", an.cats[c].notes))
    L.append("\n## What the parser extracted\n")
    L += ["- " + ln for ln in extracted_lines(an.parsed)]
    L.append("\n## Suggestions (biggest potential gain first)\n")
    for c in ranked_tips(an):
        L.append("### %s  (up to +%.1f overall)\n" % (CATEGORY_LABELS[c], an.gains[c]))
        L += ["- " + t for t in an.cats[c].tips]
        L.append("")
    if imp:
        L.append("## What the rewrite changed\n")
        L += ["- " + n for n in imp.notes]
        if imp.changes:
            L.append("\n### Bullet rewrites (review each for accuracy)\n\n| Before | After |\n|---|---|")
            for b, a in imp.changes[:60]:
                L.append("| %s | %s |" % (b.replace("|", "\\|"), a.replace("|", "\\|")))
        L.append("\n## Still needs your input\n")
        L.append("The rewrite never invents metrics, employers, degrees or skills. To push the remaining scores "
                 "toward 100 you need to supply real facts:\n")
        L += ["- " + t for t in imp.todo] or ["- Nothing outstanding."]
        if imp.dropped:
            L.append("\n## Content-loss check\n")
            L.append("These original lines have little overlap with the improved file; confirm nothing important "
                     "was lost:\n")
            L += ["- " + ln for ln in imp.dropped]
    L.append("\n## How scoring works\n")
    L.append("Ten categories are scored 0-100 (contact, headings, experience parse, education parse, skills, bullet "
             "quality, keywords, formatting, length, dates). Each simulated system weights them differently and "
             "the overall score is the plain average of the system scores:\n")
    for name, w in profiles.items():
        L.append("- **%s**: %s" % (name, ", ".join("%s %d" % (c, w.get(c, 0)) for c in CATEGORIES if w.get(c, 0))))
    if not jd_used:
        L.append("\nNo job description was supplied, so the keyword score is a generic estimate. Re-run with "
                 "`--jd job_posting.txt` for real keyword matching.")
    return "\n".join(L) + "\n"
