# Architecture

`resume_ats` is a small layered package with no third-party runtime dependencies. Each layer imports only from the
layers above it in this list, so there are no import cycles.

```
language      vocabulary and regular expressions (action verbs, section names, dates, bullet glyphs, phrase fixes)
textutil      small string helpers
models        data classes passed between stages
profiles      the 10 categories and the 5 ATS weightings
readers       file -> Doc (text + layout flags)
parsing       Doc -> Parsed (sections, contact, jobs, bullets, education, skills)
scoring       Parsed -> Analysis (category scores, profile scores, overall)
rewrite       Parsed + Analysis -> Improved (struct, notes, changes, to-do)
export        struct -> .pdf / .docx / .txt
report        Analysis/Improved -> terminal and Markdown reports
pipeline      process(): the whole run, shared by the CLI and the window
cli, gui, web user interfaces
```

`web` is the only layer that uses an optional third-party dependency (Streamlit), and the package never imports it:
`web/app.py` imports Streamlit and passes it to `ui.render(st)`, so the CLI, the window and the tests run without it.

## Data flow

```
resume file --read_any--> Doc --parse_resume--> Parsed --run_analysis--> Analysis (before)
                                                   |
                                                   +--build_improved--> Improved.struct
                                                                            |
                              write_pdf / write_docx / to_text <------------+
                                                                            |
              read_any(saved file) --run_analysis--> Analysis (after)  <----+
```

The "after" score is computed from the file that was actually written (the Word file when it exists), so it reflects
what an ATS would get back, not the in-memory structure.

## Design decisions

- **Standard library only.** PDF and Word output are written by hand (`export/pdf.py`, `export/docx.py`), so there is
  nothing to install. `pypdf` is optional and only used to read PDFs when poppler's `pdftotext` is missing.
- **The improved resume is a plain structure** (`name`, `headline`, `contact`, `sections` of `para` / `bullet` / `job` /
  `skills` blocks). Every exporter renders that one structure, which keeps the formats consistent.
- **Questions go through an interface, not a global.** The rewrite asks for facts it cannot invent (LinkedIn URL,
  results for a bullet, graduation year) through an `Asker` (`rewrite/interactive.py`). The command line passes a
  `ConsoleAsker`; the window passes itself. Without an asker, nothing is asked.
- **Platform differences live in `compat.py`** (`IS_WINDOWS`, subprocess flags) and `gui/launcher.py`. Tests patch those
  names to exercise the Windows paths on any operating system.
- **The window is thin.** `gui/app.py` only builds widgets and calls `pipeline.process`. It writes results to a
  temporary folder and copies them where the user chooses with **Download**.
- **The website is two thin layers over `pipeline.process`.** `web/service.py` is framework-free: it validates an
  upload (extension allowlist, size caps, magic bytes, a zip-bomb guard, text and keyword limits), runs the normal
  pipeline in a private temporary folder under a fixed file name (the visitor's name is never used as a path), returns
  plain data and bytes, and limits concurrent analyses. `web/ui.py` only draws that data and keeps the latest result in
  `st.session_state`. `web/app.py` (in the repo's `web/` folder, not the package) is the entry point a host runs.
- **Behaviour is pinned by tests.** `tests/fixtures/expected_scores.json` was recorded from the original single-file
  program; the regression tests fail if a refactor moves a score.

## Extending

**Add a category.** Write `score_<name>(P, ...) -> CatResult` in `scoring/categories.py`, register it in
`scoring/engine.run_analysis`, add the key to `CATEGORIES` and `CATEGORY_LABELS` in `profiles.py`, and give it a weight
in every profile (weights in a profile should still sum to 100). Update `docs/SCORING.md`; the regression numbers will
change, so re-record `expected_scores.json` deliberately.

**Add or change an ATS profile.** Edit `PROFILES` in `profiles.py`, or pass `--profiles-file`.

**Add an input format.** Add `readers/<fmt>.py` returning a `Doc`, and dispatch on the extension in
`readers/__init__.read_any`.

**Add an output format.** Add `export/<fmt>.py` with `write_<fmt>(struct, path)` and wire it into `pipeline.process`
and the `--formats` option.

## Testing

`pytest` runs without a display or Tk: `tests/fake_tk.py` records widget calls so `tests/test_gui.py` can drive the
window. `tests/fake_st.py` does the same for Streamlit, so `tests/test_web_ui.py` covers the page flow, error paths and
the deploy script, while `tests/test_web_service.py` covers upload validation, temp-folder cleanup and the busy limit.
Neither runs a real Streamlit server or builds the Docker image. `tests/test_platform.py` simulates the Windows
double-click path. PDF reader tests that need `pypdf` or
`pdftotext` skip themselves when neither is installed.
