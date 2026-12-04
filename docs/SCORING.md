# How the scoring works (and where it comes from)

## Provenance, plainly

The scoring rules in this project are **heuristics written by the author** (with Claude's help) from general knowledge
of how applicant-tracking systems tend to behave: they extract text, look for standard section headings, parse job
titles and dates, and match keywords. **No vendor documentation, API, source code or training data was consulted**, and
no external source is cited for the thresholds (for example "12-25 skills", "450-800 words", "at least half the
bullets contain a number"). Those numbers are reasonable rules of thumb, not measurements.

The five "systems" are five different *weightings* of the same ten checks, named after the kind of ATS each is meant to
resemble. They are not reimplementations of Taleo, iCIMS, Workday, SuccessFactors, Greenhouse, Lever, Ashby, Jobscan,
SmartRecruiters or any LLM ranker.

Use the output as a checklist of common problems. A high score does not mean a particular employer's system will rank
you highly, and a low one does not mean you will be rejected.

## Pipeline

1. `readers` turns the file into text plus layout flags (tables, text boxes, images, columns, header/footer text).
2. `parsing` finds the sections, contact details, jobs, bullets, education and skills.
3. `scoring.categories` / `scoring.keywords` score ten categories from 0 to 100, each with notes and tips.
4. `scoring.engine` combines them with each profile's weights, then **averages the five profile scores** (a plain mean)
   for the overall score. Letter grades: A 90+, B 80+, C 70+, D 60+, otherwise F.
5. "Potential gain" per category = `(100 - score) x average weight`, which is how the suggestions are ranked.

## The ten categories

| Category | What it checks |
|---|---|
| Contact info | Name alone on the first line, email, phone, location and LinkedIn present in the body (not only in a header) |
| Section headings | Standard headings (Work Experience, Education, Skills, Summary) present; creative headings penalised |
| Work experience parse | Each job has title, company and dates; bullets present; reverse-chronological order |
| Education parse | Degree, institution and graduation year for each entry |
| Skills section | Enough short skill items, backed by evidence in the job bullets |
| Bullet quality / impact | Strong action verbs, numbers in results, sensible length, no weak phrasing or repeated openers |
| Keywords | With `--jd`: weighted match against the job description. Without it: a generic estimate of recognisable skill terms |
| Formatting / file safety | Tables, text boxes, images, columns, header/footer content, emoji and odd symbols, garbled text, ALL CAPS |
| Length & density | Word count, page count, bullets per role |
| Dates | One consistent format, month precision, gaps over six months, open-ended ranges |

## The five weightings

Weights in each column sum to 100.

| Category | Legacy strict | Structured-field | Modern lenient | Keyword matcher | LLM screener |
|---|---:|---:|---:|---:|---:|
| Contact info | 15 | 12 | 15 | 8 | 5 |
| Section headings | 15 | 12 | 8 | 10 | 7 |
| Work experience parse | 15 | 20 | 20 | 10 | 15 |
| Education parse | 8 | 12 | 8 | 6 | 5 |
| Skills section | 7 | 6 | 12 | 18 | 10 |
| Bullet quality / impact | 3 | 4 | 10 | 6 | 30 |
| Keywords | 7 | 6 | 10 | 30 | 15 |
| Formatting / file safety | 18 | 10 | 7 | 6 | 3 |
| Length & density | 2 | 3 | 5 | 2 | 7 |
| Dates | 10 | 15 | 5 | 4 | 3 |

The intent behind each column: a strict legacy parser cares most about clean formatting and contact/section
structure; a structured-field parser about experience and dates; a lenient modern parser about experience and skills; a
keyword matcher about keywords and skills; an LLM screener about bullet quality and content.

## Using your own weightings

Pass `--profiles-file my_profiles.json` (any categories you leave out get weight 0; weights are normalised per profile):

```json
{
  "My ATS": {"keywords": 40, "formatting": 20, "experience": 20, "dates": 10, "contact": 10},
  "Content first": {"bullets": 50, "experience": 30, "skills": 20}
}
```

Valid category names: `contact, sections, experience, education, skills, bullets, keywords, formatting, length, dates`.

## What the rewrite will and won't do

It fixes structure and wording that are safe to fix: standard headings, one date format, round bullets, action-verb
openers, first-person and filler removal, a one-column layout, spelled-out degrees, and a summary assembled only from your
own titles, dates, employers and skills. It never invents metrics, employers, skills or degrees. Anything that needs a
real fact from you is listed as "Still needs your input", or asked interactively with `-i` / **Add my real numbers**.
