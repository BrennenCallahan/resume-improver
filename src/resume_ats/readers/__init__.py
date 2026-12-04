"""File readers: one entry point, `read_any`, that picks the right reader by extension."""

from __future__ import annotations

import os

from ..models import Doc
from .docx import read_docx
from .pdf import read_pdf
from .text import read_text


def read_any(path: str) -> Doc:
    """Read a resume or job description of any supported type; raises SystemExit with a friendly message."""
    if not os.path.isfile(path):
        raise SystemExit("File not found: %s" % path)
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".docx":
            return read_docx(path)
        if ext == ".pdf":
            return read_pdf(path)
        if ext in (".txt", ".md", ".text", ""):
            return read_text(path, ext)
    except PermissionError:
        raise SystemExit("Couldn't open '%s'.\nIf it is open in another program (like Word), close it or save a "
                         "copy, then try again." % os.path.basename(path)) from None
    except OSError as exc:
        raise SystemExit("Couldn't read '%s': %s" % (os.path.basename(path), exc.strerror or exc)) from exc
    raise SystemExit("Unsupported file type '%s'. Use .pdf, .docx, .txt or .md "
                     "(for .doc/.rtf/.odt, save as .docx first)." % ext)
