"""The command line: arguments, output files, and the double-click entry points."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

from resume_ats import __version__, cli

ROOT = Path(__file__).resolve().parent.parent


def run(args, capsys):
    code = cli.main(args)
    out = capsys.readouterr()
    return code, out.out, out.err


def listing(folder) -> set:
    return set(os.listdir(folder))


def test_default_run_writes_every_file_and_prints_the_scores(sample, tmp_path, capsys):
    code, out, _ = run([sample("messy_resume.txt"), "-o", str(tmp_path / "o"), "--no-color"], capsys)
    assert code == 0
    assert listing(tmp_path / "o") == {"messy_resume_improved.pdf", "messy_resume_improved.docx",
                                       "messy_resume_improved.txt", "messy_resume_ats_report.md"}
    assert "Overall ATS score (average of 5 simulated systems): 82.7 / 100   grade B" in out
    assert "Overall: 82.7" in out and "92.0" in out


def test_default_output_folder_is_next_to_the_resume(sample, capsys):
    path = sample("good_resume.txt")
    run([path, "--no-color"], capsys)
    assert (Path(path).parent / "ats_output" / "good_resume_improved.pdf").exists()


@pytest.mark.parametrize("formats, expected", [
    ("pdf", {"r_improved.pdf"}),
    ("docx", {"r_improved.docx"}),
    ("txt", {"r_improved.txt"}),
    ("pdf,docx", {"r_improved.pdf", "r_improved.docx"}),
    ("PDF, TXT", {"r_improved.pdf", "r_improved.txt"}),
    ("nonsense", {"r_improved.pdf", "r_improved.docx", "r_improved.txt"}),
])
def test_formats_option(formats, expected, sample, tmp_path, capsys):
    resume = tmp_path / "r.txt"
    resume.write_bytes(Path(sample("good_resume.txt")).read_bytes())
    run([str(resume), "-o", str(tmp_path / "o"), "--formats", formats, "--no-color"], capsys)
    assert listing(tmp_path / "o") == expected | {"r_ats_report.md"}


def test_no_rewrite_only_writes_the_report(sample, tmp_path, capsys):
    code, out, _ = run([sample("good_resume.txt"), "-o", str(tmp_path / "o"), "--no-rewrite", "--no-color"], capsys)
    assert code == 0
    assert listing(tmp_path / "o") == {"good_resume_ats_report.md"}
    assert "improved" not in out.lower().split("overall")[0]


def test_json_report(sample, tmp_path, capsys):
    run([sample("messy_resume.txt"), "-o", str(tmp_path / "o"), "--json", "--no-color"], capsys)
    data = json.loads((tmp_path / "o" / "messy_resume_ats_report.json").read_text(encoding="utf-8"))
    assert data["before"]["overall"] == 82.7 and data["after"]["overall"] == 92.0
    assert data["before"]["grade"] == "B" and data["after"]["grade"] == "A"
    assert len(data["before"]["profiles"]) == 5 and len(data["before"]["categories"]) == 10
    assert {"score", "notes", "suggestions"} <= set(data["before"]["categories"]["bullets"])
    assert any("LinkedIn" in item for item in data["todo"])


def test_no_summary_flag(sample, tmp_path, capsys):
    run([sample("messy_resume.txt"), "-o", str(tmp_path / "o"), "--no-summary", "--no-color"], capsys)
    text = (tmp_path / "o" / "messy_resume_improved.txt").read_text(encoding="utf-8")
    assert "PROFESSIONAL SUMMARY" not in text


def test_add_keywords_flag(sample, tmp_path, capsys):
    run([sample("good_resume.txt"), "-o", str(tmp_path / "o"), "--add-keywords", "Kubernetes, , Helm", "--no-color"],
        capsys)
    text = (tmp_path / "o" / "good_resume_improved.txt").read_text(encoding="utf-8")
    assert "Helm" in text


def test_job_description_flag(sample, tmp_path, capsys):
    _, out, _ = run([sample("messy_resume.txt"), "-o", str(tmp_path / "o"), "--no-color",
                     "--jd", sample("job_description.txt")], capsys)
    report = (tmp_path / "o" / "messy_resume_ats_report.md").read_text(encoding="utf-8")
    assert "job-description keywords" in report.lower()
    assert "81.4" in out                                           # score with real keyword matching


def test_custom_profiles_file(sample, tmp_path, capsys):
    profiles = tmp_path / "p.json"
    profiles.write_text(json.dumps({"Dates only": {"dates": 1}}), encoding="utf-8")
    _, out, _ = run([sample("good_resume.txt"), "-o", str(tmp_path / "o"), "--no-color",
                     "--profiles-file", str(profiles)], capsys)
    assert "Dates only" in out and "average of 1 simulated" in out


def test_interactive_without_a_terminal_is_ignored_politely(sample, tmp_path, capsys):
    code, _, err = run([sample("good_resume.txt"), "-o", str(tmp_path / "o"), "-i", "--no-color"], capsys)
    assert code == 0 and "needs a terminal" in err


def test_interactive_mode_uses_the_console_asker(sample, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    answers = iter(["https://linkedin.com/in/test"] + [""] * 40)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    run([sample("messy_resume.txt"), "-o", str(tmp_path / "o"), "-i", "--no-color"], capsys)
    text = (tmp_path / "o" / "messy_resume_improved.txt").read_text(encoding="utf-8")
    assert "https://linkedin.com/in/test" in text


def test_missing_file_exits_with_a_message(tmp_path):
    with pytest.raises(SystemExit) as err:
        cli.main([str(tmp_path / "nope.txt")])
    assert "nope.txt" in str(err.value)


def test_version(capsys):
    with pytest.raises(SystemExit) as err:
        cli.main(["--version"])
    assert err.value.code == 0
    assert capsys.readouterr().out.strip() == "resume_ats " + __version__


def test_no_arguments_opens_the_window_like_a_double_click(monkeypatch):
    launch, run_window = mock.Mock(return_value=0), mock.Mock(return_value=0)
    monkeypatch.setattr(cli, "launch_gui", launch)
    monkeypatch.setattr(cli, "run_gui", run_window)
    assert cli.main([]) == 0
    launch.assert_called_once_with()
    run_window.assert_not_called()


def test_gui_flags(monkeypatch):
    launch, run_window = mock.Mock(return_value=0), mock.Mock(return_value=0)
    monkeypatch.setattr(cli, "launch_gui", launch)
    monkeypatch.setattr(cli, "run_gui", run_window)
    cli.main(["--gui"])
    cli.main(["--gui", "--no-relaunch"])
    assert launch.call_count == 1 and run_window.call_count == 1


def test_warns_about_scanned_pdfs(monkeypatch, capsys, sample, tmp_path):
    from resume_ats import process as real_process

    def scanned(*args, **kwargs):
        res = real_process(*args, **kwargs)
        res.doc.flags["image_only"] = True
        return res
    monkeypatch.setattr(cli, "process", scanned)
    _, _, err = run([sample("good_resume.txt"), "-o", str(tmp_path / "o"), "--no-color"], capsys)
    assert "no selectable text" in err


# ---- real processes -------------------------------------------------------------------------------------------


def _python(*args, cwd):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1")
    return subprocess.run([sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=120)


def test_python_dash_m(sample, tmp_path):
    done = _python("-m", "resume_ats", sample("good_resume.txt"), "-o", str(tmp_path / "o"), "--no-color",
                   cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    assert "Overall ATS score" in done.stdout
    assert (tmp_path / "o" / "good_resume_improved.pdf").exists()


def test_double_click_launcher_script_also_works_as_a_cli(sample, tmp_path):
    done = _python(str(ROOT / "resume_checker.py"), sample("good_resume.txt"), "-o", str(tmp_path / "o"),
                   "--no-color", cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "o" / "good_resume_ats_report.md").exists()


def test_stdout_survives_a_legacy_console_encoding(sample, tmp_path):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
    done = subprocess.run([sys.executable, "-m", "resume_ats", sample("messy_resume.txt"), "-o", str(tmp_path / "o"),
                           "--no-color"], env=env, capture_output=True, timeout=120)
    assert done.returncode == 0, done.stderr.decode(errors="replace")
