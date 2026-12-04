"""The end-to-end pipeline used by both the command line and the window."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from typing import Optional

from .export.docx import write_docx
from .export.pdf import write_pdf
from .export.text import to_text
from .models import Doc, ProfileSet, Result
from .profiles import CATEGORIES, PROFILES
from .readers import read_any
from .report.markdown import render_markdown
from .rewrite.builder import build_improved
from .rewrite.checks import dropped_lines
from .rewrite.interactive import Asker
from .scoring.engine import grade, run_analysis
from .textutil import clean_text


def process(resume_path: str, out_dir: Optional[str] = None, jd_path: str = "",
            profiles: Optional[ProfileSet] = None,
            formats: Iterable[str] = ("pdf", "docx", "txt"), add_keywords: Iterable[str] = (),
            add_summary: bool = True, rewrite: bool = True, asker: Optional[Asker] = None,
            want_json: bool = False) -> Result:
    """Everything the command line and the window share: read, score, rewrite, re-score, write files."""
    profiles = profiles or PROFILES
    doc = read_any(resume_path)
    jd_text = read_any(jd_path).text if jd_path else ""
    an = run_analysis(doc, jd_text, profiles)
    res = Result(doc, an, profiles, bool(jd_text))
    stem = os.path.splitext(os.path.basename(resume_path))[0]
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(resume_path)), "ats_output")
    os.makedirs(out_dir, exist_ok=True)

    if rewrite:
        imp = build_improved(an.parsed, doc, an, add_summary=add_summary, add_keywords=list(add_keywords),
                             asker=asker)
        fmts = {f.strip().lower() for f in formats} & {"pdf", "docx", "txt"} or {"pdf", "docx", "txt"}
        redoc = None
        if "pdf" in fmts:                               # the PDF is the main deliverable, so it is listed first
            pdf_path = res.paths["pdf"] = os.path.join(out_dir, stem + "_improved.pdf")
            lossy, n_pages = write_pdf(imp.struct, pdf_path)
            res.files.append(pdf_path)
            if lossy:
                imp.notes.append("%d character(s) can't be shown in the PDF's built-in fonts and were replaced with "
                                 "'?'. The Word (.docx) version keeps them." % lossy)
            # Used only when neither Word nor text was asked for: score the same text that is in the PDF.
            redoc = Doc(pdf_path, ".pdf", clean_text(to_text(imp.struct)), n_pages,
                        {"image_only": False, "columns": False})
        if "docx" in fmts:
            written = res.paths["docx"] = os.path.join(out_dir, stem + "_improved.docx")
            write_docx(imp.struct, written)
            res.files.append(written)
            redoc = read_any(written)                   # score what an ATS gets back from the saved Word file
        if "txt" in fmts:
            txt_path = res.paths["txt"] = os.path.join(out_dir, stem + "_improved.txt")
            with open(txt_path, "w", encoding="utf-8") as fh:
                fh.write(to_text(imp.struct))
            res.files.append(txt_path)
            if "docx" not in fmts and "pdf" not in fmts:
                redoc = read_any(txt_path)
        assert redoc is not None, "at least one output format is always selected"
        imp.dropped = dropped_lines(doc.text, to_text(imp.struct), imp.removed)
        res.an2 = run_analysis(redoc, jd_text, profiles)
        res.imp = imp

    md_path = res.paths["report"] = os.path.join(out_dir, stem + "_ats_report.md")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(render_markdown(an, res.imp, res.an2, profiles, bool(jd_text)))
    res.files.append(md_path)
    if want_json:
        jp = res.paths["json"] = os.path.join(out_dir, stem + "_ats_report.json")

        def pack(a):
            return {"overall": round(a.overall, 1), "grade": grade(a.overall),
                    "profiles": {k: round(v, 1) for k, v in a.profile_scores.items()},
                    "categories": {c: {"score": round(a.cats[c].score, 1), "notes": a.cats[c].notes,
                                       "suggestions": a.cats[c].tips} for c in CATEGORIES}}
        with open(jp, "w", encoding="utf-8") as fh:
            json.dump({"input": resume_path, "before": pack(an), "after": pack(res.an2) if res.an2 else None,
                       "todo": res.imp.todo if res.imp else []}, fh, indent=2, ensure_ascii=False)
        res.files.append(jp)
    return res
