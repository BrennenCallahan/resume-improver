"""Everything a web page needs, with no web framework in sight.

``analyze_upload`` takes the bytes a visitor uploaded, refuses anything unsafe or unreasonable, runs the normal
pipeline inside a private temporary folder that is deleted afterwards, and hands back plain data (scores, text and
the improved files as bytes). Nothing is written anywhere that outlives the call, and the visitor's file name is never
used to build a path.
"""

from __future__ import annotations

import io
import os
import re
import tempfile
import threading
import unicodedata
import zipfile
from dataclasses import dataclass, field
from typing import Optional

from ..export.text import to_text
from ..pipeline import process
from ..profiles import CATEGORIES, CATEGORY_LABELS
from ..readers import read_any
from ..readers.pdf import PdfSupportMissing
from ..report.common import extracted_lines, ranked_tips
from ..scoring.engine import grade

ALLOWED_EXTENSIONS = (".pdf", ".docx", ".txt", ".md")
MAX_UPLOAD_BYTES = 5 * 1024 * 1024           # PDF / Word files
MAX_TEXT_UPLOAD_BYTES = 1024 * 1024          # plain text / Markdown: a resume is a few kilobytes
MAX_UNZIPPED_BYTES = 40 * 1024 * 1024        # a .docx is a zip file; refuse ones that expand into something huge
MAX_ZIP_ENTRIES = 2000
MAX_TEXT_CHARS = 200_000                     # extracted text; about 100 pages
MAX_JD_CHARS = 20_000
MAX_KEYWORDS = 25
MAX_KEYWORD_CHARS = 40
MAX_CONCURRENT_ANALYSES = 2

_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_ANALYSES)
_MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
    "report": "text/markdown",
}
_LABELS = {"pdf": "Improved resume (PDF)", "docx": "Improved resume (Word)", "txt": "Improved resume (text)",
           "report": "Full report (Markdown)"}
_FILENAME_SUFFIX = {"pdf": "_improved.pdf", "docx": "_improved.docx", "txt": "_improved.txt",
                    "report": "_ats_report.md"}


class UploadRejected(ValueError):
    """The visitor's input can't be processed. The message is written for them and is safe to show."""


class ServerBusy(RuntimeError):
    """Too many analyses are already running. Showing the message and asking them to retry is the right response."""


@dataclass
class ScoreRow:
    name: str
    before: float
    after: Optional[float]
    note: str = ""


@dataclass
class Suggestion:
    category: str
    potential_gain: float
    tips: list[str]


@dataclass
class Download:
    key: str                 # 'pdf', 'docx', 'txt' or 'report'
    label: str
    filename: str
    mime: str
    data: bytes


@dataclass
class WebResult:
    display_name: str
    before: float
    after: float
    grade_before: str
    grade_after: str
    jd_used: bool
    profiles: list[ScoreRow]
    categories: list[ScoreRow]
    suggestions: list[Suggestion]
    extracted: list[str]
    notes: list[str]
    changes: list[tuple[str, str]]
    todo: list[str]
    dropped: list[str]
    preview: str
    warnings: list[str] = field(default_factory=list)
    downloads: list[Download] = field(default_factory=list)


# ---- input checks -------------------------------------------------------------------------------------------


def _basename(filename: str) -> str:
    return re.split(r"[\\/]", filename or "")[-1]


def safe_stem(filename: str) -> str:
    """A harmless name to build download file names from: letters, digits, dot, dash, underscore and space only."""
    stem = os.path.splitext(_basename(filename))[0]
    stem = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode("ascii")     # Résumé -> Resume
    stem = re.sub(r"[^A-Za-z0-9._ -]+", "_", stem).strip(" ._-")[:60]
    return stem or "resume"


def display_name(filename: str) -> str:
    """The upload's name as shown back to the visitor: control characters removed, length capped."""
    name = "".join(ch for ch in _basename(filename) if ch.isprintable())[:80].strip()
    return name or "your resume"


def validate_upload(filename: str, data: bytes) -> str:
    """Check an upload without opening it fully. Returns its lower-case extension or raises UploadRejected."""
    ext = os.path.splitext(_basename(filename))[1].lower()
    if ext == ".doc":
        raise UploadRejected("Old Word (.doc) files aren't supported. In Word choose File > Save As > "
                             "Word Document (.docx), then upload that copy.")
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadRejected("Unsupported file type '%s'. Upload a .pdf, .docx, .txt or .md file." % (ext or "(none)"))
    if not data:
        raise UploadRejected("That file is empty.")
    limit = MAX_TEXT_UPLOAD_BYTES if ext in (".txt", ".md") else MAX_UPLOAD_BYTES
    if len(data) > limit:
        raise UploadRejected("That file is larger than %d MB. A resume should be far smaller; "
                             "try exporting it again." % (limit // (1024 * 1024) or 1))
    if ext == ".pdf" and b"%PDF-" not in data[:1024]:
        raise UploadRejected("That doesn't look like a PDF file.")
    if ext == ".docx":
        _check_docx_container(data)
    if ext in (".txt", ".md") and b"\x00" in data[:4096]:
        raise UploadRejected("That looks like a binary file, not text.")
    return ext


def _check_docx_container(data: bytes) -> None:
    """A .docx is a zip archive. Refuse files that aren't one, and ones that would expand into a huge amount of data."""
    not_word = UploadRejected("That doesn't look like a Word (.docx) file.")
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise not_word
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
    except zipfile.BadZipFile:
        raise not_word from None
    if len(infos) > MAX_ZIP_ENTRIES or sum(i.file_size for i in infos) > MAX_UNZIPPED_BYTES:
        raise UploadRejected("That Word file is unusually large inside. Please re-save it as a normal resume.")


def parse_keywords(text: str) -> list[str]:
    """'SQL, Tableau; dbt' -> ['SQL', 'Tableau', 'dbt'] (deduplicated, trimmed, capped)."""
    seen: dict[str, str] = {}
    for item in re.split(r"[,;\n]+", text or ""):
        item = "".join(ch for ch in item if ch.isprintable()).strip()[:MAX_KEYWORD_CHARS]
        if item and item.lower() not in seen:
            seen[item.lower()] = item
    return list(seen.values())[:MAX_KEYWORDS]


# ---- the analysis -------------------------------------------------------------------------------------------


def analyze_upload(filename: str, data: bytes, *, jd_text: str = "", keywords: str = "",
                   add_summary: bool = True) -> WebResult:
    """Score an uploaded resume, rewrite it, and return everything the page needs (see the module docstring)."""
    ext = validate_upload(filename, data)
    jd_text = (jd_text or "").strip()
    if len(jd_text) > MAX_JD_CHARS:
        raise UploadRejected("The job description is longer than %d characters. Paste just the posting."
                             % MAX_JD_CHARS)
    extra = parse_keywords(keywords)

    if not _SLOTS.acquire(blocking=False):
        raise ServerBusy("The checker is busy right now. Please try again in a moment.")
    try:
        with tempfile.TemporaryDirectory(prefix="resume_ats_") as work:
            path = os.path.join(work, "resume" + ext)                 # never the visitor's own file name
            with open(path, "wb") as fh:
                fh.write(data)
            jd_path = ""
            if jd_text:
                jd_path = os.path.join(work, "job_description.txt")
                with open(jd_path, "w", encoding="utf-8") as fh:
                    fh.write(jd_text)
            try:
                if len(read_any(path).text) > MAX_TEXT_CHARS:
                    raise UploadRejected("That file contains far more text than a resume. "
                                         "Please upload just your resume.")
                res = process(path, out_dir=os.path.join(work, "out"), jd_path=jd_path,
                              formats=("pdf", "docx", "txt"), add_keywords=extra, add_summary=add_summary)
            except PdfSupportMissing:
                raise UploadRejected("This site can't read PDF files right now. Please upload a Word (.docx) or "
                                     "text version instead.") from None
            except SystemExit as exc:                       # the readers report problems this way
                raise UploadRejected("We couldn't read that file: %s" % (exc.code or "unknown problem")) from None
            files = {}
            for key in ("pdf", "docx", "txt", "report"):
                with open(res.paths[key], "rb") as fh:
                    files[key] = fh.read()
    finally:
        _SLOTS.release()

    an, an2, imp = res.an, res.an2, res.imp
    if an2 is None or imp is None:
        raise RuntimeError("the rewrite step produced no result")
    stem = safe_stem(filename)
    warnings = []
    if res.doc.flags.get("image_only"):
        warnings.append("This PDF has no selectable text (it looks scanned), so an ATS would see an empty resume. "
                        "Export a text-based PDF or a Word file instead.")
    return WebResult(
        display_name=display_name(filename),
        before=an.overall, after=an2.overall,
        grade_before=grade(an.overall), grade_after=grade(an2.overall),
        jd_used=res.jd_used,
        profiles=[ScoreRow(name, score, an2.profile_scores[name]) for name, score in an.profile_scores.items()],
        categories=[ScoreRow(CATEGORY_LABELS[c], an.cats[c].score, an2.cats[c].score, an.cats[c].notes)
                    for c in CATEGORIES],
        suggestions=[Suggestion(CATEGORY_LABELS[c], an.gains[c], list(an.cats[c].tips)) for c in ranked_tips(an)],
        extracted=extracted_lines(an.parsed),
        notes=list(imp.notes), changes=list(imp.changes[:40]), todo=list(imp.todo), dropped=list(imp.dropped),
        preview=to_text(imp.struct),
        warnings=warnings,
        downloads=[Download(key, _LABELS[key], stem + _FILENAME_SUFFIX[key], _MIME[key], files[key])
                   for key in ("pdf", "docx", "txt", "report")],
    )
