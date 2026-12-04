"""Shared fixtures: sample resumes and a helper that copies them somewhere writable."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    return FIXTURES


@pytest.fixture(scope="session")
def expected_scores() -> dict:
    """Scores recorded from the original single-file implementation (the behaviour the package must keep)."""
    return json.loads((FIXTURES / "expected_scores.json").read_text(encoding="utf-8"))


@pytest.fixture
def sample(tmp_path):
    """sample("good_resume.txt") -> path of a private copy, so tests never write into the fixtures folder."""

    def _copy(name: str) -> str:
        dest = tmp_path / name
        shutil.copy(FIXTURES / name, dest)
        return str(dest)

    return _copy
