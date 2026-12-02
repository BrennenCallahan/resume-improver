#!/usr/bin/env python3
"""
resume_ats.py - ATS-style resume parser, scorer and rewriter (window or command line).

WINDOWS / DOUBLE-CLICK
    Double-click this file (or run `py resume_ats.py` with no arguments). A window opens:
      [Upload resume...]  opens the normal Windows file picker (.pdf .docx .txt .md)
      [Download ...]      saves the improved resume as a PDF (or Word / text) and the full report, wherever you choose
    Nothing is written next to your resume; files are only saved where you pick in the Download dialog.
    Needs Python 3 from python.org (it includes tkinter). PDFs also need the free `pypdf` add-on; the
    window offers to install it for you the first time you open a PDF.

COMMAND LINE (still works; pass a file and it runs without a window)
    python resume_ats.py resume.pdf
    python resume_ats.py resume.docx --jd job_posting.txt --out-dir out
    python resume_ats.py resume.txt --add-keywords "SQL, Tableau" --no-summary
    python resume_ats.py --gui          open the window explicitly

What it does
  1. Extracts text (+ layout red flags) from .pdf / .docx / .txt / .md
  2. Parses it the way an ATS would: contact info, sections, jobs, education, skills
  3. Scores it 0-100 in 10 categories, then simulates five different ATS "styles"
     (strict legacy parser, structured-field parser, lenient modern parser,
     keyword matcher, LLM screener) and averages them into one overall score
  4. Prints a score breakdown and prioritized rewrite suggestions
  5. Writes an improved resume (.pdf + .docx + .txt), re-scores it, and saves a full report

Honest limits: vendors do not publish their algorithms. The five profiles are
heuristic models built from publicly documented ATS behaviour and common
screening criteria, not the real Workday/Taleo/Greenhouse/etc. code. The rewrite
never invents facts (no fake metrics, employers, skills or degrees).

Requires Python 3.8+. Standard library only, except PDFs need either
`pip install pypdf` or poppler's `pdftotext` on your PATH.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
import zlib
import tempfile
import traceback
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from typing import Optional
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as xml_escape

try:                                     # tkinter ships with Python on Windows; the CLI works without it
    import tkinter as tk
    import tkinter.font as tkfont
    from tkinter import filedialog, messagebox, ttk
except ImportError:                      # pragma: no cover
    tk = tkfont = filedialog = messagebox = ttk = None  # type: ignore

# Subprocess options: never flash a console window, and never inherit an invalid stdin (both bite on
# Windows when the program runs under pythonw.exe after a double-click).
_SUBPROC: dict = {"stdin": subprocess.DEVNULL}
if os.name == "nt":
    _SUBPROC["creationflags"] = 0x08000000      # CREATE_NO_WINDOW

__version__ = "1.0.0"
TODAY = dt.date.today()

# =============================================================================
# 1. Scoring model: categories and simulated ATS profiles
# =============================================================================

CATEGORIES = ["contact", "sections", "experience", "education", "skills",
              "bullets", "keywords", "formatting", "length", "dates"]

CATEGORY_LABELS = {
    "contact": "Contact info", "sections": "Section headings",
    "experience": "Work experience parse", "education": "Education parse",
    "skills": "Skills section", "bullets": "Bullet quality / impact",
    "keywords": "Keywords", "formatting": "Formatting / file safety",
    "length": "Length & density", "dates": "Dates",
}

# Each profile weights the categories differently (weights sum to 100).
PROFILES = OrderedDict([
    ("Legacy strict parser (Taleo / iCIMS style)",
     dict(contact=15, sections=15, experience=15, education=8, skills=7, bullets=3,
          keywords=7, formatting=18, length=2, dates=10)),
    ("Structured-field parser (Workday / SuccessFactors style)",
     dict(contact=12, sections=12, experience=20, education=12, skills=6, bullets=4,
          keywords=6, formatting=10, length=3, dates=15)),
    ("Modern lenient parser (Greenhouse / Lever / Ashby style)",
     dict(contact=15, sections=8, experience=20, education=8, skills=12, bullets=10,
          keywords=10, formatting=7, length=5, dates=5)),
    ("Keyword matcher (Jobscan / SmartRecruiters style)",
     dict(contact=8, sections=10, experience=10, education=6, skills=18, bullets=6,
          keywords=30, formatting=6, length=2, dates=4)),
    ("LLM resume screener (GPT-style rankers)",
     dict(contact=5, sections=7, experience=15, education=5, skills=10, bullets=30,
          keywords=15, formatting=3, length=7, dates=3)),
])

# =============================================================================
# 2. Language resources
# =============================================================================

_IRREG = {"build": "built", "lead": "led", "run": "ran", "drive": "drove", "write": "wrote",
          "grow": "grew", "win": "won", "sell": "sold", "teach": "taught", "set": "set",
          "cut": "cut", "spend": "spent", "hold": "held", "make": "made", "oversee": "oversaw",
          "undertake": "undertook", "begin": "began", "pay": "paid", "bring": "brought",
          "take": "took", "find": "found", "give": "gave", "keep": "kept", "meet": "met", "read": "read",
          "send": "sent", "speak": "spoke", "buy": "bought", "choose": "chose", "draw": "drew",
          "understand": "understood", "rebuild": "rebuilt"}
_DOUBLE = {"plan", "ship", "map", "program", "control", "submit", "commit", "tag", "run",
           "win", "set", "cut", "stop", "drop", "wrap", "log", "plot", "trim", "scan", "format", "vet"}

_BASES = """accelerate achieve acquire adapt administer advise align analyze architect assess audit author
automate budget build calculate champion clarify coach collaborate communicate compile complete conduct
configure consolidate construct consult contribute control convert coordinate create cut debug decrease
define delegate deliver deploy design develop devise diagnose direct document drive earn edit educate
eliminate empower enable engineer enhance ensure establish evaluate execute expand expedite facilitate
forecast formulate generate grow guide identify implement improve increase initiate innovate install
integrate interview introduce investigate launch lead leverage maintain manage map market mentor migrate
minimize model modernize monitor negotiate onboard operate optimize orchestrate organize oversee own
partner perform pioneer plan prepare present prioritize process procure produce program promote propose
prototype provide publish reconcile recruit redesign reduce refactor refine reengineer replace report
research resolve restructure retain review revamp revise run safeguard save scale schedule secure select
serve ship simplify solve source spearhead standardize streamline strengthen supervise support surpass
sustain synthesize teach test track train transform translate triage troubleshoot tune unify upgrade
validate visualize win write apply verify modify notify specify sell
clean query draft assemble craft curate gather handle host inspect interpret instruct log plot trim scan format
catalog chair collect compare compose conceptualize convene correct counsel cultivate customize decide
demonstrate detect determine discover dispatch distribute enforce enlist estimate examine exceed extract
fabricate finalize finance fix import inventory label lecture locate manufacture master measure mediate merge
motivate navigate normalize obtain outline outperform overhaul package patch pilot pitch place position predict
prevent price profile protect pull purchase quantify raise rank reach realign rebuild receive recognize
recommend reconfigure record rectify reorganize repair repurpose request retrieve reverse route sample scope
score screen script sequence shape share shepherd simulate sort sponsor stabilize stage steer store study
summarize supply survey tabulate tailor target tighten trace transcribe transfer uncover update upsell vet
weigh wire wrangle find give keep meet read send speak buy choose draw understand""".split()


def _past(b):
    if b in _IRREG:
        return _IRREG[b]
    if b in _DOUBLE:
        return b + b[-1] + "ed"
    if b.endswith("e"):
        return b + "d"
    if b.endswith("y") and b[-2] not in "aeiou":
        return b[:-1] + "ied"
    return b + "ed"


def _gerund(b):
    if b.endswith("ie"):
        return b[:-2] + "ying"
    if b in _DOUBLE:
        return b + b[-1] + "ing"
    if b.endswith("e") and not b.endswith("ee"):
        return b[:-1] + "ing"
    return b + "ing"


VERB_PAST = OrderedDict((b, _past(b)) for b in _BASES)
PAST_TO_BASE = {v: k for k, v in VERB_PAST.items()}
ACTION_FORMS = set(VERB_PAST) | set(VERB_PAST.values())


def to_base(word):
    w = word.lower()
    if w in VERB_PAST:
        return w
    if w in PAST_TO_BASE:
        return PAST_TO_BASE[w]
    cands = []
    if w.endswith("ing") and len(w) > 4:
        cands += [w[:-3], w[:-3] + "e"]
        if len(w) > 5 and w[-4] == w[-5]:
            cands.append(w[:-4])
    if w.endswith("ies"):
        cands.append(w[:-3] + "y")
    if w.endswith("es"):
        cands.append(w[:-2])
    if w.endswith("s"):
        cands.append(w[:-1])
    for c in cands:
        if c in VERB_PAST:
            return c
    return None


def inflect(base, current):
    word = base if current else VERB_PAST.get(base, base + "ed")
    return word[:1].upper() + word[1:]


def is_action_word(word):
    lw = word.lower().strip(",.;:")
    if lw in ACTION_FORMS:
        return True
    if lw.endswith("ing"):
        return False
    if lw.endswith("ed") and len(lw) > 4 and lw not in ("involved", "tasked", "assisted", "helped"):
        return True
    return bool(to_base(lw))


WEAK_RE = re.compile(
    r"^(?:i\b|i'|we\b|my\b|was\b|were\b|am\b|is\b|responsible\b|duties\b|responsibilities\b|"
    r"tasked\b|in charge\b|accountable\b|worked (?:on|with)\b|working (?:on|with)\b|helped\b|"
    r"helping\b|assisted\b|assisting\b|participated\b|involved\b|took part\b)", re.I)

CLICHES = ["team player", "hard-working", "hardworking", "detail-oriented", "detail oriented",
           "results-driven", "results driven", "self-starter", "go-getter", "think outside the box",
           "synergy", "passionate", "dynamic", "highly motivated", "fast-paced", "proven track record",
           "excellent communication skills", "strong work ethic"]

METRIC_RE = re.compile(
    r"(\$\s?\d|\d\s?%|\b\d+(?:\.\d+)?\s?(?:k|m|mm|bn|x)\b|\b\d{1,3}(?:,\d{3})+\b|"
    r"\b(?:[2-9]\d|\d{3,})\b|\b(?:doubled|tripled|halved|quadrupled)\b|"
    r"\b(?:of|by|to|from|over|under|than|top|about|across|serving|managed|led)\s+\d+\b)", re.I)
YEAR_STRIP = re.compile(r"(?<![$\d,.])\b(?:19|20)\d{2}\b(?!\s?%)")


def has_metric(text):
    return bool(METRIC_RE.search(YEAR_STRIP.sub(" ", text)))


STOPWORDS = set("""a about above after again all also am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having he her
here hers him his how i if in into is it its just me more most my no nor not now of off on once only or other our
out over own same she should so some such than that the their them then there these they this those through to too
under until up very was we were what when where which while who whom why will with would you your
experience ability skills skill team work strong years year role position job company candidate including etc
preferred required requirements requirement responsibilities qualifications qualification must able new using
working knowledge understanding good excellent environment opportunity benefits join looking seeking across
within based related plus well need needs help ensure support applicants apply equal employer employment
degree bachelor bachelors master masters minimum relevant demonstrated proven display responsible
across strong""".split())

SECTION_ALIASES = {
    "summary": ["summary", "professional summary", "executive summary", "career summary", "profile",
                "professional profile", "about me", "about", "objective", "career objective",
                "professional objective", "personal statement", "overview",
                "summary of qualifications", "qualifications summary"],
    "experience": ["experience", "work experience", "professional experience", "employment history",
                   "work history", "employment", "career history", "relevant experience",
                   "professional background", "employment experience"],
    "education": ["education", "academic background", "education and training",
                  "academic qualifications", "education and certifications", "educational background",
                  "academics", "academic history"],
    "skills": ["skills", "technical skills", "core competencies", "key skills", "skills and tools",
               "technologies", "areas of expertise", "competencies", "skills and abilities",
               "tools and technologies", "technical proficiencies", "core skills",
               "skills and technologies", "technical expertise", "expertise", "tools",
               "technical skills and tools", "skills summary"],
    "projects": ["projects", "selected projects", "personal projects", "key projects",
                 "academic projects", "relevant projects", "side projects"],
    "certifications": ["certifications", "licenses and certifications", "certificates",
                       "certifications and licenses", "professional certifications", "licenses",
                       "training and certifications", "certifications and training"],
    "awards": ["awards", "honors", "honors and awards", "awards and honors",
               "awards and achievements", "recognition"],
    "publications": ["publications", "presentations", "publications and presentations"],
    "volunteer": ["volunteer", "volunteering", "volunteer experience", "community involvement",
                  "volunteer work"],
    "languages": ["languages"],
    "interests": ["interests", "hobbies", "hobbies and interests", "personal interests",
                  "activities", "extracurricular activities"],
}
ALIAS_MAP = {a: k for k, v in SECTION_ALIASES.items() for a in v}

CANON_TITLE = {"summary": "Professional Summary", "experience": "Work Experience",
               "education": "Education", "skills": "Skills", "projects": "Projects",
               "certifications": "Certifications", "awards": "Awards",
               "publications": "Publications", "volunteer": "Volunteer Experience",
               "languages": "Languages", "interests": "Interests"}

# Creative headings ATS parsers often fail to map -> best guess of what they are.
CREATIVE_HEADINGS = {
    "my journey": "experience", "where ive worked": "experience", "where i have worked": "experience",
    "what ive done": "experience", "career journey": "experience", "my experience": "experience",
    "expertise and impact": "experience", "toolbox": "skills", "my toolbox": "skills",
    "superpowers": "skills", "my superpowers": "skills", "what i do": "summary",
    "what i bring": "summary", "my story": "summary", "hire me": "summary",
    "why hire me": "summary", "fun facts": "interests", "things i do": "summary",
}

SECTION_ORDER_OUT = ["summary", "skills", "experience", "education", "projects", "certifications",
                     "awards", "publications", "volunteer", "languages", "interests"]

LEXICON_RAW = """python,java,javascript,typescript,c++,c#,golang,rust,ruby,php,swift,kotlin,scala,matlab,sql,nosql,
mysql,postgresql,postgres,mongodb,redis,elasticsearch,oracle,sqlite,snowflake,bigquery,redshift,spark,hadoop,kafka,
airflow,dbt,etl,pandas,numpy,scikit-learn,tensorflow,pytorch,keras,machine learning,deep learning,nlp,
computer vision,data science,data analysis,data engineering,data visualization,statistics,a/b testing,tableau,
power bi,looker,excel,vba,react,angular,vue,node.js,next.js,django,flask,fastapi,spring,.net,html,css,sass,graphql,
rest api,rest apis,microservices,aws,azure,gcp,docker,kubernetes,terraform,ansible,jenkins,ci/cd,github actions,
git,linux,bash,unix,devops,sre,monitoring,grafana,prometheus,datadog,splunk,agile,scrum,kanban,jira,confluence,
figma,sketch,ux,ui,user research,wireframing,prototyping,cybersecurity,penetration testing,siem,iam,encryption,
networking,tcp/ip,vpn,cisco,itil,servicenow,salesforce,hubspot,sap,erp,crm,sharepoint,power automate,zapier,
project management,program management,product management,stakeholder management,budgeting,forecasting,
financial analysis,financial modeling,accounting,gaap,reconciliation,accounts payable,accounts receivable,payroll,
audit,compliance,risk management,contract negotiation,negotiation,procurement,vendor management,supply chain,
logistics,inventory management,operations management,process improvement,lean,six sigma,strategic planning,
business development,sales,lead generation,account management,customer success,customer service,b2b,saas,
market research,seo,sem,google analytics,content marketing,social media,email marketing,copywriting,
brand management,public relations,event planning,recruiting,talent acquisition,onboarding,employee relations,hris,
performance management,training,leadership,coaching,mentoring,change management,cross-functional collaboration,
communication,public speaking,patient care,emr,epic,clinical research,hipaa,cpr,phlebotomy,nursing,triage,
pharmacy,medical coding,teaching,curriculum development,classroom management,lesson planning,autocad,solidworks,
quality assurance,test automation,selenium,cypress,unit testing,manual testing,sdlc,tdd,oop,mlops,llm,
generative ai,power query,data modeling,data warehousing,business intelligence,kpi,okr,roi"""
LEXICON = [t.strip() for t in LEXICON_RAW.replace("\n", "").split(",") if t.strip()]


def _term_regex(term, plural=False):
    body = re.escape(term) + (r"(?:s|es)?" if plural else "")
    return re.compile(r"(?<![A-Za-z0-9+#.])" + body + r"(?![A-Za-z0-9+#])", re.I)


_LEX_RX = [(t, _term_regex(t)) for t in LEXICON]


def find_lexicon_terms(text):
    """term -> (count, surface form as written in the resume)"""
    found = {}
    for term, rx in _LEX_RX:
        ms = list(rx.finditer(text))
        if ms:
            found[term] = (len(ms), ms[0].group(0))
    return found


# =============================================================================
# 3. Regexes for parsing
# =============================================================================

STATES = ("AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|"
          "NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC")
LOC_RE = re.compile(
    r"\b[A-Z][A-Za-z.'\-]+(?: [A-Z][A-Za-z.'\-]+){0,2},\s*(?:(?:%s)\b|UK|United Kingdom|Canada|India|"
    r"Germany|France|Australia|Ireland|Singapore|UAE|Remote)" % STATES)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\d.])(?:\+?\d{1,3}[\s.\-]?)?(?:\(\d{3}\)|\d{3})[\s.\-]?\d{3}[\s.\-]?\d{4}(?!\d)")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/[^\s|,;]+", re.I)
OTHERURL_RE = re.compile(
    r"(?<![@\w.])(?:https?://(?!(?:www\.)?linkedin\.com)|www\.(?!linkedin\.com)|"
    r"(?:github|gitlab|bitbucket|behance|dribbble|medium)\.(?:com|net|io)/)[^\s|,;]+", re.I)

MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
         r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
YEAR = r"(?:19|20)\d{2}"
DATE_TOKEN = r"(?:%s\.?,?\s+%s|\d{1,2}[/.]%s|%s)" % (MONTH, YEAR, YEAR, YEAR)
PRESENT = r"(?:present|current|now|today|ongoing|till date|to date)"
# The last separator alternative tolerates PDF extractors that drop a line-end hyphen ('Aug 2016 Dec 2019').
RANGE_RE = re.compile(
    r"(?<!\d)(?P<s>%s)(?:\s*[-\u2013\u2014]\s*|\s+(?:to|until|through)\s+|\s+(?=(?:%s|%s)\b))(?P<e>%s|%s)(?!\d)"
    % (DATE_TOKEN, MONTH, PRESENT, DATE_TOKEN, PRESENT), re.I)
DATE_RE = re.compile(r"(?<!\d)%s(?!\d)" % DATE_TOKEN, re.I)
SINGLE_END_RE = re.compile(r"[\s,|\-–—(]+(?P<d>%s)\)?\s*$" % DATE_TOKEN, re.I)
# Dates wrapped across lines in narrow columns:  'Jan' / '2020 - Present'   and   'Aug 2016 -' / 'Dec 2019'
_SPLIT_MONTH = re.compile(
    r"(?im)\b(%s)\.?[ \t]*\n[ \t]*(?=(?:19|20)\d{2}[ \t]*(?:[-–—]|to\b|until\b|through\b|$))" % MONTH)
_SPLIT_RANGE = re.compile(
    r"(?i)((?:%s)[ \t]*(?:[-–—]|\bto\b))[ \t]*\n[ \t]*(?=(?:%s|%s))" % (DATE_TOKEN, DATE_TOKEN, PRESENT))


def join_split_dates(text):
    text = _SPLIT_MONTH.sub(lambda m: m.group(1) + " ", text)
    return _SPLIT_RANGE.sub(lambda m: m.group(1) + " ", text)
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MON_ABBR = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

JOB_RE = re.compile(
    r"\b(engineer|developer|manager|director|analyst|consultant|specialist|coordinator|associate|lead|"
    r"intern|designer|scientist|officer|administrator|assistant|representative|architect|technician|"
    r"accountant|nurse|teacher|instructor|professor|supervisor|executive|president|vp|vice president|"
    r"head|owner|founder|partner|clerk|agent|advisor|adviser|strategist|recruiter|writer|editor|"
    r"programmer|operator|planner|controller|auditor|attorney|paralegal|pharmacist|therapist|physician|"
    r"researcher|fellow|trainee|apprentice|cashier|barista|driver|mechanic|electrician|chef|cook|"
    r"principal|senior|junior|sr|jr|staff|cto|ceo|cfo|coo)\b", re.I)
COMPANY_RE = re.compile(
    r"\b(inc|llc|ltd|corp|corporation|co|company|group|gmbh|plc|university|college|bank|labs?|"
    r"technologies|systems|solutions|partners|associates|consulting|services|agency|studio|hospital|"
    r"school|foundation|institute|holdings|enterprises|health|medical|stores?|industries)\b\.?", re.I)
DEGREE_RE = re.compile(
    r"\b(?:bachelor(?:'s|s)?|master(?:'s|s)?|associate(?:'s|s)? (?:degree|of)|doctorate|doctor of|"
    r"diploma|high school|ged)\b|(?<!, )\b(?:B\.?S\.?|B\.?A\.?|M\.?S\.?|M\.?A\.?|MBA|Ph\.?D\.?|B\.?Eng|"
    r"M\.?Eng|B\.?Tech|M\.?Tech|A\.?A\.?S?|J\.?D\.?|BSc|MSc|BBA|MPH|MFA|BFA)(?![\w])", re.I)
DEGREE_CS_RE = re.compile(r"(?<!, )\b(?:BS|BA|MS|MA|MBA|PhD|Ph\.D\.|B\.S\.|B\.A\.|M\.S\.|M\.A\.|BSc|MSc|BBA|MPH|"
                          r"MFA|BFA|AAS|AS|AA|JD|MD|BEng|MEng|BTech|MTech)\b")
INSTITUTION_RE = re.compile(r"\b(university|college|institute|school|academy|polytechnic|univ|coll)\b", re.I)
BULLET_RE = re.compile(
    "^\\s*(?:[\u2022\u25cf\u25cb\u25e6\u25aa\u25ab\u25a0\u25a1\u25b6\u25ba\u25b8\u27a2\u27a4\u2794\u279c"
    "\u2605\u2606\u2713\u2714\u2726\u2756\u2023\u2043\u2219\u00b7\ue000-\uf8ff]|[-\u2013\u2014*+](?=\\s))\\s*")
STANDARD_BULLETS = set("\u2022-\u2013*\u00b7")
BULLET_GLYPHS = "\u2022\u25cf\u25cb\u25e6\u25aa\u25ab\u25a0\u25a1\u25b6\u25ba\u25b8\u27a2\u27a4\u2794\u279c" \
                "\u2605\u2606\u2713\u2714\u2726\u2756\u2023\u2043\u2219\u00b7"
NAME_TOK = re.compile(r"[A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff][A-Za-z\u00c0-\u00d6\u00d8-\u00f6"
                      r"\u00f8-\u00ff.'\-]*,?")
INLINE_HEADING_RE = re.compile(r"^([A-Za-z &/]{3,40}?)\s*[:\-\u2013\u2014]\s+(.+)$")


def heading_key(line):
    t = line.lower().replace("&", " and ")
    t = re.sub(r"[^a-z' ]", " ", t).replace("'", "")
    return re.sub(r"\s+", " ", t).strip()


def is_heading(line):
    s = line.strip()
    return len(s) <= 60 and heading_key(s) in ALIAS_MAP


def parse_date_tok(tok):
    t = tok.strip().lower().rstrip(".,")
    if re.fullmatch(PRESENT, t):
        return "present"
    m = re.match(r"(%s)\.?,?\s+(%s)$" % (MONTH, YEAR), t)
    if m:
        return (int(m.group(2)), MONTHS[m.group(1)[:3]])
    m = re.match(r"(\d{1,2})[/.](%s)$" % YEAR, t)
    if m:
        mo = int(m.group(1))
        return (int(m.group(2)), mo if 1 <= mo <= 12 else None)
    m = re.match(r"(%s)$" % YEAR, t)
    if m:
        return (int(m.group(1)), None)
    return None


def ord_of(d, end=False):
    if d == "present":
        return TODAY.year * 12 + TODAY.month
    return d[0] * 12 + (d[1] or (12 if end else 1))


def fmt_date(tok):
    d = parse_date_tok(tok)
    if d == "present":
        return "Present"
    if d is None:
        return tok.strip()
    return "%s %d" % (MON_ABBR[d[1]], d[0]) if d[1] else str(d[0])


def date_style(tok):
    t = tok.strip().lower()
    if re.match(MONTH, t):
        return "text-month"
    if re.match(r"\d{1,2}[/.]", t):
        return "numeric-month"
    return "year-only"


# =============================================================================
# 4. File reading
# =============================================================================

MC_NS = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_ZW = re.compile("[\u200b-\u200f\u2060\ufeff]")


@dataclass
class Doc:
    path: str
    ext: str
    text: str
    pages: int = 0
    flags: dict = field(default_factory=dict)


def clean_text(t):
    t = unicodedata.normalize("NFKC", t)
    t = t.replace("\u00a0", " ").replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    t = _ZW.sub("", t)
    t = re.sub(r"[ \v]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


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


def read_docx(path):
    flags = {"tables": 0, "textboxes": 0, "images": 0, "columns": False, "header_footer_text": ""}
    try:
        z = zipfile.ZipFile(path)
        root = ET.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise SystemExit("Could not open '%s' as a .docx file.\nIt may be password-protected, damaged, or an "
                         "older .doc file that was only renamed. In Word, use File > Save As > "
                         "Word Document (.docx) and try that copy." % os.path.basename(path))
    with z:
        paras = []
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


def find_column_split(layout):
    """Return the x-offset where a right-hand column starts in `pdftotext -layout` text, or None.
    Looks both for lines with a wide internal gap and for lines indented far from the margin."""
    lines = [l for l in layout.replace("\f", "\n").split("\n") if l.strip()]
    if len(lines) < 10:
        return None
    starts = []
    for l in lines:
        lead = len(l) - len(l.lstrip())
        if lead >= 20:
            starts.append(lead)                      # a line that exists only in the right column
            continue
        best = None
        for m in re.finditer(r"(?<=\S)( {3,})(?=\S)", l):
            right = l[m.end():].strip()
            if len(right) < 8 or (DATE_RE.search(right) and len(right) <= 30):
                continue                             # too short, or a right-aligned date, not a column
            if best is None or (m.end() - m.start()) > (best[1] - best[0]):
                best = (m.start(), m.end())
        if best:
            starts.append(best[1])
    need = max(5, int(0.3 * len(lines)))
    if len(starts) < need:
        return None
    mode = Counter(s // 4 for s in starts).most_common(1)[0][0]
    cluster = [s for s in starts if abs(s // 4 - mode) <= 1]
    if len(cluster) < need:
        return None
    x0 = min(cluster)
    both = [l for l in lines if l[:x0].strip() and l[x0:].strip()]
    left_only = [l for l in lines if l[:x0].strip() and not l[x0:].strip()]
    right_only = [l for l in lines if not l[:x0].strip() and l[x0:].strip()]
    if len(left_only) + len(right_only) < 3:
        return None                                  # real columns leave some lines with one side empty
    if both and sum(1 for l in both if not l[max(0, x0 - 2):x0].strip()) / len(both) < 0.7:
        return None                                  # text runs across the supposed gutter: not columns
    return x0


def split_columns(layout, x0):
    """Rebuild reading order for a two-column page: full-width lines in place, then left column, then right."""
    out = []
    for page in layout.split("\f"):
        left, right = [], []

        def flush():
            out.extend(left)
            out.extend(right)
            del left[:], right[:]
        for l in page.split("\n"):
            if not l.strip():
                left.append("")
                right.append("")
                continue
            lp, rp = l[:x0].strip(), l[x0:].strip()
            if not rp:
                left.append(lp)
            elif not lp:
                right.append(rp)
            elif l[max(0, x0 - 2):x0].strip():       # text crosses the gutter: a full-width line (name, contact)
                flush()
                out.append(l.strip())
            else:
                left.append(lp)
                right.append(rp)
        flush()
        out.append("")
    return "\n".join(out)


def join_orphans(text):
    """Re-attach a wrapped line that a PDF reader separated from its bullet with a blank line
    (it starts in lowercase and the line before it never finished its sentence)."""
    out = []
    for line in text.split("\n"):
        s = line.strip()
        if s and s[0].islower() and len(out) >= 2 and not out[-1].strip():
            prev = next((x for x in reversed(out) if x.strip()), "")
            ps = prev.strip()
            if ps and not ps.endswith((".", "!", "?", ":", ";")) and not ps.isupper() \
                    and (ps[0] in BULLET_GLYPHS or len(ps) >= 30):
                while out and not out[-1].strip():
                    out.pop()
                out[-1] = out[-1].rstrip() + " " + s
                continue
        out.append(line)
    return "\n".join(out)


class PdfSupportMissing(SystemExit):
    """No PDF text extractor is installed. (A SystemExit so the CLI prints it; the window offers to install.)"""


def read_pdf(path):
    flags = {"image_only": False, "columns": False}
    text, layout, pages = "", "", 0
    if shutil.which("pdftotext"):
        try:
            a = subprocess.run(["pdftotext", "-enc", "UTF-8", path, "-"], capture_output=True, timeout=90,
                               **_SUBPROC)
            text = a.stdout.decode("utf-8", "replace")
            pages = text.count("\f")
            b = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"],
                               capture_output=True, timeout=90, **_SUBPROC)
            layout = b.stdout.decode("utf-8", "replace")
        except Exception:
            text = ""
    if not text.strip():
        reader_mod = None
        try:
            import pypdf as reader_mod  # type: ignore
        except ImportError:
            try:
                import PyPDF2 as reader_mod  # type: ignore
            except ImportError:
                reader_mod = None
        if reader_mod is not None:
            try:
                r = reader_mod.PdfReader(path)
                pages = len(r.pages)
                text = "\n".join((pg.extract_text() or "") for pg in r.pages)
                try:
                    layout = "\n".join((pg.extract_text(extraction_mode="layout") or "") for pg in r.pages)
                except Exception:
                    layout = ""
            except Exception as exc:
                raise SystemExit("Could not read PDF: %s" % exc)
        elif not shutil.which("pdftotext"):
            raise PdfSupportMissing("Reading PDF files needs a small free add-on called 'pypdf'.\n"
                                    "Install it with:   pip install pypdf\n"
                                    "(or install poppler so `pdftotext` is on your PATH).")
    if len(text.strip()) < 40:
        flags["image_only"] = True
    x0 = find_column_split(layout) if layout else None
    flags["columns"] = x0 is not None
    if x0 is not None:
        text = split_columns(layout, x0)             # parse in true column order, but still penalize the layout
    text = join_orphans(text)
    return Doc(path, ".pdf", clean_text(text), max(pages, 1), flags)


def read_text(path, ext):
    raw = open(path, "rb").read()
    try:
        t = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = raw.decode("cp1252", "replace")
    if ext == ".md":
        t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
        t = re.sub(r"(\*\*|__|`)", "", t)
        t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", t)
    return Doc(path, ext or ".txt", clean_text(t), 0, {})


def read_any(path):
    if not os.path.isfile(path):
        raise SystemExit("File not found: %s" % path)
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".docx":
            return read_docx(path)
        if ext == ".pdf":
            return read_pdf(path)
        if ext in (".txt", ".md", ".text", ""):
            return read_text(path, ext)
    except PermissionError:
        raise SystemExit("Couldn't open '%s'.\nIf it is open in another program (like Word), close it or save a "
                         "copy, then try again." % os.path.basename(path))
    except OSError as exc:
        raise SystemExit("Couldn't read '%s': %s" % (os.path.basename(path), exc.strerror or exc))
    raise SystemExit("Unsupported file type '%s'. Use .pdf, .docx, .txt or .md "
                     "(for .doc/.rtf/.odt, save as .docx first)." % ext)


def risky_glyphs(text):
    c = Counter()
    for ch in text:
        if ch in BULLET_GLYPHS or ch in "\u00a9\u00ae\u2122\u00b0":
            continue
        cat = unicodedata.category(ch)
        if cat in ("Co", "Cn", "Cs") or (cat == "So" and ord(ch) > 0x2000) or ord(ch) >= 0x1F000 or ch == "\ufffd":
            c[ch] += 1
    return c


# =============================================================================
# 5. Parsing
# =============================================================================

@dataclass
class Entry:
    header_raw: list = field(default_factory=list)
    title: str = ""
    company: str = ""
    location: str = ""
    start_tok: str = ""
    end_tok: str = ""
    start: object = None
    end: object = None
    current: bool = False
    bullets: list = field(default_factory=list)
    paragraphs: list = field(default_factory=list)
    open: bool = True
    uncertain: bool = False


@dataclass
class Parsed:
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list = field(default_factory=list)
    email_from_header: bool = False
    phone_from_header: bool = False
    headline: list = field(default_factory=list)
    implicit_summary: str = ""
    sections: OrderedDict = field(default_factory=OrderedDict)
    raw_headings: list = field(default_factory=list)
    creative_headings: list = field(default_factory=list)
    entries: list = field(default_factory=list)
    edu_lines: list = field(default_factory=list)
    edu_stats: dict = field(default_factory=dict)
    skills: list = field(default_factory=list)
    skill_groups: OrderedDict = field(default_factory=OrderedDict)
    skill_raw_items: list = field(default_factory=list)
    summary: str = ""
    bullets: list = field(default_factory=list)
    bullet_styles: Counter = field(default_factory=Counter)
    date_tokens: list = field(default_factory=list)
    edu_date_tokens: list = field(default_factory=list)
    caps_ratio: float = 0.0
    name_was_caps: bool = False


def to_lines(text):
    out, styles, pending = [], Counter(), False
    for raw in text.split("\n"):
        s = raw.replace("\t", "   ").rstrip()
        if not s.strip():
            out.append(("blank", ""))
            pending = False
            continue
        if is_heading(s):
            out.append(("text", s.strip()))
            pending = False
            continue
        m = BULLET_RE.match(s)
        if m:
            styles[m.group(0).strip()] += 1
            body = s[m.end():].strip()
            if not body:
                pending = True
                continue
            out.append(("bullet", body))
            pending = False
        else:
            body = s.strip()
            if pending:
                out.append(("bullet", body))
                pending = False
            else:
                out.append(("text", body))
    return out, styles


def merge_wrapped(lines):
    """Join wrapped continuation lines onto the bullet above them."""
    n = len(lines)

    def header_ahead(i):
        seen = 0
        for j in range(i + 1, n):
            k, t = lines[j]
            if k == "blank":
                continue
            if k == "bullet":
                return False
            if RANGE_RE.search(t):
                return True
            if SINGLE_END_RE.search(t) and len(t.split()) <= 14 and not t.rstrip().endswith(".") \
                    and (JOB_RE.search(t) or JOB_RE.search(lines[i][1])):
                return True
            seen += 1
            if seen >= 2:
                return False
        return False

    out = []
    for i, (kind, text) in enumerate(lines):
        if kind == "text" and out and out[-1][0] == "bullet":
            prev = out[-1][1]
            lower_start = text[:1].islower()
            long_open = (len(prev) >= 70 and prev[-1] not in ".!?:;" and len(text) < 100
                         and not RANGE_RE.search(text) and not is_heading(text) and not text.isupper()
                         and not header_ahead(i))
            if lower_start or long_open:
                out[-1] = ("bullet", prev + " " + text)
                continue
        out.append((kind, text))
    return out


def classify_header(parts):
    joined = " | ".join(p for p in parts if p and p.strip())
    loc = ""
    m = LOC_RE.search(joined)
    if m:
        loc = m.group(0)
        joined = LOC_RE.sub(" | ", joined, count=1)
    elif re.search(r"\bRemote\b", joined):
        loc = "Remote"
        joined = re.sub(r"\bRemote\b", " | ", joined, count=1)
    raw = re.split(r"\s*\|\s*|\s+[-\u2013\u2014]\s+|\s{2,}|\s+@\s+|\s+at\s+|,\s+(?=[A-Z&])", joined)
    pieces = []
    for p in raw:
        p = p.strip(" ,-\u2013\u2014|\u2022\t()")
        if not p:
            continue
        if pieces and re.fullmatch(r"(?i)(inc|llc|ltd|corp|co|plc|gmbh|l\.l\.c|incorporated)\.?", p):
            pieces[-1] += ", " + p
        else:
            pieces.append(p)
    title_parts = [p for p in pieces if JOB_RE.search(p) and not COMPANY_RE.search(p)]
    company_parts = [p for p in pieces if COMPANY_RE.search(p)]
    rest = [p for p in pieces if p not in title_parts and p not in company_parts]
    uncertain = False
    if not title_parts and not company_parts and len(pieces) >= 2:
        title_parts, rest = [pieces[0]], pieces[1:]
        uncertain = True
    elif not title_parts and company_parts and rest:
        title_parts, rest = [rest[0]], rest[1:]
    if company_parts:
        company_parts += rest
    else:
        company_parts = rest
    return ", ".join(title_parts), ", ".join(company_parts), loc, uncertain


def parse_experience(lines):
    items = list(lines)
    n = len(items)

    def date_ahead(i, k=2):
        cnt, j = 0, i + 1
        while j < n and cnt < k:
            kind, text = items[j]
            if kind == "blank":
                j += 1
                continue
            if kind == "bullet":
                return False
            if RANGE_RE.search(text):
                return True
            if SINGLE_END_RE.search(text) and len(text.split()) <= 14 and not text.rstrip().endswith(".") \
                    and (JOB_RE.search(items[i][1]) or JOB_RE.search(text)):
                return True
            cnt += 1
            j += 1
        return False

    entries, cur, pending = [], None, []
    for i, (kind, text) in enumerate(items):
        if kind == "blank":
            continue
        m = RANGE_RE.search(text) if kind == "text" else None
        sm = None
        if kind == "text" and not m and len(text.split()) <= 14 and not text.rstrip().endswith("."):
            sm = SINGLE_END_RE.search(text)
            if sm and not (JOB_RE.search(text[:sm.start()]) or (pending and JOB_RE.search(pending[-1]))):
                sm = None
        if m or sm:
            e = Entry()
            if m:
                e.start_tok, e.end_tok = m.group("s"), m.group("e")
                rest = (text[:m.start()] + " " + text[m.end():]).strip(" |,-\u2013\u2014\u2022\t()")
            else:
                e.start_tok = e.end_tok = sm.group("d")
                rest = text[:sm.start()].strip(" |,-\u2013\u2014\u2022\t()")
            e.header_raw = [p for p in pending[-2:]] + ([rest] if rest else [])
            pending = []
            entries.append(e)
            cur = e
        elif kind == "bullet":
            if cur is None:
                cur = Entry()
                cur.open = False
                entries.append(cur)
            cur.bullets.append(text)
            cur.open = False
        else:
            short = len(text.split()) <= 14
            if cur is not None and cur.open and not cur.bullets and short and not date_ahead(i) \
                    and not text.rstrip().endswith(".") and len(cur.header_raw) < 3:
                t, c, _, _ = classify_header(cur.header_raw)
                if not (t and c):
                    cur.header_raw.append(text)
                    continue
            if date_ahead(i) and short:
                pending.append(text)
            elif cur is not None:
                cur.paragraphs.append(text)
                cur.open = False
            else:
                pending.append(text)
    for e in entries:
        e.title, e.company, e.location, e.uncertain = classify_header(e.header_raw)
        if e.start_tok:
            e.start = parse_date_tok(e.start_tok)
            e.end = parse_date_tok(e.end_tok)
            e.current = (e.end == "present")
    return entries


def parse_skills(lines):
    items, groups, raw = [], OrderedDict(), []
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


def parse_resume(doc):
    P = Parsed()
    lines, P.bullet_styles = to_lines(join_split_dates(doc.text))
    lines = merge_wrapped(lines)

    sections, header, cur_key = OrderedDict(), [], None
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
    for i, l in enumerate(head_lines):
        if EMAIL_RE.search(l) or PHONE_RE.search(l) or LINKEDIN_RE.search(l) or OTHERURL_RE.search(l):
            continue
        toks = l.split()
        if 2 <= len(toks) <= 5 and all(NAME_TOK.fullmatch(t) for t in toks) \
                and not re.fullmatch(r"(?i)(resume|curriculum vitae|cv)", l.strip()):
            cands.append((i, l))
    name_line = None
    for i, l in cands:
        if not JOB_RE.search(l):
            name_line = (i, l)
            break
    if name_line is None and cands:
        name_line = cands[0]
    if name_line:
        P.name = name_line[1].strip().rstrip(",")
        P.name_was_caps = P.name.isupper()
    label_rx = re.compile(r"(?i)\b(e-?mail|phone|tel|mobile|cell|linkedin|github|portfolio|website|"
                          r"location|address)\b\s*:?")
    extras = []
    for i, l in enumerate(head_lines):
        if name_line and i == name_line[0]:
            continue
        r = l
        for rx in (EMAIL_RE, PHONE_RE, LINKEDIN_RE, OTHERURL_RE, LOC_RE):
            r = rx.sub(" ", r)
        r = label_rx.sub(" ", r)
        r = re.sub(r"[|\u2022\u00b7,;:\-\u2013\u2014/()]", " ", r)
        r = re.sub(r"\s+", " ", r).strip()
        if len(re.findall(r"[A-Za-z]", r)) >= 3:
            extras.append(l if not (EMAIL_RE.search(l) or PHONE_RE.search(l)) else r)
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


# =============================================================================
# 6. Scoring
# =============================================================================

@dataclass
class CatResult:
    score: float
    notes: str = ""
    tips: list = field(default_factory=list)
    detail: dict = field(default_factory=dict)


def _tick(ok):
    return "\u2713" if ok else "\u2717"


def _short(s, n=75):
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + "\u2026"


def score_contact(P, doc):
    pts, tips = 0.0, []
    if P.name:
        pts += 20
    else:
        tips.append("Put your full name alone on the first line (no 'Resume' or 'CV' title above it) so "
                    "parsers capture it as the candidate name.")
    if P.email:
        pts += 15 if P.email_from_header else 30
    else:
        tips.append("Add a plain-text email address in the body of the resume.")
    if P.phone:
        pts += 12.5 if P.phone_from_header else 25
    else:
        tips.append("Add a phone number in the body (e.g. 555-123-4567).")
    if P.location:
        pts += 10
    else:
        tips.append("Add your city and state (e.g. 'Austin, TX'). A full street address is not needed.")
    li = any("linkedin" in u.lower() for u in P.links)
    if li:
        pts += 10
    elif P.links:
        pts += 6
        tips.append("Add your LinkedIn URL; most recruiter workflows look for it.")
    else:
        tips.append("Add your LinkedIn URL (and portfolio/GitHub if relevant) as plain text.")
    hf = doc.flags.get("header_footer_text", "")
    if not hf:
        pts += 5
    elif not (P.email_from_header or P.phone_from_header):
        pts += 2
    if P.email_from_header or P.phone_from_header:
        tips.insert(0, "Your contact details only exist in the Word header/footer, which many ATS skip. "
                       "Move them into the main body.")
    notes = "name %s  email %s  phone %s  location %s  linkedin %s" % (
        _tick(P.name), _tick(P.email), _tick(P.phone), _tick(P.location), _tick(li))
    return CatResult(min(100, pts), notes, tips)


def score_sections(P):
    secs, tips, pts = P.sections, [], 0
    present = {k for k, v in secs.items() if any(kind != "blank" for kind, _ in v)}
    has_implicit_summary = bool(P.implicit_summary)
    for key, w, label in (("experience", 35, "Work Experience"), ("education", 25, "Education"),
                          ("skills", 25, "Skills"), ("summary", 15, "Professional Summary")):
        if key in present:
            pts += w
        elif key == "summary" and has_implicit_summary:
            pts += w * 0.5
            tips.append("Your summary paragraph has no heading. Put it under a 'Professional Summary' heading.")
        else:
            tips.append("Add a '%s' section with that exact standard heading." % label)
    for h in P.creative_headings:
        pts -= 10
        tips.append("Rename the creative heading '%s' to a standard one (Work Experience, Skills, Summary...). "
                    "Parsers match headings against a fixed list." % h)
    pts = max(0, min(100, pts))
    notes = "found: " + (", ".join(k for k in SECTION_ORDER_OUT if k in present) or "none")
    return CatResult(pts, notes, tips)


def score_experience(P):
    es = P.entries
    if not es:
        tips = ["No jobs could be parsed. Each role needs a title, company and a date range on the lines "
                "just above its bullets (e.g. 'Data Analyst | Acme Corp | Jan 2020 - Present')."]
        return CatResult(0, "0 roles parsed", tips)
    tips = []
    comp_total = 0.0
    for i, e in enumerate(es, 1):
        missing = []
        if not e.title:
            missing.append("job title")
        if not e.company:
            missing.append("company")
        if not e.start:
            missing.append("start date")
        if not e.end:
            missing.append("end date (or 'Present')")
        comp_total += (4 - len(missing)) / 4.0
        if missing:
            tips.append("Role %d (%s) is missing: %s." % (
                i, _short(e.title or e.company or " ".join(e.header_raw) or "unlabeled", 40), ", ".join(missing)))
    comp = comp_total / len(es)
    bul = sum(min(1.0, len(e.bullets) / 2.0) if e.bullets else (0.3 if e.paragraphs else 0.0) for e in es) / len(es)
    if any(e.paragraphs and not e.bullets for e in es):
        tips.append("Some roles are written as paragraphs. Convert them to 3-6 bullet points each.")
    elif bul < 0.99:
        tips.append("Give every role at least 2 bullets.")
    dated = [e for e in es if e.start]
    order_ok = 1.0
    if len(dated) >= 2:
        viol = sum(1 for a, b in zip(dated, dated[1:]) if ord_of(a.start) < ord_of(b.start))
        order_ok = 1 - viol / (len(dated) - 1)
        if viol:
            tips.append("List jobs in reverse-chronological order (most recent first); ATS use the first "
                        "entry as your current role.")
    pts = 30 + 45 * comp + 15 * bul + 10 * order_ok
    notes = "%d roles parsed, field completeness %d%%" % (len(es), round(comp * 100))
    return CatResult(min(100, pts), notes, tips)


def score_education(P):
    st = P.edu_stats
    if not P.edu_lines:
        return CatResult(0, "no education section", [
            "Add an Education section (degree, school, graduation year). If you have no degree, list "
            "relevant training or certifications under it."])
    n = max(1, st["entries"])
    deg = min(1, st["deg"] / n)
    inst = min(1, st["inst"] / n)
    yr = min(1, st["year"] / n)
    tips = []
    if deg < 1:
        tips.append("Spell out the degree (e.g. 'Bachelor of Science in Biology') so it parses as a degree.")
    if inst < 1:
        tips.append("Include the full institution name (e.g. 'University of Texas at Austin').")
    if yr < 1:
        tips.append("Add the graduation year (or expected year) to each education entry.")
    pts = 40 + 25 * deg + 25 * inst + 10 * yr
    return CatResult(pts, "%d entr%s, degree %s school %s year %s" % (
        n, "y" if n == 1 else "ies", _tick(deg >= 1), _tick(inst >= 1), _tick(yr >= 1)), tips)


def score_skills(P):
    tips = []
    if not P.skills:
        return CatResult(0, "no skills section", [
            "Add a 'Skills' section listing tools, technologies and domain skills as plain comma-separated "
            "text. Keyword-matching ATS lean on it heavily."])
    n = len(P.skills)
    cnt = min(1.0, n / 12.0)
    clean = sum(1 for it in P.skill_raw_items if len(it.split()) <= 4) / max(1, len(P.skill_raw_items))
    exp_text = " ".join(b for e in P.entries for b in e.bullets).lower() + " " + P.summary.lower()
    if exp_text.strip():
        backed = sum(1 for s in P.skills if _term_regex(s.lower()).search(exp_text)) / n
    else:
        backed = 0.0
    if n < 12:
        tips.append("List more skills: you have %d, aim for 12-25 relevant ones." % n)
    if clean < 0.95:
        tips.append("Some skills entries read like sentences; keep each to 1-4 words.")
    if backed < 0.5:
        tips.append("Only %d%% of your listed skills also appear in your job bullets. Work the most important "
                    "ones into bullets so they are backed by evidence." % round(backed * 100))
    pts = 35 + 35 * cnt + 15 * clean + 15 * min(1.0, backed / 0.5)
    return CatResult(min(100, pts), "%d skills listed, %d%% evidenced in experience" % (n, round(backed * 100)),
                     tips, {"backed": backed})


def analyze_bullet(b):
    words = b.split()
    first = words[0].strip(",.;:") if words else ""
    return {"words": len(words), "action": is_action_word(first), "weak": bool(WEAK_RE.match(b)),
            "metric": has_metric(b), "first": first.lower()}


def score_bullets(P):
    bl = P.bullets
    if not bl:
        return CatResult(0, "no bullet points found", [
            "Describe each role with bullet points that start with action verbs and include results."])
    infos = [analyze_bullet(b) for b in bl]
    n = len(bl)
    strong = sum(1 for i in infos if i["action"] and not i["weak"]) / n
    metr = sum(1 for i in infos if i["metric"]) / n
    length_ok = sum(1 for i in infos if 8 <= i["words"] <= 30) / n
    clean = sum(1 for i in infos if not i["weak"]) / n
    firsts = Counter(i["first"] for i in infos)
    variety = min(1.0, (len(firsts) / n) / 0.8) if n > 3 else 1.0
    tips = []
    weak = [b for b, i in zip(bl, infos) if i["weak"] or not i["action"]]
    if weak:
        ex = "; ".join("'%s' \u2192 '%s'" % (_short(b, 45), _short(fix_bullet(b, False)[0], 45)) for b in weak[:2])
        tips.append("%d of %d bullets don't open with a strong action verb (or use 'responsible for', 'helped', "
                    "'I/we'). Example rewrites: %s" % (len(weak), n, ex))
    nometric = [b for b, i in zip(bl, infos) if not i["metric"]]
    if metr < 0.5:
        tips.append("Only %d%% of bullets contain a number. Aim for at least half: add %%, $, time saved, team size "
                    "or volume. e.g. '%s'" % (round(metr * 100), _short(nometric[0], 70)))
    longb = [b for b, i in zip(bl, infos) if i["words"] > 30]
    shortb = [b for b, i in zip(bl, infos) if i["words"] < 8]
    if longb:
        tips.append("%d bullet(s) run over 30 words; split or tighten them, e.g. '%s'" % (len(longb), _short(longb[0], 70)))
    if shortb:
        tips.append("%d bullet(s) are under 8 words and likely lack context or results." % len(shortb))
    rep = [w for w, c in firsts.most_common(3) if c > 2 and w]
    if rep:
        tips.append("You start many bullets with the same verb (%s). Vary your openers." % ", ".join(rep))
    text = " ".join(bl + [P.summary]).lower()
    cl = [c for c in CLICHES if c in text]
    if cl:
        tips.append("Cut filler phrases ATS/LLM screeners ignore: %s." % ", ".join("'%s'" % c for c in cl[:4]))
    pts = 30 * strong + 30 * min(1.0, metr / 0.5) + 15 * length_ok + 15 * clean + 10 * variety
    notes = "%d bullets: %d%% action verbs, %d%% quantified, %d%% good length" % (
        n, round(strong * 100), round(metr * 100), round(length_ok * 100))
    return CatResult(min(100, pts), notes, tips, {"quantified": metr, "strong": strong})


# ---- keywords --------------------------------------------------------------------------------

def jd_terms(jd, top=40):
    low = jd.lower()
    toks = re.findall(r"[a-z][a-z0-9+#./\-]*[a-z0-9+#]|[a-z]", low)
    uni = Counter(t for t in toks if t not in STOPWORDS and len(t) >= 3 and not t.isdigit())
    bi = Counter()
    for a, b in zip(toks, toks[1:]):
        if a not in STOPWORDS and b not in STOPWORDS and len(a) >= 3 and len(b) >= 3:
            bi[a + " " + b] += 1
    weights = {}
    for t, (c, _) in find_lexicon_terms(jd).items():
        weights[t] = 2.0 + c
    for t, c in uni.items():
        if c >= 2:
            weights.setdefault(t, float(c))
    for t, c in bi.items():
        if c >= 2:
            weights[t] = max(weights.get(t, 0), c * 1.5)
    for t in re.findall(r"\b[A-Z][A-Za-z0-9+#.]*[A-Z0-9+#][A-Za-z0-9+#.]*\b|\b[A-Z]{2,}\b", jd):
        tl = t.lower()
        if tl not in STOPWORDS and len(tl) >= 2:
            weights[tl] = max(weights.get(tl, 0), 1.5)
    multi = [t for t in weights if " " in t]
    for t in list(weights):
        if " " not in t and any(t in m.split() for m in multi) and t not in LEXICON:
            weights.pop(t, None)
    ranked = sorted(weights.items(), key=lambda kv: -kv[1])[:top]
    return OrderedDict(ranked)


def score_keywords(P, doc, jd_text, extra_text=""):
    text = (doc.text + " " + extra_text).lower()
    if jd_text:
        terms = jd_terms(jd_text)
        if not terms:
            jd_text = ""
    if jd_text:
        matched, missing = [], []
        tot = sum(terms.values())
        got = 0.0
        for t, w in terms.items():
            if _term_regex(t, plural=True).search(text):
                got += w
                matched.append(t)
            else:
                missing.append(t)
        pct = got / tot if tot else 0
        score = min(100.0, 100 * pct / 0.80)
        tips = []
        if missing:
            tips.append("Missing job-description keywords (add them only where they are true for you): %s." %
                        ", ".join(missing[:12]))
        if pct < 0.8:
            tips.append("Keyword match is %d%%; recruiters usually want 75-80%%+. Mirror the posting's exact "
                        "wording for skills and tools you really have." % round(pct * 100))
        return CatResult(score, "%d%% of weighted job-description keywords matched (%d/%d)" % (
            round(pct * 100), len(matched), len(terms)), tips,
            {"matched": matched, "missing": missing, "pct": pct, "jd": True})
    found = find_lexicon_terms(doc.text)
    n = len(found)
    score = min(100.0, n * 100 / 14.0)
    tips = ["No job description supplied, so this is a generic skills-richness estimate (%d recognizable skill "
            "terms). Re-run with --jd job_posting.txt for a real keyword-match score." % n]
    if n < 14:
        tips.append("Add more concrete tools, methods and domain terms that you actually use.")
    return CatResult(score, "generic estimate: %d recognizable skill terms (no --jd given)" % n, tips,
                     {"jd": False, "terms": n})


def score_formatting(P, doc):
    f = doc.flags
    if f.get("image_only"):
        return CatResult(0, "PDF has no extractable text", [
            "This PDF is an image/scan; ATS cannot read it. Export a text-based PDF or .docx from your editor."])
    pen, tips, parts = 0, [], []
    if f.get("tables"):
        pen += 20
        parts.append("%d table(s)" % f["tables"])
        tips.append("Remove tables: many ATS read them cell-by-cell and scramble the order. Use plain paragraphs.")
    if f.get("textboxes"):
        pen += 20
        parts.append("text boxes")
        tips.append("Move text-box content into the normal document flow; most ATS skip text boxes entirely.")
    if f.get("images"):
        pen += 10
        parts.append("images/graphics")
        tips.append("Remove images, logos, icons and skill-bar graphics; ATS can't read them.")
    if f.get("columns"):
        pen += 15
        parts.append("multi-column layout")
        tips.append("Use a single-column layout; columns often get read straight across and merge unrelated text.")
    if f.get("header_footer_text"):
        pen += 10
        parts.append("header/footer text")
        tips.append("Don't put content in the page header/footer; many parsers ignore it.")
    risky = risky_glyphs(doc.text)
    if risky:
        pen += min(15, 3 * len(risky))
        parts.append("%d unusual symbol(s)" % len(risky))
        tips.append("Replace icons/emoji/special symbols (%s) with plain text." %
                    " ".join(repr(c)[1:-1] for c in list(risky)[:6]))
    fancy = [g for g in P.bullet_styles if g not in STANDARD_BULLETS]
    if fancy:
        pen += min(10, 5 * len(fancy))
        parts.append("decorative bullets")
        tips.append("Use standard round bullets (\u2022); decorative bullet glyphs (%s) can turn into junk characters." %
                    " ".join(fancy[:4]))
    if len(P.bullet_styles) > 1:
        pen += 3
        tips.append("Use one bullet style throughout.")
    if "\ufffd" in doc.text:
        pen += 25
        tips.append("Garbled characters detected; re-export from the original source with embedded fonts.")
    if P.caps_ratio > 0.25:
        pen += 5
        tips.append("Too much ALL-CAPS text; use normal capitalization outside section headings.")
    return CatResult(max(0, 100 - pen), ", ".join(parts) if parts else "clean single-column text", tips)


def score_length(P, doc):
    words = len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'+#./&\-]*", doc.text))
    pages = doc.pages or max(1, math.ceil(words / 500.0))
    if 400 <= words <= 850:
        ws = 1.0
    elif words < 400:
        ws = max(0.0, (words - 100) / 300.0)
    else:
        ws = max(0.0, 1 - (words - 850) / 650.0)
    ps = 1.0 if pages <= 2 else (0.5 if pages == 3 else 0.0)
    es = P.entries
    avg = (sum(len(e.bullets) for e in es) / len(es)) if es else 0
    bs = 1.0 if 3 <= avg <= 6 else (avg / 3.0 if avg < 3 else max(0.0, 1 - (avg - 6) / 4.0))
    tips = []
    if words < 400:
        tips.append("Resume is thin (%d words). Aim for roughly 450-800 words of real content." % words)
    if words > 850:
        tips.append("Resume is long (%d words). Trim older or low-impact content toward 850 words or fewer." % words)
    if pages > 2:
        tips.append("It spans about %d pages; keep it to 2 pages (1 page if under 10 years of experience)." % pages)
    if es and avg < 3:
        tips.append("Average of %.1f bullets per role; give recent roles 3-6 bullets each." % avg)
    if es and avg > 6:
        tips.append("Average of %.1f bullets per role is a lot; keep 3-6 and cut the weakest." % avg)
    return CatResult(50 * ws + 25 * ps + 25 * bs, "%d words, ~%d page(s), %.1f bullets/role" % (words, pages, avg), tips)


def date_gaps(entries):
    ds = [e for e in entries if e.start and e.end]
    ds.sort(key=lambda e: ord_of(e.start))
    gaps = []
    for a, b in zip(ds, ds[1:]):
        g = ord_of(b.start) - ord_of(a.end, True)
        if g > 6:
            gaps.append((a, b, g))
    return gaps


def score_dates(P):
    # Graduation years are conventionally year-only, so consistency is judged on job dates alone.
    toks = P.date_tokens or P.edu_date_tokens
    if not toks:
        return CatResult(0, "no dates found", [
            "Add dates to every role and degree in a consistent format like 'Jan 2020 - Present'."])
    styles = Counter(date_style(t) for t in toks)
    consistency = styles.most_common(1)[0][1] / len(toks)
    precision = sum(1.0 if date_style(t) != "year-only" else 0.6 for t in toks) / len(toks)
    gaps = date_gaps(P.entries)
    gap_s = 1.0 if not gaps else max(0.0, 1 - 0.34 * len(gaps))
    es = [e for e in P.entries if e.start_tok]
    closed = (sum(1 for e in es if e.end) / len(es)) if es else 1.0
    tips = []
    if consistency < 1:
        tips.append("Use one date format everywhere (found a mix: %s)." % ", ".join(sorted(styles)))
    if precision < 1:
        tips.append("Use month + year (e.g. 'Mar 2021') rather than year-only dates; ATS compute tenure from them.")
    for a, b, g in gaps[:2]:
        tips.append("Gap of ~%d months between '%s' and '%s'. Fine if intentional, but consider a one-line "
                    "explanation (career break, freelance, study)." % (g, _short(a.title or a.company, 30),
                                                                      _short(b.title or b.company, 30)))
    pts = 40 * consistency + 30 * precision + 20 * gap_s + 10 * closed
    return CatResult(pts, "%d dates, %d%% one consistent format, %d gap(s) >6mo" % (
        len(toks), round(consistency * 100), len(gaps)), tips)


# =============================================================================
# 7. Analysis driver
# =============================================================================

@dataclass
class Analysis:
    doc: Doc
    parsed: Parsed
    cats: OrderedDict
    profile_scores: OrderedDict
    overall: float
    gains: dict


def run_analysis(doc, jd_text="", profiles=None, extra_text=""):
    profiles = profiles or PROFILES
    P = parse_resume(doc)
    cats = OrderedDict()
    cats["contact"] = score_contact(P, doc)
    cats["sections"] = score_sections(P)
    cats["experience"] = score_experience(P)
    cats["education"] = score_education(P)
    cats["skills"] = score_skills(P)
    cats["bullets"] = score_bullets(P)
    cats["keywords"] = score_keywords(P, doc, jd_text, extra_text)
    cats["formatting"] = score_formatting(P, doc)
    cats["length"] = score_length(P, doc)
    cats["dates"] = score_dates(P)
    ps = OrderedDict()
    for name, w in profiles.items():
        tot = sum(w.get(c, 0) for c in CATEGORIES) or 1
        ps[name] = sum(cats[c].score * w.get(c, 0) for c in CATEGORIES) / tot
    overall = sum(ps.values()) / len(ps)
    avgw = {c: sum(w.get(c, 0) / (sum(w.get(k, 0) for k in CATEGORIES) or 1) for w in profiles.values()) / len(profiles)
            for c in CATEGORIES}
    gains = {c: (100 - cats[c].score) * avgw[c] for c in CATEGORIES}
    return Analysis(doc, P, cats, ps, overall, gains)


def grade(x):
    return "A" if x >= 90 else "B" if x >= 80 else "C" if x >= 70 else "D" if x >= 60 else "F"


# =============================================================================
# 8. Rewrite
# =============================================================================

_COORD_STOP = re.compile(r"\s(?:by|while|to|for|through|using|with|via|in order)\s", re.I)


def _coord(t, current):
    """'Cleaned data and writing queries' -> 'Cleaned data and wrote queries'.
    Only touches the leading clause (before by/while/to/for/using...) so purpose clauses stay intact."""
    m = _COORD_STOP.search(t)
    head, tail = (t[:m.start()], t[m.start():]) if m else (t, "")

    def sub(mm):
        b = to_base(mm.group(2).lower())
        return (mm.group(1) + inflect(b, current).lower()) if b else mm.group(0)
    return re.sub(r"(,\s+and\s+|\s+and\s+)([A-Za-z]+ing)\b", sub, head) + tail


def _verbify(rest, current, default_base):
    first = rest.split(" ")[0]
    base = to_base(first) if first.lower().endswith("ing") else None
    if base:
        return _coord(inflect(base, current) + rest[len(first):], current)
    return inflect(default_base, current) + " " + rest


def fix_bullet(text, current):
    t = re.sub(r"\s+", " ", text).strip().rstrip(" .;")
    orig = t
    t = re.sub(r"^(?:i|we)(?:'ve| have)?\s+(?=[a-z])", "", t, flags=re.I)
    t = re.sub(r"^my\s+(?:main\s+|key\s+|primary\s+)?(?:duties|responsibilities|role)\s+"
               r"(?:include[sd]?|was|were|is)?\s*(?:to\s+)?", "", t, flags=re.I)
    patterns = [
        (r"^(?:was |were )?(?:responsible for|accountable for)\s+(.+)$", "manage"),
        (r"^(?:was |were )?in charge of\s+(.+)$", "lead"),
        (r"^(?:duties|responsibilities)(?: included| include| were| are| consisted of)?:?\s+(.+)$", "perform"),
        (r"^tasked with\s+(.+)$", None),
    ]
    done = False
    for rx, default in patterns:
        m = re.match(rx, t, flags=re.I)
        if m:
            rest = m.group(1)
            if default is None:
                first = rest.split(" ")[0]
                base = to_base(first) if first.lower().endswith("ing") else None
                if base:
                    t = _coord(inflect(base, current) + rest[len(first):], current)
            else:
                t = _verbify(rest, current, default)
            done = True
            break
    if not done:
        m = re.match(r"^(?:worked on|working on)\s+(.+)$", t, re.I)
        if m:
            t = "Contributed to " + m.group(1)
        else:
            m = re.match(r"^(?:worked with|working with)\s+(.+)$", t, re.I)
            if m:
                t = "Collaborated with " + m.group(1)
            else:
                m = re.match(r"^(?:helped|helping|assisted|assisting)(?: with| in| to)?\s+(.+)$", t, re.I)
                if m:
                    rest = m.group(1)
                    first = rest.split(" ")[0]
                    if first.lower() in VERB_PAST:
                        t = "Contributed to " + _gerund(first.lower()) + rest[len(first):]
                    else:
                        t = "Supported " + rest
                else:
                    m = re.match(r"^(?:participated in|involved in|took part in)\s+(.+)$", t, re.I)
                    if m:
                        t = "Contributed to " + m.group(1)
    first = t.split(" ")[0]
    fl = first.lower()
    b = to_base(fl)
    if b:
        if fl.endswith("ing"):
            t = _coord(inflect(b, current) + t[len(first):], current)
        elif fl != VERB_PAST[b]:
            t = inflect(b, current) + t[len(first):]
        elif not current and fl == b:
            t = inflect(b, False) + t[len(first):]
    t = t[:1].upper() + t[1:]
    return t, t != orig


def strip_first_person(sentence):
    s = sentence.strip()
    s2 = re.sub(r"^I(?: am|'m) (?:an? )?", "", s)
    s2 = re.sub(r"^(?:I|We)(?:'ve| have)?\s+(?=[a-z])", "", s2)
    return (s2[:1].upper() + s2[1:]) if s2 != s else s


def sentences(par):
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+(?=[A-Z])", par) if x.strip()]


def years_of_experience(entries):
    iv = sorted((ord_of(e.start), ord_of(e.end, True)) for e in entries if e.start and e.end)
    if not iv:
        return 0
    total, cs, ce = 0, iv[0][0], iv[0][1]
    for s, e in iv[1:]:
        if s <= ce:
            ce = max(ce, e)
        else:
            total += ce - cs
            cs, ce = s, e
    total += ce - cs
    return total // 12


def normalize_phone(p):
    digits = re.sub(r"\D", "", p)
    if len(digits) == 10:
        return "(%s) %s-%s" % (digits[:3], digits[3:6], digits[6:])
    if len(digits) == 11 and digits[0] == "1":
        return "(%s) %s-%s" % (digits[1:4], digits[4:7], digits[7:])
    return p.strip()


ACRONYMS = {"sql", "nlp", "etl", "aws", "gcp", "kpi", "okr", "roi", "crm", "erp", "hris", "iam", "siem", "sre",
            "css", "html", "php", "vba", "sdlc", "tdd", "oop", "llm", "itil", "gaap", "emr", "hipaa", "cpr",
            "b2b", "saas", "seo", "sem", "vpn", "tcp/ip", "ci/cd", "mlops", "dbt", "api", "apis", "sap",
            "ux", "ui"}
SPECIAL_CASE = {"power bi": "Power BI", "a/b testing": "A/B testing", "node.js": "Node.js",
                "next.js": "Next.js", "postgresql": "PostgreSQL", "mysql": "MySQL", "mongodb": "MongoDB",
                "tensorflow": "TensorFlow", "pytorch": "PyTorch", "javascript": "JavaScript",
                "typescript": "TypeScript", "github actions": "GitHub Actions", "nosql": "NoSQL",
                "rest api": "REST API", "rest apis": "REST APIs", "bigquery": "BigQuery",
                "sharepoint": "SharePoint", "servicenow": "ServiceNow", "hubspot": "HubSpot",
                "graphql": "GraphQL", "fastapi": "FastAPI", "power query": "Power Query",
                "power automate": "Power Automate", "google analytics": "Google Analytics", ".net": ".NET",
                "c++": "C++", "c#": "C#", "golang": "Golang", "scikit-learn": "scikit-learn"}
# Lexicon words that also have ordinary meanings; never auto-added to Skills.
AMBIGUOUS = {"lean", "epic", "spring", "swift", "sketch", "rust", "communication", "training", "sales",
             "audit", "tools", "triage"}


def display_skill(surface):
    s = surface.strip()
    low = s.lower()
    if low in SPECIAL_CASE:
        return SPECIAL_CASE[low]
    if low in ACRONYMS:
        return s.upper()
    return (s[:1].upper() + s[1:]) if s == low else s


def mine_skills(P, existing):
    """Skills the person already wrote in their experience/summary but left out of the Skills list."""
    text = " ".join([P.summary] + [b for e in P.entries for b in e.bullets]
                    + [p for e in P.entries for p in e.paragraphs])
    have = {s.lower() for s in existing}
    out = []
    for term, (cnt, surf) in sorted(find_lexicon_terms(text).items(), key=lambda kv: (-kv[1][0], kv[0])):
        if term in AMBIGUOUS or term in have or surf.lower() in have:
            continue
        out.append(display_skill(surf))
    return out


_DEG_MAP = [
    (r"B\.?B\.?A\.?", "Bachelor of Business Administration"),
    (r"B\.?S\.?|B\.?Sc\.?", "Bachelor of Science"),
    (r"B\.?A\.?", "Bachelor of Arts"),
    (r"M\.?B\.?A\.?", "Master of Business Administration"),
    (r"M\.?S\.?|M\.?Sc\.?", "Master of Science"),
    (r"M\.?A\.?", "Master of Arts"),
    (r"Ph\.?D\.?", "Doctor of Philosophy"),
]


def normalize_edu_line(t):
    """Spell out degree/school abbreviations at the start of a line. Never adds facts."""
    t = re.sub(r"\bUniv\b\.?", "University", t)
    t = re.sub(r"\bColl\b\.?", "College", t)
    for rx, full in _DEG_MAP:
        m = re.match(r"^(?:%s)(?![A-Za-z.])\s*(?P<rest>.*)$" % rx, t)
        if not m:
            continue
        rest = m.group("rest").strip()
        if not rest:
            return full
        if re.match(r"(?i)in\b", rest):
            return full + " " + rest
        had_sep = bool(re.match(r"[,|–—-]", rest))
        segs = [s.strip() for s in re.split(r"[,|–—]", rest) if s.strip()]
        rest = rest.lstrip(",|-–— ")
        if not segs or INSTITUTION_RE.search(segs[0]):
            return full + ", " + rest                # 'BS, Texas State University'
        later = [s for s in segs[1:] if not DATE_RE.fullmatch(s)]
        if any(INSTITUTION_RE.search(s) for s in later):
            return full + " in " + rest              # 'B.S. Statistics, Texas State University'
        if not later and not had_sep:
            return full + " in " + rest              # 'B.S. Statistics' / 'B.S. Statistics, 2017'
        # Ambiguous ('MBA, UC Berkeley Haas, 2016'): keep the author's own punctuation rather than guess.
        return full + (", " if had_sep else " ") + rest
    return t


def sanitize(s, strip=True):
    """Remove emoji/icons/decorative glyphs that ATS parsers turn into junk."""
    s = re.sub(r"\s[%s]\s" % re.escape(BULLET_GLYPHS), ", ", s)
    for ch in list(risky_glyphs(s)):
        s = s.replace(ch, "")
    s = "".join(ch for ch in s if ch not in BULLET_GLYPHS)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip() if strip else s


_WEAK_WORDS = {"duties", "duty", "included", "include", "includes", "responsible", "responsibilities", "charge",
               "tasked", "worked", "working", "helped", "helping", "assisted", "assisting", "involved",
               "participated", "part"}


def dropped_lines(orig, new, ignore=()):
    """Original lines whose content words mostly don't appear in the new text (safety net against data loss).
    Compares word stems and skips filler words, so deliberate rewrites ('Duties included cleaning' ->
    'Cleaned') are not flagged. `ignore` holds sentences the rewrite removed on purpose."""
    def toks(s):
        out = set()
        for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9+#./&'\-]*", s.lower()):
            w = re.sub(r"[^a-z0-9]", "", w)
            if len(w) >= 4 and w not in _WEAK_WORDS:
                out.add(to_base(w) or w)
        return out
    have = toks(new)
    out = []
    for raw in orig.split("\n"):
        line = BULLET_RE.sub("", raw).strip()
        for ig in ignore:
            line = line.replace(ig, " ")
        line = line.strip()
        if not line or is_heading(line) or heading_key(line) in CREATIVE_HEADINGS:
            continue
        t = toks(line)
        if len(t) >= 3 and len(t & have) / len(t) < 0.6:
            out.append(line)
    return out


def clean_summary(text):
    """Strip first-person openers; drop sentences that are only cliches (no number, <2 hard skills)."""
    kept, removed = [], []
    for s in sentences(text):
        s2 = strip_first_person(s)
        has_cliche = any(c in s2.lower() for c in CLICHES)
        concrete = has_metric(s2) or len(find_lexicon_terms(s2)) >= 2
        if has_cliche and not concrete:
            removed.append(s)
        else:
            kept.append(s2)
    return " ".join(kept), removed


ASK_HOOK = None      # the window sets this to a function(prompt) -> str so questions appear as dialog boxes


def _ask(prompt):
    if ASK_HOOK is not None:
        return (ASK_HOOK(prompt) or "").strip()
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return ""


def _ask_metric(text, where):
    q = "Add a REAL number/result that continues this sentence (e.g. 'cutting report time by 40%')"
    if ASK_HOOK is not None:
        resp = _ask("%s\n\n\"%s\"\n\n%s" % (_short(where, 50), text, q))
    else:
        print("\n  [%s]\n  \"%s\"" % (_short(where, 50), text))
        resp = _ask("  %s, or Enter to skip: " % q)
    if not resp:
        return text
    sep = " " if re.match(r"(?i)^(by|for|to|across|from|with|in|over|of|at|within|using|via)\b", resp) else ", "
    return text.rstrip(" .") + sep + resp.rstrip(" .")


@dataclass
class Improved:
    struct: dict
    dropped: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    changes: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    todo: list = field(default_factory=list)
    skills_added: list = field(default_factory=list)


def build_improved(P, doc, jd_analysis, add_summary=True, add_keywords=None, interactive=False):
    S = {"name": "", "headline": [], "contact": [], "sections": []}
    I = Improved(S)
    notes, changes, todo = I.notes, I.changes, I.todo

    # header
    name = P.name
    if name and P.name_was_caps:
        name = name.title()
        notes.append("Converted ALL-CAPS name to normal capitalization.")
    S["name"] = name
    S["headline"] = list(P.headline)
    contact = []
    if P.location:
        contact.append(P.location)
    if P.phone:
        contact.append(normalize_phone(P.phone))
    if P.email:
        contact.append(P.email)
    contact += [u for u in P.links[:3]]
    S["contact"] = contact
    if interactive and not any("linkedin" in u.lower() for u in P.links):
        v = _ask("\n  LinkedIn URL (Enter to skip): ")
        if v:
            contact.append(v)
            P.links.append(v)
    if P.email_from_header or P.phone_from_header:
        notes.append("Moved contact details from the Word header/footer into the body.")
    if not P.name:
        todo.append("Name not detected; put your full name on the first line of the improved file.")
    for what, ok in (("email", P.email), ("phone number", P.phone), ("city/state", P.location)):
        if not ok:
            todo.append("Add your %s to the contact line (none was found in your resume)." % what)
    if not any("linkedin" in u.lower() for u in P.links):
        todo.append("Add your LinkedIn URL to the contact line.")

    sec = {}
    exp_current_title = ""

    # --- experience
    exp_blocks = []
    entries = P.entries
    if entries and any(e.title or e.company for e in entries):
        dated = [e for e in entries if e.start]
        order = list(entries)
        if len(dated) == len(entries) and len(entries) > 1:
            srt = sorted(entries, key=lambda e: (ord_of(e.end or e.start, True), ord_of(e.start)), reverse=True)
            if [id(x) for x in srt] != [id(x) for x in order]:
                notes.append("Re-ordered jobs into reverse-chronological order.")
            order = srt
        for e in order:
            title, company = e.title, e.company
            hdr = " | ".join(e.header_raw)
            l1 = title or company or hdr or "Position"
            parts = []
            if title and company:
                parts.append(company)
            elif not title and company:
                pass
            if e.location:
                parts.append(e.location)
            l2 = ", ".join(parts)
            if e.start_tok:
                if e.start_tok == e.end_tok:
                    dates = fmt_date(e.start_tok)
                else:
                    dates = "%s - %s" % (fmt_date(e.start_tok), fmt_date(e.end_tok))
                l2 = (l2 + " | " + dates) if l2 else dates
                if date_style(e.start_tok) == "year-only":
                    todo.append("Add months to the dates on '%s' (year-only dates give ATS a less precise "
                                "tenure)." % _short(l1, 40))
            exp_blocks.append(("job", l1, l2))
            bl = list(e.bullets)
            if e.paragraphs:
                for p in e.paragraphs:
                    bl += sentences(p)
                notes.append("Converted paragraph text under '%s' into bullet points." % _short(l1, 40))
            for b in bl:
                nb, ch = fix_bullet(b, False)   # past tense throughout keeps every role consistent
                nb0 = nb
                if interactive and not has_metric(nb):
                    nb = _ask_metric(nb, l1)
                if ch or nb != nb0:
                    changes.append((b, nb))
                exp_blocks.append(("bullet", nb))
                if not has_metric(nb):
                    todo.append("Add a measurable result to: \"%s\" (%s)" % (_short(nb, 80), _short(l1, 30)))
                if len(nb.split()) > 30:
                    todo.append("Tighten this %d-word bullet: \"%s\"" % (len(nb.split()), _short(nb, 80)))
            if e.uncertain:
                todo.append("Double-check the job title vs. company on the entry '%s'; the parser guessed." % _short(l1, 40))
        exp_current_title = next((e.title for e in order if e.title), "")
    elif sections_nonempty(P, "experience"):
        exp_blocks = clean_blocks(P.sections["experience"])
        notes.append("Experience entries could not be structured; kept your original lines under a standard heading.")
        todo.append("Format each job as: Title / Company, City, ST | Mon YYYY - Mon YYYY, then bullets.")
    else:
        todo.append("No work experience found. Add a Work Experience section (or Projects/Internships if early-career).")
    if exp_blocks:
        sec["experience"] = exp_blocks

    # --- skills
    skills_blocks = []
    skills = list(P.skills)
    extra = [s.strip() for s in (add_keywords or []) if s.strip()]
    if not skills:
        found = find_lexicon_terms(doc.text)
        ranked = sorted(found.items(), key=lambda kv: (-kv[1][0], kv[0]))
        skills = [surf for _, (c, surf) in ranked[:15]]
        if skills:
            notes.append("Built a Skills section from tools/terms already mentioned in your resume.")
    lower = {s.lower() for s in skills}
    for s in extra:
        if s.lower() not in lower:
            skills.append(s)
            I.skills_added.append(s)
            lower.add(s.lower())
    if I.skills_added:
        notes.append("Added the skills you passed via --add-keywords: %s." % ", ".join(I.skills_added))
    mined = mine_skills(P, skills)[:10]
    if mined:
        skills += mined
        notes.append("Added %d skill(s) that already appear in your experience but were missing from your "
                     "Skills list: %s." % (len(mined), ", ".join(mined)))
    extra_added = I.skills_added + mined
    labeled = [k for k in P.skill_groups if k]
    if P.skills and labeled and len(labeled) == len([k for k in P.skill_groups]):
        for lab, items in P.skill_groups.items():
            skills_blocks.append(("skills", lab, ", ".join(items)))
        if extra_added:
            skills_blocks.append(("skills", "Additional", ", ".join(extra_added)))
    elif skills:
        skills_blocks.append(("skills", "", ", ".join(skills)))
    if skills_blocks:
        sec["skills"] = skills_blocks
    if len(skills) < 12:
        todo.append("Your Skills list has %d items; add more real tools/skills (12-25 is a healthy range)." % len(skills))

    # --- summary
    summary_text = P.summary or P.implicit_summary
    if summary_text:
        summary_text, removed_filler = clean_summary(summary_text)
        I.removed += removed_filler
        if removed_filler:
            notes.append("Removed %d filler sentence(s) from your summary (e.g. \"%s\"); ATS and LLM screeners "
                         "ignore clichés like 'team player'." % (len(removed_filler), _short(removed_filler[0], 70)))
    if summary_text:
        sec["summary"] = [("para", summary_text)]
        if P.implicit_summary and not P.summary:
            notes.append("Moved your untitled intro paragraph under a 'Professional Summary' heading.")
        if re.search(r"\b(?:I|I'm|me|my)\b", summary_text):
            todo.append("Your summary still uses 'I/my'; rewrite it without first-person pronouns.")
    elif add_summary and exp_current_title:
        yrs = years_of_experience(entries)
        companies = []
        for e in entries:
            if e.company and e.company not in companies:
                companies.append(e.company)
        yr_part = " with %d+ years of professional experience" % yrs if yrs >= 1 else ""
        co_part = (" at " + " and ".join(companies[:2])) if companies else ""
        txt = re.sub(r"\.{2,}$", ".", "%s%s%s." % (exp_current_title, yr_part, co_part))
        top = skills[:4]
        if top:
            txt += " Core strengths: %s." % ", ".join(top)
        sec["summary"] = [("para", txt)]
        notes.append("Generated a Professional Summary from your own job title, dates, employers and skills.")
        todo.append("Review the generated Professional Summary and add a sentence on your strongest, "
                    "verifiable accomplishment.")
    elif add_summary:
        todo.append("Add a 2-3 line Professional Summary (no job titles were detected to generate one from).")

    # --- education / others (original wording preserved)
    for key in ("education", "projects", "certifications", "awards", "publications", "volunteer",
                "languages", "interests"):
        if sections_nonempty(P, key):
            sec[key] = clean_blocks(P.sections[key])
    if "education" in sec:
        new_blocks, changed = [], False
        for kind, t in sec["education"]:
            nt = normalize_edu_line(t)
            changed = changed or (nt != t)
            if interactive and (DEGREE_RE.search(nt) or DEGREE_CS_RE.search(nt) or INSTITUTION_RE.search(nt)) \
                    and not DATE_RE.search(nt):
                y = _ask("\n  Graduation year for '%s' (Enter to skip): " % _short(nt, 60))
                if re.fullmatch(r"(?:19|20)\d{2}", y):
                    nt = nt + ", " + y
            new_blocks.append((kind, nt))
        sec["education"] = new_blocks
        if changed:
            notes.append("Spelled out degree and school abbreviations in Education.")
    if "education" not in sec:
        todo.append("No Education section found. Add degree, school and year (or relevant training).")
    else:
        et = [t for _, t in sec["education"]]
        if not any(DEGREE_RE.search(t) or DEGREE_CS_RE.search(t) for t in et):
            todo.append("Education: write out the full degree name (e.g. 'Bachelor of Science in Biology').")
        if not any(INSTITUTION_RE.search(t) for t in et):
            todo.append("Education: include the full school name (e.g. 'University of Texas at Austin').")
        if not any(DATE_RE.search(t) for t in et):
            todo.append("Education: add the graduation year (or expected year) to each entry.")
    if "interests" in sec:
        todo.append("Consider deleting the Interests section; it adds no ATS value and uses space.")
    for h in P.creative_headings:
        notes.append("Renamed creative heading '%s' to a standard one." % h)

    # jd keywords
    kd = jd_analysis.cats["keywords"].detail if jd_analysis else {}
    if kd.get("jd") and kd.get("missing"):
        todo.append("Job-description keywords not found in your resume (add only if true): %s" %
                    ", ".join(kd["missing"][:15]))

    order_keys = [k for k in SECTION_ORDER_OUT if k in sec]
    S["sections"] = [(CANON_TITLE[k], sec[k]) for k in order_keys]
    if changes:
        notes.append("Rewrote %d bullet(s) to open with strong action verbs / remove first-person and weak phrasing." % len(changes))
    notes.append("Normalized dates to 'Mon YYYY - Mon YYYY', removed trailing periods from bullets, and used "
                 "standard section headings.")
    return I


def sections_nonempty(P, key):
    return any(k != "blank" for k, _ in P.sections.get(key, []))


def clean_blocks(lines):
    out = []
    for k, t in lines:
        if k == "bullet":
            out.append(("bullet", t.rstrip(" .;") if len(t.split()) > 3 else t))
        elif k == "text":
            out.append(("para", t))
    return out


# ---- renderers -----------------------------------------------------------------------------------

def to_text(S):
    out = [S["name"]] if S["name"] else []
    out += S["headline"]
    if S["contact"]:
        out.append(" | ".join(S["contact"]))
    for title, blocks in S["sections"]:
        out += ["", title.upper()]
        first_job = True
        for b in blocks:
            if b[0] == "job":
                if not first_job:
                    out.append("")
                first_job = False
                out.append(b[1])
                if b[2]:
                    out.append(b[2])
            elif b[0] == "bullet":
                out.append("- " + b[1])
            elif b[0] == "skills":
                out.append((b[1] + ": " if b[1] else "") + b[2])
            else:
                out.append(b[1])
    return "\n".join(sanitize(l) for l in out).strip() + "\n"


_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _run(text, bold=False, size=None):
    rpr = ""
    if bold:
        rpr += "<w:b/>"
    if size:
        rpr += '<w:sz w:val="%d"/><w:szCs w:val="%d"/>' % (size, size)
    return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (
        "<w:rPr>%s</w:rPr>" % rpr if rpr else "", xml_escape(sanitize(text, strip=False)))


def _para(runs, style=None, bullet=False, keep_next=False, after=None, before=None):
    ppr = ""
    if style:
        ppr += '<w:pStyle w:val="%s"/>' % style
    if keep_next:
        ppr += "<w:keepNext/>"
    if bullet:
        ppr += '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
    if after is not None or before is not None:
        ppr += "<w:spacing%s%s/>" % (' w:before="%d"' % before if before is not None else "",
                                     ' w:after="%d"' % after if after is not None else "")
    return "<w:p>%s%s</w:p>" % ("<w:pPr>%s</w:pPr>" % ppr if ppr else "", "".join(runs))


_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles %s>
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/><w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-US"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="60" w:line="259" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:spacing w:after="40"/><w:jc w:val="center"/></w:pPr><w:rPr><w:b/><w:sz w:val="40"/><w:szCs w:val="40"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="7F7F7F"/></w:pBdr><w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:b/><w:sz w:val="24"/><w:szCs w:val="24"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="ListBullet"><w:name w:val="List Bullet"/><w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr><w:spacing w:after="30"/><w:ind w:left="360" w:hanging="270"/></w:pPr></w:style>
</w:styles>""" % _NS

_NUMBERING = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering %s><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="\u2022"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="360" w:hanging="270"/></w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:hint="default"/></w:rPr></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>""" % _NS

_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>"""

_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>"""

_DOC_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/></Relationships>"""


def write_docx(S, path):
    body = []
    if S["name"]:
        body.append(_para([_run(S["name"])], style="Title"))
    for h in S["headline"]:
        body.append(_para([_run(h)], after=20))
    if S["contact"]:
        body.append(_para([_run(" | ".join(S["contact"]))], after=60))
    for title, blocks in S["sections"]:
        body.append(_para([_run(title)], style="Heading1"))
        first_job = True
        for b in blocks:
            if b[0] == "job":
                body.append(_para([_run(b[1], bold=True)], keep_next=True, before=0 if first_job else 120, after=0))
                first_job = False
                if b[2]:
                    body.append(_para([_run(b[2])], keep_next=True, after=40))
            elif b[0] == "bullet":
                body.append(_para([_run(b[1])], style="ListBullet", bullet=True))
            elif b[0] == "skills":
                runs = ([_run(b[1] + ": ", bold=True)] if b[1] else []) + [_run(b[2])]
                body.append(_para(runs))
            else:
                body.append(_para([_run(b[1])]))
    sect = ('<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1008" w:right="1080" w:bottom="1008" '
            'w:left="1080" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>')
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document %s><w:body>%s%s</w:body>'
                '</w:document>' % (_NS, "".join(body), sect))
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="http://schemas.'
            'openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/">'
            '<dc:title>%s</dc:title><dc:creator>%s</dc:creator></cp:coreProperties>'
            % (xml_escape((S["name"] or "Resume") + " - Resume"), xml_escape(S["name"] or "")))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CONTENT_TYPES)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", _STYLES)
        z.writestr("word/numbering.xml", _NUMBERING)
        z.writestr("word/_rels/document.xml.rels", _DOC_RELS)
        z.writestr("docProps/core.xml", core)


# ---- PDF writer ---------------------------------------------------------------------------------------
# A plain, text-based, single-column PDF made with no outside libraries. It uses the PDF built-in Helvetica
# fonts (nothing to embed, every reader and every ATS text extractor handles them) and keeps each line as real
# selectable text in reading order. The tables below are the Helvetica / Helvetica-Bold character widths
# (units of 1/1000 em) for Windows-1252 codes 32..255, used to wrap lines.

_HELV = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
    556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667,
    556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556,
    556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722,
    500, 500, 500, 334, 260, 334, 584, 761, 556, 0, 222, 556, 333, 1000, 556, 556, 333, 1000, 667, 333, 1000, 0,
    611, 0, 0, 222, 222, 333, 333, 350, 556, 1000, 333, 1000, 500, 333, 944, 0, 500, 667, 278, 333, 556, 556, 556,
    556, 260, 556, 333, 737, 370, 556, 584, 333, 737, 333, 400, 584, 333, 333, 333, 556, 537, 278, 333, 333, 365,
    556, 834, 834, 834, 611, 667, 667, 667, 667, 667, 667, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278, 722,
    722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611, 556, 556, 556, 556, 556, 556, 889,
    500, 556, 556, 556, 556, 278, 278, 278, 278, 556, 556, 556, 556, 556, 556, 556, 584, 611, 556, 556, 556, 556,
    500, 556, 500
]
_HELV_BOLD = [
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
    556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722,
    611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556,
    611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778,
    556, 556, 500, 389, 280, 389, 584, 761, 556, 0, 278, 556, 500, 1000, 556, 556, 333, 1000, 667, 333, 1000, 0,
    611, 0, 0, 278, 278, 500, 500, 350, 556, 1000, 333, 1000, 556, 333, 944, 0, 500, 667, 278, 333, 556, 556, 556,
    556, 280, 556, 333, 737, 370, 556, 584, 333, 737, 333, 400, 584, 333, 333, 333, 611, 556, 278, 333, 333, 365,
    556, 834, 834, 834, 611, 722, 722, 722, 722, 722, 722, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278, 722,
    722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611, 556, 556, 556, 556, 556, 556, 889,
    556, 556, 556, 556, 556, 278, 278, 278, 278, 611, 611, 611, 611, 611, 611, 611, 584, 611, 611, 611, 611, 611,
    556, 611, 556
]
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
        base = _TRANSLIT.get(ch) or "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
        try:
            out += base.encode("ascii")
        except UnicodeEncodeError:
            out += b"?"
            lossy += 1
    return bytes(out), lossy


def _pdf_width(data, bold, size):
    table = _HELV_BOLD if bold else _HELV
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


def write_pdf(S, path):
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
        objs[pid] = ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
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


# =============================================================================
# 9. Reports
# =============================================================================

class Style:
    def __init__(self, on):
        self.on = on

    def c(self, text, code):
        return "\033[%sm%s\033[0m" % (code, text) if self.on else text

    def score(self, x, text=None):
        text = text if text is not None else "%5.1f" % x
        return self.c(text, "32" if x >= 85 else "33" if x >= 70 else "31")

    def bold(self, t):
        return self.c(t, "1")

    def dim(self, t):
        return self.c(t, "2")


def bar(x, width=20):
    n = int(round(max(0, min(100, x)) / 100 * width))
    return "\u2588" * n + "\u2591" * (width - n)


def extracted_lines(P):
    out = ["Name: %s" % (P.name or "\u2014"), "Email: %s" % (P.email or "\u2014"),
           "Phone: %s" % (P.phone or "\u2014"), "Location: %s" % (P.location or "\u2014"),
           "Links: %s" % (", ".join(P.links) or "\u2014"),
           "Sections: %s" % (", ".join(k for k in SECTION_ORDER_OUT if sections_nonempty(P, k)) or "none")]
    for i, e in enumerate(P.entries, 1):
        out.append("Role %d: %s @ %s  [%s \u2192 %s]  (%d bullets)" % (
            i, e.title or "?", e.company or "?", e.start_tok or "?", e.end_tok or "?", len(e.bullets)))
    out.append("Education lines: %d (degree %d, school %d)" % (
        len(P.edu_lines), P.edu_stats.get("deg", 0), P.edu_stats.get("inst", 0)))
    out.append("Skills parsed: %d" % len(P.skills))
    return out


def ranked_tips(an, limit=None):
    cats = [c for c in sorted(CATEGORIES, key=lambda c: -an.gains[c]) if an.cats[c].tips]
    return cats if limit is None else cats[:limit]


# Old Windows consoles (cmd.exe without Windows Terminal) can't draw block/check glyphs; fall back to ASCII.
_ASCII_TERMINAL = sys.platform == "win32" and not os.environ.get("WT_SESSION")
_ASCII_MAP = {"█": "#", "░": "-", "✓": "+", "✗": "x", "→": "->", "…": "...",
              "—": "-", "•": "*", "★": "*"}


def _term(s):
    if _ASCII_TERMINAL:
        for k, v in _ASCII_MAP.items():
            s = s.replace(k, v)
    return s


def print_terminal(an, imp, an2, files, st, profiles):
    def p(*parts):
        print(*[_term(str(x)) for x in parts])
    p(st.bold("\n=== ATS RESUME ANALYSIS: %s ===" % os.path.basename(an.doc.path)))
    p("Overall ATS score (average of %d simulated systems): %s / 100   grade %s\n" % (
        len(profiles), st.score(an.overall, st.bold("%.1f" % an.overall)), grade(an.overall)))
    p(st.bold("Simulated ATS systems"))
    for name, s in an.profile_scores.items():
        p("  %-58s %s  %s" % (name, st.score(s), st.score(s, bar(s))))
    p(st.bold("\nCategory breakdown"))
    for c in CATEGORIES:
        r = an.cats[c]
        p("  %-26s %s  %s  %s" % (CATEGORY_LABELS[c], st.score(r.score, "%5.1f" % r.score),
                                  st.score(r.score, bar(r.score)), st.dim(r.notes)))
    p(st.bold("\nWhat the parser extracted"))
    for l in extracted_lines(an.parsed):
        p("  " + l)
    cats = ranked_tips(an)
    if cats:
        p(st.bold("\nRewrite suggestions (biggest potential gain first)"))
        n = 0
        for c in cats[:6]:
            p("  %s  %s" % (st.bold(CATEGORY_LABELS[c]), st.dim("(up to +%.1f overall)" % an.gains[c])))
            for t in an.cats[c].tips[:3]:
                n += 1
                p("    %d. %s" % (n, t))
        if len(cats) > 6 or any(len(an.cats[c].tips) > 3 for c in cats):
            p(st.dim("  (full list in the report file)"))
    if an2:
        p(st.bold("\nImproved resume"))
        p("  Overall: %s  \u2192  %s   (%+.1f)" % (st.score(an.overall, "%.1f" % an.overall),
                                                  st.score(an2.overall, st.bold("%.1f" % an2.overall)),
                                                  an2.overall - an.overall))
        for c in CATEGORIES:
            a, b = an.cats[c].score, an2.cats[c].score
            if abs(b - a) >= 0.5 or b < 90:
                p("    %-26s %5.1f \u2192 %s" % (CATEGORY_LABELS[c], a, st.score(b)))
        if imp.todo:
            p(st.bold("\nStill needs YOUR input (the tool will not invent facts)"))
            for t in imp.todo[:8]:
                p("  - %s" % t)
            if len(imp.todo) > 8:
                p(st.dim("  ... %d more in the report" % (len(imp.todo) - 8)))
    if imp and imp.dropped:
        p(st.bold("\nCheck these original lines; they may not have carried into the improved file"))
        for l in imp.dropped[:6]:
            p("  ! " + _short(l, 100))
    p(st.bold("\nFiles written"))
    for f in files:
        p("  " + f)
    p("")


def render_markdown(an, imp, an2, profiles, jd_used):
    L = []
    L.append("# ATS Resume Report: %s\n" % os.path.basename(an.doc.path))
    L.append("**Overall ATS score: %.1f / 100 (grade %s)**" % (an.overall, grade(an.overall)))
    if an2:
        L.append("\n**After rewrite: %.1f / 100 (grade %s), a change of %+.1f**" % (
            an2.overall, grade(an2.overall), an2.overall - an.overall))
    L.append("\n> Scores come from five heuristic ATS models built from publicly documented parser behaviour. "
             "They are not the vendors' real algorithms. Treat them as a strong checklist, not a guarantee.\n")
    L.append("## Simulated ATS systems\n\n| System | Before | After |\n|---|---:|---:|")
    for name in an.profile_scores:
        L.append("| %s | %.1f | %s |" % (name, an.profile_scores[name],
                                        "%.1f" % an2.profile_scores[name] if an2 else "-"))
    L.append("\n## Category breakdown\n\n| Category | Before | After | Findings |\n|---|---:|---:|---|")
    for c in CATEGORIES:
        L.append("| %s | %.1f | %s | %s |" % (CATEGORY_LABELS[c], an.cats[c].score,
                                              "%.1f" % an2.cats[c].score if an2 else "-", an.cats[c].notes))
    L.append("\n## What the parser extracted\n")
    L += ["- " + l for l in extracted_lines(an.parsed)]
    L.append("\n## Suggestions (biggest potential gain first)\n")
    for c in ranked_tips(an):
        L.append("### %s  (up to +%.1f overall)\n" % (CATEGORY_LABELS[c], an.gains[c]))
        L += ["- " + t for t in an.cats[c].tips]
        L.append("")
    if imp:
        L.append("## What the rewrite changed\n")
        L += ["- " + n for n in imp.notes]
        if imp.changes:
            L.append("\n### Bullet rewrites (review each for accuracy)\n\n| Before | After |\n|---|---|")
            for b, a in imp.changes[:60]:
                L.append("| %s | %s |" % (b.replace("|", "\\|"), a.replace("|", "\\|")))
        L.append("\n## Still needs your input\n")
        L.append("The rewrite never invents metrics, employers, degrees or skills. To push the remaining scores "
                 "toward 100 you need to supply real facts:\n")
        L += ["- " + t for t in imp.todo] or ["- Nothing outstanding."]
        if imp.dropped:
            L.append("\n## Content-loss check\n")
            L.append("These original lines have little overlap with the improved file; confirm nothing important "
                     "was lost:\n")
            L += ["- " + l for l in imp.dropped]
    L.append("\n## How scoring works\n")
    L.append("Ten categories are scored 0-100 (contact, headings, experience parse, education parse, skills, bullet "
             "quality, keywords, formatting, length, dates). Each simulated system weights them differently and "
             "the overall score is the plain average of the system scores:\n")
    for name, w in profiles.items():
        L.append("- **%s**: %s" % (name, ", ".join("%s %d" % (c, w.get(c, 0)) for c in CATEGORIES if w.get(c, 0))))
    if not jd_used:
        L.append("\nNo job description was supplied, so the keyword score is a generic estimate. Re-run with "
                 "`--jd job_posting.txt` for real keyword matching.")
    return "\n".join(L) + "\n"


# =============================================================================
# 10. CLI
# =============================================================================

def load_profiles(path):
    if not path:
        return PROFILES
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception as exc:
        raise SystemExit("Could not read profiles file: %s" % exc)
    prof = OrderedDict()
    for name, w in data.items():
        bad = [k for k in w if k not in CATEGORIES]
        if bad:
            raise SystemExit("Unknown categories in profile '%s': %s. Valid: %s" % (name, bad, CATEGORIES))
        prof[name] = {c: float(w.get(c, 0)) for c in CATEGORIES}
    if not prof:
        raise SystemExit("Profiles file is empty.")
    return prof


@dataclass
class Result:
    doc: Doc
    an: Analysis
    profiles: dict
    jd_used: bool = False
    imp: Optional[Improved] = None
    an2: Optional[Analysis] = None
    files: list = field(default_factory=list)
    paths: dict = field(default_factory=dict)        # 'docx' / 'txt' / 'report' / 'json' -> file path


def process(resume_path, out_dir=None, jd_path="", profiles=None, formats=("pdf", "docx", "txt"),
            add_keywords=(), add_summary=True, rewrite=True, interactive=False, want_json=False):
    """Everything the command line and the window share: read, score, rewrite, re-score, write files."""
    profiles = profiles or PROFILES
    doc = read_any(resume_path)
    jd_text = read_any(jd_path).text if jd_path else ""
    an = run_analysis(doc, jd_text, profiles)
    res = Result(doc, an, profiles, bool(jd_text))
    stem = os.path.splitext(os.path.basename(resume_path))[0]
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(resume_path)), "ats_output")
    os.makedirs(out_dir, exist_ok=True)

    if rewrite:
        imp = build_improved(an.parsed, doc, an, add_summary=add_summary, add_keywords=list(add_keywords),
                             interactive=interactive)
        fmts = {f.strip().lower() for f in formats} & {"pdf", "docx", "txt"} or {"pdf", "docx", "txt"}
        redoc = None
        if "pdf" in fmts:                               # the PDF is the main deliverable, so it is listed first
            pdf_path = res.paths["pdf"] = os.path.join(out_dir, stem + "_improved.pdf")
            lossy, n_pages = write_pdf(imp.struct, pdf_path)
            res.files.append(pdf_path)
            if lossy:
                imp.notes.append("%d character(s) can't be shown in the PDF's built-in fonts and were replaced with "
                                 "'?'. The Word (.docx) version keeps them." % lossy)
            # Used only when neither Word nor text was asked for: score the same text that is in the PDF.
            redoc = Doc(pdf_path, ".pdf", clean_text(to_text(imp.struct)), n_pages,
                        {"image_only": False, "columns": False})
        if "docx" in fmts:
            written = res.paths["docx"] = os.path.join(out_dir, stem + "_improved.docx")
            write_docx(imp.struct, written)
            res.files.append(written)
            redoc = read_any(written)                   # score what an ATS gets back from the saved Word file
        if "txt" in fmts:
            txt_path = res.paths["txt"] = os.path.join(out_dir, stem + "_improved.txt")
            with open(txt_path, "w", encoding="utf-8") as fh:
                fh.write(to_text(imp.struct))
            res.files.append(txt_path)
            if "docx" not in fmts and "pdf" not in fmts:
                redoc = read_any(txt_path)
        imp.dropped = dropped_lines(doc.text, to_text(imp.struct), imp.removed)
        res.an2 = run_analysis(redoc, jd_text, profiles)
        res.imp = imp

    md_path = res.paths["report"] = os.path.join(out_dir, stem + "_ats_report.md")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(render_markdown(an, res.imp, res.an2, profiles, bool(jd_text)))
    res.files.append(md_path)
    if want_json:
        jp = res.paths["json"] = os.path.join(out_dir, stem + "_ats_report.json")

        def pack(a):
            return {"overall": round(a.overall, 1), "grade": grade(a.overall),
                    "profiles": {k: round(v, 1) for k, v in a.profile_scores.items()},
                    "categories": {c: {"score": round(a.cats[c].score, 1), "notes": a.cats[c].notes,
                                       "suggestions": a.cats[c].tips} for c in CATEGORIES}}
        with open(jp, "w", encoding="utf-8") as fh:
            json.dump({"input": resume_path, "before": pack(an), "after": pack(res.an2) if res.an2 else None,
                       "todo": res.imp.todo if res.imp else []}, fh, indent=2, ensure_ascii=False)
        res.files.append(jp)
    return res


# =============================================================================
# 11. Desktop window (tkinter ships with Python on Windows - nothing extra to install)
# =============================================================================

def _fatal(msg, title="Resume ATS Checker"):
    """Show an error even when there is no console (double-click / pythonw.exe)."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, str(msg), title, 0x10)      # MB_ICONERROR
            return
        except Exception:
            pass
    print("%s: %s" % (title, msg), file=sys.stderr)


def install_pypdf():
    """pip-install pypdf for the current user. Returns (ok, detail)."""
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        exe = exe[:-len("pythonw.exe")] + "python.exe"
    cmd = [exe, "-m", "pip", "install", "--disable-pip-version-check", "pypdf"]
    if sys.prefix == getattr(sys, "base_prefix", sys.prefix):       # not inside a virtualenv
        cmd.insert(4, "--user")
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=300, **_SUBPROC)
    except Exception as exc:
        return False, str(exc)
    if p.returncode != 0:
        return False, (p.stderr or p.stdout or "pip reported an error.")[-700:]
    try:
        import importlib
        import site
        user_site = site.getusersitepackages()
        if user_site not in sys.path:
            sys.path.append(user_site)
        importlib.invalidate_caches()
    except Exception:
        pass
    return True, ""


def _plain(s):
    """Window text: swap symbols that some Windows fonts lack for words."""
    return s.replace("✓", "yes").replace("✗", "no").replace("→", "->")


class ResumeApp:
    """Upload a resume, see the scores, download the improved file."""

    GOOD, OK, BAD = "#1a7f37", "#9a6700", "#cf222e"

    def __init__(self, root):
        self.root = root
        self.resume_path = ""
        self.jd_path = ""
        self.result = None
        self.skip_all = False
        self.workdir = tempfile.mkdtemp(prefix="resume_ats_")
        win = sys.platform == "win32"

        family = "Segoe UI" if win else tkfont.nametofont("TkDefaultFont").actual("family")
        self.f_body = tkfont.Font(family=family, size=10)
        self.f_bold = tkfont.Font(family=family, size=10, weight="bold")
        self.f_title = tkfont.Font(family=family, size=20, weight="bold")
        self.f_big = tkfont.Font(family=family, size=32, weight="bold")
        self.f_mono = tkfont.nametofont("TkFixedFont").copy()
        if win:
            self.f_mono.configure(family="Consolas", size=10)

        style = ttk.Style(root)
        theme = "vista" if win else "clam"
        if theme in style.theme_names():
            style.theme_use(theme)
        style.configure("TButton", padding=(12, 6), font=self.f_body)
        style.configure("Primary.TButton", padding=(16, 9), font=self.f_bold)
        style.configure("Treeview", rowheight=26, font=self.f_body)
        style.configure("Treeview.Heading", font=self.f_bold)

        root.title("Resume ATS Checker")
        outer = ttk.Frame(root, padding=18)
        outer.pack(fill="both", expand=True)

        ttk.Label(outer, text="Resume ATS Checker", font=self.f_title).pack(anchor="w")
        ttk.Label(outer, font=self.f_body, wraplength=800, justify="left",
                  text="Upload your resume (PDF, Word or text). You'll get a score, suggestions, and an "
                       "improved file to download.").pack(anchor="w", pady=(2, 14))

        row = ttk.Frame(outer)
        row.pack(fill="x")
        self.upload_btn = ttk.Button(row, text="Upload resume...", style="Primary.TButton",
                                     command=self.choose_resume)
        self.upload_btn.pack(side="left")
        self.file_lbl = ttk.Label(row, text="No file chosen yet", font=self.f_body)
        self.file_lbl.pack(side="left", padx=14)

        row2 = ttk.Frame(outer)
        row2.pack(fill="x", pady=(8, 0))
        self.jd_btn = ttk.Button(row2, text="Add a job description (optional)...", command=self.choose_jd)
        self.jd_btn.pack(side="left")
        self.jd_lbl = ttk.Label(row2, text="Used for a real keyword-match score", font=self.f_body)
        self.jd_lbl.pack(side="left", padx=14)
        self.jd_clear = ttk.Button(row2, text="Remove", command=self.clear_jd)
        self.jd_clear.state(["disabled"])
        self.jd_clear.pack(side="left")

        # The button bar is packed to the bottom BEFORE the expanding tabs, so a short window clips the tabs
        # and never the Download button.
        bar = ttk.Frame(outer)
        bar.pack(side="bottom", fill="x")
        self.dl_pdf = ttk.Button(bar, text="Download improved resume (PDF)", style="Primary.TButton",
                                 command=lambda: self.download("pdf"))
        self.dl_pdf.pack(side="left")
        self.dl_docx = ttk.Button(bar, text="Word (.docx)", command=lambda: self.download("docx"))
        self.dl_docx.pack(side="left", padx=(8, 0))
        self.dl_txt = ttk.Button(bar, text="Text (.txt)", command=lambda: self.download("txt"))
        self.dl_txt.pack(side="left", padx=(8, 0))
        self.dl_report = ttk.Button(bar, text="Report (.md)", command=lambda: self.download("report"))
        self.dl_report.pack(side="left", padx=(8, 0))
        self.fill_btn = ttk.Button(bar, text="Add my real numbers...", command=self.fill_gaps)
        self.fill_btn.pack(side="right")
        for b in (self.dl_pdf, self.dl_docx, self.dl_txt, self.dl_report, self.fill_btn):
            b.state(["disabled"])

        self.status = ttk.Label(outer, text="", font=self.f_body, wraplength=800, justify="left")
        self.status.pack(anchor="w", pady=(10, 0))

        cards = ttk.Frame(outer)
        cards.pack(fill="x", pady=(10, 4))
        box1 = ttk.LabelFrame(cards, text=" Your resume ", padding=(22, 2))
        box1.pack(side="left")
        self.before_num = ttk.Label(box1, text="--", font=self.f_big, width=5, anchor="center")
        self.before_num.pack()
        self.before_grade = ttk.Label(box1, text=" ", font=self.f_body)
        self.before_grade.pack()
        ttk.Label(cards, text="  ->  ", font=self.f_big).pack(side="left")
        box2 = ttk.LabelFrame(cards, text=" Improved version ", padding=(22, 2))
        box2.pack(side="left")
        self.after_num = ttk.Label(box2, text="--", font=self.f_big, width=5, anchor="center")
        self.after_num.pack()
        self.after_grade = ttk.Label(box2, text=" ", font=self.f_body)
        self.after_grade.pack()
        self.summary_lbl = ttk.Label(cards, text="", font=self.f_body, wraplength=330, justify="left")
        self.summary_lbl.pack(side="left", padx=20)

        self.nb = ttk.Notebook(outer)
        self.nb.pack(fill="both", expand=True, pady=(8, 10))

        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text="  Scores  ")
        self.tree = ttk.Treeview(tab, columns=("before", "after", "note"), show="tree headings",
                                 selectmode="none")
        self.tree.heading("#0", text="Category")
        self.tree.heading("before", text="Before")
        self.tree.heading("after", text="After")
        self.tree.heading("note", text="What was found")
        self.tree.column("#0", width=270, stretch=False)
        self.tree.column("before", width=70, anchor="center", stretch=False)
        self.tree.column("after", width=70, anchor="center", stretch=False)
        self.tree.column("note", width=400, stretch=True)
        for tag, color in (("good", self.GOOD), ("ok", self.OK), ("bad", self.BAD)):
            self.tree.tag_configure(tag, foreground=color)
        self.tree.tag_configure("group", font=self.f_bold)
        tsb = ttk.Scrollbar(tab, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tsb.set)
        tsb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)

        self.t_tips = self._text_tab("  Suggestions  ", self.f_body)
        self.t_changes = self._text_tab("  Changes & to-do  ", self.f_body)
        self.t_preview = self._text_tab("  Improved resume preview  ", self.f_mono)

        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self.on_error
        root.update_idletasks()
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(940, sw - 60), min(780, sh - 110)          # never taller/wider than a small laptop screen
        root.minsize(min(760, w), min(560, h))
        root.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 3)))

    # ---- small helpers ----------------------------------------------------------------------------

    def _text_tab(self, title, font):
        frame = ttk.Frame(self.nb)
        self.nb.add(frame, text=title)
        txt = tk.Text(frame, wrap="word", font=font, padx=12, pady=8, relief="flat", height=10)
        sb = ttk.Scrollbar(frame, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set, state="disabled")
        txt.tag_configure("h", font=self.f_bold, spacing1=10, spacing3=3)
        sb.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        return txt

    @staticmethod
    def _write(widget, parts):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        for text, tag in parts:
            if tag:
                widget.insert("end", text, tag)
            else:
                widget.insert("end", text)
        widget.configure(state="disabled")
        widget.yview_moveto(0)

    def set_status(self, text):
        self.status.configure(text=text)

    def _busy(self, on, text=""):
        self.root.configure(cursor="watch" if on else "")
        self.set_status(text)
        self.root.update()

    def _band(self, x):
        return "good" if x >= 85 else "ok" if x >= 70 else "bad"

    def _color(self, x):
        return {"good": self.GOOD, "ok": self.OK, "bad": self.BAD}[self._band(x)]

    # ---- choosing files ---------------------------------------------------------------------------

    def choose_resume(self):
        kw: dict = {}
        if self.resume_path:
            kw["initialdir"] = os.path.dirname(self.resume_path)
        path = filedialog.askopenfilename(
            parent=self.root, title="Choose your resume",
            filetypes=[("Resumes", ("*.pdf", "*.docx", "*.txt", "*.md")), ("PDF", "*.pdf"),
                       ("Word", "*.docx"), ("Text", ("*.txt", "*.md")), ("All files", "*.*")], **kw)
        if not path:
            return
        self.resume_path = os.path.normpath(path)
        self.file_lbl.configure(text=os.path.basename(self.resume_path))
        self.analyze()

    def choose_jd(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Choose the job description",
            filetypes=[("Job descriptions", ("*.txt", "*.md", "*.docx", "*.pdf")), ("All files", "*.*")])
        if not path:
            return
        self.jd_path = os.path.normpath(path)
        self.jd_lbl.configure(text=os.path.basename(self.jd_path))
        self.jd_clear.state(["!disabled"])
        if self.resume_path:
            self.analyze()

    def clear_jd(self):
        self.jd_path = ""
        self.jd_lbl.configure(text="Used for a real keyword-match score")
        self.jd_clear.state(["disabled"])
        if self.resume_path:
            self.analyze()

    def fill_gaps(self):
        self.analyze(interactive=True)

    # ---- running the analysis -----------------------------------------------------------------------

    def analyze(self, interactive=False):
        global ASK_HOOK
        if not self.resume_path:
            return
        self.skip_all = False
        self._busy(True, "Re-running with your answers..." if interactive else "Analyzing your resume...")
        old_hook = ASK_HOOK
        ASK_HOOK = self.ask if interactive else None
        res, problem, need_pdf = None, None, False
        try:
            res = process(self.resume_path, out_dir=self.workdir, jd_path=self.jd_path,
                          interactive=interactive)
        except PdfSupportMissing:
            need_pdf = True
        except SystemExit as exc:
            problem = ("Couldn't read that file", str(exc.code))
        except Exception:
            problem = ("Something went wrong", traceback.format_exc()[-1400:])
        finally:
            ASK_HOOK = old_hook
            self._busy(False)
        if need_pdf:
            if self.offer_pdf_install():
                self.analyze(interactive)
            return
        if problem:
            self.set_status(problem[0] + ".")
            messagebox.showerror(problem[0], problem[1], parent=self.root)
            return
        if res is not None:
            self.show(res)

    def offer_pdf_install(self):
        if not messagebox.askyesno(
                "PDF support needed",
                "Reading PDF files needs a small free add-on called 'pypdf'.\n\n"
                "Install it now? (Needs an internet connection and takes a few seconds.)", parent=self.root):
            self.set_status("PDF support isn't installed. Try a Word (.docx) or text file instead.")
            return False
        import threading
        out = {}

        def work():
            out["r"] = install_pypdf()
        th = threading.Thread(target=work, daemon=True)
        th.start()
        self.root.configure(cursor="watch")
        self.set_status("Installing PDF support (this can take a minute)...")
        while th.is_alive():
            self.root.update()
            th.join(0.1)
        self.root.configure(cursor="")
        ok, detail = out.get("r", (False, "The installer did not finish."))
        if ok:
            self.set_status("PDF support installed.")
            return True
        self.set_status("Couldn't install PDF support.")
        messagebox.showerror("Couldn't install PDF support",
                             "%s\n\nYou can install it yourself: open Command Prompt and run\n"
                             "    py -m pip install pypdf" % detail, parent=self.root)
        return False

    # ---- questions (the 'Add my real numbers' flow) ----------------------------------------------------

    def ask(self, prompt):
        if self.skip_all:
            return ""
        text = prompt.replace("(Enter to skip)", "").strip().rstrip(":").strip()
        dlg = tk.Toplevel(self.root)
        dlg.title("A quick question")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        ttk.Label(dlg, text=text, font=self.f_body, wraplength=500, justify="left").pack(
            padx=18, pady=(18, 8), anchor="w")
        var = tk.StringVar()
        entry = ttk.Entry(dlg, textvariable=var, width=64)
        entry.pack(padx=18, pady=4, fill="x")
        ttk.Label(dlg, text="Only enter facts that are true. Leave it blank to skip.",
                  font=self.f_body).pack(padx=18, anchor="w")
        answer = [""]

        def done(value=None):
            answer[0] = var.get() if value is None else value
            dlg.destroy()

        def skip_everything():
            self.skip_all = True
            done("")
        btns = ttk.Frame(dlg)
        btns.pack(padx=18, pady=(12, 16), fill="x")
        ttk.Button(btns, text="Add", style="Primary.TButton", command=done).pack(side="left")
        ttk.Button(btns, text="Skip", command=lambda: done("")).pack(side="left", padx=8)
        ttk.Button(btns, text="Skip all questions", command=skip_everything).pack(side="right")
        dlg.bind("<Return>", lambda e: done())
        dlg.bind("<Escape>", lambda e: done(""))
        dlg.protocol("WM_DELETE_WINDOW", lambda: done(""))
        dlg.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - dlg.winfo_reqwidth()) // 2)
        y = self.root.winfo_rooty() + 120
        dlg.geometry("+%d+%d" % (x, y))
        entry.focus_set()
        dlg.wait_visibility()
        dlg.grab_set()
        self.root.wait_window(dlg)
        return answer[0]

    # ---- showing results --------------------------------------------------------------------------

    def _set_score(self, num, grade_lbl, x):
        num.configure(text="%.1f" % x, foreground=self._color(x))
        grade_lbl.configure(text="Grade %s" % grade(x))

    def show(self, res):
        self.result = res
        an, an2, imp = res.an, res.an2, res.imp
        self._set_score(self.before_num, self.before_grade, an.overall)
        if an2 is not None:
            self._set_score(self.after_num, self.after_grade, an2.overall)
        self.summary_lbl.configure(text="Average of %d simulated ATS systems.\n%s" % (
            len(res.profiles),
            "Keyword score is based on your job description." if res.jd_used else
            "Add a job description for a real keyword-match score."))

        t = self.tree
        t.delete(*t.get_children())

        def add(label, before, after, note="", tag=""):
            ref = after if after is not None else before
            shown = tag or (self._band(ref) if ref is not None else "")
            t.insert("", "end", text=label, tags=(shown,) if shown else (), values=(
                "%.1f" % before if before is not None else "",
                "%.1f" % after if after is not None else "", _plain(note)))
        add("Simulated ATS systems", None, None, tag="group")
        for name, score in an.profile_scores.items():
            add("   " + name, score, an2.profile_scores[name] if an2 else None)
        add("Categories", None, None, tag="group")
        for c in CATEGORIES:
            add("   " + CATEGORY_LABELS[c], an.cats[c].score, an2.cats[c].score if an2 else None,
                an.cats[c].notes)

        parts = []
        cats = ranked_tips(an)
        if not cats:
            parts.append(("Nothing major to fix. Your resume already reads well to an ATS.\n", ""))
        for c in cats:
            parts.append(("%s   (up to +%.1f points overall)\n" % (CATEGORY_LABELS[c], an.gains[c]), "h"))
            parts += [("  •  %s\n" % tip, "") for tip in an.cats[c].tips]
        self._write(self.t_tips, parts)

        parts = [("What an ATS reads from your resume\n", "h")]
        parts += [("  •  %s\n" % _plain(line), "") for line in extracted_lines(an.parsed)]
        if imp is not None:
            parts.append(("\nWhat the rewrite changed\n", "h"))
            parts += [("  •  %s\n" % n, "") for n in imp.notes]
            if imp.changes:
                parts.append(("\nBullets that were reworded (check each is still accurate)\n", "h"))
                for before, after in imp.changes[:40]:
                    parts.append(("  Before:  %s\n  After:   %s\n\n" % (before, after), ""))
            parts.append(("\nStill needs YOUR input (the tool never invents facts)\n", "h"))
            parts += [("  •  %s\n" % item, "") for item in (imp.todo or ["Nothing outstanding."])]
            if imp.dropped:
                parts.append(("\nPlease check: these original lines may not have carried over\n", "h"))
                parts += [("  !  %s\n" % line, "") for line in imp.dropped]
        self._write(self.t_changes, parts)

        self._write(self.t_preview, [(to_text(imp.struct) if imp is not None else "", "")])

        for key, btn in (("pdf", self.dl_pdf), ("docx", self.dl_docx), ("txt", self.dl_txt),
                         ("report", self.dl_report)):
            btn.state(["!disabled"] if key in res.paths else ["disabled"])
        self.fill_btn.state(["!disabled"] if imp is not None else ["disabled"])
        if res.doc.flags.get("image_only"):
            self.set_status("Warning: this PDF has no selectable text, so an ATS would see an empty resume.")
        else:
            self.set_status("Done. Download the improved PDF below. If you want to fill in the items on the "
                            "'Changes & to-do' tab first, use the Word (.docx) version, which you can edit.")

    # ---- downloading ---------------------------------------------------------------------------------

    def download(self, kind):
        res = self.result
        src = res.paths.get(kind) if res else None
        if not src or not os.path.exists(src):
            messagebox.showinfo("Nothing to download", "Upload a resume first.", parent=self.root)
            return
        ext = os.path.splitext(src)[1]
        types = {".pdf": [("PDF document", "*.pdf")], ".docx": [("Word document", "*.docx")],
                 ".txt": [("Text file", "*.txt")], ".md": [("Markdown", "*.md")]}
        kw: dict = {}
        if self.resume_path:
            kw["initialdir"] = os.path.dirname(self.resume_path)
        dest = filedialog.asksaveasfilename(
            parent=self.root, title="Save as", defaultextension=ext, initialfile=os.path.basename(src),
            filetypes=types.get(ext, [("All files", "*.*")]), **kw)
        if not dest:
            return
        try:
            shutil.copyfile(src, dest)
        except OSError as exc:
            messagebox.showerror("Couldn't save the file",
                                 "%s\n\nIf the file is open in Word, close it and try again." % exc,
                                 parent=self.root)
            return
        self.set_status("Saved: %s" % os.path.normpath(dest))

    # ---- housekeeping ---------------------------------------------------------------------------------

    def on_error(self, exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))[-1500:]
        try:
            messagebox.showerror("Something went wrong", text, parent=self.root)
        except Exception:
            _fatal(text)

    def close(self):
        shutil.rmtree(self.workdir, ignore_errors=True)
        self.root.destroy()


def run_gui():
    if tk is None:
        _fatal("This program needs Python's built-in 'tkinter' module, which wasn't found.\n\n"
               "Reinstall Python from python.org and keep the 'tcl/tk and IDLE' option ticked.")
        return 1
    if sys.platform == "win32":                      # crisp text on high-DPI screens
        try:
            import ctypes
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        _fatal("Couldn't open a window: %s" % exc)
        return 1
    ResumeApp(root)
    root.mainloop()
    return 0


def launch_gui():
    """Open the window. On Windows, hand off to pythonw.exe so no black console window stays behind."""
    if sys.platform == "win32" and os.path.basename(sys.executable).lower() == "python.exe":
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if os.path.exists(pyw):
            try:
                subprocess.Popen([pyw, os.path.abspath(__file__), "--gui", "--no-relaunch"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, close_fds=True,
                                 creationflags=0x00000008 | 0x00000200)  # DETACHED_PROCESS | NEW_PROCESS_GROUP
                return 0
            except OSError:
                pass
    return run_gui()


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="resume_ats",
        description="Parse a resume like an ATS, score it, suggest fixes and write an improved version. "
                    "Run it with no arguments (or double-click it) to open the point-and-click window.")
    ap.add_argument("resume", nargs="?", help="resume file (.pdf, .docx, .txt, .md); omit to open the window")
    ap.add_argument("--gui", action="store_true", help="open the point-and-click window")
    ap.add_argument("--no-relaunch", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--jd", metavar="FILE", help="job description file (txt/md/docx/pdf) for real keyword matching")
    ap.add_argument("-o", "--out-dir", help="output folder (default: <resume folder>/ats_output)")
    ap.add_argument("--formats", default="pdf,docx,txt",
                    help="improved-resume formats to write: pdf,docx,txt (default: all three)")
    ap.add_argument("--add-keywords", default="", metavar="LIST",
                    help="comma-separated skills YOU actually have to add to the Skills section")
    ap.add_argument("--no-summary", action="store_true", help="don't auto-generate a Professional Summary")
    ap.add_argument("--no-rewrite", action="store_true", help="score only; skip the improved file")
    ap.add_argument("-i", "--interactive", action="store_true",
                    help="ask for the real numbers/LinkedIn/graduation years the tool can't invent, "
                         "and weave your answers into the improved file")
    ap.add_argument("--json", action="store_true", help="also write a machine-readable JSON report")
    ap.add_argument("--profiles-file", metavar="JSON",
                    help='JSON of custom ATS profiles: {"My ATS": {"keywords": 40, "formatting": 20, ...}} '
                         "(categories: " + ", ".join(CATEGORIES) + ")")
    ap.add_argument("--no-color", action="store_true")
    ap.add_argument("--version", action="version", version="resume_ats " + __version__)
    args = ap.parse_args(argv)

    if args.gui or not args.resume:
        return run_gui() if args.no_relaunch else launch_gui()

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")      # type: ignore[union-attr]
    except Exception:
        pass
    if os.name == "nt":
        os.system("")                                                    # enable ANSI colours in the console
    st = Style(bool(sys.stdout) and sys.stdout.isatty() and not args.no_color and not os.environ.get("NO_COLOR"))

    profiles = load_profiles(args.profiles_file)
    interactive = args.interactive
    if interactive and not sys.stdin.isatty():
        print("Note: --interactive needs a terminal; ignoring it.", file=sys.stderr)
        interactive = False
    if interactive and not args.no_rewrite:
        print("\nInteractive mode: answer with REAL facts only, or press Enter to skip any prompt.")
    res = process(args.resume, out_dir=args.out_dir, jd_path=args.jd or "", profiles=profiles,
                  formats=args.formats.split(","), add_keywords=[k for k in args.add_keywords.split(",") if k.strip()],
                  add_summary=not args.no_summary, rewrite=not args.no_rewrite, interactive=interactive,
                  want_json=args.json)
    if res.doc.flags.get("image_only"):
        print("Warning: this PDF has no selectable text. An ATS would see an empty resume.", file=sys.stderr)
    print_terminal(res.an, res.imp, res.an2, res.files, st, profiles)
    return 0


if __name__ == "__main__":
    sys.exit(main())
