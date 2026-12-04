"""One-click install of the optional pypdf dependency."""

from __future__ import annotations

import subprocess
import sys

from ..compat import SUBPROCESS_KWARGS


def install_pypdf() -> tuple[bool, str]:
    """pip-install pypdf for the current user. Returns (ok, detail)."""
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        exe = exe[:-len("pythonw.exe")] + "python.exe"
    cmd = [exe, "-m", "pip", "install", "--disable-pip-version-check", "pypdf"]
    if sys.prefix == getattr(sys, "base_prefix", sys.prefix):       # not inside a virtualenv
        cmd.insert(4, "--user")
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=300, **SUBPROCESS_KWARGS)
    except Exception as exc:
        return False, str(exc)
    if p.returncode != 0:
        return False, (p.stderr or p.stdout or "pip reported an error.")[-700:]
    try:
        import importlib
        import site
        user_site = site.getusersitepackages()
        if user_site not in sys.path:
            sys.path.append(user_site)
        importlib.invalidate_caches()
    except Exception:
        pass
    return True, ""
