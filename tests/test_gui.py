"""The window's behaviour, driven through a recording stand-in for tkinter."""

from __future__ import annotations

import os
import zipfile
from pathlib import Path
from unittest import mock

import pytest

from resume_ats.gui import app as gui_app
from resume_ats.readers.pdf import PdfSupportMissing
from tests.fake_tk import FakeTk
from tests.helpers import needs_pypdf


@pytest.fixture
def gui(monkeypatch, sample, tmp_path):
    fake = FakeTk()
    fake.install(monkeypatch, gui_app)
    fake.app = gui_app.ResumeApp(fake.root)
    fake.sample = sample
    fake.tmp = tmp_path
    yield fake
    if os.path.isdir(fake.app.workdir):
        fake.app.close()


def upload(gui, name="messy_resume.txt"):
    gui.filedialog.askopenfilename.return_value = gui.sample(name)
    gui.app.choose_resume()
    return gui.app.result


def shown_text(widget):
    return "".join(call.args[1] for call in widget.insert.call_args_list)


# ---- construction ----------------------------------------------------------------------------------------------


def test_window_starts_clean(gui):
    assert os.path.isdir(gui.app.workdir)
    assert gui.app.dl_docx.state.call_args_list[0] == mock.call(["disabled"])
    assert len({id(gui.app.t_tips), id(gui.app.t_changes), id(gui.app.t_preview)}) == 3     # three tabs


def test_window_fits_a_small_screen(gui):
    geometry = gui.root.geometry.call_args[0][0]
    width, height = (int(n) for n in geometry.split("+")[0].split("x"))
    assert width <= 1366 - 60 and height <= 768 - 110


# ---- upload and results ----------------------------------------------------------------------------------------


def test_upload_shows_scores_suggestions_and_enables_downloads(gui):
    res = upload(gui)
    app = gui.app
    assert res is not None and res.an2 is not None
    assert app.before_num.configure.call_args.kwargs["text"] == "%.1f" % res.an.overall
    assert app.after_num.configure.call_args.kwargs["text"] == "%.1f" % res.an2.overall
    assert res.an2.overall > res.an.overall

    rows = app.tree.insert.call_args_list
    assert len(rows) == 1 + 5 + 1 + 10                      # two group headers, five ATS systems, ten categories
    assert rows[0].kwargs["tags"] == ("group",)

    assert "Bullet quality" in shown_text(app.t_tips)
    changes = shown_text(app.t_changes)
    assert "Still needs YOUR input" in changes and "What an ATS reads" in changes
    assert "Jordan M. Reyes" in shown_text(app.t_preview)

    for button in (app.dl_pdf, app.dl_docx, app.dl_txt, app.dl_report):
        assert button.state.call_args == mock.call(["!disabled"])
    assert gui.button("Download improved resume (PDF)")._kw.get("style") == "Primary.TButton"
    assert app.status.configure.call_args.kwargs["text"].startswith("Done")


def test_results_are_written_to_a_temp_folder_only(gui, fixtures_dir):
    res = upload(gui)
    assert set(res.paths) >= {"pdf", "docx", "txt", "report"}
    assert all(os.path.dirname(p) == gui.app.workdir for p in res.paths.values())
    assert not os.path.exists(os.path.join(os.path.dirname(gui.sample("good_resume.txt")), "ats_output"))
    assert not (fixtures_dir / "ats_output").exists()


# ---- downloads -------------------------------------------------------------------------------------------------


def test_download_pdf(gui):
    upload(gui)
    dest = str(gui.tmp / "final.pdf")
    gui.filedialog.asksaveasfilename.return_value = dest
    gui.app.download("pdf")
    raw = Path(dest).read_bytes()
    assert raw.startswith(b"%PDF-") and raw.endswith(b"%%EOF\n")
    kwargs = gui.filedialog.asksaveasfilename.call_args.kwargs
    assert kwargs["initialfile"].endswith("_improved.pdf")
    assert kwargs["defaultextension"] == ".pdf" and kwargs["filetypes"] == [("PDF document", "*.pdf")]
    assert gui.app.status.configure.call_args.kwargs["text"].startswith("Saved:")


@needs_pypdf
def test_downloaded_pdf_has_selectable_text(gui):
    import pypdf
    upload(gui)
    dest = str(gui.tmp / "final.pdf")
    gui.filedialog.asksaveasfilename.return_value = dest
    gui.app.download("pdf")
    text = pypdf.PdfReader(dest).pages[0].extract_text()
    assert "Jordan M. Reyes" in text and "Work Experience" in text


def test_download_docx_and_report(gui):
    upload(gui)
    docx_dest = str(gui.tmp / "final.docx")
    gui.filedialog.asksaveasfilename.return_value = docx_dest
    gui.app.download("docx")
    assert zipfile.is_zipfile(docx_dest)
    assert gui.filedialog.asksaveasfilename.call_args.kwargs["defaultextension"] == ".docx"
    report = str(gui.tmp / "report.md")
    gui.filedialog.asksaveasfilename.return_value = report
    gui.app.download("report")
    assert os.path.getsize(report) > 500


def test_cancelling_the_save_dialog_writes_nothing(gui):
    upload(gui)
    before = set(os.listdir(gui.tmp))
    gui.filedialog.asksaveasfilename.return_value = ""
    gui.app.download("txt")
    assert set(os.listdir(gui.tmp)) == before


def test_unwritable_destination_shows_an_error_instead_of_crashing(gui):
    upload(gui)
    gui.filedialog.asksaveasfilename.return_value = str(gui.tmp / "no_such_folder" / "x.docx")
    gui.app.download("docx")
    assert gui.messagebox.showerror.called
    assert gui.messagebox.showerror.call_args.args[0] == "Couldn't save the file"


def test_download_before_upload_explains_what_to_do(gui):
    gui.app.download("pdf")
    assert gui.messagebox.showinfo.call_args.args[0] == "Nothing to download"


# ---- job description -------------------------------------------------------------------------------------------


def test_job_description_can_be_added_and_removed(gui):
    upload(gui)
    gui.filedialog.askopenfilename.return_value = gui.sample("job_description.txt")
    gui.app.choose_jd()
    assert gui.app.result.jd_used
    assert gui.app.jd_clear.state.call_args == mock.call(["!disabled"])
    gui.app.clear_jd()
    assert not gui.app.result.jd_used
    assert gui.app.jd_clear.state.call_args == mock.call(["disabled"])


# ---- "Add my real numbers" -------------------------------------------------------------------------------------


def test_fill_gaps_asks_one_dialog_per_missing_fact(gui):
    upload(gui)
    base = gui.app.result.an2.overall
    gui.reset_dialogs()
    gui.script(["linkedin.com/in/jordanreyes", "cutting report build time by 40%", "for 14 regional teams",
                "", "", "", "", "", "for 800 enrolled students", "", "", "2017"])
    gui.app.fill_gaps()
    text = Path(gui.app.result.paths["txt"]).read_text(encoding="utf-8")
    assert len(gui.toplevels) >= 10
    assert "linkedin.com/in/jordanreyes" in text
    assert "cutting report build time by 40%" in text and "for 14 regional teams" in text
    assert "Texas State University, 2017" in text
    assert gui.app.result.an2.overall > base + 1.5


def test_questions_are_only_asked_in_that_flow(gui):
    upload(gui)
    gui.reset_dialogs()
    gui.app.analyze()                                         # a normal re-run must not pop up dialogs
    assert gui.toplevels == []


def test_skip_all_stops_after_the_first_dialog(gui):
    upload(gui)
    gui.reset_dialogs()
    gui.click_text = "Skip all questions"
    gui.script(["x"] * 30)
    gui.app.fill_gaps()
    assert len(gui.toplevels) == 1
    assert "linkedin" not in Path(gui.app.result.paths["txt"]).read_text(encoding="utf-8").lower()


def test_the_metric_question_names_the_bullet_and_the_job(gui):
    gui.script([""])
    gui.app.ask_metric("Built dashboards", "Senior Data Analyst")
    labels = [call.kwargs.get("text", "") for call in gui.ttk.Label.call_args_list]
    shown = next(t for t in labels if "Built dashboards" in t)
    assert "Senior Data Analyst" in shown and "REAL number" in shown


# ---- errors ----------------------------------------------------------------------------------------------------


def test_corrupt_docx_gives_a_friendly_error(gui):
    bad = gui.tmp / "broken.docx"
    bad.write_text("not a zip", encoding="utf-8")
    gui.filedialog.askopenfilename.return_value = str(bad)
    gui.app.choose_resume()
    title, body = gui.messagebox.showerror.call_args.args[:2]
    assert title == "Couldn't read that file" and "Could not open" in body
    assert gui.app.root.configure.call_args == mock.call(cursor="")          # busy cursor cleared


def test_old_doc_files_say_to_save_as_docx(gui):
    old = gui.tmp / "old.doc"
    old.write_text("x", encoding="utf-8")
    gui.filedialog.askopenfilename.return_value = str(old)
    gui.app.choose_resume()
    body = gui.messagebox.showerror.call_args.args[1]
    assert "Unsupported file type" in body and "save as .docx" in body


def test_cancelled_file_dialog_does_nothing(gui):
    gui.filedialog.askopenfilename.return_value = ""
    gui.app.choose_resume()
    assert gui.app.result is None and not gui.messagebox.showerror.called


def test_unexpected_errors_in_callbacks_show_a_message_box(gui):
    gui.app.on_error(ValueError, ValueError("kaboom"), None)
    assert "kaboom" in gui.messagebox.showerror.call_args.args[1]


def test_closing_deletes_the_temp_folder(gui):
    workdir = gui.app.workdir
    gui.app.close()
    assert not os.path.exists(workdir) and gui.root.destroy.called


# ---- PDF support prompt ----------------------------------------------------------------------------------------


def test_missing_pdf_support_yes_installs_then_retries(gui, monkeypatch):
    real = gui_app.process(gui.sample("good_resume.txt"), out_dir=str(gui.tmp / "out"))
    gui.filedialog.askopenfilename.return_value = gui.sample("good_resume.txt")
    gui.messagebox.askyesno.return_value = True
    process = mock.Mock(side_effect=[PdfSupportMissing("need pypdf"), real])
    install = mock.Mock(return_value=(True, ""))
    monkeypatch.setattr(gui_app, "process", process)
    monkeypatch.setattr(gui_app, "install_pypdf", install)
    gui.app.choose_resume()
    assert install.call_count == 1 and process.call_count == 2
    assert gui.app.result is real


def test_missing_pdf_support_no_installs_nothing(gui, monkeypatch):
    gui.filedialog.askopenfilename.return_value = gui.sample("good_resume.txt")
    gui.messagebox.askyesno.return_value = False
    install = mock.Mock()
    monkeypatch.setattr(gui_app, "process", mock.Mock(side_effect=PdfSupportMissing("need pypdf")))
    monkeypatch.setattr(gui_app, "install_pypdf", install)
    gui.app.choose_resume()
    assert install.call_count == 0
    assert "isn't installed" in gui.app.status.configure.call_args.kwargs["text"]


def test_failed_pdf_support_install_shows_the_reason_and_manual_command(gui, monkeypatch):
    gui.filedialog.askopenfilename.return_value = gui.sample("good_resume.txt")
    gui.messagebox.askyesno.return_value = True
    monkeypatch.setattr(gui_app, "process", mock.Mock(side_effect=PdfSupportMissing("need pypdf")))
    monkeypatch.setattr(gui_app, "install_pypdf", mock.Mock(return_value=(False, "boom")))
    gui.app.choose_resume()
    body = gui.messagebox.showerror.call_args.args[1]
    assert "boom" in body and "pip install pypdf" in body
