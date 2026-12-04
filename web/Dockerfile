# Build from the repository root (the build needs src/ as well as web/):
#   docker build -f web/Dockerfile -t resume-checker .
#   docker run --rm -p 8501:8501 resume-checker        then open http://localhost:8501
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_SERVER_MAX_UPLOAD_SIZE=5 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    PORT=8501

# poppler's pdftotext gives the best PDF text extraction; pypdf (installed below) is the fallback.
RUN apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install ".[web]"
COPY web ./web

# Run as an ordinary user, not root.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://localhost:%s/_stcore/health' % os.environ.get('PORT', '8501'))"

# Hosts such as Render, Fly.io and Cloud Run tell the container which port to use through $PORT.
CMD ["sh", "-c", "exec streamlit run web/app.py --server.port=${PORT} --server.address=0.0.0.0"]
