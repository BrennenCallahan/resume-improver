# resume-improver
checks against 5 AI ATS systems and improves the resume you upload to it. Gives detailed reasoning and grade of the resume you upload as well as changes. Does not make stuff up or invent facts.

Python standard library only (PDF *input* needs the optional `pypdf`). It scores your resume against five simulated
ATS styles, suggests rewrites, and exports an improved PDF (plus Word and plain text).

## Windows quick start

1. Install Python 3.9+ from [python.org](https://www.python.org/downloads/) (keep the **tcl/tk and IDLE** option ticked).
2. Download or clone this folder and **double-click `resume_checker.py`**. A window opens (no console, nothing to install).
3. Click **Upload resume...** and pick a `.pdf`, `.docx`, `.txt` or `.md` file from the normal Windows file picker.
4. Read the scores and suggestions, then click **Download improved resume (PDF)**. Word, text and a full report are
   one click away too.

Opening a PDF needs the free `pypdf` add-on; the window offers to install it the first time. If double-clicking opens an
editor instead, right-click the file, choose **Open with**, then **Python**.

## Command line

```
python resume_checker.py resume.pdf                      # straight from the folder, nothing to install
python -m resume_ats resume.docx --jd job_posting.txt -o out
resume-ats resume.txt --add-keywords "SQL, Tableau" --formats pdf
resume-ats -i resume.docx          # asks for the real numbers/LinkedIn/graduation year it can't invent
resume-ats                         # no arguments: opens the window
```

`resume-ats` and `resume-ats-gui` exist after `pip install .` (or `pip install ".[pdf]"` to include PDF reading).

Output folder (default `<resume folder>/ats_output`): `<name>_improved.pdf`, `.docx`, `.txt`, and `<name>_ats_report.md`.
`--formats pdf,docx,txt` chooses which improved files to write; `--json` adds a machine-readable report;
`--profiles-file` swaps in your own ATS weightings (see [docs/SCORING.md](docs/SCORING.md)).

## Web version

`web/` holds a Streamlit page and a Dockerfile, so the same checker can run as a website: visitors upload a resume,
read the scores and suggestions in the browser, and download the improved PDF, Word and text files.

```
pip install ".[web]"
cd web && streamlit run app.py          # http://localhost:8501
```

The upload checks (file type, size, zip-bomb guard, concurrency cap) live in a framework-free service layer that is
tested without Streamlit. Hosting steps and a pre-launch checklist (HTTPS, rate limiting, a privacy notice) are in
[web/README.md](web/README.md). The page and the Docker image have not been run on a real host yet; see that file's
notes.

## What it does

- Extracts text from `.pdf` / `.docx` / `.txt` / `.md` and flags layout problems (columns, tables, text boxes, images,
  header/footer contact details, odd symbols).
- Parses contact info, sections, jobs, education and skills the way an ATS would.
- Scores 10 categories from 0 to 100, then averages five simulated ATS styles (strict legacy parser, structured-field
  parser, lenient modern parser, keyword matcher, LLM screener) into one overall score.
- Suggests fixes, biggest potential gain first. Give it a job description (`--jd`) for a real keyword-match score.
- Writes an improved resume and scores it again by reading the saved file back.

## Project layout

```
resume_checker.py        double-click launcher (adds src/ to the path, opens the window or runs the CLI)
src/resume_ats/
  cli.py  __main__.py    command line (python -m resume_ats)
  pipeline.py            read -> score -> rewrite -> export -> re-score, shared by the CLI and the window
  models.py  profiles.py data classes; the 10 categories and 5 ATS weightings
  readers/               .txt/.md, .docx (zip + XML), .pdf (poppler or pypdf, two-column repair)
  parsing/               lines -> sections -> contact, jobs, bullets, education, skills
  scoring/               the 10 category scorers, keyword matching, and the engine that averages the profiles
  rewrite/               the improved resume, plus the questions it may ask (a small Asker interface)
  export/                pure-stdlib PDF, Word and text writers
  report/                terminal and Markdown reports
  gui/                   tkinter window, Windows launch helpers, one-click pypdf install
  web/                   upload checks and analysis for the website (service.py), Streamlit page (ui.py)
web/                     deploy files: app.py entry script, Dockerfile, requirements.txt, Streamlit config, README
tests/                   pytest suite (fixtures, regression scores, readers, writers, CLI, window, platform, web)
docs/                    ARCHITECTURE.md, SCORING.md
```

## Development

```
pip install -e ".[dev]"
pytest                   # needs no display or Streamlit: the window and the web page use stand-ins for tkinter / st
ruff check .
mypy
```

`tests/fixtures/expected_scores.json` holds the scores the original single-file version produced for the sample
resumes; `tests/test_regression.py` fails if a change moves any of them. See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for how the pieces fit and how to add a category, profile or file format.

## Honest limits

- Vendors don't publish their algorithms, and this project did not use any vendor data or documentation. The five
  profiles are heuristic models written from general knowledge of how ATS parsers behave. The category checks and the
  weights are judgment calls, not the real Workday, Taleo or Greenhouse logic. Treat the scores as a checklist for
  common parsing and screening problems, not a prediction of what any employer's system will do. Details:
  [docs/SCORING.md](docs/SCORING.md).
- The rewrite never invents facts (no made-up metrics, employers, skills or degrees). Anything it can't know is listed
  under "Still needs your input".
- The PDF uses built-in fonts, so characters outside Western European text are replaced; the Word version keeps them.
- Scanned (image-only) PDFs have no text to read. Export a text-based PDF or `.docx` instead.
- Developed and tested on Linux. The Windows launch logic is covered by tests that simulate Windows, and the
  workflow in `.github/workflows/ci.yml` runs the suite on Windows and macOS, but treat a first run on your own machine
  as the real test.

Requires Python 3.9+. PDF input needs `pip install pypdf` or poppler's `pdftotext` on your PATH.
