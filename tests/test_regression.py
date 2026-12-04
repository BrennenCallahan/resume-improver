"""The package must score and rewrite exactly like the original single-file program."""

from __future__ import annotations

import pytest

from resume_ats import process
from tests.helpers import needs_pdf_reader, needs_pdftotext

TEXT_AND_WORD = ["good_resume.txt", "messy_resume.txt", "messy_resume.docx", "word_like.docx"]


def _scores(res, which):
    a = res.an if which == "before" else res.an2
    return {"overall": round(a.overall, 1), "profiles": {k: round(v, 1) for k, v in a.profile_scores.items()},
            "categories": {k: round(c.score, 1) for k, c in a.cats.items()}}


@pytest.mark.parametrize("name", TEXT_AND_WORD)
def test_scores_match_the_original_program(name, sample, tmp_path, expected_scores):
    res = process(sample(name), out_dir=str(tmp_path / "out"))
    for which in ("before", "after"):
        want = expected_scores[name][which]
        got = _scores(res, which)
        assert got["overall"] == want["overall"], "%s %s overall" % (name, which)
        assert got["profiles"] == want["profiles"]
        assert got["categories"] == want["categories"]


@needs_pdftotext
@pytest.mark.parametrize("name", ["messy_resume.pdf", "good_single_column.pdf"])
def test_pdf_scores_match_the_original_program(name, sample, tmp_path, expected_scores):
    res = process(sample(name), out_dir=str(tmp_path / "out"))
    for which in ("before", "after"):
        want = expected_scores[name][which]
        got = _scores(res, which)
        assert got["overall"] == want["overall"]
        assert got["categories"] == want["categories"]


def test_headline_numbers(sample, tmp_path):
    """The figures quoted in the README: messy text 82.7 -> 92.0, messy Word 68.0 -> 81.3."""
    assert [round(process(sample(n), out_dir=str(tmp_path / ("out_" + n))).an2.overall, 1)
            for n in ("messy_resume.txt", "messy_resume.docx")] == [92.0, 81.3]


def test_job_description_changes_keyword_score(sample, tmp_path, expected_scores):
    jd = sample("job_description.txt")
    res = process(sample("messy_resume.txt"), out_dir=str(tmp_path / "out"), jd_path=jd)
    assert res.jd_used
    assert round(res.an.overall, 1) == expected_scores["messy_resume.txt+jd"]["before"]["overall"]
    assert round(res.an2.overall, 1) == expected_scores["messy_resume.txt+jd"]["after"]["overall"]


@needs_pdf_reader
def test_pdf_scores_are_sane_with_any_reader(sample, tmp_path):
    res = process(sample("messy_resume.pdf"), out_dir=str(tmp_path / "out"))
    assert 40 < res.an.overall < 100
    assert res.an2.overall > res.an.overall


@pytest.mark.parametrize("name", TEXT_AND_WORD)
def test_rewrite_never_lowers_the_score(name, sample, tmp_path):
    res = process(sample(name), out_dir=str(tmp_path / "out"))
    assert res.an2.overall >= res.an.overall - 0.05
