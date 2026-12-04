"""Read .docx files with the standard library (text, tables, text boxes, headers, layout flags)."""

from __future__ import annotations

import os
import re
import zipfile
from typing import Any
from xml.etree import ElementTree as ET

from ..models import Doc
from ..textutil import clean_text

MC_NS = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _p_text(p):
    parts = []

    def rec(e):
        for c in e:
            tag = c.tag
            if tag in (W + "txbxContent", MC_NS + "Fallback", W + "pPr"):
                continue
            if tag == W + "t":
                parts.append(c.text or "")
            elif tag == W + "tab":
                parts.append("\t")
            elif tag in (W + "br", W + "cr"):
                parts.append("\n")
            elif tag == W + "noBreakHyphen":
                parts.append("-")                    # Word's non-breaking hyphen carries no text of its own
            elif tag == W + "ptab":
                parts.append("\t")                   # absolute-position tab (right-aligned dates in templates)
            else:
                rec(c)
    rec(p)
    return "".join(parts)


def _textboxes(e):
    for c in e:
        if c.tag == MC_NS + "Fallback":
            continue
        if c.tag == W + "txbxContent":
            yield c
        else:
            yield from _textboxes(c)


def _collect(el, paras, flags):
    for c in el:
        if c.tag == MC_NS + "Fallback":
            continue
        if c.tag == W + "tbl":
            flags["tables"] += 1
            _collect(c, paras, flags)
        elif c.tag == W + "p":
            paras.append(c)
            for tb in _textboxes(c):
                flags["textboxes"] += 1
                _collect(tb, paras, flags)
        else:
            _collect(c, paras, flags)


def read_docx(path: str) -> Doc:
    """Read a .docx into a Doc, flagging tables, text boxes, images, columns and header/footer text."""
    flags = {"tables": 0, "textboxes": 0, "images": 0, "columns": False, "header_footer_text": ""}
    try:
        z = zipfile.ZipFile(path)
        root = ET.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise SystemExit("Could not open '%s' as a .docx file.\nIt may be password-protected, damaged, or an "
                         "older .doc file that was only renamed. In Word, use File > Save As > "
                         "Word Document (.docx) and try that copy." % os.path.basename(path)) from None
    with z:
        paras: list[Any] = []
        _collect(root, paras, flags)
        lines = []
        for p in paras:
            t = _p_text(p)
            ppr = p.find(W + "pPr")
            listy = False
            if ppr is not None:
                if ppr.find(W + "numPr") is not None:
                    listy = True
                ps = ppr.find(W + "pStyle")
                if ps is not None and "list" in (ps.get(W + "val") or "").lower():
                    listy = True
            for i, seg in enumerate(t.split("\n")):
                seg = seg.strip()
                if seg:
                    lines.append(("\u2022 " + seg) if (listy and i == 0) else seg)
                elif i == 0 and not t.strip():
                    lines.append("")
        flags["images"] = sum(1 for _ in root.iter(A_NS + "blip"))
        for cols in root.iter(W + "cols"):
            try:
                if int(cols.get(W + "num", "1")) > 1:
                    flags["columns"] = True
            except ValueError:
                pass
        hf = []
        pages = 0
        for n in z.namelist():
            if re.match(r"word/(header|footer)\d*\.xml$", n):
                try:
                    hr = ET.fromstring(z.read(n))
                    txt = re.sub(r"\s+", " ", " ".join(_p_text(p).strip() for p in hr.iter(W + "p"))).strip()
                    if txt:
                        hf.append(txt)
                except ET.ParseError:
                    pass
        flags["header_footer_text"] = " | ".join(hf)
        if "docProps/app.xml" in z.namelist():
            m = re.search(r"<Pages>(\d+)</Pages>", z.read("docProps/app.xml").decode("utf-8", "ignore"))
            if m:
                pages = int(m.group(1))
    return Doc(path, ".docx", clean_text("\n".join(lines)), pages, flags)
