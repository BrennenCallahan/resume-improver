# Web version

The same checker as the window and the command line, as a web page built with [Streamlit](https://streamlit.io).
Visitors upload a resume, see the scores and suggestions, and download the improved PDF, Word and text files.

```
web/
  app.py            the entry script Streamlit runs (three lines of real work)
  Dockerfile        container image for any host that runs Docker (build from the repository root)
  requirements.txt  for hosts that install from a requirements file
  .streamlit/       Streamlit settings (5 MB upload limit, no usage tracking)
src/resume_ats/web/
  service.py        upload checks + the analysis, with no web framework (tested)
  ui.py             the page layout (tested with a stand-in for Streamlit)
```

## Run it on your own computer

```
pip install ".[web]"        # from the repository root
cd web
streamlit run app.py
```

Then open http://localhost:8501. (Run it from inside `web/` so the settings in `.streamlit/` are picked up.)

## Run it in Docker

From the repository root:

```
docker build -f web/Dockerfile -t resume-checker .
docker run --rm -p 8501:8501 resume-checker
```

The image installs poppler for best-quality PDF reading, runs as a non-root user, and listens on `$PORT` (default
8501), which is how most hosting services tell a container where to listen.

## Put it on the internet

Any service that runs a Docker container **and supports WebSockets** (Streamlit needs them) will work. Point it at
`web/Dockerfile` with the repository root as the build context. Render, Fly.io, Railway and Google Cloud Run are all
common choices; check their current free tiers and prices before choosing. Streamlit's own Community Cloud should also
be able to run `web/app.py` straight from the GitHub repository using `web/requirements.txt` (PDFs would then be read
with `pypdf` alone). None of these hosts has been tried yet, so expect to adjust a setting or two on the first deploy.

## Before you share the link

The app already refuses wrong or oversized files and runs at most two analyses at a time. It cannot do these for you:

- **Rate limiting.** Put the site behind something that limits requests per visitor (many hosts and CDNs offer this).
- **HTTPS.** Hosting services provide it; don't expose the container directly over plain HTTP.
- **A privacy notice.** Resumes contain personal details. The page explains that files are analysed in a temporary
  folder and not saved to a database, but your host may keep ordinary access logs. If you collect any analytics or
  logs, keep resume contents out of them. This is a practical checklist, not legal advice.
- **Cost control.** Set a spending or instance limit on the host.

## What is different from the window

- There is no "Add my real numbers" question-and-answer step. Visitors can add skills they really have and paste a job
  description instead.
- Results live in server memory for the browser session only; closing the tab ends them.

## Limits you can change

They are constants at the top of `src/resume_ats/web/service.py`: `MAX_UPLOAD_BYTES` (5 MB), `MAX_TEXT_UPLOAD_BYTES`,
`MAX_CONCURRENT_ANALYSES` (2), `MAX_JD_CHARS`, `MAX_KEYWORDS`. If you change the upload limit, change
`maxUploadSize` in `.streamlit/config.toml` and `STREAMLIT_SERVER_MAX_UPLOAD_SIZE` in the Dockerfile to match.
