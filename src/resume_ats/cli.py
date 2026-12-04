"""Command-line interface."""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
from collections.abc import Sequence
from typing import Any, Optional, cast

from ._version import __version__
from .compat import IS_WINDOWS
from .gui.launcher import launch_gui, run_gui
from .pipeline import process
from .profiles import CATEGORIES, load_profiles
from .report.terminal import Style, print_terminal
from .rewrite.interactive import ConsoleAsker


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Command-line entry point. With no resume argument it opens the window."""
    ap = argparse.ArgumentParser(
        prog="resume_ats",
        description="Parse a resume like an ATS, score it, suggest fixes and write an improved version. "
                    "Run it with no arguments (or double-click it) to open the point-and-click window.")
    ap.add_argument("resume", nargs="?", help="resume file (.pdf, .docx, .txt, .md); omit to open the window")
    ap.add_argument("--gui", action="store_true", help="open the point-and-click window")
    ap.add_argument("--no-relaunch", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--jd", metavar="FILE", help="job description file (txt/md/docx/pdf) for real keyword matching")
    ap.add_argument("-o", "--out-dir", help="output folder (default: <resume folder>/ats_output)")
    ap.add_argument("--formats", default="pdf,docx,txt",
                    help="improved-resume formats to write: pdf,docx,txt (default: all three)")
    ap.add_argument("--add-keywords", default="", metavar="LIST",
                    help="comma-separated skills YOU actually have to add to the Skills section")
    ap.add_argument("--no-summary", action="store_true", help="don't auto-generate a Professional Summary")
    ap.add_argument("--no-rewrite", action="store_true", help="score only; skip the improved file")
    ap.add_argument("-i", "--interactive", action="store_true",
                    help="ask for the real numbers/LinkedIn/graduation years the tool can't invent, "
                         "and weave your answers into the improved file")
    ap.add_argument("--json", action="store_true", help="also write a machine-readable JSON report")
    ap.add_argument("--profiles-file", metavar="JSON",
                    help='JSON of custom ATS profiles: {"My ATS": {"keywords": 40, "formatting": 20, ...}} '
                         "(categories: " + ", ".join(CATEGORIES) + ")")
    ap.add_argument("--no-color", action="store_true")
    ap.add_argument("--version", action="version", version="resume_ats " + __version__)
    args = ap.parse_args(argv)

    if args.gui or not args.resume:
        return run_gui() if args.no_relaunch else launch_gui()

    with contextlib.suppress(Exception):
        cast(Any, sys.stdout).reconfigure(encoding="utf-8", errors="replace")
    if IS_WINDOWS:
        os.system("")                                                    # enable ANSI colours in the console
    st = Style(bool(sys.stdout) and sys.stdout.isatty() and not args.no_color and not os.environ.get("NO_COLOR"))

    profiles = load_profiles(args.profiles_file)
    interactive = args.interactive
    if interactive and not sys.stdin.isatty():
        print("Note: --interactive needs a terminal; ignoring it.", file=sys.stderr)
        interactive = False
    if interactive and not args.no_rewrite:
        print("\nInteractive mode: answer with REAL facts only, or press Enter to skip any prompt.")
    res = process(args.resume, out_dir=args.out_dir, jd_path=args.jd or "", profiles=profiles,
                  formats=args.formats.split(","), add_keywords=[k for k in args.add_keywords.split(",") if k.strip()],
                  add_summary=not args.no_summary, rewrite=not args.no_rewrite,
                  asker=ConsoleAsker() if interactive else None, want_json=args.json)
    if res.doc.flags.get("image_only"):
        print("Warning: this PDF has no selectable text. An ATS would see an empty resume.", file=sys.stderr)
    print_terminal(res.an, res.imp, res.an2, res.files, st, profiles)
    return 0
