"""The ten 0-100 category scorers (contact, headings, jobs, education, skills, bullets, formatting, length, dates)."""

from __future__ import annotations

import math
import re
from collections import Counter

from ..language.dates import date_style, ord_of
from ..language.patterns import STANDARD_BULLETS
from ..language.phrasing import fix_bullet
from ..language.verbs import CLICHES, WEAK_RE, has_metric, is_action_word
from ..language.vocab import SECTION_ORDER_OUT, term_regex
from ..models import CatResult
from ..textutil import risky_glyphs, shorten, tick


def score_contact(P, doc):
    """Name, email, phone, location and LinkedIn present in the body (not only the header)."""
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
        tick(P.name), tick(P.email), tick(P.phone), tick(P.location), tick(li))
    return CatResult(min(100, pts), notes, tips)


def score_sections(P):
    """Standard section headings present; creative headings penalized."""
    secs, tips = P.sections, []
    pts: float = 0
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
    """Jobs parsed with title, company and dates; bullets present; reverse-chronological order."""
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
                i, shorten(e.title or e.company or " ".join(e.header_raw) or "unlabeled", 40), ", ".join(missing)))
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
    """Degree, school and graduation year present for each education entry."""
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
        n, "y" if n == 1 else "ies", tick(deg >= 1), tick(inst >= 1), tick(yr >= 1)), tips)


def score_skills(P):
    """Skills listed, short, and backed by evidence in the job bullets."""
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
        backed = sum(1 for s in P.skills if term_regex(s.lower()).search(exp_text)) / n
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
    """Word count, action verb, weak opener and metric flags for one bullet."""
    words = b.split()
    first = words[0].strip(",.;:") if words else ""
    return {"words": len(words), "action": is_action_word(first), "weak": bool(WEAK_RE.match(b)),
            "metric": has_metric(b), "first": first.lower()}


def score_bullets(P):
    """Action verbs, quantified results, length, weak phrasing and variety across all bullets."""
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
        ex = "; ".join("'%s' \u2192 '%s'" % (shorten(b, 45), shorten(fix_bullet(b, False)[0], 45)) for b in weak[:2])
        tips.append("%d of %d bullets don't open with a strong action verb (or use 'responsible for', 'helped', "
                    "'I/we'). Example rewrites: %s" % (len(weak), n, ex))
    nometric = [b for b, i in zip(bl, infos) if not i["metric"]]
    if metr < 0.5:
        tips.append("Only %d%% of bullets contain a number. Aim for at least half: add %%, $, time saved, team size "
                    "or volume. e.g. '%s'" % (round(metr * 100), shorten(nometric[0], 70)))
    longb = [b for b, i in zip(bl, infos) if i["words"] > 30]
    shortb = [b for b, i in zip(bl, infos) if i["words"] < 8]
    if longb:
        tips.append("%d bullet(s) run over 30 words; split or tighten them, e.g. '%s'"
                    % (len(longb), shorten(longb[0], 70)))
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


def score_formatting(P, doc):
    """File-safety problems: tables, text boxes, images, columns, odd symbols, garbled text."""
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
        tips.append("Use standard round bullets (\u2022); decorative bullet glyphs (%s) can turn into junk "
                    "characters." % " ".join(fancy[:4]))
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
    """Word count, page count and bullets per role."""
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
    return CatResult(50 * ws + 25 * ps + 25 * bs,
                     "%d words, ~%d page(s), %.1f bullets/role" % (words, pages, avg), tips)


def date_gaps(entries):
    """Gaps longer than six months between consecutive jobs."""
    ds = [e for e in entries if e.start and e.end]
    ds.sort(key=lambda e: ord_of(e.start))
    gaps = []
    for a, b in zip(ds, ds[1:]):
        g = ord_of(b.start) - ord_of(a.end, True)
        if g > 6:
            gaps.append((a, b, g))
    return gaps


def score_dates(P):
    """Date format consistency, month precision, gaps and open-ended ranges."""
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
                    "explanation (career break, freelance, study)." % (g, shorten(a.title or a.company, 30),
                                                                      shorten(b.title or b.company, 30)))
    pts = 40 * consistency + 30 * precision + 20 * gap_s + 10 * closed
    return CatResult(pts, "%d dates, %d%% one consistent format, %d gap(s) >6mo" % (
        len(toks), round(consistency * 100), len(gaps)), tips)
