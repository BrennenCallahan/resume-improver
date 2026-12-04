"""Spell out degree and school abbreviations without adding facts."""

from __future__ import annotations

import re

from ..language.dates import DATE_RE
from ..language.patterns import INSTITUTION_RE

_DEG_MAP = [
    (r"B\.?B\.?A\.?", "Bachelor of Business Administration"),
    (r"B\.?S\.?|B\.?Sc\.?", "Bachelor of Science"),
    (r"B\.?A\.?", "Bachelor of Arts"),
    (r"M\.?B\.?A\.?", "Master of Business Administration"),
    (r"M\.?S\.?|M\.?Sc\.?", "Master of Science"),
    (r"M\.?A\.?", "Master of Arts"),
    (r"Ph\.?D\.?", "Doctor of Philosophy"),
]


def normalize_edu_line(t):
    """Spell out degree/school abbreviations at the start of a line. Never adds facts."""
    t = re.sub(r"\bUniv\b\.?", "University", t)
    t = re.sub(r"\bColl\b\.?", "College", t)
    for rx, full in _DEG_MAP:
        m = re.match(r"^(?:%s)(?![A-Za-z.])\s*(?P<rest>.*)$" % rx, t)
        if not m:
            continue
        rest = m.group("rest").strip()
        if not rest:
            return full
        if re.match(r"(?i)in\b", rest):
            return full + " " + rest
        had_sep = bool(re.match(r"[,|–—-]", rest))
        segs = [s.strip() for s in re.split(r"[,|–—]", rest) if s.strip()]
        rest = rest.lstrip(",|-–— ")
        if not segs or INSTITUTION_RE.search(segs[0]):
            return full + ", " + rest                # 'BS, Texas State University'
        later = [s for s in segs[1:] if not DATE_RE.fullmatch(s)]
        if any(INSTITUTION_RE.search(s) for s in later):
            return full + " in " + rest              # 'B.S. Statistics, Texas State University'
        if not later and not had_sep:
            return full + " in " + rest              # 'B.S. Statistics' / 'B.S. Statistics, 2017'
        # Ambiguous ('MBA, UC Berkeley Haas, 2016'): keep the author's own punctuation rather than guess.
        return full + (", " if had_sep else " ") + rest
    return t
