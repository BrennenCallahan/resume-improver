"""Start the window; on Windows, relaunch under pythonw.exe so no console stays open."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Any, cast

from ..compat import IS_WINDOWS
from .app import ResumeApp, tk
from .errors import show_fatal

_DETACHED_PROCESS = 0x00000008
_CREATE_NEW_PROCESS_GROUP = 0x00000200


def _enable_dpi_awareness() -> None:
    """Crisp text on high-DPI Windows screens."""
    try:
        import ctypes
        windll = cast(Any, ctypes).windll
        try:
            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def run_gui() -> int:
    """Open the window and run its event loop."""
    if tk is None:
        show_fatal("This program needs Python's built-in 'tkinter' module, which wasn't found.\n\n"
                   "Reinstall Python from python.org and keep the 'tcl/tk and IDLE' option ticked.")
        return 1
    if IS_WINDOWS:
        _enable_dpi_awareness()
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        show_fatal("Couldn't open a window: %s" % exc)
        return 1
    ResumeApp(root)
    root.mainloop()
    return 0


def launch_gui() -> int:
    """Open the window. On Windows, hand off to pythonw.exe so no black console window stays behind."""
    if IS_WINDOWS and os.path.basename(sys.executable).lower() == "python.exe":
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if os.path.exists(pyw):
            source_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            env = dict(os.environ)
            env["PYTHONPATH"] = os.pathsep.join(p for p in (source_root, env.get("PYTHONPATH", "")) if p)
            try:
                subprocess.Popen([pyw, "-m", "resume_ats", "--gui", "--no-relaunch"], env=env,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, close_fds=True,
                                 creationflags=_DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP)
                return 0
            except OSError:
                pass
    return run_gui()


def main() -> int:
    """Entry point for the `resume-ats-gui` launcher (a console-less program on Windows)."""
    return run_gui()
