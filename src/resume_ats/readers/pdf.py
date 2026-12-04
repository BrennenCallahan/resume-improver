"""Read PDFs through poppler's pdftotext or pypdf, rebuilding reading order for two-column pages."""

from __future__ import annotations

import importlib
import re
import shutil
import subprocess
from collections import Counter
from typing import Any

from ..compat import SUBPROCESS_KWARGS
from ..language.dates import DATE_RE
from ..language.patterns import BULLET_GLYPHS
from ..models import Doc
from ..textutil import clean_text


def find_column_split(layout):
    """Return the x-offset where a right-hand column starts in `pdftotext -layout` text, or None.
    Looks both for lines with a wide internal gap and for lines indented far from the margin."""
    lines = [ln for ln in layout.replace("\f", "\n").split("\n") if ln.strip()]
    if len(lines) < 10:
        return None
    starts = []
    for ln in lines:
        lead = len(ln) - len(ln.lstrip())
        if lead >= 20:
            starts.append(lead)                      # a line that exists only in the right column
            continue
        best = None
        for m in re.finditer(r"(?<=\S)( {3,})(?=\S)", ln):
            right = ln[m.end():].strip()
            if len(right) < 8 or (DATE_RE.search(right) and len(right) <= 30):
                continue                             # too short, or a right-aligned date, not a column
            if best is None or (m.end() - m.start()) > (best[1] - best[0]):
                best = (m.start(), m.end())
        if best:
            starts.append(best[1])
    need = max(5, int(0.3 * len(lines)))
    if len(starts) < need:
        return None
    mode = Counter(s // 4 for s in starts).most_common(1)[0][0]
    cluster = [s for s in starts if abs(s // 4 - mode) <= 1]
    if len(cluster) < need:
        return None
    x0 = min(cluster)
    both = [ln for ln in lines if ln[:x0].strip() and ln[x0:].strip()]
    left_only = [ln for ln in lines if ln[:x0].strip() and not ln[x0:].strip()]
    right_only = [ln for ln in lines if not ln[:x0].strip() and ln[x0:].strip()]
    if len(left_only) + len(right_only) < 3:
        return None                                  # real columns leave some lines with one side empty
    if both and sum(1 for ln in both if not ln[max(0, x0 - 2):x0].strip()) / len(both) < 0.7:
        return None                                  # text runs across the supposed gutter: not columns
    return x0


def _flush(out, left, right):
    """Move the pending left- then right-column lines into the output, in reading order."""
    out.extend(left)
    out.extend(right)
    del left[:], right[:]


def split_columns(layout, x0):
    """Rebuild reading order for a two-column page: full-width lines in place, then left column, then right."""
    out: list[str] = []
    for page in layout.split("\f"):
        left, right = [], []
        for ln in page.split("\n"):
            if not ln.strip():
                left.append("")
                right.append("")
                continue
            lp, rp = ln[:x0].strip(), ln[x0:].strip()
            if not rp:
                left.append(lp)
            elif not lp:
                right.append(rp)
            elif ln[max(0, x0 - 2):x0].strip():       # text crosses the gutter: a full-width line (name, contact)
                _flush(out, left, right)
                out.append(ln.strip())
            else:
                left.append(lp)
                right.append(rp)
        _flush(out, left, right)
        out.append("")
    return "\n".join(out)


def join_orphans(text):
    """Re-attach a wrapped line that a PDF reader separated from its bullet with a blank line
    (it starts in lowercase and the line before it never finished its sentence)."""
    out: list[str] = []
    for line in text.split("\n"):
        s = line.strip()
        if s and s[0].islower() and len(out) >= 2 and not out[-1].strip():
            prev = next((x for x in reversed(out) if x.strip()), "")
            ps = prev.strip()
            if ps and not ps.endswith((".", "!", "?", ":", ";")) and not ps.isupper() \
                    and (ps[0] in BULLET_GLYPHS or len(ps) >= 30):
                while out and not out[-1].strip():
                    out.pop()
                out[-1] = out[-1].rstrip() + " " + s
                continue
        out.append(line)
    return "\n".join(out)


class PdfSupportMissing(SystemExit):
    """No PDF text extractor is installed. (A SystemExit so the CLI prints it; the window offers to install.)"""


def read_pdf(path: str) -> Doc:
    """Read a PDF with pdftotext or pypdf; flags image-only files and multi-column layouts."""
    flags = {"image_only": False, "columns": False}
    text, layout, pages = "", "", 0
    if shutil.which("pdftotext"):
        try:
            a = subprocess.run(["pdftotext", "-enc", "UTF-8", path, "-"], capture_output=True, timeout=90,
                               **SUBPROCESS_KWARGS)
            text = a.stdout.decode("utf-8", "replace")
            pages = text.count("\f")
            b = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"],
                               capture_output=True, timeout=90, **SUBPROCESS_KWARGS)
            layout = b.stdout.decode("utf-8", "replace")
        except Exception:
            text = ""
    if not text.strip():
        reader_mod: Any = None
        for module_name in ("pypdf", "PyPDF2"):
            try:
                reader_mod = importlib.import_module(module_name)
                break
            except ImportError:
                continue
        if reader_mod is not None:
            try:
                r = reader_mod.PdfReader(path)
                pages = len(r.pages)
                text = "\n".join((pg.extract_text() or "") for pg in r.pages)
                try:
                    layout = "\n".join((pg.extract_text(extraction_mode="layout") or "") for pg in r.pages)
                except Exception:
                    layout = ""
            except Exception as exc:
                raise SystemExit("Could not read PDF: %s" % exc) from exc
        elif not shutil.which("pdftotext"):
            raise PdfSupportMissing("Reading PDF files needs a small free add-on called 'pypdf'.\n"
                                    "Install it with:   pip install pypdf\n"
                                    "(or install poppler so `pdftotext` is on your PATH).")
    if len(text.strip()) < 40:
        flags["image_only"] = True
    x0 = find_column_split(layout) if layout else None
    flags["columns"] = x0 is not None
    if x0 is not None:
        text = split_columns(layout, x0)             # parse in true column order, but still penalize the layout
    text = join_orphans(text)
    return Doc(path, ".pdf", clean_text(text), max(pages, 1), flags)
