"""Write the improved resume as a one-column, text-based PDF with no outside libraries."""

from __future__ import annotations

import re
import unicodedata
import zlib
from typing import Any

from ..textutil import sanitize
from .pdf_metrics import HELVETICA, HELVETICA_BOLD

_PAGE_W, _PAGE_H = 612.0, 792.0                       # US Letter, in points


# Letters outside Windows-1252 that have an obvious plain-letter spelling (common in names).
_TRANSLIT = {"Ł": "L", "ł": "l", "Đ": "D", "đ": "d", "Ħ": "H", "ħ": "h",
             "ı": "i", "İ": "I", "ẞ": "SS"}


def _pdf_encode(s):
    """Text -> (Windows-1252 bytes, how many characters the built-in fonts cannot show)."""
    s = unicodedata.normalize("NFC", s)
    s = re.sub(r"[\x00-\x1f]", " ", s)
    for a, b in (("\u2192", "->"), ("\u2010", "-"), ("\u2011", "-"), ("\u2212", "-"), ("\u00a0", " ")):
        s = s.replace(a, b)
    out, lossy = bytearray(), 0
    for ch in s:
        try:
            out += ch.encode("cp1252")
            continue
        except UnicodeEncodeError:
            pass
        base = _TRANSLIT.get(ch) or "".join(
            c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
        try:
            out += base.encode("ascii")
        except UnicodeEncodeError:
            out += b"?"
            lossy += 1
    return bytes(out), lossy


def _pdf_width(data, bold, size):
    table = HELVETICA_BOLD if bold else HELVETICA
    return sum(table[b - 32] for b in data if b >= 32) * size / 1000.0


def _pdf_wrap(runs, size, width):
    """runs: [(text, bold)] -> wrapped lines, each a list of (bytes, bold) pieces."""
    toks = []
    for text, bold in runs:
        data, _ = _pdf_encode(text)
        for m in re.finditer(rb"\S+|\s+", data):
            tok = m.group(0)
            toks.append((b" " if tok.isspace() else tok, bold))
    lines: list = []
    cur: list = []
    used = 0.0

    def flush():
        nonlocal cur, used
        while cur and cur[-1][0] == b" ":
            cur.pop()
        if cur:
            lines.append(cur)
        cur, used = [], 0.0
    for tok, bold in toks:
        tw = _pdf_width(tok, bold, size)
        if tok == b" ":
            if cur:
                cur.append((tok, bold))
                used += tw
            continue
        if tw > width:                                   # one enormous word (a long URL): break it by letters
            flush()
            piece = b""
            for i in range(len(tok)):
                if piece and _pdf_width(piece + tok[i:i + 1], bold, size) > width:
                    lines.append([(piece, bold)])
                    piece = b""
                piece += tok[i:i + 1]
            cur = [(piece, bold)] if piece else []
            used = _pdf_width(piece, bold, size)
            continue
        if cur and used + tw > width:
            flush()
        cur.append((tok, bold))
        used += tw
    flush()
    return lines or [[]]


def _pdf_str(data):
    out = bytearray(b"(")
    for b in data:
        if b in (0x28, 0x29, 0x5c):
            out += b"\\" + bytes([b])
        elif 32 <= b < 127:
            out.append(b)
        else:
            out += b"\\%03o" % b
    return bytes(out + b")")


def _pdf_meta_str(s):
    try:
        return _pdf_str(s.encode("ascii"))
    except UnicodeEncodeError:
        return b"<FEFF" + s.encode("utf-16-be").hex().upper().encode("ascii") + b">"


def write_pdf(S: dict[str, Any], path: str) -> tuple[int, int]:
    """Write the improved resume as a clean one-column PDF. Returns (characters replaced, page count)."""
    LM, TOP, BOT = 54.0, 54.0, 54.0
    width = _PAGE_W - 2 * LM
    L = []
    lossy = [0]

    def add(runs, size, indent=0.0, before=0.0, center=False, keep=False, bullet=False, heading=False):
        runs = [(sanitize(t, strip=False), b) for t, b in runs]
        for t, _ in runs:
            lossy[0] += _pdf_encode(t)[1]
        wrapped = _pdf_wrap(runs, size, width - indent)
        for k, segs in enumerate(wrapped):
            last = k == len(wrapped) - 1
            L.append({"segs": segs, "size": size, "x": LM + indent, "center": center,
                      "before": before if k == 0 else 0.0, "lead": size * 1.3 + (3.0 if heading else 0.0),
                      "keep": keep if last else (len(wrapped) == 2),    # never strand half of a 2-line item
                      "bullet": bullet and k == 0, "rule": heading})

    if S["name"]:
        add([(S["name"], True)], 20, center=True)
    for h in S["headline"]:
        add([(h, False)], 11, center=True, before=1)
    if S["contact"]:
        add([(" | ".join(S["contact"]), False)], 9.5, center=True, before=3)
    for title, blocks in S["sections"]:
        add([(title, True)], 11.5, before=13, keep=True, heading=True)
        first_job = True
        for b in blocks:
            if b[0] == "job":
                add([(b[1], True)], 10.5, before=4 if first_job else 8, keep=True)
                first_job = False
                if b[2]:
                    add([(b[2], False)], 10, keep=True)
            elif b[0] == "bullet":
                add([(b[1], False)], 10, indent=16, before=2, bullet=True)
            elif b[0] == "skills":
                add(([(b[1] + ": ", True)] if b[1] else []) + [(b[2], False)], 10, before=3)
            else:
                add([(b[1], False)], 10, before=3)

    pages: list = []
    ops: list = []
    y, top_of_page = _PAGE_H - TOP, True
    n = len(L)
    for i, ln in enumerate(L):
        need, j = 0.0, i                                   # this line plus the lines glued to it
        while True:
            need += L[j]["before"] + L[j]["lead"]
            if L[j]["keep"] and j + 1 < n:
                j += 1
            else:
                break
        if not top_of_page and y - need < BOT:
            pages.append(ops)
            ops, y, top_of_page = [], _PAGE_H - TOP, True
        before = 0.0 if top_of_page else ln["before"]
        base = y - before - ln["size"]
        x = ln["x"]
        if ln["center"]:
            x = LM + (width - sum(_pdf_width(d, bd, ln["size"]) for d, bd in ln["segs"])) / 2.0
        ops.append(b"BT\n")
        if ln["bullet"]:
            ops.append(b"/F1 %.2f Tf 1 0 0 1 %.2f %.2f Tm %s Tj\n" % (ln["size"], LM + 4, base, _pdf_str(b"\x95")))
        ops.append(b"1 0 0 1 %.2f %.2f Tm\n" % (x, base))
        for data, bold in ln["segs"]:
            ops.append(b"/F%d %.2f Tf %s Tj\n" % (2 if bold else 1, ln["size"], _pdf_str(data)))
        ops.append(b"ET\n")
        if ln["rule"]:
            ops.append(b"q 0.55 G 0.6 w %.2f %.2f m %.2f %.2f l S Q\n" % (LM, base - 3.6, LM + width, base - 3.6))
        y = y - before - ln["lead"]
        top_of_page = False
    pages.append(ops)

    objs = {}
    n_pages = len(pages)
    kids = " ".join("%d 0 R" % (6 + 2 * k) for k in range(n_pages))
    objs[1] = b"<< /Type /Catalog /Pages 2 0 R /Lang (en-US) >>"
    objs[2] = ("<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, n_pages)).encode("ascii")
    objs[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    objs[4] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
    title = (S["name"] or "Resume") + " - Resume"
    objs[5] = (b"<< /Title " + _pdf_meta_str(title) + b" /Author " + _pdf_meta_str(S["name"] or "")
               + b" /Producer (resume_ats) >>")
    for k, page_ops in enumerate(pages):
        pid, cid = 6 + 2 * k, 7 + 2 * k
        objs[pid] = ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
                     "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                     "/Contents %d 0 R >>" % (_PAGE_W, _PAGE_H, cid)).encode("ascii")
        data = zlib.compress(b"".join(page_ops))
        objs[cid] = b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(data) + data + b"\nendstream"
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for num in sorted(objs):
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + objs[num] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for num in sorted(objs):
        out += b"%010d 00000 n \n" % offsets[num]
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info 5 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    with open(path, "wb") as fh:
        fh.write(bytes(out))
    return lossy[0], n_pages
