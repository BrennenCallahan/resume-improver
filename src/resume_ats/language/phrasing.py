"""Bullet and summary phrasing fixes: strong action verbs, tense, first-person removal."""

from __future__ import annotations

import re

from .verbs import CLICHES, VERB_PAST, _gerund, has_metric, inflect, to_base
from .vocab import find_lexicon_terms

_COORD_STOP = re.compile(r"\s(?:by|while|to|for|through|using|with|via|in order)\s", re.I)


def _coord(t, current):
    """'Cleaned data and writing queries' -> 'Cleaned data and wrote queries'.
    Only touches the leading clause (before by/while/to/for/using...) so purpose clauses stay intact."""
    m = _COORD_STOP.search(t)
    head, tail = (t[:m.start()], t[m.start():]) if m else (t, "")

    def sub(mm):
        b = to_base(mm.group(2).lower())
        return (mm.group(1) + inflect(b, current).lower()) if b else mm.group(0)
    return re.sub(r"(,\s+and\s+|\s+and\s+)([A-Za-z]+ing)\b", sub, head) + tail


def _verbify(rest, current, default_base):
    """Turn a phrase like 'cleaning data' into 'Cleaned data'."""
    first = rest.split(" ")[0]
    base = to_base(first) if first.lower().endswith("ing") else None
    if base:
        return _coord(inflect(base, current) + rest[len(first):], current)
    return inflect(default_base, current) + " " + rest


def fix_bullet(text, current):
    """Rewrite one bullet to open with a strong verb; returns (text, changed)."""
    t = re.sub(r"\s+", " ", text).strip().rstrip(" .;")
    orig = t
    t = re.sub(r"^(?:i|we)(?:'ve| have)?\s+(?=[a-z])", "", t, flags=re.I)
    t = re.sub(r"^my\s+(?:main\s+|key\s+|primary\s+)?(?:duties|responsibilities|role)\s+"
               r"(?:include[sd]?|was|were|is)?\s*(?:to\s+)?", "", t, flags=re.I)
    patterns = [
        (r"^(?:was |were )?(?:responsible for|accountable for)\s+(.+)$", "manage"),
        (r"^(?:was |were )?in charge of\s+(.+)$", "lead"),
        (r"^(?:duties|responsibilities)(?: included| include| were| are| consisted of)?:?\s+(.+)$", "perform"),
        (r"^tasked with\s+(.+)$", None),
    ]
    done = False
    for rx, default in patterns:
        m = re.match(rx, t, flags=re.I)
        if m:
            rest = m.group(1)
            if default is None:
                first = rest.split(" ")[0]
                base = to_base(first) if first.lower().endswith("ing") else None
                if base:
                    t = _coord(inflect(base, current) + rest[len(first):], current)
            else:
                t = _verbify(rest, current, default)
            done = True
            break
    if not done:
        m = re.match(r"^(?:worked on|working on)\s+(.+)$", t, re.I)
        if m:
            t = "Contributed to " + m.group(1)
        else:
            m = re.match(r"^(?:worked with|working with)\s+(.+)$", t, re.I)
            if m:
                t = "Collaborated with " + m.group(1)
            else:
                m = re.match(r"^(?:helped|helping|assisted|assisting)(?: with| in| to)?\s+(.+)$", t, re.I)
                if m:
                    rest = m.group(1)
                    first = rest.split(" ")[0]
                    if first.lower() in VERB_PAST:
                        t = "Contributed to " + _gerund(first.lower()) + rest[len(first):]
                    else:
                        t = "Supported " + rest
                else:
                    m = re.match(r"^(?:participated in|involved in|took part in)\s+(.+)$", t, re.I)
                    if m:
                        t = "Contributed to " + m.group(1)
    first = t.split(" ")[0]
    fl = first.lower()
    b = to_base(fl)
    if b:
        if fl.endswith("ing"):
            t = _coord(inflect(b, current) + t[len(first):], current)
        elif fl != VERB_PAST[b]:
            t = inflect(b, current) + t[len(first):]
        elif not current and fl == b:
            t = inflect(b, False) + t[len(first):]
    t = t[:1].upper() + t[1:]
    return t, t != orig


def strip_first_person(sentence):
    """Remove 'I', 'we' and 'I am' openers from a sentence."""
    s = sentence.strip()
    s2 = re.sub(r"^I(?: am|'m) (?:an? )?", "", s)
    s2 = re.sub(r"^(?:I|We)(?:'ve| have)?\s+(?=[a-z])", "", s2)
    return (s2[:1].upper() + s2[1:]) if s2 != s else s


def sentences(par):
    """Split a paragraph into sentences."""
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+(?=[A-Z])", par) if x.strip()]


def clean_summary(text):
    """Strip first-person openers; drop sentences that are only cliches (no number, <2 hard skills)."""
    kept, removed = [], []
    for s in sentences(text):
        s2 = strip_first_person(s)
        has_cliche = any(c in s2.lower() for c in CLICHES)
        concrete = has_metric(s2) or len(find_lexicon_terms(s2)) >= 2
        if has_cliche and not concrete:
            removed.append(s)
        else:
            kept.append(s2)
    return " ".join(kept), removed
