"""Report pieces shared by the terminal and Markdown reports."""

from __future__ import annotations

from ..language.vocab import SECTION_ORDER_OUT
from ..parsing.resume import sections_nonempty
from ..profiles import CATEGORIES


def extracted_lines(P):
    """What the parser extracted, as short human-readable lines."""
    out = ["Name: %s" % (P.name or "\u2014"), "Email: %s" % (P.email or "\u2014"),
           "Phone: %s" % (P.phone or "\u2014"), "Location: %s" % (P.location or "\u2014"),
           "Links: %s" % (", ".join(P.links) or "\u2014"),
           "Sections: %s" % (", ".join(k for k in SECTION_ORDER_OUT if sections_nonempty(P, k)) or "none")]
    for i, e in enumerate(P.entries, 1):
        out.append("Role %d: %s @ %s  [%s \u2192 %s]  (%d bullets)" % (
            i, e.title or "?", e.company or "?", e.start_tok or "?", e.end_tok or "?", len(e.bullets)))
    out.append("Education lines: %d (degree %d, school %d)" % (
        len(P.edu_lines), P.edu_stats.get("deg", 0), P.edu_stats.get("inst", 0)))
    out.append("Skills parsed: %d" % len(P.skills))
    return out


def ranked_tips(an, limit=None):
    """Categories that have suggestions, ordered by potential score gain."""
    cats = [c for c in sorted(CATEGORIES, key=lambda c: -an.gains[c]) if an.cats[c].tips]
    return cats if limit is None else cats[:limit]
