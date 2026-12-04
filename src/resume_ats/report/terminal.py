"""Colored terminal report (falls back to ASCII on legacy Windows consoles)."""

from __future__ import annotations

import os

from ..compat import IS_WINDOWS
from ..profiles import CATEGORIES, CATEGORY_LABELS
from ..scoring.engine import grade
from ..textutil import shorten
from .common import extracted_lines, ranked_tips


class Style:
    def __init__(self, on):
        self.on = on

    def c(self, text, code):
        return "\033[%sm%s\033[0m" % (code, text) if self.on else text

    def score(self, x, text=None):
        text = text if text is not None else "%5.1f" % x
        return self.c(text, "32" if x >= 85 else "33" if x >= 70 else "31")

    def bold(self, t):
        return self.c(t, "1")

    def dim(self, t):
        return self.c(t, "2")


def bar(x, width=20):
    """Text progress bar for a 0-100 score."""
    n = int(round(max(0, min(100, x)) / 100 * width))
    return "\u2588" * n + "\u2591" * (width - n)


# Old Windows consoles (cmd.exe without Windows Terminal) can't draw block/check glyphs; fall back to ASCII.
_ASCII_TERMINAL = IS_WINDOWS and not os.environ.get("WT_SESSION")

_ASCII_MAP = {"█": "#", "░": "-", "✓": "+", "✗": "x", "→": "->", "…": "...",
              "—": "-", "•": "*", "★": "*"}


def _term(s):
    """Replace glyphs a legacy console cannot draw."""
    if _ASCII_TERMINAL:
        for k, v in _ASCII_MAP.items():
            s = s.replace(k, v)
    return s


def print_terminal(an, imp, an2, files, st, profiles):
    """Print the full terminal report."""
    def p(*parts):
        print(*[_term(str(x)) for x in parts])
    p(st.bold("\n=== ATS RESUME ANALYSIS: %s ===" % os.path.basename(an.doc.path)))
    p("Overall ATS score (average of %d simulated systems): %s / 100   grade %s\n" % (
        len(profiles), st.score(an.overall, st.bold("%.1f" % an.overall)), grade(an.overall)))
    p(st.bold("Simulated ATS systems"))
    for name, s in an.profile_scores.items():
        p("  %-58s %s  %s" % (name, st.score(s), st.score(s, bar(s))))
    p(st.bold("\nCategory breakdown"))
    for c in CATEGORIES:
        r = an.cats[c]
        p("  %-26s %s  %s  %s" % (CATEGORY_LABELS[c], st.score(r.score, "%5.1f" % r.score),
                                  st.score(r.score, bar(r.score)), st.dim(r.notes)))
    p(st.bold("\nWhat the parser extracted"))
    for ln in extracted_lines(an.parsed):
        p("  " + ln)
    cats = ranked_tips(an)
    if cats:
        p(st.bold("\nRewrite suggestions (biggest potential gain first)"))
        n = 0
        for c in cats[:6]:
            p("  %s  %s" % (st.bold(CATEGORY_LABELS[c]), st.dim("(up to +%.1f overall)" % an.gains[c])))
            for t in an.cats[c].tips[:3]:
                n += 1
                p("    %d. %s" % (n, t))
        if len(cats) > 6 or any(len(an.cats[c].tips) > 3 for c in cats):
            p(st.dim("  (full list in the report file)"))
    if an2:
        p(st.bold("\nImproved resume"))
        p("  Overall: %s  \u2192  %s   (%+.1f)" % (st.score(an.overall, "%.1f" % an.overall),
                                                  st.score(an2.overall, st.bold("%.1f" % an2.overall)),
                                                  an2.overall - an.overall))
        for c in CATEGORIES:
            a, b = an.cats[c].score, an2.cats[c].score
            if abs(b - a) >= 0.5 or b < 90:
                p("    %-26s %5.1f \u2192 %s" % (CATEGORY_LABELS[c], a, st.score(b)))
        if imp.todo:
            p(st.bold("\nStill needs YOUR input (the tool will not invent facts)"))
            for t in imp.todo[:8]:
                p("  - %s" % t)
            if len(imp.todo) > 8:
                p(st.dim("  ... %d more in the report" % (len(imp.todo) - 8)))
    if imp and imp.dropped:
        p(st.bold("\nCheck these original lines; they may not have carried into the improved file"))
        for ln in imp.dropped[:6]:
            p("  ! " + shorten(ln, 100))
    p(st.bold("\nFiles written"))
    for f in files:
        p("  " + f)
    p("")
