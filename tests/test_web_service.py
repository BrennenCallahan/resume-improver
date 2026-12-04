"""The web service layer: upload checks, private temp processing, and the data handed to the page."""

from __future__ import annotations

import io
import threading
import zipfile
from pathlib import Path

import pytest

from resume_ats.readers import pdf as pdf_reader
from resume_ats.web import service
from resume_ats.web.service import ServerBusy, UploadRejected, analyze_upload, parse_keywords, validate_upload
from tests.helpers import needs_pdf_reader


def read(fixtures_dir, name) -> bytes:
    return (fixtures_dir / name).read_bytes()


# ---- upload checks -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("filename, ext", [("resume.pdf", ".pdf"), ("RESUME.DOCX", ".docx"), ("cv.txt", ".txt"),
                                           ("notes.md", ".md"), ("C:\\Users\\me\\My Resume.txt", ".txt")])
def test_accepted_extensions(filename, ext):
    data = {".pdf": b"%PDF-1.4 x", ".docx": None}.get(ext, b"hello")
    if ext == ".docx":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml", "<x/>")
        data = buf.getvalue()
    assert validate_upload(filename, data) == ext


@pytest.mark.parametrize("filename, message", [
    ("virus.exe", "Unsupported file type '.exe'"),
    ("noextension", "Unsupported file type '(none)'"),
    ("old.doc", "Old Word (.doc) files aren't supported"),
    ("archive.zip", "Unsupported file type '.zip'"),
])
def test_rejected_extensions(filename, message):
    with pytest.raises(UploadRejected, match=message.replace("(", r"\(").replace(")", r"\)").replace(".", r"\.")):
        validate_upload(filename, b"data")


def test_empty_file_is_rejected():
    with pytest.raises(UploadRejected, match="empty"):
        validate_upload("a.txt", b"")


def test_oversized_files_are_rejected():
    with pytest.raises(UploadRejected, match="larger than 5 MB"):
        validate_upload("a.pdf", b"%PDF-" + b"x" * service.MAX_UPLOAD_BYTES)
    with pytest.raises(UploadRejected, match="larger than 1 MB"):
        validate_upload("a.txt", b"x" * (service.MAX_TEXT_UPLOAD_BYTES + 1))


def test_file_contents_must_match_the_extension():
    with pytest.raises(UploadRejected, match="doesn't look like a PDF"):
        validate_upload("a.pdf", b"just some text")
    with pytest.raises(UploadRejected, match="doesn't look like a Word"):
        validate_upload("a.docx", b"PK\x03\x04 but not really a zip")
    with pytest.raises(UploadRejected, match="binary file"):
        validate_upload("a.txt", b"abc\x00def")


def test_a_zip_bomb_disguised_as_docx_is_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (service.MAX_UNZIPPED_BYTES + 1024 * 1024))
    assert len(buf.getvalue()) < 200_000                      # tiny on the wire, huge when unpacked
    with pytest.raises(UploadRejected, match="unusually large inside"):
        validate_upload("bomb.docx", buf.getvalue())


def test_a_docx_with_thousands_of_parts_is_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i in range(service.MAX_ZIP_ENTRIES + 1):
            z.writestr("p%d.xml" % i, "")
    with pytest.raises(UploadRejected, match="unusually large inside"):
        validate_upload("many.docx", buf.getvalue())


def test_file_names_are_made_safe():
    assert service.safe_stem("../../etc/passwd.pdf") == "passwd"
    assert service.safe_stem("C:\\Users\\me\\Jos\u00e9 Garc\u00eda (final).docx") == "Jose Garcia _final"
    assert service.safe_stem("<script>.pdf") == "script"
    assert service.safe_stem("....") == "resume"
    assert service.safe_stem("") == "resume"
    assert len(service.safe_stem("a" * 500 + ".txt")) == 60
    assert service.display_name("evil\x1b[31m\nname.pdf") == "evil[31mname.pdf"


@pytest.mark.parametrize("text, expected", [
    ("SQL, Tableau; dbt\nLooker", ["SQL", "Tableau", "dbt", "Looker"]),
    ("sql, SQL,  Sql ", ["sql"]),
    ("", []),
    (" , ;; ", []),
    ("x" * 100, ["x" * service.MAX_KEYWORD_CHARS]),
])
def test_parse_keywords(text, expected):
    assert parse_keywords(text) == expected


def test_keyword_list_is_capped():
    assert len(parse_keywords(",".join("skill%d" % i for i in range(100)))) == service.MAX_KEYWORDS


# ---- the analysis --------------------------------------------------------------------------------------------


def test_analysis_matches_the_command_line_scores(fixtures_dir, expected_scores):
    res = analyze_upload("messy_resume.txt", read(fixtures_dir, "messy_resume.txt"))
    want = expected_scores["messy_resume.txt"]
    assert (round(res.before, 1), round(res.after, 1)) == (want["before"]["overall"], want["after"]["overall"])
    assert (res.grade_before, res.grade_after) == ("B", "A")
    assert [r.name for r in res.categories][:2] == ["Contact info", "Section headings"]
    assert len(res.profiles) == 5 and len(res.categories) == 10
    assert all(r.after is not None for r in res.profiles + res.categories)


def test_analysis_returns_the_improved_files_as_bytes(fixtures_dir):
    res = analyze_upload("My Resume.docx", read(fixtures_dir, "messy_resume.docx"))
    files = {d.key: d for d in res.downloads}
    assert list(files) == ["pdf", "docx", "txt", "report"]
    assert files["pdf"].data.startswith(b"%PDF-") and files["pdf"].filename == "My Resume_improved.pdf"
    assert zipfile.is_zipfile(io.BytesIO(files["docx"].data))
    assert files["pdf"].mime == "application/pdf" and files["report"].filename == "My Resume_ats_report.md"
    assert "Priya" in files["txt"].data.decode("utf-8") or "Product Manager" in res.preview


def test_analysis_content_for_the_page(fixtures_dir):
    res = analyze_upload("messy_resume.txt", read(fixtures_dir, "messy_resume.txt"))
    assert res.suggestions and res.suggestions[0].potential_gain >= res.suggestions[-1].potential_gain
    assert any("LinkedIn" in item for item in res.todo)
    assert res.changes and all(len(pair) == 2 for pair in res.changes)
    assert res.preview.startswith("Jordan M. Reyes")
    assert any(line.startswith("Name: ") for line in res.extracted)


def test_job_description_and_keywords_are_used(fixtures_dir):
    res = analyze_upload("messy_resume.txt", read(fixtures_dir, "messy_resume.txt"),
                         jd_text=(fixtures_dir / "job_description.txt").read_text(encoding="utf-8"),
                         keywords="Kubernetes, Helm", add_summary=False)
    assert res.jd_used
    assert "Kubernetes" in res.preview and "Helm" in res.preview
    assert "PROFESSIONAL SUMMARY" not in res.preview.upper()


def test_too_long_job_description_is_rejected(fixtures_dir):
    with pytest.raises(UploadRejected, match="job description is longer"):
        analyze_upload("a.txt", read(fixtures_dir, "good_resume.txt"), jd_text="x" * (service.MAX_JD_CHARS + 1))


def test_far_too_much_text_is_rejected():
    with pytest.raises(UploadRejected, match="far more text than a resume"):
        analyze_upload("a.txt", b"word " * (service.MAX_TEXT_CHARS // 5 + 10))


@needs_pdf_reader
def test_pdf_upload(fixtures_dir):
    res = analyze_upload("messy_resume.pdf", read(fixtures_dir, "messy_resume.pdf"))
    assert res.after > res.before and not res.warnings


def test_a_pdf_without_any_reader_gives_a_visitor_friendly_message(fixtures_dir, monkeypatch):
    monkeypatch.setattr(pdf_reader.shutil, "which", lambda name: None)
    monkeypatch.setattr(pdf_reader.importlib, "import_module", lambda name: (_ for _ in ()).throw(ImportError(name)))
    with pytest.raises(UploadRejected) as err:
        analyze_upload("a.pdf", read(fixtures_dir, "good_single_column.pdf"))
    assert "can't read PDF files right now" in str(err.value) and "pip" not in str(err.value)


def test_unreadable_files_become_rejections_not_crashes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("hello.txt", "hi")                          # a zip, but not a Word document
    with pytest.raises(UploadRejected, match="We couldn't read that file"):
        analyze_upload("a.docx", buf.getvalue())


# ---- privacy and safety ----------------------------------------------------------------------------------------


def test_nothing_is_left_on_disk_afterwards(fixtures_dir, monkeypatch, tmp_path):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    analyze_upload("messy_resume.txt", read(fixtures_dir, "messy_resume.txt"))
    assert list(tmp_path.iterdir()) == []


def test_nothing_is_left_on_disk_after_a_failure(monkeypatch, tmp_path):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    with pytest.raises(UploadRejected):
        analyze_upload("a.txt", b"word " * (service.MAX_TEXT_CHARS // 5 + 10))
    assert list(tmp_path.iterdir()) == []


def test_the_visitors_file_name_is_never_used_as_a_path(fixtures_dir, monkeypatch, tmp_path):
    seen = []
    real = service.process

    def spy(path, **kwargs):
        seen.append(path)
        return real(path, **kwargs)
    monkeypatch.setattr(service, "process", spy)
    analyze_upload("../../../tmp/evil.txt", read(fixtures_dir, "good_resume.txt"))
    assert Path(seen[0]).name == "resume.txt" and "evil" not in seen[0]


def test_busy_server_says_so_and_recovers(fixtures_dir, monkeypatch):
    monkeypatch.setattr(service, "_SLOTS", threading.BoundedSemaphore(1))
    assert service._SLOTS.acquire(blocking=False)               # someone else is using the only slot
    with pytest.raises(ServerBusy, match="busy"):
        analyze_upload("a.txt", read(fixtures_dir, "good_resume.txt"))
    service._SLOTS.release()
    assert analyze_upload("a.txt", read(fixtures_dir, "good_resume.txt")).after > 0


def test_the_slot_is_released_even_when_the_analysis_fails(monkeypatch):
    monkeypatch.setattr(service, "_SLOTS", threading.BoundedSemaphore(1))
    for _ in range(3):
        with pytest.raises(UploadRejected):
            analyze_upload("a.docx", b"PK\x03\x04 not really")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("hello.txt", "hi")
    for _ in range(3):
        with pytest.raises(UploadRejected, match="couldn't read"):
            analyze_upload("a.docx", buf.getvalue())
    assert service._SLOTS.acquire(blocking=False)


def test_scanned_pdf_warning(fixtures_dir, monkeypatch):
    real = service.process

    def scanned(path, **kwargs):
        res = real(path, **kwargs)
        res.doc.flags["image_only"] = True
        return res
    monkeypatch.setattr(service, "process", scanned)
    res = analyze_upload("a.txt", read(fixtures_dir, "good_resume.txt"))
    assert any("no selectable text" in w for w in res.warnings)
