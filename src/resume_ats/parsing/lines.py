"""Classify raw lines as text/bullet/blank and re-join wrapped bullets."""

from __future__ import annotations

from collections import Counter

from ..language.dates import RANGE_RE, SINGLE_END_RE
from ..language.patterns import BULLET_RE, JOB_RE, is_heading


def to_lines(text):
    """Split text into ('text'|'bullet'|'blank', content) lines and count the bullet glyphs used."""
    out: list[tuple[str, str]] = []
    styles: Counter[str] = Counter()
    pending = False
    for raw in text.split("\n"):
        s = raw.replace("\t", "   ").rstrip()
        if not s.strip():
            out.append(("blank", ""))
            pending = False
            continue
        if is_heading(s):
            out.append(("text", s.strip()))
            pending = False
            continue
        m = BULLET_RE.match(s)
        if m:
            styles[m.group(0).strip()] += 1
            body = s[m.end():].strip()
            if not body:
                pending = True
                continue
            out.append(("bullet", body))
            pending = False
        else:
            body = s.strip()
            if pending:
                out.append(("bullet", body))
                pending = False
            else:
                out.append(("text", body))
    return out, styles


def merge_wrapped(lines):
    """Join wrapped continuation lines onto the bullet above them."""
    n = len(lines)

    def header_ahead(i):
        seen = 0
        for j in range(i + 1, n):
            k, t = lines[j]
            if k == "blank":
                continue
            if k == "bullet":
                return False
            if RANGE_RE.search(t):
                return True
            if SINGLE_END_RE.search(t) and len(t.split()) <= 14 and not t.rstrip().endswith(".") \
                    and (JOB_RE.search(t) or JOB_RE.search(lines[i][1])):
                return True
            seen += 1
            if seen >= 2:
                return False
        return False

    out: list[tuple[str, str]] = []
    for i, (kind, text) in enumerate(lines):
        if kind == "text" and out and out[-1][0] == "bullet":
            prev = out[-1][1]
            lower_start = text[:1].islower()
            long_open = (len(prev) >= 70 and prev[-1] not in ".!?:;" and len(text) < 100
                         and not RANGE_RE.search(text) and not is_heading(text) and not text.isupper()
                         and not header_ahead(i))
            if lower_start or long_open:
                out[-1] = ("bullet", prev + " " + text)
                continue
        out.append((kind, text))
    return out
