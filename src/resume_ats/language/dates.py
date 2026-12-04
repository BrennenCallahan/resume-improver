"""Date regexes and helpers (parsing, ordering, formatting, joining wrapped dates)."""

from __future__ import annotations

import datetime as dt
import re

TODAY = dt.date.today()

MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
         r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")

YEAR = r"(?:19|20)\d{2}"

DATE_TOKEN = r"(?:%s\.?,?\s+%s|\d{1,2}[/.]%s|%s)" % (MONTH, YEAR, YEAR, YEAR)

PRESENT = r"(?:present|current|now|today|ongoing|till date|to date)"


# The last separator alternative tolerates PDF extractors that drop a line-end hyphen ('Aug 2016 Dec 2019').
RANGE_RE = re.compile(
    r"(?<!\d)(?P<s>%s)(?:\s*[-\u2013\u2014]\s*|\s+(?:to|until|through)\s+|\s+(?=(?:%s|%s)\b))(?P<e>%s|%s)(?!\d)"
    % (DATE_TOKEN, MONTH, PRESENT, DATE_TOKEN, PRESENT), re.I)

DATE_RE = re.compile(r"(?<!\d)%s(?!\d)" % DATE_TOKEN, re.I)

SINGLE_END_RE = re.compile(r"[\s,|\-–—(]+(?P<d>%s)\)?\s*$" % DATE_TOKEN, re.I)


# Dates wrapped across lines in narrow columns:  'Jan' / '2020 - Present'   and   'Aug 2016 -' / 'Dec 2019'
_SPLIT_MONTH = re.compile(
    r"(?im)\b(%s)\.?[ \t]*\n[ \t]*(?=(?:19|20)\d{2}[ \t]*(?:[-–—]|to\b|until\b|through\b|$))" % MONTH)

_SPLIT_RANGE = re.compile(
    r"(?i)((?:%s)[ \t]*(?:[-–—]|\bto\b))[ \t]*\n[ \t]*(?=(?:%s|%s))" % (DATE_TOKEN, DATE_TOKEN, PRESENT))


def join_split_dates(text):
    """Re-join dates that a narrow column split across lines ('Jan' / '2020 - Present')."""
    text = _SPLIT_MONTH.sub(lambda m: m.group(1) + " ", text)
    return _SPLIT_RANGE.sub(lambda m: m.group(1) + " ", text)


MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

MON_ABBR = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def parse_date_tok(tok):
    """Parse 'Mar 2021', '03/2021', '2021' or 'Present' into (year, month) / 'present' / None."""
    t = tok.strip().lower().rstrip(".,")
    if re.fullmatch(PRESENT, t):
        return "present"
    m = re.match(r"(%s)\.?,?\s+(%s)$" % (MONTH, YEAR), t)
    if m:
        return (int(m.group(2)), MONTHS[m.group(1)[:3]])
    m = re.match(r"(\d{1,2})[/.](%s)$" % YEAR, t)
    if m:
        mo = int(m.group(1))
        return (int(m.group(2)), mo if 1 <= mo <= 12 else None)
    m = re.match(r"(%s)$" % YEAR, t)
    if m:
        return (int(m.group(1)), None)
    return None


def ord_of(d, end=False):
    """Month ordinal of a parsed date, for comparing and subtracting dates."""
    if d == "present":
        return TODAY.year * 12 + TODAY.month
    return d[0] * 12 + (d[1] or (12 if end else 1))


def fmt_date(tok):
    """Format a date token as 'Mon YYYY' (or 'YYYY' / 'Present')."""
    d = parse_date_tok(tok)
    if d == "present":
        return "Present"
    if d is None:
        return tok.strip()
    return "%s %d" % (MON_ABBR[d[1]], d[0]) if d[1] else str(d[0])


def date_style(tok):
    """'text-month', 'numeric-month' or 'year-only'."""
    t = tok.strip().lower()
    if re.match(MONTH, t):
        return "text-month"
    if re.match(r"\d{1,2}[/.]", t):
        return "numeric-month"
    return "year-only"
