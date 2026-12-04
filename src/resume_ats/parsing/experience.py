"""Turn the Work Experience lines into structured job entries."""

from __future__ import annotations

import re
from typing import Optional

from ..language.dates import RANGE_RE, SINGLE_END_RE, parse_date_tok
from ..language.patterns import COMPANY_RE, JOB_RE, LOC_RE
from ..models import Entry


def classify_header(parts):
    """Split a job header into (title, company, location, uncertain)."""
    joined = " | ".join(p for p in parts if p and p.strip())
    loc = ""
    m = LOC_RE.search(joined)
    if m:
        loc = m.group(0)
        joined = LOC_RE.sub(" | ", joined, count=1)
    elif re.search(r"\bRemote\b", joined):
        loc = "Remote"
        joined = re.sub(r"\bRemote\b", " | ", joined, count=1)
    raw = re.split(r"\s*\|\s*|\s+[-\u2013\u2014]\s+|\s{2,}|\s+@\s+|\s+at\s+|,\s+(?=[A-Z&])", joined)
    pieces: list[str] = []
    for p in raw:
        p = p.strip(" ,-\u2013\u2014|\u2022\t()")
        if not p:
            continue
        if pieces and re.fullmatch(r"(?i)(inc|llc|ltd|corp|co|plc|gmbh|l\.l\.c|incorporated)\.?", p):
            pieces[-1] += ", " + p
        else:
            pieces.append(p)
    title_parts = [p for p in pieces if JOB_RE.search(p) and not COMPANY_RE.search(p)]
    company_parts = [p for p in pieces if COMPANY_RE.search(p)]
    rest = [p for p in pieces if p not in title_parts and p not in company_parts]
    uncertain = False
    if not title_parts and not company_parts and len(pieces) >= 2:
        title_parts, rest = [pieces[0]], pieces[1:]
        uncertain = True
    elif not title_parts and company_parts and rest:
        title_parts, rest = [rest[0]], rest[1:]
    if company_parts:
        company_parts += rest
    else:
        company_parts = rest
    return ", ".join(title_parts), ", ".join(company_parts), loc, uncertain


def parse_experience(lines):
    """Group experience lines into Entry objects (header, dates, bullets)."""
    items = list(lines)
    n = len(items)

    def date_ahead(i, k=2):
        cnt, j = 0, i + 1
        while j < n and cnt < k:
            kind, text = items[j]
            if kind == "blank":
                j += 1
                continue
            if kind == "bullet":
                return False
            if RANGE_RE.search(text):
                return True
            if SINGLE_END_RE.search(text) and len(text.split()) <= 14 and not text.rstrip().endswith(".") \
                    and (JOB_RE.search(items[i][1]) or JOB_RE.search(text)):
                return True
            cnt += 1
            j += 1
        return False

    entries: list[Entry] = []
    cur: Optional[Entry] = None
    pending: list[str] = []
    for i, (kind, text) in enumerate(items):
        if kind == "blank":
            continue
        m = RANGE_RE.search(text) if kind == "text" else None
        sm = None
        if kind == "text" and not m and len(text.split()) <= 14 and not text.rstrip().endswith("."):
            sm = SINGLE_END_RE.search(text)
            if sm and not (JOB_RE.search(text[:sm.start()]) or (pending and JOB_RE.search(pending[-1]))):
                sm = None
        if m or sm:
            e = Entry()
            if m:
                e.start_tok, e.end_tok = m.group("s"), m.group("e")
                rest = (text[:m.start()] + " " + text[m.end():]).strip(" |,-\u2013\u2014\u2022\t()")
            elif sm:
                e.start_tok = e.end_tok = sm.group("d")
                rest = text[:sm.start()].strip(" |,-\u2013\u2014\u2022\t()")
            e.header_raw = list(pending[-2:]) + ([rest] if rest else [])
            pending = []
            entries.append(e)
            cur = e
        elif kind == "bullet":
            if cur is None:
                cur = Entry()
                cur.open = False
                entries.append(cur)
            cur.bullets.append(text)
            cur.open = False
        else:
            short = len(text.split()) <= 14
            if cur is not None and cur.open and not cur.bullets and short and not date_ahead(i) \
                    and not text.rstrip().endswith(".") and len(cur.header_raw) < 3:
                t, c, _, _ = classify_header(cur.header_raw)
                if not (t and c):
                    cur.header_raw.append(text)
                    continue
            if date_ahead(i) and short:
                pending.append(text)
            elif cur is not None:
                cur.paragraphs.append(text)
                cur.open = False
            else:
                pending.append(text)
    for e in entries:
        e.title, e.company, e.location, e.uncertain = classify_header(e.header_raw)
        if e.start_tok:
            e.start = parse_date_tok(e.start_tok)
            e.end = parse_date_tok(e.end_tok)
            e.current = (e.end == "present")
    return entries
