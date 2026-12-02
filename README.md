# resume-improver
checks against 5 AI ATS systems and improves the resume you upload to it. Gives detailed reasoning and grade of the resume you upload as well as changes. Does not make stuff up or invent facts.

One file (`resume_ats.py`), Python standard library only. It scores your resume against five simulated ATS styles, suggests rewrites, and exports an improved PDF (plus Word and plain text).

## Windows quick start

1. Install Python 3 from [python.org](https://www.python.org/downloads/) (keep the **tcl/tk and IDLE** option ticked).
2. **Double-click `resume_ats.py`.** A window opens (no console).
3. Click **Upload resume...** and pick a `.pdf`, `.docx`, `.txt` or `.md` file from the normal Windows file picker.
4. Read the scores and suggestions, then click **Download improved resume (PDF)**. Word, text and a full report are
   one click away too.

Opening a PDF needs the free `pypdf` add-on; the window offers to install it the first time. If double-clicking opens an
editor instead, right-click the file, choose **Open with**, then **Python**.

## Command line

```
python resume_ats.py resume.pdf
python resume_ats.py resume.docx --jd job_posting.txt -o out
python resume_ats.py resume.txt --add-keywords "SQL, Tableau" --formats pdf
python resume_ats.py -i resume.docx        # asks for the real numbers/LinkedIn/graduation year it can't invent
python resume_ats.py                       # no arguments: opens the window
```

Output folder (default `<resume folder>/ats_output`): `<name>_improved.pdf`, `.docx`, `.txt`, and `<name>_ats_report.md`.
`--formats pdf,docx,txt` chooses which improved files to write.

## What it does

- Extracts text from `.pdf` / `.docx` / `.txt` / `.md` and flags layout problems (columns, tables, text boxes, images,
  header/footer contact details, odd symbols).
- Parses contact info, sections, jobs, education and skills the way an ATS would.
- Scores 10 categories from 0 to 100, then averages five simulated ATS styles (strict legacy parser, structured-field
  parser, lenient modern parser, keyword matcher, LLM screener) into one overall score.
- Suggests fixes, biggest potential gain first. Give it a job description (`--jd`) for a real keyword-match score.
- Writes an improved resume and scores it again by reading the saved file back.

## Honest limits

- Vendors don't publish their algorithms. The five profiles are heuristic models built from public ATS behaviour and
  common screening criteria, not the real Workday, Taleo or Greenhouse code. Treat the scores as a strong checklist,
  not a guarantee.
- The rewrite never invents facts (no made-up metrics, employers, skills or degrees). Anything it can't know is listed
  under "Still needs your input".
- The PDF uses built-in fonts, so characters outside Western European text are replaced; the Word version keeps them.
- Scanned (image-only) PDFs have no text to read. Export a text-based PDF or `.docx` instead.

Requires Python 3.8+. PDF input needs `pip install pypdf` or poppler's `pdftotext` on your PATH.
