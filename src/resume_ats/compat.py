"""Platform differences in one place (subprocess options for Windows)."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Any

IS_WINDOWS = sys.platform == "win32"

# Never flash a console window and never inherit an invalid stdin (both bite on Windows under pythonw.exe).
SUBPROCESS_KWARGS: dict[str, Any] = {"stdin": subprocess.DEVNULL}
if os.name == "nt":
    SUBPROCESS_KWARGS["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
