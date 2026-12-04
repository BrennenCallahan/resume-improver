"""Regular expressions for contact details, job titles, degrees, bullets and headings."""

from __future__ import annotations

import re

from .vocab import ALIAS_MAP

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
    """Normalize a line for section-heading lookup."""
    t = line.lower().replace("&", " and ")
    t = re.sub(r"[^a-z' ]", " ", t).replace("'", "")
    return re.sub(r"\s+", " ", t).strip()


def is_heading(line):
    """True if the line is a standard section heading."""
    s = line.strip()
    return len(s) <= 60 and heading_key(s) in ALIAS_MAP
