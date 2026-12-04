"""A recording stand-in for tkinter, so the window's logic can be tested without a display (or Tk at all)."""

from __future__ import annotations

from unittest import mock

WIDGETS_TTK = ("Label", "Frame", "LabelFrame", "Button", "Notebook", "Treeview", "Scrollbar", "Entry", "Style")
WIDGETS_TK = ("Text", "Toplevel", "StringVar")


class FakeTk:
    """Build with a gui module, then call install(monkeypatch) to replace the module's tkinter names."""

    def __init__(self):
        self.tk = mock.MagicMock(name="tkinter")
        self.tkfont = mock.MagicMock(name="tkinter.font")
        self.filedialog = mock.MagicMock(name="filedialog")
        self.messagebox = mock.MagicMock(name="messagebox")
        self.ttk = mock.MagicMock(name="ttk")
        self.buttons: list = []
        self.toplevels: list = []
        self.answers = iter(())
        self.click_text = "Add"                 # which button of an open dialog gets "clicked"
        self.root = self._make_root()
        for name in WIDGETS_TTK:
            getattr(self.ttk, name).side_effect = self._factory(name)
        for name in WIDGETS_TK:
            getattr(self.tk, name).side_effect = self._factory(name)
        self.tk.StringVar.side_effect = self._string_var

    # -- widgets ----------------------------------------------------------------------------------------------
    def _factory(self, name):
        def make(*args, **kwargs):
            widget = mock.MagicMock(name=name)
            widget._kw, widget._text, widget._cmd = kwargs, kwargs.get("text"), kwargs.get("command")
            if name == "Button":
                self.buttons.append(widget)
            if name == "Toplevel":
                widget.winfo_reqwidth.return_value = 520
                self.toplevels.append(widget)
            return widget
        return make

    def _string_var(self, *args, **kwargs):
        var = mock.MagicMock(name="StringVar")
        var.get.side_effect = lambda: next(self.answers, "")
        return var

    def _make_root(self):
        root = mock.MagicMock(name="root")
        root.winfo_screenwidth.return_value = 1366
        root.winfo_screenheight.return_value = 768
        root.winfo_width.return_value = 900
        root.winfo_rootx.return_value = 100
        root.winfo_rooty.return_value = 100
        root.wait_window.side_effect = self._press_button
        return root

    def _press_button(self, dialog):
        wanted = [b for b in self.buttons if b._text == self.click_text]
        wanted[-1]._cmd()

    # -- test helpers -----------------------------------------------------------------------------------------
    def script(self, values):
        """The text the dialogs' entry boxes return, in order (blank once the list runs out)."""
        self.answers = iter(values)

    def button(self, text):
        return [b for b in self.buttons if b._text == text][-1]

    def reset_dialogs(self):
        self.buttons.clear()
        self.toplevels.clear()

    def install(self, monkeypatch, *modules):
        """Point every given module's tkinter names at the fakes (modules that don't have a name are skipped)."""
        for module in modules:
            for attr, fake in (("tk", self.tk), ("tkfont", self.tkfont), ("filedialog", self.filedialog),
                               ("messagebox", self.messagebox), ("ttk", self.ttk)):
                if hasattr(module, attr):
                    monkeypatch.setattr(module, attr, fake)
