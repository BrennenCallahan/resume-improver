"""Windows double-click behaviour and the other platform-specific helpers, tested on any operating system."""

from __future__ import annotations

import os
import subprocess
import sys
from unittest import mock

import pytest

from resume_ats import compat
from resume_ats.gui import errors, installer, launcher
from tests.fake_tk import FakeTk

# ---- compat ----------------------------------------------------------------------------------------------------


def test_subprocess_kwargs_never_inherit_stdin():
    assert compat.SUBPROCESS_KWARGS["stdin"] == subprocess.DEVNULL


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_subprocess_kwargs_hide_the_console_on_windows():               # pragma: no cover
    assert compat.SUBPROCESS_KWARGS["creationflags"] == 0x08000000


@pytest.mark.skipif(os.name == "nt", reason="POSIX only")
def test_subprocess_kwargs_have_no_windows_flags_elsewhere():
    assert "creationflags" not in compat.SUBPROCESS_KWARGS


def test_is_windows_follows_sys_platform():
    assert compat.IS_WINDOWS is (sys.platform == "win32")


# ---- relaunching under pythonw.exe -----------------------------------------------------------------------------


@pytest.fixture
def windows(monkeypatch):
    """Pretend to be a Windows session started by double-clicking with python.exe."""
    monkeypatch.setattr(launcher, "IS_WINDOWS", True)
    monkeypatch.setattr(sys, "executable", "C:/Py/python.exe")
    monkeypatch.setattr(launcher.os.path, "exists", lambda p: True)
    monkeypatch.setattr(launcher, "run_gui", mock.Mock(return_value=42))
    popen = mock.Mock()
    monkeypatch.setattr(launcher.subprocess, "Popen", popen)
    return popen


def test_double_click_on_windows_relaunches_without_a_console(windows):
    assert launcher.launch_gui() == 0
    command = windows.call_args.args[0]
    kwargs = windows.call_args.kwargs
    assert command[0].endswith("pythonw.exe")
    assert command[1:] == ["-m", "resume_ats", "--gui", "--no-relaunch"]
    assert kwargs["creationflags"] == 0x208                       # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    assert kwargs["stdin"] == subprocess.DEVNULL and kwargs["stdout"] == subprocess.DEVNULL
    launcher.run_gui.assert_not_called()


def test_relaunch_can_find_the_package_even_when_it_is_not_installed(windows):
    launcher.launch_gui()
    source_root = windows.call_args.kwargs["env"]["PYTHONPATH"].split(os.pathsep)[0]
    assert os.path.isfile(os.path.join(source_root, "resume_ats", "__main__.py"))


def test_already_under_pythonw_does_not_relaunch_again(windows, monkeypatch):
    monkeypatch.setattr(sys, "executable", "C:/Py/pythonw.exe")
    assert launcher.launch_gui() == 42                            # run_gui's stub value
    windows.assert_not_called()


def test_falls_back_to_the_console_window_if_pythonw_cannot_start(windows):
    windows.side_effect = OSError("blocked")
    assert launcher.launch_gui() == 42


def test_falls_back_when_pythonw_is_missing(windows, monkeypatch):
    monkeypatch.setattr(launcher.os.path, "exists", lambda p: False)
    assert launcher.launch_gui() == 42
    windows.assert_not_called()


def test_no_relaunch_on_other_systems(windows, monkeypatch):
    monkeypatch.setattr(launcher, "IS_WINDOWS", False)
    assert launcher.launch_gui() == 42
    windows.assert_not_called()


# ---- opening the window ----------------------------------------------------------------------------------------


def test_run_gui_opens_the_window_and_runs_the_event_loop(monkeypatch):
    fake = FakeTk()
    fake.install(monkeypatch, launcher)
    fake.tk.Tk.return_value = fake.root
    app = mock.Mock()
    monkeypatch.setattr(launcher, "ResumeApp", app)
    monkeypatch.setattr(launcher, "IS_WINDOWS", False)
    assert launcher.run_gui() == 0
    app.assert_called_once_with(fake.root)
    assert fake.root.mainloop.called


def test_run_gui_turns_on_dpi_awareness_on_windows(monkeypatch):
    fake = FakeTk()
    fake.install(monkeypatch, launcher)
    fake.tk.Tk.return_value = fake.root
    monkeypatch.setattr(launcher, "ResumeApp", mock.Mock())
    monkeypatch.setattr(launcher, "IS_WINDOWS", True)
    dpi = mock.Mock()
    monkeypatch.setattr(launcher, "_enable_dpi_awareness", dpi)
    launcher.run_gui()
    dpi.assert_called_once_with()


def test_without_tkinter_the_user_gets_a_clear_message(monkeypatch):
    monkeypatch.setattr(launcher, "tk", None)
    fatal = mock.Mock()
    monkeypatch.setattr(launcher, "show_fatal", fatal)
    assert launcher.run_gui() == 1
    assert "tkinter" in fatal.call_args.args[0]


def test_a_display_error_is_reported_not_raised(monkeypatch):
    fake = FakeTk()
    fake.install(monkeypatch, launcher)
    fake.tk.TclError = RuntimeError
    fake.tk.Tk.side_effect = RuntimeError("no display name")
    fatal = mock.Mock()
    monkeypatch.setattr(launcher, "show_fatal", fatal)
    monkeypatch.setattr(launcher, "IS_WINDOWS", False)
    assert launcher.run_gui() == 1
    assert "no display name" in fatal.call_args.args[0]


def test_gui_script_entry_point_opens_the_window(monkeypatch):
    run = mock.Mock(return_value=0)
    monkeypatch.setattr(launcher, "run_gui", run)
    assert launcher.main() == 0
    run.assert_called_once_with()


# ---- error boxes -----------------------------------------------------------------------------------------------


def test_show_fatal_prints_to_stderr_off_windows(monkeypatch, capsys):
    monkeypatch.setattr(errors, "IS_WINDOWS", False)
    errors.show_fatal("it broke")
    assert "Resume ATS Checker: it broke" in capsys.readouterr().err


def test_show_fatal_uses_a_message_box_on_windows(monkeypatch):
    import ctypes
    windll = mock.Mock()
    monkeypatch.setattr(ctypes, "windll", windll, raising=False)
    monkeypatch.setattr(errors, "IS_WINDOWS", True)
    errors.show_fatal("it broke", title="Oops")
    windll.user32.MessageBoxW.assert_called_once_with(0, "it broke", "Oops", 0x10)


def test_show_fatal_falls_back_to_stderr_if_the_message_box_fails(monkeypatch, capsys):
    import ctypes
    windll = mock.Mock()
    windll.user32.MessageBoxW.side_effect = OSError
    monkeypatch.setattr(ctypes, "windll", windll, raising=False)
    monkeypatch.setattr(errors, "IS_WINDOWS", True)
    errors.show_fatal("it broke")
    assert "it broke" in capsys.readouterr().err


# ---- installing pypdf ------------------------------------------------------------------------------------------


@pytest.fixture
def pip(monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return mock.Mock(returncode=0, stderr="", stdout="")
    monkeypatch.setattr(installer.subprocess, "run", fake_run)
    monkeypatch.setattr(sys, "prefix", "/a")
    monkeypatch.setattr(sys, "base_prefix", "/a")
    return calls


def test_pip_command_for_a_double_clicked_windows_install(pip, monkeypatch):
    monkeypatch.setattr(sys, "executable", "C:/Py/pythonw.exe")
    ok, _ = installer.install_pypdf()
    command, kwargs = pip[0]
    assert ok
    assert command[0] == "C:/Py/python.exe"                       # pythonw.exe cannot run pip
    assert command[1:6] == ["-m", "pip", "install", "--user", "--disable-pip-version-check"]
    assert command[-1] == "pypdf"
    assert kwargs["stdin"] == subprocess.DEVNULL                  # pythonw has no stdin; pip would crash otherwise


def test_no_user_flag_inside_a_virtualenv(pip, monkeypatch):
    monkeypatch.setattr(sys, "prefix", "/venv")
    installer.install_pypdf()
    assert "--user" not in pip[0][0]


def test_pip_failure_is_reported_with_its_message(monkeypatch):
    monkeypatch.setattr(installer.subprocess, "run",
                        lambda cmd, **k: mock.Mock(returncode=1, stderr="no network", stdout=""))
    ok, detail = installer.install_pypdf()
    assert not ok and "no network" in detail


def test_pip_that_cannot_start_is_reported(monkeypatch):
    def boom(cmd, **kwargs):
        raise FileNotFoundError("no python")
    monkeypatch.setattr(installer.subprocess, "run", boom)
    assert installer.install_pypdf() == (False, "no python")
