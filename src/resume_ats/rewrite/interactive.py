"""Optional questions for facts the tool can never invent (metrics, LinkedIn, graduation year).

The rewrite engine only talks to an ``Asker``: the command line supplies ``ConsoleAsker`` and the window supplies
its own dialog-based asker, so the engine has no global state and no knowledge of either front end.
"""

from __future__ import annotations

import re
from typing import Protocol

from ..textutil import shorten

METRIC_QUESTION = "Add a REAL number/result that continues this sentence (e.g. 'cutting report time by 40%')"


class Asker(Protocol):
    """Source of answers for facts that only the person can supply. Return '' to skip a question."""

    def ask(self, prompt: str) -> str:
        """Ask a short question such as 'LinkedIn URL'."""

    def ask_metric(self, sentence: str, where: str) -> str:
        """Ask for a real result to append to a bullet; `where` names the job it belongs to."""


class ConsoleAsker:
    """Ask on the terminal with input(); end of input or Ctrl+C counts as skipping."""

    @staticmethod
    def _input(prompt: str) -> str:
        try:
            return input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            return ""

    def ask(self, prompt: str) -> str:
        return self._input("\n  %s (Enter to skip): " % prompt)

    def ask_metric(self, sentence: str, where: str) -> str:
        print("\n  [%s]\n  \"%s\"" % (shorten(where, 50), sentence))
        return self._input("  %s, or Enter to skip: " % METRIC_QUESTION)


def add_metric(sentence: str, answer: str) -> str:
    """Attach the person's real result to a bullet: 'by 40%' joins directly, anything else follows a comma."""
    answer = answer.strip()
    if not answer:
        return sentence
    sep = " " if re.match(r"(?i)^(by|for|to|across|from|with|in|over|of|at|within|using|via)\b", answer) else ", "
    return sentence.rstrip(" .") + sep + answer.rstrip(" .")
