"""Plain-text rendering of the improved resume."""

from __future__ import annotations

from typing import Any

from ..textutil import sanitize


def to_text(S: dict[str, Any]) -> str:
    """Render the improved resume structure as plain text."""
    out = [S["name"]] if S["name"] else []
    out += S["headline"]
    if S["contact"]:
        out.append(" | ".join(S["contact"]))
    for title, blocks in S["sections"]:
        out += ["", title.upper()]
        first_job = True
        for b in blocks:
            if b[0] == "job":
                if not first_job:
                    out.append("")
                first_job = False
                out.append(b[1])
                if b[2]:
                    out.append(b[2])
            elif b[0] == "bullet":
                out.append("- " + b[1])
            elif b[0] == "skills":
                out.append((b[1] + ": " if b[1] else "") + b[2])
            else:
                out.append(b[1])
    return "\n".join(sanitize(ln) for ln in out).strip() + "\n"
