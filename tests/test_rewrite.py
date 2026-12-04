"""The rewrite: better wording and structure, and never invented facts."""

from __future__ import annotations

import re

import pytest

from resume_ats import process, read_any, run_analysis
from resume_ats.export.text import to_text
from resume_ats.rewrite.builder import build_improved
from resume_ats.rewrite.interactive import METRIC_QUESTION, ConsoleAsker, add_metric


def improve(fixtures_dir, name="messy_resume.txt", **kwargs):
    doc = read_any(str(fixtures_dir / name))
    an = run_analysis(doc)
    return doc, build_improved(an.parsed, doc, an, **kwargs)


def test_messy_resume_is_cleaned_up(fixtures_dir):
    _, imp = improve(fixtures_dir)
    s = imp.struct
    assert s["name"] == "Jordan M. Reyes"                       # ALL CAPS name normalised
    assert s["contact"] == ["Austin, TX", "(512) 555-0142", "jordan.reyes@example.com"]
    assert [title for title, _ in s["sections"]] == [
        "Professional Summary", "Skills", "Work Experience", "Education", "Interests"]
    text = to_text(s)
    assert "★" not in text and "\U0001f3b8" not in text        # decorative glyphs removed


def test_weak_openers_become_action_verbs(fixtures_dir):
    _, imp = improve(fixtures_dir)
    assert ("Responsible for building weekly dashboards for the operations team",
            "Built weekly dashboards for the operations team") in imp.changes


def test_first_person_filler_is_removed_and_reported(fixtures_dir):
    _, imp = improve(fixtures_dir)
    assert any("hard-working" in s for s in imp.removed)
    assert not re.search(r"\b(I am|I'm)\b", to_text(imp.struct))


def test_it_lists_what_only_the_user_can_supply(fixtures_dir):
    _, imp = improve(fixtures_dir)
    todo = " ".join(imp.todo)
    assert "LinkedIn" in todo
    assert "measurable result" in todo
    assert "graduation year" in todo


def test_it_does_not_invent_facts(fixtures_dir):
    doc, imp = improve(fixtures_dir)
    original, improved = doc.text, to_text(imp.struct)
    assert "linkedin" not in improved.lower()                                   # no made-up profile link
    assert set(re.findall(r"\d+(?:\.\d+)?%", improved)) <= set(re.findall(r"\d+(?:\.\d+)?%", original))
    for company in ("BrightPath Logistics Inc.", "Lone Star Health Partners LLC", "Texas State University"):
        assert company in improved
    for skill in imp.skills_added:                                              # only skills already in the resume
        assert skill.lower() in original.lower()


def test_add_keywords_are_added_as_given_and_flagged(fixtures_dir):
    _, imp = improve(fixtures_dir, add_keywords=["Kubernetes"])
    assert "Kubernetes" in to_text(imp.struct)
    assert "Kubernetes" in imp.skills_added
    assert any("--add-keywords" in n for n in imp.notes)


def test_no_summary_option(fixtures_dir):
    _, imp = improve(fixtures_dir, add_summary=False)
    assert "Professional Summary" not in [title for title, _ in imp.struct["sections"]]


def test_good_resume_is_left_nearly_alone(fixtures_dir):
    doc, imp = improve(fixtures_dir, "good_resume.txt")
    assert imp.changes == []
    assert imp.struct["name"] == "Dana K. Whitfield"


# ---- the questions the tool asks (command line and window share this interface) --------------------------------


class ScriptedAsker:
    """Stands in for a person: answers by what is being asked."""

    def __init__(self):
        self.prompts = []
        self.metrics = []

    def ask(self, prompt):
        self.prompts.append(prompt)
        if "LinkedIn" in prompt:
            return "linkedin.com/in/jordanreyes "
        if "Graduation year" in prompt:
            return "2017"
        return ""

    def ask_metric(self, sentence, where):
        self.metrics.append((sentence, where))
        return "cutting report build time by 40%" if "dashboards" in sentence else ""


def test_asker_answers_are_woven_into_the_resume(fixtures_dir):
    asker = ScriptedAsker()
    _, imp = improve(fixtures_dir, asker=asker)
    text = to_text(imp.struct)
    assert "linkedin.com/in/jordanreyes" in text
    assert "Built weekly dashboards for the operations team, cutting report build time by 40%" in text
    assert "Texas State University, 2017" in text
    assert any("LinkedIn" in p for p in asker.prompts)
    assert asker.metrics, "bullets without numbers should have been asked about"


def test_answers_improve_the_score(fixtures_dir, tmp_path):
    base = process(str(fixtures_dir / "messy_resume.txt"), out_dir=str(tmp_path / "a")).an2.overall
    asked = process(str(fixtures_dir / "messy_resume.txt"), out_dir=str(tmp_path / "b"), asker=ScriptedAsker())
    assert asked.an2.overall > base


def test_blank_answers_change_nothing(fixtures_dir):
    class Silent:
        def ask(self, prompt):
            return ""

        def ask_metric(self, sentence, where):
            return ""
    _, with_asker = improve(fixtures_dir, asker=Silent())
    _, without = improve(fixtures_dir)
    assert to_text(with_asker.struct) == to_text(without.struct)


@pytest.mark.parametrize("sentence, answer, expected", [
    ("Led a team", "by 20%", "Led a team by 20%"),
    ("Reduced latency", "for 3 teams", "Reduced latency for 3 teams"),
    ("Cut cost", "cutting spend by 10%", "Cut cost, cutting spend by 10%"),
    ("Cut cost", "", "Cut cost"),
    ("Cut cost", "   ", "Cut cost"),
])
def test_add_metric(sentence, answer, expected):
    assert add_metric(sentence, answer) == expected


def test_console_asker_reads_from_input(monkeypatch, capsys):
    replies = iter(["  https://linkedin.com/in/x  ", "by 25%"])
    monkeypatch.setattr("builtins.input", lambda prompt="": print(prompt, end="") or next(replies))
    asker = ConsoleAsker()
    assert asker.ask("LinkedIn URL").strip() == "https://linkedin.com/in/x"
    assert asker.ask_metric("Built dashboards", "Analyst") == "by 25%"
    out = capsys.readouterr().out
    assert "LinkedIn URL (Enter to skip)" in out
    assert "Built dashboards" in out and "Analyst" in out


def test_console_asker_survives_end_of_input(monkeypatch):
    def eof(prompt=""):
        raise EOFError
    monkeypatch.setattr("builtins.input", eof)
    assert ConsoleAsker().ask("LinkedIn URL") == ""


def test_metric_question_text_is_shared():
    assert "REAL number" in METRIC_QUESTION
