"""Reading .txt / .md / .docx / .pdf files, including the awkward real-world cases."""

from __future__ import annotations

import pytest

from resume_ats import read_any
from resume_ats.readers import pdf as pdf_reader
from tests.helpers import make_docx, needs_pdf_reader, needs_pdftotext, needs_pypdf, para

# ---- plain text ----------------------------------------------------------------------------------------------


def test_text_utf8(sample):
    doc = read_any(sample("good_resume.txt"))
    assert doc.ext == ".txt"
    assert doc.text.startswith("Dana K. Whitfield")
    assert "dana.whitfield@example.com" in doc.text


def test_text_windows_1252_fallback(tmp_path):
    path = tmp_path / "cp1252.txt"
    path.write_bytes("Jos\xe9 Garc\xeda\nEngineer \x96 Python".encode("latin-1"))
    assert "José García" in read_any(str(path)).text


def test_text_with_bom_and_markdown_headings(tmp_path):
    path = tmp_path / "r.md"
    path.write_bytes(b"\xef\xbb\xbf# Ada Lovelace\n\n## Skills\n\n- Python\n")
    doc = read_any(str(path))
    assert doc.ext == ".md"
    assert doc.text.startswith("Ada Lovelace")
    assert "#" not in doc.text


# ---- Word ------------------------------------------------------------------------------------------------------


def test_docx_table_layout_and_header_contact_are_flagged(sample):
    doc = read_any(sample("messy_resume.docx"))
    assert doc.flags["tables"] == 1
    assert "priya.n@example.com" in doc.flags["header_footer_text"]
    assert "Senior Product Manager" in doc.text


def test_docx_plain_resume_has_no_flags(sample):
    doc = read_any(sample("word_like.docx"))
    assert not doc.flags["tables"] and not doc.flags["textboxes"] and not doc.flags["images"]
    assert doc.text.startswith("Morgan T. Ellis")


def test_docx_non_breaking_hyphen_and_ptab_are_kept(tmp_path):
    body = ("<w:p><w:r><w:t>full</w:t><w:noBreakHyphen/><w:t>truck</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>Engineer</w:t><w:ptab/><w:t>2020</w:t></w:r></w:p>")
    doc = read_any(make_docx(tmp_path / "x.docx", body))
    assert "full-truck" in doc.text
    assert "Engineer\t2020" in doc.text


def test_docx_text_box_content_is_read_and_flagged(tmp_path):
    box = ('<w:p><w:r><w:pict><w:txbxContent>%s</w:txbxContent></w:pict></w:r></w:p>' % para("Boxed skills: SQL"))
    doc = read_any(make_docx(tmp_path / "box.docx", para("Name") + box))
    assert doc.flags["textboxes"] >= 1
    assert "Boxed skills: SQL" in doc.text


def test_docx_header_text_is_collected(tmp_path):
    doc = read_any(make_docx(tmp_path / "h.docx", para("Body"), header_xml=para("me@example.com | 555-0100")))
    assert "me@example.com" in doc.flags["header_footer_text"]


def test_docx_that_is_not_a_zip(tmp_path):
    path = tmp_path / "broken.docx"
    path.write_text("not a zip", encoding="utf-8")
    with pytest.raises(SystemExit) as err:
        read_any(str(path))
    assert "Could not open 'broken.docx' as a .docx file" in str(err.value)


def test_docx_without_document_part(tmp_path):
    import zipfile
    path = tmp_path / "empty.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("hello.txt", "hi")
    with pytest.raises(SystemExit) as err:
        read_any(str(path))
    assert "Could not open" in str(err.value)


# ---- unsupported / missing -------------------------------------------------------------------------------------


def test_old_doc_format_gets_a_helpful_message(tmp_path):
    path = tmp_path / "old.doc"
    path.write_bytes(b"\xd0\xcf\x11\xe0")
    with pytest.raises(SystemExit) as err:
        read_any(str(path))
    assert "Unsupported file type '.doc'" in str(err.value)
    assert "save as .docx" in str(err.value)


def test_missing_file(tmp_path):
    with pytest.raises(SystemExit) as err:
        read_any(str(tmp_path / "nope.pdf"))
    assert "not found" in str(err.value).lower() or "Couldn't" in str(err.value)


# ---- PDF -------------------------------------------------------------------------------------------------------


@needs_pdf_reader
def test_pdf_single_column(sample):
    doc = read_any(sample("good_single_column.pdf"))
    assert doc.ext == ".pdf" and doc.pages == 1
    assert doc.flags["columns"] is False and doc.flags["image_only"] is False
    assert doc.text.startswith("Dana K. Whitfield")


@needs_pdf_reader
def test_pdf_two_columns_are_detected_and_reordered(sample):
    doc = read_any(sample("messy_resume.pdf"))
    assert doc.flags["columns"] is True
    # reading order: the whole left column (Skills) before the right column (experience)
    assert doc.text.index("Roadmapping") < doc.text.index("Senior Product Manager")


@needs_pypdf
def test_pdf_via_pypdf_only(sample, monkeypatch):
    monkeypatch.setattr(pdf_reader.shutil, "which", lambda name: None)       # pretend poppler isn't installed
    doc = read_any(sample("messy_resume.pdf"))
    assert doc.flags["columns"] is True
    assert "Senior Product Manager" in doc.text
    assert doc.text.index("Roadmapping") < doc.text.index("Senior Product Manager")


def test_pdf_without_any_reader_asks_for_pypdf(sample, monkeypatch):
    monkeypatch.setattr(pdf_reader.shutil, "which", lambda name: None)
    monkeypatch.setattr(pdf_reader.importlib, "import_module", lambda name: (_ for _ in ()).throw(ImportError(name)))
    with pytest.raises(pdf_reader.PdfSupportMissing) as err:
        read_any(sample("good_single_column.pdf"))
    assert "pypdf" in str(err.value)


@needs_pdftotext
def test_pdf_that_is_not_a_pdf(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_text("definitely not a pdf", encoding="utf-8")
    with pytest.raises(SystemExit):
        read_any(str(path))


# ---- helpers ---------------------------------------------------------------------------------------------------


def test_join_orphans_reattaches_a_wrapped_bullet():
    text = "• Led a migration of the billing platform for\n\nthree regional teams\n\nNext"
    assert "billing platform for three regional teams" in pdf_reader.join_orphans(text)


def test_join_orphans_leaves_finished_sentences_alone():
    text = "• Led a migration.\n\nthree regional teams"
    assert pdf_reader.join_orphans(text) == text


def test_split_columns_keeps_full_width_lines_in_place():
    layout = ("Jane Doe  jane@example.com\n"
              "\n"
              "SKILLS              EXPERIENCE\n"
              "Python              Engineer at Acme\n")
    out = pdf_reader.split_columns(layout, 20)
    lines = [ln for ln in out.split("\n") if ln.strip()]
    assert lines[0].startswith("Jane Doe")
    assert lines.index("Python") < lines.index("Engineer at Acme")
