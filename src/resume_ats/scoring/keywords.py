"""Keyword scoring against a job description (or a generic skills estimate without one)."""

from __future__ import annotations

import re
from collections import Counter, OrderedDict

from ..language.vocab import LEXICON, STOPWORDS, find_lexicon_terms, term_regex
from ..models import CatResult


def jd_terms(jd, top=40):
    """Weighted keyword/phrase list extracted from a job description."""
    low = jd.lower()
    toks = re.findall(r"[a-z][a-z0-9+#./\-]*[a-z0-9+#]|[a-z]", low)
    uni = Counter(t for t in toks if t not in STOPWORDS and len(t) >= 3 and not t.isdigit())
    bi: Counter[str] = Counter()
    for a, b in zip(toks, toks[1:]):
        if a not in STOPWORDS and b not in STOPWORDS and len(a) >= 3 and len(b) >= 3:
            bi[a + " " + b] += 1
    weights = {}
    for t, (c, _) in find_lexicon_terms(jd).items():
        weights[t] = 2.0 + c
    for t, c in uni.items():
        if c >= 2:
            weights.setdefault(t, float(c))
    for t, c in bi.items():
        if c >= 2:
            weights[t] = max(weights.get(t, 0), c * 1.5)
    for t in re.findall(r"\b[A-Z][A-Za-z0-9+#.]*[A-Z0-9+#][A-Za-z0-9+#.]*\b|\b[A-Z]{2,}\b", jd):
        tl = t.lower()
        if tl not in STOPWORDS and len(tl) >= 2:
            weights[tl] = max(weights.get(tl, 0), 1.5)
    multi = [t for t in weights if " " in t]
    for t in list(weights):
        if " " not in t and any(t in m.split() for m in multi) and t not in LEXICON:
            weights.pop(t, None)
    ranked = sorted(weights.items(), key=lambda kv: -kv[1])[:top]
    return OrderedDict(ranked)


def score_keywords(P, doc, jd_text, extra_text=""):
    """Keyword match against a job description, or a generic estimate when none is given."""
    text = (doc.text + " " + extra_text).lower()
    if jd_text:
        terms = jd_terms(jd_text)
        if not terms:
            jd_text = ""
    if jd_text:
        matched, missing = [], []
        tot = sum(terms.values())
        got = 0.0
        for t, w in terms.items():
            if term_regex(t, plural=True).search(text):
                got += w
                matched.append(t)
            else:
                missing.append(t)
        pct = got / tot if tot else 0
        score = min(100.0, 100 * pct / 0.80)
        tips = []
        if missing:
            tips.append("Missing job-description keywords (add them only where they are true for you): %s." %
                        ", ".join(missing[:12]))
        if pct < 0.8:
            tips.append("Keyword match is %d%%; recruiters usually want 75-80%%+. Mirror the posting's exact "
                        "wording for skills and tools you really have." % round(pct * 100))
        return CatResult(score, "%d%% of weighted job-description keywords matched (%d/%d)" % (
            round(pct * 100), len(matched), len(terms)), tips,
            {"matched": matched, "missing": missing, "pct": pct, "jd": True})
    found = find_lexicon_terms(doc.text)
    n = len(found)
    score = min(100.0, n * 100 / 14.0)
    tips = ["No job description supplied, so this is a generic skills-richness estimate (%d recognizable skill "
            "terms). Re-run with --jd job_posting.txt for a real keyword-match score." % n]
    if n < 14:
        tips.append("Add more concrete tools, methods and domain terms that you actually use.")
    return CatResult(score, "generic estimate: %d recognizable skill terms (no --jd given)" % n, tips,
                     {"jd": False, "terms": n})
