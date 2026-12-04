"""Plain data containers passed between the pipeline stages."""

from __future__ import annotations

from collections import Counter, OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Optional

# ATS name -> {category: weight}
ProfileSet = Mapping[str, Mapping[str, float]]


@dataclass
class Doc:
    path: str
    ext: str
    text: str
    pages: int = 0
    flags: dict[str, Any] = field(default_factory=dict)


@dataclass
class Entry:
    header_raw: list[str] = field(default_factory=list)
    title: str = ""
    company: str = ""
    location: str = ""
    start_tok: str = ""
    end_tok: str = ""
    start: Any = None                      # (year, month), "present" or None
    end: Any = None
    current: bool = False
    bullets: list[str] = field(default_factory=list)
    paragraphs: list[str] = field(default_factory=list)
    open: bool = True
    uncertain: bool = False


@dataclass
class Parsed:
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[str] = field(default_factory=list)
    email_from_header: bool = False
    phone_from_header: bool = False
    headline: list[str] = field(default_factory=list)
    implicit_summary: str = ""
    sections: OrderedDict[str, list[tuple[str, str]]] = field(default_factory=OrderedDict)    # key -> (kind, text)
    raw_headings: list[tuple[str, str]] = field(default_factory=list)      # (section key, heading as written)
    creative_headings: list[str] = field(default_factory=list)
    entries: list[Entry] = field(default_factory=list)
    edu_lines: list[tuple[str, str]] = field(default_factory=list)
    edu_stats: dict[str, Any] = field(default_factory=dict)
    skills: list[str] = field(default_factory=list)
    skill_groups: OrderedDict[str, list[str]] = field(default_factory=OrderedDict)
    skill_raw_items: list[str] = field(default_factory=list)
    summary: str = ""
    bullets: list[str] = field(default_factory=list)
    bullet_styles: Counter[str] = field(default_factory=Counter)
    date_tokens: list[str] = field(default_factory=list)
    edu_date_tokens: list[str] = field(default_factory=list)
    caps_ratio: float = 0.0
    name_was_caps: bool = False


@dataclass
class CatResult:
    score: float
    notes: str = ""
    tips: list[str] = field(default_factory=list)
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class Analysis:
    doc: Doc
    parsed: Parsed
    cats: OrderedDict[str, CatResult]
    profile_scores: OrderedDict[str, float]
    overall: float
    gains: dict[str, float]


@dataclass
class Improved:
    struct: dict[str, Any]                  # name, headline, contact, sections: see docs/ARCHITECTURE.md
    dropped: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changes: list[tuple[str, str]] = field(default_factory=list)      # (before, after) bullet pairs
    notes: list[str] = field(default_factory=list)
    todo: list[str] = field(default_factory=list)
    skills_added: list[str] = field(default_factory=list)


@dataclass
class Result:
    doc: Doc
    an: Analysis
    profiles: ProfileSet
    jd_used: bool = False
    imp: Optional[Improved] = None
    an2: Optional[Analysis] = None
    files: list[str] = field(default_factory=list)
    paths: dict[str, str] = field(default_factory=dict)        # 'pdf' / 'docx' / 'txt' / 'report' / 'json' -> path
