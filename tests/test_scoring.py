"""Category scores, the five ATS profiles, and the overall average."""

from __future__ import annotations

import json

import pytest

from resume_ats import CATEGORIES, PROFILES, Doc, grade, load_profiles, read_any, run_analysis


def test_five_profiles_with_weights_that_sum_to_100():
    assert len(PROFILES) == 5
    for name, weights in PROFILES.items():
        assert set(weights) == set(CATEGORIES), name
        assert sum(weights.values()) == 100, name


def test_overall_is_the_plain_average_of_the_profiles(fixtures_dir):
    an = run_analysis(read_any(str(fixtures_dir / "messy_resume.txt")))
    assert len(an.profile_scores) == 5
    assert an.overall == pytest.approx(sum(an.profile_scores.values()) / 5)


def test_every_profile_is_the_weighted_mean_of_the_categories(fixtures_dir):
    an = run_analysis(read_any(str(fixtures_dir / "messy_resume.txt")))
    for name, weights in PROFILES.items():
        want = sum(an.cats[c].score * weights[c] for c in CATEGORIES) / sum(weights.values())
        assert an.profile_scores[name] == pytest.approx(want)


@pytest.mark.parametrize("name", ["good_resume.txt", "messy_resume.txt", "messy_resume.docx", "word_like.docx"])
def test_scores_stay_between_0_and_100(name, fixtures_dir):
    an = run_analysis(read_any(str(fixtures_dir / name)))
    assert list(an.cats) == CATEGORIES
    assert all(0 <= c.score <= 100 for c in an.cats.values())
    assert all(0 <= s <= 100 for s in an.profile_scores.values())
    assert 0 <= an.overall <= 100


def test_a_clean_resume_beats_a_messy_one(fixtures_dir):
    good = run_analysis(read_any(str(fixtures_dir / "good_resume.txt")))
    messy = run_analysis(read_any(str(fixtures_dir / "messy_resume.txt")))
    assert good.overall > messy.overall + 10


def test_biggest_potential_gain_is_computed_for_every_category(fixtures_dir):
    an = run_analysis(read_any(str(fixtures_dir / "messy_resume.txt")))
    assert set(an.gains) == set(CATEGORIES)
    assert all(g >= 0 for g in an.gains.values())


def test_an_image_only_pdf_scores_terribly():
    doc = Doc("scan.pdf", ".pdf", "", 1, {"image_only": True, "columns": False})
    an = run_analysis(doc)
    assert an.cats["formatting"].score == 0
    assert an.overall < 10


def test_a_job_description_turns_on_real_keyword_matching(fixtures_dir):
    doc = read_any(str(fixtures_dir / "good_resume.txt"))
    jd = (fixtures_dir / "job_description.txt").read_text(encoding="utf-8")
    without, with_jd = run_analysis(doc), run_analysis(doc, jd)
    assert with_jd.cats["keywords"].score < without.cats["keywords"].score
    assert "snowflake" in " ".join(with_jd.cats["keywords"].tips).lower()


@pytest.mark.parametrize("score, letter", [(100, "A"), (90, "A"), (89.9, "B"), (80, "B"), (79.9, "C"), (70, "C"),
                                           (69.9, "D"), (60, "D"), (59.9, "F"), (0, "F")])
def test_letter_grades(score, letter):
    assert grade(score) == letter


# ---- custom profiles ---------------------------------------------------------------------------------------


def test_no_profiles_file_means_the_built_in_five():
    assert load_profiles(None) is PROFILES
    assert load_profiles("") is PROFILES


def test_custom_profile_file(tmp_path, fixtures_dir):
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"Keywords only": {"keywords": 100}, "Dates only": {"dates": 1}}), encoding="utf-8")
    profiles = load_profiles(str(path))
    assert list(profiles) == ["Keywords only", "Dates only"]
    assert set(profiles["Dates only"]) == set(CATEGORIES)
    an = run_analysis(read_any(str(fixtures_dir / "good_resume.txt")), profiles=profiles)
    assert an.profile_scores["Keywords only"] == pytest.approx(an.cats["keywords"].score)
    assert an.profile_scores["Dates only"] == pytest.approx(an.cats["dates"].score)
    assert an.overall == pytest.approx((an.cats["keywords"].score + an.cats["dates"].score) / 2)


@pytest.mark.parametrize("content, message", [
    ('{"Mine": {"charisma": 50}}', "Unknown categories in profile 'Mine'"),
    ("{}", "empty"),
    ("not json", "Could not read profiles file"),
])
def test_bad_profile_files_are_rejected_clearly(tmp_path, content, message):
    path = tmp_path / "p.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(SystemExit) as err:
        load_profiles(str(path))
    assert message in str(err.value)


def test_missing_profile_file(tmp_path):
    with pytest.raises(SystemExit) as err:
        load_profiles(str(tmp_path / "missing.json"))
    assert "Could not read profiles file" in str(err.value)
