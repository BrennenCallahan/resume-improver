"""Environment-dependent skip markers shared by the test modules."""

from __future__ import annotations

import shutil

import pytest

has_pdftotext = shutil.which("pdftotext") is not None

try:                                         # pragma: no cover - depends on the environment
    import pypdf  # noqa: F401
    has_pypdf = True
except ImportError:                          # pragma: no cover
    has_pypdf = False

needs_pdf_reader = pytest.mark.skipif(not (has_pdftotext or has_pypdf), reason="no PDF reader (pypdf/pdftotext)")
needs_pdftotext = pytest.mark.skipif(not has_pdftotext, reason="exact PDF scores were recorded with poppler")
needs_pypdf = pytest.mark.skipif(not has_pypdf, reason="pypdf is not installed")


def make_docx(path, body_xml: str, header_xml: str = "") -> str:
    """Write a minimal but valid .docx whose body is the given WordprocessingML (for reader edge cases)."""
    import zipfile

    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    parts = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
            'content-types"><Default Extension="xml" ContentType="application/xml"/><Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override '
            'PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document.main+xml"/></Types>'),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/'
            '2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
            '2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'),
        "word/document.xml": '<?xml version="1.0" encoding="UTF-8"?><w:document %s><w:body>%s</w:body></w:document>'
                             % (ns, body_xml),
    }
    if header_xml:
        parts["word/header1.xml"] = '<?xml version="1.0" encoding="UTF-8"?><w:hdr %s>%s</w:hdr>' % (ns, header_xml)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return str(path)


def para(text: str) -> str:
    return "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % text
