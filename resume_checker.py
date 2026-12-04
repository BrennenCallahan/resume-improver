"""Double-click this file to open the Resume ATS Checker window (nothing to install).

It also works from a terminal:  python resume_checker.py my_resume.pdf
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

try:
    from resume_ats.cli import main
except ImportError as exc:        # e.g. the file was copied out of the project folder
    message = ("Can't find the 'src' folder next to this file (%s).\n"
               "Keep resume_checker.py inside the project folder." % exc)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message, "Resume ATS Checker", 0x10)
        except Exception:
            pass
    sys.exit(message)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
