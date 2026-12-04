"""Small text helpers shared by readers, scorers and writers."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from .language.patterns import BULLET_GLYPHS

_ZW = re.compile("[\u200b-\u200f\u2060\ufeff]")


def clean_text(t: str) -> str:
    """Normalize unicode, newlines, zero-width characters and blank lines."""
    t = unicodedata.normalize("NFKC", t)
    t = t.replace("\u00a0", " ").replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    t = _ZW.sub("", t)
    t = re.sub(r"[ \v]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def risky_glyphs(text):
    """Characters an ATS may turn into junk: emoji, icons, private-use and replacement characters."""
    c: Counter[str] = Counter()
    for ch in text:
        if ch in BULLET_GLYPHS or ch in "\u00a9\u00ae\u2122\u00b0":
            continue
        cat = unicodedata.category(ch)
        if cat in ("Co", "Cn", "Cs") or (cat == "So" and ord(ch) > 0x2000) or ord(ch) >= 0x1F000 or ch == "\ufffd":
            c[ch] += 1
    return c


def tick(ok):
    """Check or cross mark for terminal notes."""
    return "\u2713" if ok else "\u2717"


def shorten(s: str, n: int = 75) -> str:
    """Collapse whitespace and truncate with an ellipsis."""
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + "\u2026"


def sanitize(s: str, strip: bool = True) -> str:
    """Remove emoji/icons/decorative glyphs that ATS parsers turn into junk."""
    s = re.sub(r"\s[%s]\s" % re.escape(BULLET_GLYPHS), ", ", s)
    for ch in list(risky_glyphs(s)):
        s = s.replace(ch, "")
    s = "".join(ch for ch in s if ch not in BULLET_GLYPHS)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip() if strip else s
