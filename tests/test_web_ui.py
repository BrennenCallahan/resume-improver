"""The Streamlit page logic, driven through a fake ``st`` (no Streamlit needed)."""

from __future__ import annotations

import dataclasses
import logging
import runpy
import sys
from pathlib import Path

import pytest

from resume_ats.web import ui
from resume_ats.web.service import ServerBusy, UploadRejected
from tests.fake_st import FakeSt, FakeUpload

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def good_upload(fixtures_dir) -> FakeUpload:
    return FakeUpload("messy_resume.txt", (fixtures_dir / "messy_resume.txt").read_bytes())


def download_names(st: FakeSt) -> list[str]:
    return [kwargs["file_name"] for _, kwargs in st.named("download_button")]


# ---- the empty page ------------------------------------------------------------------------------------------


def test_empty_page_shows_the_inputs_and_nothing_else():
    st = FakeSt()
    ui.render(st)
    assert st.named("title") == [(("Resume ATS Checker",), {})]
    (uploader_args, uploader_kwargs), = st.named("file_uploader")
    assert sorted(uploader_kwargs["type"]) == ["docx", "md", "pdf", "txt"]
    (_, button_kwargs), = st.named("button")
    assert button_kwargs["disabled"] is True                   # nothing to check yet
    assert not st.named("download_button") and not st.named("error") and not st.named("metric")


def test_the_about_text_is_honest_about_scoring_and_privacy():
    st = FakeSt()
    ui.render(st)
    about = st.text("markdown")
    assert "not the real logic of any vendor" in about
    assert "deleted straight afterwards" in about and "does not save it" in about


def test_button_is_enabled_once_a_file_is_chosen(good_upload):
    st = FakeSt(upload=good_upload)
    ui.render(st)
    (_, button_kwargs), = st.named("button")
    assert button_kwargs["disabled"] is False
    assert not st.named("download_button")                      # chosen, but not analysed until the click


def test_clicking_without_a_file_does_nothing(monkeypatch):
    monkeypatch.setattr(ui, "analyze_upload", lambda *a, **k: pytest.fail("should not run"))
    st = FakeSt(upload=None, clicked=True)
    ui.render(st)
    assert ui.RESULT_KEY not in st.session_state and not st.named("error")


# ---- a successful run ----------------------------------------------------------------------------------------


def test_checking_a_resume_shows_scores_downloads_and_tabs(good_upload):
    st = FakeSt(upload=good_upload, clicked=True)
    ui.render(st)
    assert ui.RESULT_KEY in st.session_state
    assert download_names(st) == ["messy_resume_improved.pdf", "messy_resume_improved.docx",
                                  "messy_resume_improved.txt", "messy_resume_ats_report.md"]
    before, after = [a for a, _ in st.named("metric")][:2]
    assert before == ("Before", "82.7  (grade B)") and after[0] == "After the rewrite" and "grade A" in after[1]
    (tab_labels,), _ = st.named("tabs")[0]
    assert tab_labels == ["Scores", "Suggestions", "What changed", "Improved resume"]
    assert len(st.named("dataframe")) == 2
    assert not st.named("error") and not st.named("warning")


def test_the_pdf_download_is_the_primary_button(good_upload):
    st = FakeSt(upload=good_upload, clicked=True)
    ui.render(st)
    kinds = {kwargs["key"]: kwargs["type"] for _, kwargs in st.named("download_button")}
    assert kinds["download-pdf"] == "primary" and kinds["download-docx"] == "secondary"


def test_the_visitors_inputs_reach_the_analysis(good_upload, fixtures_dir):
    jd = (fixtures_dir / "job_description.txt").read_text(encoding="utf-8")
    st = FakeSt(upload=good_upload, jd=jd, keywords="Kubernetes", summary=False, clicked=True)
    ui.render(st)
    result = st.session_state[ui.RESULT_KEY]
    assert result.jd_used and "Kubernetes" in result.preview
    assert "keyword score is based on your job description" in st.text("caption")


def test_results_survive_the_rerun_that_a_download_click_causes(good_upload):
    st = FakeSt(upload=good_upload, clicked=True)
    ui.render(st)
    st.calls.clear()
    st.clicked = False                                          # Streamlit re-runs the script; the button is False
    ui.render(st)
    assert len(st.named("download_button")) == 4 and not st.named("error")


def test_a_new_check_replaces_the_old_result(good_upload, fixtures_dir):
    st = FakeSt(upload=good_upload, clicked=True)
    ui.render(st)
    first = st.session_state[ui.RESULT_KEY]
    st.upload = FakeUpload("good_resume.txt", (fixtures_dir / "good_resume.txt").read_bytes())
    ui.render(st)
    assert st.session_state[ui.RESULT_KEY] is not first
    assert st.session_state[ui.RESULT_KEY].display_name == "good_resume.txt"


def test_user_derived_text_is_shown_literally_not_as_markdown(fixtures_dir):
    upload = FakeUpload("**bold** [link](x).txt", (fixtures_dir / "good_resume.txt").read_bytes())
    st = FakeSt(upload=upload, clicked=True)
    ui.render(st)
    results_line = next(a[0] for a, _ in st.named("markdown") if a[0].startswith("**Results for**"))
    assert results_line == r"**Results for** \*\*bold\*\* \[link\]\(x\)\.txt"


@pytest.mark.parametrize("raw, escaped", [
    ("plain words", "plain words"),
    ("**bold** and _it_", r"\*\*bold\*\* and \_it\_"),
    ("[x](http://e)", r"\[x\]\(http://e\)"),
    ("# heading", r"\# heading"),
    ("$5 and $10", r"\$5 and \$10"),
    ("a | b", r"a \| b"),
    ("<b>", r"\<b\>"),
    ("back\\slash `code`", r"back\\slash \`code\`"),
    ("", ""),
])
def test_escape_markdown(raw, escaped):
    assert ui.escape_markdown(raw) == escaped


# ---- result variations ---------------------------------------------------------------------------------------


@pytest.fixture
def result(good_upload):
    st = FakeSt(upload=good_upload, clicked=True)
    ui.render(st)
    return st.session_state[ui.RESULT_KEY]


def show(res) -> FakeSt:
    st = FakeSt()
    st.session_state[ui.RESULT_KEY] = res
    ui.render(st)
    return st


def test_warnings_are_shown(result):
    st = show(dataclasses.replace(result, warnings=["No selectable text was found."]))
    assert "No selectable text" in st.text("warning")


def test_no_suggestions_shows_a_positive_message(result):
    st = show(dataclasses.replace(result, suggestions=[], dropped=[], changes=[], todo=[], notes=[]))
    assert "Nothing major to fix" in st.text("success")
    shown = st.text("markdown")
    assert ui.escape_markdown("No structural changes were needed.") in shown      # shown escaped, renders the same
    assert ui.escape_markdown("Nothing outstanding.") in shown
    assert "may not have carried over" not in st.text("subheader")


def test_dropped_lines_and_rewording_are_listed(result):
    st = show(dataclasses.replace(result, dropped=["Some stray line"], changes=[("old *text*", "new text")]))
    assert "may not have carried over" in st.text("subheader")
    assert "Some stray line" in st.text("markdown")
    assert r"Before: old \*text\*" in st.text("markdown")


def test_single_download_layout(result):
    only_pdf = dataclasses.replace(result, downloads=result.downloads[:1])
    st = show(only_pdf)
    assert len(st.named("download_button")) == 1


def test_score_tables_have_the_expected_columns(result):
    st = show(result)
    profiles, categories = [args[0] for args, _ in st.named("dataframe")]
    assert list(profiles[0]) == ["ATS system", "Before", "After"] and len(profiles) == 5
    assert list(categories[0]) == ["Category", "Before", "After", "What the checker found"] and len(categories) == 10


# ---- failures ------------------------------------------------------------------------------------------------


def test_a_rejected_upload_shows_the_reason_and_clears_any_old_result(monkeypatch, good_upload, result):
    def reject(*args, **kwargs):
        raise UploadRejected("Unsupported file type '.exe'.")
    monkeypatch.setattr(ui, "analyze_upload", reject)
    st = FakeSt(upload=good_upload, clicked=True)
    st.session_state[ui.RESULT_KEY] = result
    ui.render(st)
    assert "Unsupported file type '.exe'." in st.text("error")
    assert ui.RESULT_KEY not in st.session_state and not st.named("download_button")


def test_a_busy_server_shows_a_warning_not_an_error(monkeypatch, good_upload):
    def busy(*args, **kwargs):
        raise ServerBusy("The checker is busy right now. Please try again in a minute.")
    monkeypatch.setattr(ui, "analyze_upload", busy)
    st = FakeSt(upload=good_upload, clicked=True)
    ui.render(st)
    assert "busy right now" in st.text("warning") and not st.named("error")


def test_unexpected_errors_show_a_friendly_message_and_never_log_resume_text(monkeypatch, good_upload, caplog):
    def boom(*args, **kwargs):
        raise RuntimeError("Jordan Reyes jordan@example.com 555-0100")
    monkeypatch.setattr(ui, "analyze_upload", boom)
    st = FakeSt(upload=good_upload, clicked=True)
    with caplog.at_level(logging.DEBUG):
        ui.render(st)
    assert "Something went wrong" in st.text("error")
    assert "Traceback" not in st.text("error") and "jordan@example.com" not in st.text("error")
    assert "RuntimeError" in caplog.text and "jordan@example.com" not in caplog.text


# ---- the deploy entry script ---------------------------------------------------------------------------------


def test_app_script_draws_the_page_using_the_streamlit_module(monkeypatch):
    fake = FakeSt()
    monkeypatch.setitem(sys.modules, "streamlit", fake)
    runpy.run_path(str(REPO / "web" / "app.py"), run_name="__main__")
    assert fake.named("title") == [(("Resume ATS Checker",), {})]


def test_app_script_finds_the_package_when_it_is_not_installed(monkeypatch):
    """Simulates a host that just runs `streamlit run web/app.py` from a checkout without installing the package."""
    src = str(REPO / "src")
    for name in [m for m in sys.modules if m == "resume_ats" or m.startswith("resume_ats.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(sys, "path", [p for p in sys.path if Path(p or ".").resolve() != Path(src).resolve()])
    monkeypatch.setattr(sys, "meta_path", [f for f in sys.meta_path if "editable" not in type(f).__module__.lower()
                                           and "editable" not in type(f).__name__.lower()])
    fake = FakeSt()
    monkeypatch.setitem(sys.modules, "streamlit", fake)
    runpy.run_path(str(REPO / "web" / "app.py"), run_name="__main__")
    assert fake.named("title")
    assert sys.path[0] == src                                   # app.py added the checkout's src folder itself
