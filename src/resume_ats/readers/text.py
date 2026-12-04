"""Read plain-text and Markdown resumes."""

from __future__ import annotations

import re

from ..models import Doc
from ..textutil import clean_text


def read_text(path: str, ext: str) -> Doc:
    """Read a .txt or .md resume (UTF-8 or Windows-1252)."""
    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        t = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = raw.decode("cp1252", "replace")
    if ext == ".md":
        t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
        t = re.sub(r"(\*\*|__|`)", "", t)
        t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", t)
    return Doc(path, ext or ".txt", clean_text(t), 0, {})
