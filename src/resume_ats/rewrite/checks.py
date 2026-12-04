"""Safety net: find original lines that did not make it into the rewrite."""

from __future__ import annotations

import re

from ..language.patterns import BULLET_RE, heading_key, is_heading
from ..language.verbs import to_base
from ..language.vocab import CREATIVE_HEADINGS

_WEAK_WORDS = {"duties", "duty", "included", "include", "includes", "responsible", "responsibilities", "charge",
               "tasked", "worked", "working", "helped", "helping", "assisted", "assisting", "involved",
               "participated", "part"}


def dropped_lines(orig, new, ignore=()):
    """Original lines whose content words mostly don't appear in the new text (safety net against data loss).
    Compares word stems and skips filler words, so deliberate rewrites ('Duties included cleaning' ->
    'Cleaned') are not flagged. `ignore` holds sentences the rewrite removed on purpose."""
    def toks(s):
        out = set()
        for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9+#./&'\-]*", s.lower()):
            w = re.sub(r"[^a-z0-9]", "", w)
            if len(w) >= 4 and w not in _WEAK_WORDS:
                out.add(to_base(w) or w)
        return out
    have = toks(new)
    out = []
    for raw in orig.split("\n"):
        line = BULLET_RE.sub("", raw).strip()
        for ig in ignore:
            line = line.replace(ig, " ")
        line = line.strip()
        if not line or is_heading(line) or heading_key(line) in CREATIVE_HEADINGS:
            continue
        t = toks(line)
        if len(t) >= 3 and len(t & have) / len(t) < 0.6:
            out.append(line)
    return out
