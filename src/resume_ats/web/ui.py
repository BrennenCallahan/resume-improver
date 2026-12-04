"""The Streamlit page. ``render(st)`` draws the whole page; the Streamlit module is passed in so it can be tested.

Streamlit re-runs the page from the top on every click, so the latest result is kept in ``st.session_state`` (server
memory for that visitor's session only) and the page is redrawn from it.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from .service import (
    ALLOWED_EXTENSIONS,
    MAX_JD_CHARS,
    MAX_UPLOAD_BYTES,
    ScoreRow,
    ServerBusy,
    UploadRejected,
    WebResult,
    analyze_upload,
)

RESULT_KEY = "resume_ats_result"
log = logging.getLogger(__name__)

ABOUT = """
**How the score works.** Your resume is checked in ten areas (contact details, headings, experience, dates,
keywords, formatting and more) and scored by five simulated ATS styles, then averaged. The rules are rules of thumb
written for this project, **not the real logic of any vendor's system**, so treat the result as a checklist of common
problems rather than a prediction of what a particular employer will do.

**Your file.** It is analysed in a temporary folder that is deleted straight afterwards, and this app does not save it
to a database. The results stay in server memory only for your browser session. The website's host may keep ordinary
server logs.

**No invented facts.** The rewrite never makes up numbers, employers, skills or degrees. Anything it can't know is
listed under "Still needs your input".
"""


def escape_markdown(text: str) -> str:
    """Show user-derived text literally inside st.markdown (no accidental bold, links, headings or maths)."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~$&])", r"\\\1", text)


def render(st: Any) -> None:
    """Draw the page: inputs, then (if there is one) the latest result."""
    st.set_page_config(page_title="Resume ATS Checker", layout="wide")
    st.title("Resume ATS Checker")
    st.caption("See how applicant-tracking systems are likely to read your resume, get suggestions, "
               "and download an improved copy.")
    with st.expander("How scoring works, and what happens to your file"):
        st.markdown(ABOUT)

    uploaded = st.file_uploader(
        "Upload your resume", type=[ext.lstrip(".") for ext in ALLOWED_EXTENSIONS],
        help="PDF, Word (.docx), text or Markdown, up to %d MB." % (MAX_UPLOAD_BYTES // (1024 * 1024)))
    jd_text = st.text_area("Job description (optional)", height=150, max_chars=MAX_JD_CHARS,
                           help="Paste a job posting to get a real keyword-match score for that role.")
    keywords = st.text_input("Extra skills to add (optional, comma-separated)",
                             help="Only list skills you genuinely have. They are added to your Skills section.")
    add_summary = st.checkbox("Add a professional summary built from my own details", value=True)

    if st.button("Check my resume", type="primary", disabled=uploaded is None) and uploaded is not None:
        _run(st, uploaded, jd_text, keywords, add_summary)

    result = st.session_state.get(RESULT_KEY)
    if result is not None:
        _show(st, result)


def _run(st: Any, uploaded: Any, jd_text: str, keywords: str, add_summary: bool) -> None:
    st.session_state.pop(RESULT_KEY, None)
    try:
        with st.spinner("Reading and scoring your resume..."):
            st.session_state[RESULT_KEY] = analyze_upload(
                uploaded.name, uploaded.getvalue(), jd_text=jd_text, keywords=keywords, add_summary=add_summary)
    except UploadRejected as exc:
        st.error(str(exc))
    except ServerBusy as exc:
        st.warning(str(exc))
    except Exception as exc:                                  # never show a traceback, never log resume text
        log.warning("analysis failed: %s", type(exc).__name__)
        st.error("Something went wrong while analysing that file. Please try another copy of your resume.")


def _rows(rows: list[ScoreRow], first_column: str, with_notes: bool) -> list[dict[str, Any]]:
    table = []
    for row in rows:
        entry: dict[str, Any] = {first_column: row.name, "Before": round(row.before, 1),
                                 "After": round(row.after, 1) if row.after is not None else None}
        if with_notes:
            entry["What the checker found"] = row.note
        table.append(entry)
    return table


def _bullets(st: Any, items: list[str]) -> None:
    for item in items:
        st.markdown("- " + escape_markdown(item))


def _show(st: Any, res: WebResult) -> None:
    st.divider()
    st.markdown("**Results for** " + escape_markdown(res.display_name))
    for warning in res.warnings:
        st.warning(warning)

    before, after, _ = st.columns(3)
    before.metric("Before", "%.1f  (grade %s)" % (res.before, res.grade_before))
    after.metric("After the rewrite", "%.1f  (grade %s)" % (res.after, res.grade_after),
                 delta="%+.1f" % (res.after - res.before))
    st.caption("Average of %d simulated ATS systems. %s" % (
        len(res.profiles), "The keyword score is based on your job description." if res.jd_used
        else "Add a job description above for a real keyword-match score."))

    columns = st.columns(len(res.downloads))
    for column, download in zip(columns, res.downloads):
        column.download_button(download.label, data=download.data, file_name=download.filename,
                               mime=download.mime, key="download-" + download.key,
                               type="primary" if download.key == "pdf" else "secondary")

    scores, suggestions, changes, preview = st.tabs(["Scores", "Suggestions", "What changed", "Improved resume"])
    with scores:
        st.subheader("Simulated ATS systems")
        st.dataframe(_rows(res.profiles, "ATS system", with_notes=False), hide_index=True)
        st.subheader("Categories")
        st.dataframe(_rows(res.categories, "Category", with_notes=True), hide_index=True)
    with suggestions:
        if not res.suggestions:
            st.success("Nothing major to fix. Your resume already reads well to an ATS.")
        for suggestion in res.suggestions:
            st.markdown("**%s**  (up to +%.1f points overall)" % (escape_markdown(suggestion.category),
                                                                  suggestion.potential_gain))
            _bullets(st, suggestion.tips)
    with changes:
        st.subheader("What an ATS reads from your resume")
        _bullets(st, res.extracted)
        st.subheader("What the rewrite changed")
        _bullets(st, res.notes or ["No structural changes were needed."])
        if res.changes:
            st.subheader("Bullets that were reworded (check each is still accurate)")
            for old, new in res.changes:
                st.markdown("Before: %s  \nAfter: %s" % (escape_markdown(old), escape_markdown(new)))
        st.subheader("Still needs YOUR input (the tool never invents facts)")
        _bullets(st, res.todo or ["Nothing outstanding."])
        if res.dropped:
            st.subheader("Please check: these original lines may not have carried over")
            _bullets(st, res.dropped)
    with preview:
        st.text_area("Improved resume (plain text)", value=res.preview, height=480, disabled=True,
                     label_visibility="collapsed")
