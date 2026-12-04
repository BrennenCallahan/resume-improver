"""Parse a document into contact details, sections, jobs, education and skills."""

from __future__ import annotations

import re
from collections import OrderedDict
from typing import Optional

from ..language.dates import DATE_RE, join_split_dates, parse_date_tok
from ..language.patterns import (
    DEGREE_CS_RE,
    DEGREE_RE,
    EMAIL_RE,
    INLINE_HEADING_RE,
    INSTITUTION_RE,
    JOB_RE,
    LINKEDIN_RE,
    LOC_RE,
    NAME_TOK,
    OTHERURL_RE,
    PHONE_RE,
    heading_key,
    is_heading,
)
from ..language.vocab import ALIAS_MAP, CREATIVE_HEADINGS
from ..models import Doc, Parsed
from .experience import parse_experience
from .lines import merge_wrapped, to_lines


def parse_skills(lines):
    """Split the Skills section into items, labeled groups and the raw item list."""
    items: list[str] = []
    groups: OrderedDict[str, list[str]] = OrderedDict()
    raw: list[str] = []
    seen = set()
    for kind, text in lines:
        if kind == "blank":
            continue
        label = None
        m = re.match(r"^([A-Za-z][A-Za-z &/+]{1,30}):\s*(.+)$", text)
        rest = text
        if m:
            label, rest = m.group(1).strip(), m.group(2)
        for it in re.split(r"[,;|\u2022\u00b7]|\s{3,}", rest):
            it = it.strip(" .-\u2013\u2014\t")
            if not it:
                continue
            raw.append(it)
            if len(it.split()) > 5:
                continue
            key = it.lower()
            if key in seen:
                continue
            seen.add(key)
            items.append(it)
            groups.setdefault(label or "", []).append(it)
    return items, groups, raw


def parse_resume(doc: Doc) -> Parsed:
    """Parse a Doc into a Parsed structure: contact, sections, jobs, education, skills, dates."""
    P = Parsed()
    lines, P.bullet_styles = to_lines(join_split_dates(doc.text))
    lines = merge_wrapped(lines)

    sections: OrderedDict[str, list[tuple[str, str]]] = OrderedDict()
    header: list[tuple[str, str]] = []
    cur_key: Optional[str] = None
    for kind, t in lines:
        if kind == "text":
            hk = heading_key(t)
            if hk in ALIAS_MAP and len(t) <= 60:
                cur_key = ALIAS_MAP[hk]
                sections.setdefault(cur_key, [])
                P.raw_headings.append((cur_key, t))
                continue
            if hk in CREATIVE_HEADINGS:
                cur_key = CREATIVE_HEADINGS[hk]
                sections.setdefault(cur_key, [])
                P.creative_headings.append(t)
                continue
            m = INLINE_HEADING_RE.match(t)
            if m and heading_key(m.group(1)) in ALIAS_MAP and len(m.group(1).split()) <= 4 \
                    and cur_key != "skills":   # 'Languages: Python, Go' inside Skills is a sub-label, not a heading
                cur_key = ALIAS_MAP[heading_key(m.group(1))]
                sections.setdefault(cur_key, [])
                P.raw_headings.append((cur_key, m.group(1)))
                sections[cur_key].append(("text", m.group(2).strip()))
                continue
        if cur_key is None:
            header.append((kind, t))
        else:
            sections[cur_key].append((kind, t))
    P.sections = sections

    # ---- header block: name, contact, headline ------------------------------------------
    hf = doc.flags.get("header_footer_text", "")
    head_lines = [t for k, t in header if k != "blank"][:15]
    head_text = "\n".join(head_lines)
    full = doc.text

    def first(rx, *texts):
        for tx in texts:
            m = rx.search(tx)
            if m:
                return m.group(0)
        return ""

    P.email = first(EMAIL_RE, head_text, full)
    if not P.email:
        P.email = first(EMAIL_RE, hf)
        P.email_from_header = bool(P.email)
    P.phone = first(PHONE_RE, head_text)
    if not P.phone:
        P.phone = first(PHONE_RE, hf)
        P.phone_from_header = bool(P.phone)
    for rx in (LINKEDIN_RE, OTHERURL_RE):
        for m in rx.finditer(full + "\n" + hf):
            u = m.group(0).rstrip(".)")
            if u.lower() not in [x.lower() for x in P.links]:
                P.links.append(u)
    m = LOC_RE.search(head_text) or re.search(r"\bRemote\b", head_text)
    P.location = m.group(0) if m else ""

    cands = []
    for i, ln in enumerate(head_lines):
        if EMAIL_RE.search(ln) or PHONE_RE.search(ln) or LINKEDIN_RE.search(ln) or OTHERURL_RE.search(ln):
            continue
        toks = ln.split()
        if 2 <= len(toks) <= 5 and all(NAME_TOK.fullmatch(t) for t in toks) \
                and not re.fullmatch(r"(?i)(resume|curriculum vitae|cv)", ln.strip()):
            cands.append((i, ln))
    name_line = None
    for i, ln in cands:
        if not JOB_RE.search(ln):
            name_line = (i, ln)
            break
    if name_line is None and cands:
        name_line = cands[0]
    if name_line:
        P.name = name_line[1].strip().rstrip(",")
        P.name_was_caps = P.name.isupper()
    label_rx = re.compile(r"(?i)\b(e-?mail|phone|tel|mobile|cell|linkedin|github|portfolio|website|"
                          r"location|address)\b\s*:?")
    extras = []
    for i, ln in enumerate(head_lines):
        if name_line and i == name_line[0]:
            continue
        r = ln
        for rx in (EMAIL_RE, PHONE_RE, LINKEDIN_RE, OTHERURL_RE, LOC_RE):
            r = rx.sub(" ", r)
        r = label_rx.sub(" ", r)
        r = re.sub(r"[|\u2022\u00b7,;:\-\u2013\u2014/()]", " ", r)
        r = re.sub(r"\s+", " ", r).strip()
        if len(re.findall(r"[A-Za-z]", r)) >= 3:
            extras.append(ln if not (EMAIL_RE.search(ln) or PHONE_RE.search(ln)) else r)
    long_extra = [e for e in extras if len(e.split()) >= 12]
    P.headline = [e for e in extras if len(e.split()) < 12 and e.strip().lower() != P.name.lower()][:2]
    P.implicit_summary = " ".join(long_extra)

    # ---- summary ---------------------------------------------------------------------------
    P.summary = " ".join(t for k, t in sections.get("summary", []) if k != "blank")

    # ---- experience / education / skills ------------------------------------------------------
    exp_lines = sections.get("experience", [])
    P.entries = parse_experience(exp_lines) if exp_lines else []
    P.bullets = [b for e in P.entries for b in e.bullets]
    if not P.bullets:
        P.bullets = [t for k, t in sections.get("projects", []) if k == "bullet"]
    P.edu_lines = [(k, t) for k, t in sections.get("education", []) if k != "blank"]
    etext = [t for _, t in P.edu_lines]
    n_deg = sum(1 for t in etext if DEGREE_RE.search(t) or DEGREE_CS_RE.search(t))
    n_inst = sum(1 for t in etext if INSTITUTION_RE.search(t))
    n_year = sum(1 for t in etext if DATE_RE.search(t))
    P.edu_stats = {"deg": n_deg, "inst": n_inst, "year": n_year,
                   "entries": max(n_deg, n_inst, 1 if etext else 0)}
    if sections.get("skills"):
        P.skills, P.skill_groups, P.skill_raw_items = parse_skills(sections["skills"])

    # ---- dates ----------------------------------------------------------------------------------
    for e in P.entries:
        if e.start_tok:
            P.date_tokens.append(e.start_tok)
            if e.end_tok and parse_date_tok(e.end_tok) != "present":
                P.date_tokens.append(e.end_tok)
    for t in etext:
        P.edu_date_tokens += [m.group(0) for m in DATE_RE.finditer(t)]

    txt_lines = [t for k, t in lines if k == "text"]
    caps = [t for t in txt_lines if len(re.findall(r"[A-Za-z]", t)) >= 4 and t.isupper()
            and not is_heading(t) and t != P.name]
    P.caps_ratio = len(caps) / max(1, len(txt_lines))
    return P


def sections_nonempty(P, key):
    """True if the section has any non-blank line."""
    return any(k != "blank" for k, _ in P.sections.get(key, []))
