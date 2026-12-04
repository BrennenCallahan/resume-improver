"""Show an error even when there is no console (double-click / pythonw.exe)."""

from __future__ import annotations

import sys
from typing import Any, cast

from ..compat import IS_WINDOWS


def show_fatal(msg: object, title: str = "Resume ATS Checker") -> None:
    """Show an error even when there is no console (double-click / pythonw.exe)."""
    if IS_WINDOWS:
        try:
            import ctypes
            cast(Any, ctypes).windll.user32.MessageBoxW(0, str(msg), title, 0x10)      # MB_ICONERROR
            return
        except Exception:
            pass
    print("%s: %s" % (title, msg), file=sys.stderr)
