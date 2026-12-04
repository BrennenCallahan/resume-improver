"""Facts derived from the resume itself (years of experience, phone formatting)."""

from __future__ import annotations

import re

from ..language.dates import ord_of


def years_of_experience(entries):
    """Years of work experience, counting overlapping jobs once."""
    iv = sorted((ord_of(e.start), ord_of(e.end, True)) for e in entries if e.start and e.end)
    if not iv:
        return 0
    total, cs, ce = 0, iv[0][0], iv[0][1]
    for s, e in iv[1:]:
        if s <= ce:
            ce = max(ce, e)
        else:
            total += ce - cs
            cs, ce = s, e
    total += ce - cs
    return total // 12


def normalize_phone(p):
    """Format a 10-digit US number as (555) 123-4567; leave anything else as written."""
    digits = re.sub(r"\D", "", p)
    if len(digits) == 10:
        return "(%s) %s-%s" % (digits[:3], digits[3:6], digits[6:])
    if len(digits) == 11 and digits[0] == "1":
        return "(%s) %s-%s" % (digits[1:4], digits[4:7], digits[7:])
    return p.strip()
