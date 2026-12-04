"""The stdlib-only PDF, Word and text writers."""

from __future__ import annotations

import re
import shutil
import subprocess
import zipfile
from xml.etree import ElementTree as ET

import pytest

from resume_ats import read_any
from resume_ats.export.docx import write_docx
from resume_ats.export.pdf import write_pdf
from resume_ats.export.text import to_text
from tests.helpers import needs_pypdf


def make_struct(bullets: int = 3, name: str = "Ada Lovelace") -> dict:
    return {
        "name": name,
        "headline": ["Analytical Engine Programmer"],
        "contact": ["ada@example.com", "London, UK"],
        "sections": [
            ("Professional Summary", [("para", "Mathematician who wrote the first published algorithm.")]),
            ("Skills", [("skills", "Languages", "Python, SQL"), ("skills", "", "Mathematics")]),
            ("Work Experience", [
                ("job", "Programmer, Analytical Engines Ltd", "Jan 2020 - Present"),
                *[("bullet", "Built reusable subroutine number %d for the engine's operation cards" % i)
                  for i in range(bullets)],
                ("job", "Assistant, Royal Society", ""),
                ("bullet", "Translated and annotated a paper"),
            ]),
        ],
    }


# ---- text ---------------------------------------------------------------------------------------------------


def test_text_layout():
    text = to_text(make_struct(bullets=1))
    lines = text.split("\n")
    assert lines[0] == "Ada Lovelace"
    assert lines[2] == "ada@example.com | London, UK"
    assert "WORK EXPERIENCE" in lines
    assert "Languages: Python, SQL" in lines
    assert "- Built reusable subroutine number 0 for the engine's operation cards" in lines
    assert text.endswith("\n") and not text.endswith("\n\n")


def test_text_strips_decorative_glyphs():
    s = make_struct()
    s["sections"][0] = ("Professional Summary", [("para", "★ Great ☎ engineer")])
    out = to_text(s)
    assert "★" not in out and "☎" not in out
    assert "Great engineer" in out


# ---- PDF ---------------------------------------------------------------------------------------------------


def _check_xref(raw: bytes) -> int:
    """Verify every cross-reference entry points at its object. Returns the object count."""
    start = int(re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$", raw).group(1))
    assert raw[start:start + 4] == b"xref"
    header = re.match(rb"xref\n0 (\d+)\n", raw[start:])
    count = int(header.group(1))
    entries = raw[start + header.end():].split(b"\n")[:count]
    assert entries[0].startswith(b"0000000000 65535 f")
    for num, entry in enumerate(entries[1:], start=1):
        offset = int(entry[:10])
        assert raw[offset:].startswith(b"%d 0 obj" % num), "object %d is not at offset %d" % (num, offset)
    return count


def test_pdf_is_structurally_valid(tmp_path):
    path = tmp_path / "r.pdf"
    lossy, pages = write_pdf(make_struct(), str(path))
    raw = path.read_bytes()
    assert (lossy, pages) == (0, 1)
    assert raw.startswith(b"%PDF-1.") and raw.endswith(b"%%EOF\n")
    assert b"/Type /Catalog" in raw and b"/BaseFont /Helvetica-Bold" in raw
    assert _check_xref(raw) >= 6


@pytest.mark.skipif(shutil.which("qpdf") is None, reason="qpdf not installed")
def test_pdf_passes_qpdf(tmp_path):
    path = tmp_path / "r.pdf"
    write_pdf(make_struct(bullets=80), str(path))
    done = subprocess.run(["qpdf", "--check", str(path)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr + done.stdout


@needs_pypdf
def test_pdf_text_round_trips(tmp_path):
    import pypdf
    path = tmp_path / "r.pdf"
    write_pdf(make_struct(), str(path))
    text = pypdf.PdfReader(str(path)).pages[0].extract_text()
    for expected in ("Ada Lovelace", "ada@example.com | London, UK", "Programmer, Analytical Engines Ltd",
                     "Languages: Python, SQL", "Work Experience"):
        assert expected in text


@needs_pypdf
def test_pdf_flows_onto_several_pages(tmp_path):
    import pypdf
    path = tmp_path / "long.pdf"
    _, pages = write_pdf(make_struct(bullets=120), str(path))
    assert pages >= 3
    assert len(pypdf.PdfReader(str(path)).pages) == pages


@needs_pypdf
def test_pdf_wraps_long_lines_inside_the_margins(tmp_path):
    import pypdf
    path = tmp_path / "wrap.pdf"
    struct = make_struct(bullets=0)
    struct["sections"][2][1].append(("bullet", "word " * 120))
    write_pdf(struct, str(path))
    text = pypdf.PdfReader(str(path)).pages[0].extract_text()
    assert max(len(line) for line in text.split("\n")) < 130


def test_pdf_counts_characters_its_fonts_cannot_show(tmp_path):
    path = tmp_path / "lossy.pdf"
    struct = make_struct(name="José 张伟")           # é is fine, two CJK characters are not
    lossy, _ = write_pdf(struct, str(path))
    assert lossy == 2


@needs_pypdf
def test_pdf_keeps_western_european_accents(tmp_path):
    import pypdf
    path = tmp_path / "accents.pdf"
    write_pdf(make_struct(name="Zoë Müller-Østergaard"), str(path))
    assert "Zoë Müller-Østergaard" in pypdf.PdfReader(str(path)).pages[0].extract_text()


def test_pdf_with_an_empty_structure(tmp_path):
    path = tmp_path / "empty.pdf"
    empty = {"name": "", "headline": [], "contact": [], "sections": []}
    lossy, pages = write_pdf(empty, str(path))
    assert (lossy, pages) == (0, 1)
    _check_xref(path.read_bytes())


def test_pdf_escapes_parentheses_and_backslashes(tmp_path):
    path = tmp_path / "esc.pdf"
    struct = make_struct(name=r"Ada (the \first) Lovelace")
    write_pdf(struct, str(path))
    _check_xref(path.read_bytes())


# ---- Word --------------------------------------------------------------------------------------------------


def test_docx_package_is_complete_and_well_formed(tmp_path):
    path = tmp_path / "r.docx"
    write_docx(make_struct(), str(path))
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        names = set(z.namelist())
        assert {"[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml", "word/numbering.xml",
                "word/_rels/document.xml.rels", "docProps/core.xml"} <= names
        for name in names:
            ET.fromstring(z.read(name))            # raises if any part is not well-formed XML


def test_docx_round_trips_through_the_reader(tmp_path):
    path = tmp_path / "r.docx"
    write_docx(make_struct(), str(path))
    doc = read_any(str(path))
    assert doc.text.startswith("Ada Lovelace")
    assert "Programmer, Analytical Engines Ltd" in doc.text
    assert "Languages: Python, SQL" in doc.text
    assert not doc.flags["tables"] and not doc.flags["textboxes"]


def test_docx_escapes_xml_characters(tmp_path):
    path = tmp_path / "x.docx"
    write_docx(make_struct(name="R&D <Lead> \"Ada\""), str(path))
    assert 'R&D <Lead> "Ada"' in read_any(str(path)).text


def test_docx_opens_in_python_docx(tmp_path):
    docx = pytest.importorskip("docx")
    path = tmp_path / "r.docx"
    write_docx(make_struct(), str(path))
    document = docx.Document(str(path))
    assert document.paragraphs[0].text == "Ada Lovelace"
    assert document.paragraphs[0].style.name == "Title"
    assert any(p.style.name == "List Bullet" for p in document.paragraphs)
    assert document.core_properties.title == "Ada Lovelace - Resume"
