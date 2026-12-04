"""Entry point for hosting the checker as a web page:  streamlit run app.py   (see web/README.md)."""

import sys
from pathlib import Path

try:
    import resume_ats  # noqa: F401  (already installed, for example inside the Docker image)
except ImportError:      # running from a plain checkout: use the package in ../src
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import streamlit as st

from resume_ats.web.ui import render

render(st)
