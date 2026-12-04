"""A recording stand-in for the ``streamlit`` module, so the page logic can be tested without Streamlit installed."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any


class FakeUpload:
    """Looks like the object ``st.file_uploader`` returns."""

    def __init__(self, name: str, data: bytes) -> None:
        self.name = name
        self._data = data

    def getvalue(self) -> bytes:
        return self._data


class _Widget:
    """A column: records the calls made on it (metric, download_button) in the parent's log."""

    def __init__(self, log: list[tuple[str, tuple, dict]]) -> None:
        self._log = log

    def metric(self, *args: Any, **kwargs: Any) -> None:
        self._log.append(("metric", args, kwargs))

    def download_button(self, *args: Any, **kwargs: Any) -> bool:
        self._log.append(("download_button", args, kwargs))
        return False


class FakeSt:
    """Pretends to be ``streamlit``. Set the "visitor" inputs, call ``render``, then inspect ``calls``."""

    def __init__(self, upload: FakeUpload | None = None, jd: str = "", keywords: str = "",
                 summary: bool = True, clicked: bool = False) -> None:
        self.upload, self.jd, self.keywords, self.summary, self.clicked = upload, jd, keywords, summary, clicked
        self.session_state: dict[str, Any] = {}
        self.calls: list[tuple[str, tuple, dict]] = []

    # -- helpers for the tests
    def named(self, name: str) -> list[tuple[tuple, dict]]:
        return [(a, k) for n, a, k in self.calls if n == name]

    def text(self, name: str) -> str:
        """All the text passed to one kind of call, joined (for 'was this message shown' checks)."""
        return "\n".join(str(a[0]) for a, _ in self.named(name) if a)

    # -- widgets that return the visitor's input
    def file_uploader(self, *args: Any, **kwargs: Any) -> FakeUpload | None:
        self.calls.append(("file_uploader", args, kwargs))
        return self.upload

    def text_area(self, *args: Any, **kwargs: Any) -> str:
        self.calls.append(("text_area", args, kwargs))
        return kwargs["value"] if kwargs.get("disabled") else self.jd

    def text_input(self, *args: Any, **kwargs: Any) -> str:
        self.calls.append(("text_input", args, kwargs))
        return self.keywords

    def checkbox(self, *args: Any, **kwargs: Any) -> bool:
        self.calls.append(("checkbox", args, kwargs))
        return self.summary

    def button(self, *args: Any, **kwargs: Any) -> bool:
        self.calls.append(("button", args, kwargs))
        return self.clicked

    # -- layout
    def columns(self, spec: Any) -> list[_Widget]:
        count = spec if isinstance(spec, int) else len(spec)
        self.calls.append(("columns", (spec,), {}))
        return [_Widget(self.calls) for _ in range(count)]

    def tabs(self, labels: list[str]) -> list[Any]:
        self.calls.append(("tabs", (labels,), {}))
        return [self._block() for _ in labels]

    def expander(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append(("expander", args, kwargs))
        return self._block()

    def spinner(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append(("spinner", args, kwargs))
        return self._block()

    @staticmethod
    @contextmanager
    def _block():
        yield

    # -- everything else just records itself
    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)

        def record(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, args, kwargs))
        return record
