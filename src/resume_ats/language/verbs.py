"""Verb morphology, weak-phrase detection and metric detection for resume bullets."""

from __future__ import annotations

import re
from collections import OrderedDict

_IRREG = {"build": "built", "lead": "led", "run": "ran", "drive": "drove", "write": "wrote",
          "grow": "grew", "win": "won", "sell": "sold", "teach": "taught", "set": "set",
          "cut": "cut", "spend": "spent", "hold": "held", "make": "made", "oversee": "oversaw",
          "undertake": "undertook", "begin": "began", "pay": "paid", "bring": "brought",
          "take": "took", "find": "found", "give": "gave", "keep": "kept", "meet": "met", "read": "read",
          "send": "sent", "speak": "spoke", "buy": "bought", "choose": "chose", "draw": "drew",
          "understand": "understood", "rebuild": "rebuilt"}

_DOUBLE = {"plan", "ship", "map", "program", "control", "submit", "commit", "tag", "run",
           "win", "set", "cut", "stop", "drop", "wrap", "log", "plot", "trim", "scan", "format", "vet"}

_BASES = """accelerate achieve acquire adapt administer advise align analyze architect assess audit author
automate budget build calculate champion clarify coach collaborate communicate compile complete conduct
configure consolidate construct consult contribute control convert coordinate create cut debug decrease
define delegate deliver deploy design develop devise diagnose direct document drive earn edit educate
eliminate empower enable engineer enhance ensure establish evaluate execute expand expedite facilitate
forecast formulate generate grow guide identify implement improve increase initiate innovate install
integrate interview introduce investigate launch lead leverage maintain manage map market mentor migrate
minimize model modernize monitor negotiate onboard operate optimize orchestrate organize oversee own
partner perform pioneer plan prepare present prioritize process procure produce program promote propose
prototype provide publish reconcile recruit redesign reduce refactor refine reengineer replace report
research resolve restructure retain review revamp revise run safeguard save scale schedule secure select
serve ship simplify solve source spearhead standardize streamline strengthen supervise support surpass
sustain synthesize teach test track train transform translate triage troubleshoot tune unify upgrade
validate visualize win write apply verify modify notify specify sell
clean query draft assemble craft curate gather handle host inspect interpret instruct log plot trim scan format
catalog chair collect compare compose conceptualize convene correct counsel cultivate customize decide
demonstrate detect determine discover dispatch distribute enforce enlist estimate examine exceed extract
fabricate finalize finance fix import inventory label lecture locate manufacture master measure mediate merge
motivate navigate normalize obtain outline outperform overhaul package patch pilot pitch place position predict
prevent price profile protect pull purchase quantify raise rank reach realign rebuild receive recognize
recommend reconfigure record rectify reorganize repair repurpose request retrieve reverse route sample scope
score screen script sequence shape share shepherd simulate sort sponsor stabilize stage steer store study
summarize supply survey tabulate tailor target tighten trace transcribe transfer uncover update upsell vet
weigh wire wrangle find give keep meet read send speak buy choose draw understand""".split()


def _past(b):
    """Past tense of a base verb ('build' -> 'built')."""
    if b in _IRREG:
        return _IRREG[b]
    if b in _DOUBLE:
        return b + b[-1] + "ed"
    if b.endswith("e"):
        return b + "d"
    if b.endswith("y") and b[-2] not in "aeiou":
        return b[:-1] + "ied"
    return b + "ed"


def _gerund(b):
    """-ing form of a base verb."""
    if b.endswith("ie"):
        return b[:-2] + "ying"
    if b in _DOUBLE:
        return b + b[-1] + "ing"
    if b.endswith("e") and not b.endswith("ee"):
        return b[:-1] + "ing"
    return b + "ing"


VERB_PAST = OrderedDict((b, _past(b)) for b in _BASES)

PAST_TO_BASE = {v: k for k, v in VERB_PAST.items()}

ACTION_FORMS = set(VERB_PAST) | set(VERB_PAST.values())


def to_base(word):
    """Base form of an inflected verb, or None if it is not a known resume action verb."""
    w = word.lower()
    if w in VERB_PAST:
        return w
    if w in PAST_TO_BASE:
        return PAST_TO_BASE[w]
    cands = []
    if w.endswith("ing") and len(w) > 4:
        cands += [w[:-3], w[:-3] + "e"]
        if len(w) > 5 and w[-4] == w[-5]:
            cands.append(w[:-4])
    if w.endswith("ies"):
        cands.append(w[:-3] + "y")
    if w.endswith("es"):
        cands.append(w[:-2])
    if w.endswith("s"):
        cands.append(w[:-1])
    for c in cands:
        if c in VERB_PAST:
            return c
    return None


def inflect(base, current):
    """Capitalized base or past-tense form of a verb, depending on `current`."""
    word = base if current else VERB_PAST.get(base, base + "ed")
    return word[:1].upper() + word[1:]


def is_action_word(word):
    """True if the word is a strong action verb (any tense)."""
    lw = word.lower().strip(",.;:")
    if lw in ACTION_FORMS:
        return True
    if lw.endswith("ing"):
        return False
    if lw.endswith("ed") and len(lw) > 4 and lw not in ("involved", "tasked", "assisted", "helped"):
        return True
    return bool(to_base(lw))


WEAK_RE = re.compile(
    r"^(?:i\b|i'|we\b|my\b|was\b|were\b|am\b|is\b|responsible\b|duties\b|responsibilities\b|"
    r"tasked\b|in charge\b|accountable\b|worked (?:on|with)\b|working (?:on|with)\b|helped\b|"
    r"helping\b|assisted\b|assisting\b|participated\b|involved\b|took part\b)", re.I)

CLICHES = ["team player", "hard-working", "hardworking", "detail-oriented", "detail oriented",
           "results-driven", "results driven", "self-starter", "go-getter", "think outside the box",
           "synergy", "passionate", "dynamic", "highly motivated", "fast-paced", "proven track record",
           "excellent communication skills", "strong work ethic"]

METRIC_RE = re.compile(
    r"(\$\s?\d|\d\s?%|\b\d+(?:\.\d+)?\s?(?:k|m|mm|bn|x)\b|\b\d{1,3}(?:,\d{3})+\b|"
    r"\b(?:[2-9]\d|\d{3,})\b|\b(?:doubled|tripled|halved|quadrupled)\b|"
    r"\b(?:of|by|to|from|over|under|than|top|about|across|serving|managed|led)\s+\d+\b)", re.I)

YEAR_STRIP = re.compile(r"(?<![$\d,.])\b(?:19|20)\d{2}\b(?!\s?%)")


def has_metric(text):
    """True if the text contains a number, percentage, amount or similar measurable result."""
    return bool(METRIC_RE.search(YEAR_STRIP.sub(" ", text)))
