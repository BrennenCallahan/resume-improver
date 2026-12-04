"""Build the improved resume structure from the parsed resume. Never invents facts."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any, Optional

from ..language.dates import DATE_RE, date_style, fmt_date, ord_of
from ..language.patterns import DEGREE_CS_RE, DEGREE_RE, INSTITUTION_RE
from ..language.phrasing import clean_summary, fix_bullet, sentences
from ..language.verbs import has_metric
from ..language.vocab import CANON_TITLE, SECTION_ORDER_OUT, find_lexicon_terms
from ..models import Analysis, Doc, Improved, Parsed
from ..parsing.resume import sections_nonempty
from ..textutil import shorten
from .education import normalize_edu_line
from .facts import normalize_phone, years_of_experience
from .interactive import Asker, add_metric
from .skills import mine_skills


def build_improved(P: Parsed, doc: Doc, jd_analysis: Analysis, add_summary: bool = True,
                   add_keywords: Optional[Sequence[str]] = None, asker: Optional[Asker] = None) -> Improved:
    """Build the improved resume structure, notes and to-do list from a parsed resume."""
    S: dict[str, Any] = {"name": "", "headline": [], "contact": [], "sections": []}
    imp = Improved(S)
    notes, changes, todo = imp.notes, imp.changes, imp.todo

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
    contact += list(P.links[:3])
    S["contact"] = contact
    if asker and not any("linkedin" in u.lower() for u in P.links):
        v = asker.ask("LinkedIn URL").strip()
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

    sec: dict[str, list[tuple[Any, ...]]] = {}
    exp_current_title = ""

    # --- experience
    exp_blocks: list[tuple[Any, ...]] = []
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
                                "tenure)." % shorten(l1, 40))
            exp_blocks.append(("job", l1, l2))
            bl = list(e.bullets)
            if e.paragraphs:
                for p in e.paragraphs:
                    bl += sentences(p)
                notes.append("Converted paragraph text under '%s' into bullet points." % shorten(l1, 40))
            for b in bl:
                nb, ch = fix_bullet(b, False)   # past tense throughout keeps every role consistent
                nb0 = nb
                if asker and not has_metric(nb):
                    nb = add_metric(nb, asker.ask_metric(nb, l1))
                if ch or nb != nb0:
                    changes.append((b, nb))
                exp_blocks.append(("bullet", nb))
                if not has_metric(nb):
                    todo.append("Add a measurable result to: \"%s\" (%s)" % (shorten(nb, 80), shorten(l1, 30)))
                if len(nb.split()) > 30:
                    todo.append("Tighten this %d-word bullet: \"%s\"" % (len(nb.split()), shorten(nb, 80)))
            if e.uncertain:
                todo.append("Double-check the job title vs. company on the entry '%s'; the parser guessed."
                            % shorten(l1, 40))
        exp_current_title = next((e.title for e in order if e.title), "")
    elif sections_nonempty(P, "experience"):
        exp_blocks = clean_blocks(P.sections["experience"])
        notes.append("Experience entries could not be structured; kept your original lines under a standard heading.")
        todo.append("Format each job as: Title / Company, City, ST | Mon YYYY - Mon YYYY, then bullets.")
    else:
        todo.append("No work experience found. Add a Work Experience section "
                    "(or Projects/Internships if early-career).")
    if exp_blocks:
        sec["experience"] = exp_blocks

    # --- skills
    skills_blocks: list[tuple[Any, ...]] = []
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
            imp.skills_added.append(s)
            lower.add(s.lower())
    if imp.skills_added:
        notes.append("Added the skills you passed via --add-keywords: %s." % ", ".join(imp.skills_added))
    mined = mine_skills(P, skills)[:10]
    if mined:
        skills += mined
        notes.append("Added %d skill(s) that already appear in your experience but were missing from your "
                     "Skills list: %s." % (len(mined), ", ".join(mined)))
    extra_added = imp.skills_added + mined
    labeled = [k for k in P.skill_groups if k]
    if P.skills and labeled and len(labeled) == len(P.skill_groups):
        for lab, items in P.skill_groups.items():
            skills_blocks.append(("skills", lab, ", ".join(items)))
        if extra_added:
            skills_blocks.append(("skills", "Additional", ", ".join(extra_added)))
    elif skills:
        skills_blocks.append(("skills", "", ", ".join(skills)))
    if skills_blocks:
        sec["skills"] = skills_blocks
    if len(skills) < 12:
        todo.append("Your Skills list has %d items; add more real tools/skills (12-25 is a healthy range)."
                    % len(skills))

    # --- summary
    summary_text = P.summary or P.implicit_summary
    if summary_text:
        summary_text, removed_filler = clean_summary(summary_text)
        imp.removed += removed_filler
        if removed_filler:
            notes.append("Removed %d filler sentence(s) from your summary (e.g. \"%s\"); ATS and LLM screeners "
                         "ignore clichés like 'team player'." % (len(removed_filler), shorten(removed_filler[0], 70)))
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
            if asker and (DEGREE_RE.search(nt) or DEGREE_CS_RE.search(nt) or INSTITUTION_RE.search(nt)) \
                    and not DATE_RE.search(nt):
                y = asker.ask("Graduation year for '%s'" % shorten(nt, 60)).strip()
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
        notes.append("Rewrote %d bullet(s) to open with strong action verbs / remove first-person and weak phrasing."
                     % len(changes))
    notes.append("Normalized dates to 'Mon YYYY - Mon YYYY', removed trailing periods from bullets, and used "
                 "standard section headings.")
    return imp


def clean_blocks(lines):
    """Convert raw section lines into ('bullet'|'para', text) blocks."""
    out = []
    for k, t in lines:
        if k == "bullet":
            out.append(("bullet", t.rstrip(" .;") if len(t.split()) > 3 else t))
        elif k == "text":
            out.append(("para", t))
    return out
