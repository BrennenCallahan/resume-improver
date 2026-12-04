"""Resume ATS Checker: score a resume the way applicant-tracking systems read it, then improve it.

Typical use::

    from resume_ats import process

    result = process("my_resume.pdf", out_dir="out")
    print(result.an.overall)          # score before
    print(result.an2.overall)         # score of the improved file
    print(result.files)               # every file that was written

The command line lives in :mod:`resume_ats.cli` (``python -m resume_ats``), the window in
:mod:`resume_ats.gui`.
"""

from __future__ import annotations

from ._version import __version__
from .models import Analysis, CatResult, Doc, Improved, Parsed, Result
from .pipeline import process
from .profiles import CATEGORIES, PROFILES, load_profiles
from .readers import read_any
from .scoring.engine import grade, run_analysis

__all__ = [
    "CATEGORIES",
    "PROFILES",
    "Analysis",
    "CatResult",
    "Doc",
    "Improved",
    "Parsed",
    "Result",
    "__version__",
    "grade",
    "load_profiles",
    "process",
    "read_any",
    "run_analysis",
]
