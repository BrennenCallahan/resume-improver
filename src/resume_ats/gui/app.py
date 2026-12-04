"""The tkinter window: upload a resume, review scores, download the improved file."""

from __future__ import annotations

import os
import shutil
import tempfile
import traceback

from ..compat import IS_WINDOWS
from ..export.text import to_text
from ..pipeline import process
from ..profiles import CATEGORIES, CATEGORY_LABELS
from ..readers.pdf import PdfSupportMissing
from ..report.common import extracted_lines, ranked_tips
from ..rewrite.interactive import METRIC_QUESTION
from ..scoring.engine import grade
from ..textutil import shorten
from .errors import show_fatal
from .installer import install_pypdf

try:                                     # tkinter ships with Python on Windows; the CLI works without it
    import tkinter as tk
    import tkinter.font as tkfont
    from tkinter import filedialog, messagebox, ttk
except ImportError:                      # pragma: no cover
    tk = tkfont = filedialog = messagebox = ttk = None  # type: ignore


def _plain(s):
    """Window text: swap symbols that some Windows fonts lack for words."""
    return s.replace("✓", "yes").replace("✗", "no").replace("→", "->")


class ResumeApp:
    """Upload a resume, see the scores, download the improved file."""

    GOOD, OK, BAD = "#1a7f37", "#9a6700", "#cf222e"

    def __init__(self, root):
        self.root = root
        self.resume_path = ""
        self.jd_path = ""
        self.result = None
        self.skip_all = False
        self.workdir = tempfile.mkdtemp(prefix="resume_ats_")
        win = IS_WINDOWS

        family = "Segoe UI" if win else tkfont.nametofont("TkDefaultFont").actual("family")
        self.f_body = tkfont.Font(family=family, size=10)
        self.f_bold = tkfont.Font(family=family, size=10, weight="bold")
        self.f_title = tkfont.Font(family=family, size=20, weight="bold")
        self.f_big = tkfont.Font(family=family, size=32, weight="bold")
        self.f_mono = tkfont.nametofont("TkFixedFont").copy()
        if win:
            self.f_mono.configure(family="Consolas", size=10)

        style = ttk.Style(root)
        theme = "vista" if win else "clam"
        if theme in style.theme_names():
            style.theme_use(theme)
        style.configure("TButton", padding=(12, 6), font=self.f_body)
        style.configure("Primary.TButton", padding=(16, 9), font=self.f_bold)
        style.configure("Treeview", rowheight=26, font=self.f_body)
        style.configure("Treeview.Heading", font=self.f_bold)

        root.title("Resume ATS Checker")
        outer = ttk.Frame(root, padding=18)
        outer.pack(fill="both", expand=True)

        ttk.Label(outer, text="Resume ATS Checker", font=self.f_title).pack(anchor="w")
        ttk.Label(outer, font=self.f_body, wraplength=800, justify="left",
                  text="Upload your resume (PDF, Word or text). You'll get a score, suggestions, and an "
                       "improved file to download.").pack(anchor="w", pady=(2, 14))

        row = ttk.Frame(outer)
        row.pack(fill="x")
        self.upload_btn = ttk.Button(row, text="Upload resume...", style="Primary.TButton",
                                     command=self.choose_resume)
        self.upload_btn.pack(side="left")
        self.file_lbl = ttk.Label(row, text="No file chosen yet", font=self.f_body)
        self.file_lbl.pack(side="left", padx=14)

        row2 = ttk.Frame(outer)
        row2.pack(fill="x", pady=(8, 0))
        self.jd_btn = ttk.Button(row2, text="Add a job description (optional)...", command=self.choose_jd)
        self.jd_btn.pack(side="left")
        self.jd_lbl = ttk.Label(row2, text="Used for a real keyword-match score", font=self.f_body)
        self.jd_lbl.pack(side="left", padx=14)
        self.jd_clear = ttk.Button(row2, text="Remove", command=self.clear_jd)
        self.jd_clear.state(["disabled"])
        self.jd_clear.pack(side="left")

        # The button bar is packed to the bottom BEFORE the expanding tabs, so a short window clips the tabs
        # and never the Download button.
        bar = ttk.Frame(outer)
        bar.pack(side="bottom", fill="x")
        self.dl_pdf = ttk.Button(bar, text="Download improved resume (PDF)", style="Primary.TButton",
                                 command=lambda: self.download("pdf"))
        self.dl_pdf.pack(side="left")
        self.dl_docx = ttk.Button(bar, text="Word (.docx)", command=lambda: self.download("docx"))
        self.dl_docx.pack(side="left", padx=(8, 0))
        self.dl_txt = ttk.Button(bar, text="Text (.txt)", command=lambda: self.download("txt"))
        self.dl_txt.pack(side="left", padx=(8, 0))
        self.dl_report = ttk.Button(bar, text="Report (.md)", command=lambda: self.download("report"))
        self.dl_report.pack(side="left", padx=(8, 0))
        self.fill_btn = ttk.Button(bar, text="Add my real numbers...", command=self.fill_gaps)
        self.fill_btn.pack(side="right")
        for b in (self.dl_pdf, self.dl_docx, self.dl_txt, self.dl_report, self.fill_btn):
            b.state(["disabled"])

        self.status = ttk.Label(outer, text="", font=self.f_body, wraplength=800, justify="left")
        self.status.pack(anchor="w", pady=(10, 0))

        cards = ttk.Frame(outer)
        cards.pack(fill="x", pady=(10, 4))
        box1 = ttk.LabelFrame(cards, text=" Your resume ", padding=(22, 2))
        box1.pack(side="left")
        self.before_num = ttk.Label(box1, text="--", font=self.f_big, width=5, anchor="center")
        self.before_num.pack()
        self.before_grade = ttk.Label(box1, text=" ", font=self.f_body)
        self.before_grade.pack()
        ttk.Label(cards, text="  ->  ", font=self.f_big).pack(side="left")
        box2 = ttk.LabelFrame(cards, text=" Improved version ", padding=(22, 2))
        box2.pack(side="left")
        self.after_num = ttk.Label(box2, text="--", font=self.f_big, width=5, anchor="center")
        self.after_num.pack()
        self.after_grade = ttk.Label(box2, text=" ", font=self.f_body)
        self.after_grade.pack()
        self.summary_lbl = ttk.Label(cards, text="", font=self.f_body, wraplength=330, justify="left")
        self.summary_lbl.pack(side="left", padx=20)

        self.nb = ttk.Notebook(outer)
        self.nb.pack(fill="both", expand=True, pady=(8, 10))

        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text="  Scores  ")
        self.tree = ttk.Treeview(tab, columns=("before", "after", "note"), show="tree headings",
                                 selectmode="none")
        self.tree.heading("#0", text="Category")
        self.tree.heading("before", text="Before")
        self.tree.heading("after", text="After")
        self.tree.heading("note", text="What was found")
        self.tree.column("#0", width=270, stretch=False)
        self.tree.column("before", width=70, anchor="center", stretch=False)
        self.tree.column("after", width=70, anchor="center", stretch=False)
        self.tree.column("note", width=400, stretch=True)
        for tag, color in (("good", self.GOOD), ("ok", self.OK), ("bad", self.BAD)):
            self.tree.tag_configure(tag, foreground=color)
        self.tree.tag_configure("group", font=self.f_bold)
        tsb = ttk.Scrollbar(tab, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tsb.set)
        tsb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)

        self.t_tips = self._text_tab("  Suggestions  ", self.f_body)
        self.t_changes = self._text_tab("  Changes & to-do  ", self.f_body)
        self.t_preview = self._text_tab("  Improved resume preview  ", self.f_mono)

        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self.on_error
        root.update_idletasks()
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(940, sw - 60), min(780, sh - 110)          # never taller/wider than a small laptop screen
        root.minsize(min(760, w), min(560, h))
        root.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 3)))

    # ---- small helpers ----------------------------------------------------------------------------

    def _text_tab(self, title, font):
        frame = ttk.Frame(self.nb)
        self.nb.add(frame, text=title)
        txt = tk.Text(frame, wrap="word", font=font, padx=12, pady=8, relief="flat", height=10)
        sb = ttk.Scrollbar(frame, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set, state="disabled")
        txt.tag_configure("h", font=self.f_bold, spacing1=10, spacing3=3)
        sb.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        return txt

    @staticmethod
    def _write(widget, parts):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        for text, tag in parts:
            if tag:
                widget.insert("end", text, tag)
            else:
                widget.insert("end", text)
        widget.configure(state="disabled")
        widget.yview_moveto(0)

    def set_status(self, text):
        self.status.configure(text=text)

    def _busy(self, on, text=""):
        self.root.configure(cursor="watch" if on else "")
        self.set_status(text)
        self.root.update()

    def _band(self, x):
        return "good" if x >= 85 else "ok" if x >= 70 else "bad"

    def _color(self, x):
        return {"good": self.GOOD, "ok": self.OK, "bad": self.BAD}[self._band(x)]

    # ---- choosing files ---------------------------------------------------------------------------

    def choose_resume(self):
        kw: dict = {}
        if self.resume_path:
            kw["initialdir"] = os.path.dirname(self.resume_path)
        path = filedialog.askopenfilename(
            parent=self.root, title="Choose your resume",
            filetypes=[("Resumes", ("*.pdf", "*.docx", "*.txt", "*.md")), ("PDF", "*.pdf"),
                       ("Word", "*.docx"), ("Text", ("*.txt", "*.md")), ("All files", "*.*")], **kw)
        if not path:
            return
        self.resume_path = os.path.normpath(path)
        self.file_lbl.configure(text=os.path.basename(self.resume_path))
        self.analyze()

    def choose_jd(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Choose the job description",
            filetypes=[("Job descriptions", ("*.txt", "*.md", "*.docx", "*.pdf")), ("All files", "*.*")])
        if not path:
            return
        self.jd_path = os.path.normpath(path)
        self.jd_lbl.configure(text=os.path.basename(self.jd_path))
        self.jd_clear.state(["!disabled"])
        if self.resume_path:
            self.analyze()

    def clear_jd(self):
        self.jd_path = ""
        self.jd_lbl.configure(text="Used for a real keyword-match score")
        self.jd_clear.state(["disabled"])
        if self.resume_path:
            self.analyze()

    def fill_gaps(self):
        self.analyze(interactive=True)

    # ---- running the analysis -----------------------------------------------------------------------

    def analyze(self, interactive=False):
        if not self.resume_path:
            return
        self.skip_all = False
        self._busy(True, "Re-running with your answers..." if interactive else "Analyzing your resume...")
        res, problem, need_pdf = None, None, False
        try:
            res = process(self.resume_path, out_dir=self.workdir, jd_path=self.jd_path,
                          asker=self if interactive else None)
        except PdfSupportMissing:
            need_pdf = True
        except SystemExit as exc:
            problem = ("Couldn't read that file", str(exc.code))
        except Exception:
            problem = ("Something went wrong", traceback.format_exc()[-1400:])
        finally:
            self._busy(False)
        if need_pdf:
            if self.offer_pdf_install():
                self.analyze(interactive)
            return
        if problem:
            self.set_status(problem[0] + ".")
            messagebox.showerror(problem[0], problem[1], parent=self.root)
            return
        if res is not None:
            self.show(res)

    def offer_pdf_install(self):
        if not messagebox.askyesno(
                "PDF support needed",
                "Reading PDF files needs a small free add-on called 'pypdf'.\n\n"
                "Install it now? (Needs an internet connection and takes a few seconds.)", parent=self.root):
            self.set_status("PDF support isn't installed. Try a Word (.docx) or text file instead.")
            return False
        import threading
        out = {}

        def work():
            out["r"] = install_pypdf()
        th = threading.Thread(target=work, daemon=True)
        th.start()
        self.root.configure(cursor="watch")
        self.set_status("Installing PDF support (this can take a minute)...")
        while th.is_alive():
            self.root.update()
            th.join(0.1)
        self.root.configure(cursor="")
        ok, detail = out.get("r", (False, "The installer did not finish."))
        if ok:
            self.set_status("PDF support installed.")
            return True
        self.set_status("Couldn't install PDF support.")
        messagebox.showerror("Couldn't install PDF support",
                             "%s\n\nYou can install it yourself: open Command Prompt and run\n"
                             "    py -m pip install pypdf" % detail, parent=self.root)
        return False

    # ---- questions (the 'Add my real numbers' flow) ----------------------------------------------------

    def ask_metric(self, sentence, where):
        return self.ask("%s\n\n\"%s\"\n\n%s" % (shorten(where, 50), sentence, METRIC_QUESTION))

    def ask(self, prompt):
        if self.skip_all:
            return ""
        text = prompt
        dlg = tk.Toplevel(self.root)
        dlg.title("A quick question")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        ttk.Label(dlg, text=text, font=self.f_body, wraplength=500, justify="left").pack(
            padx=18, pady=(18, 8), anchor="w")
        var = tk.StringVar()
        entry = ttk.Entry(dlg, textvariable=var, width=64)
        entry.pack(padx=18, pady=4, fill="x")
        ttk.Label(dlg, text="Only enter facts that are true. Leave it blank to skip.",
                  font=self.f_body).pack(padx=18, anchor="w")
        answer = [""]

        def done(value=None):
            answer[0] = var.get() if value is None else value
            dlg.destroy()

        def skip_everything():
            self.skip_all = True
            done("")
        btns = ttk.Frame(dlg)
        btns.pack(padx=18, pady=(12, 16), fill="x")
        ttk.Button(btns, text="Add", style="Primary.TButton", command=done).pack(side="left")
        ttk.Button(btns, text="Skip", command=lambda: done("")).pack(side="left", padx=8)
        ttk.Button(btns, text="Skip all questions", command=skip_everything).pack(side="right")
        dlg.bind("<Return>", lambda e: done())
        dlg.bind("<Escape>", lambda e: done(""))
        dlg.protocol("WM_DELETE_WINDOW", lambda: done(""))
        dlg.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - dlg.winfo_reqwidth()) // 2)
        y = self.root.winfo_rooty() + 120
        dlg.geometry("+%d+%d" % (x, y))
        entry.focus_set()
        dlg.wait_visibility()
        dlg.grab_set()
        self.root.wait_window(dlg)
        return answer[0]

    # ---- showing results --------------------------------------------------------------------------

    def _set_score(self, num, grade_lbl, x):
        num.configure(text="%.1f" % x, foreground=self._color(x))
        grade_lbl.configure(text="Grade %s" % grade(x))

    def show(self, res):
        self.result = res
        an, an2, imp = res.an, res.an2, res.imp
        self._set_score(self.before_num, self.before_grade, an.overall)
        if an2 is not None:
            self._set_score(self.after_num, self.after_grade, an2.overall)
        self.summary_lbl.configure(text="Average of %d simulated ATS systems.\n%s" % (
            len(res.profiles),
            "Keyword score is based on your job description." if res.jd_used else
            "Add a job description for a real keyword-match score."))

        t = self.tree
        t.delete(*t.get_children())

        def add(label, before, after, note="", tag=""):
            ref = after if after is not None else before
            shown = tag or (self._band(ref) if ref is not None else "")
            t.insert("", "end", text=label, tags=(shown,) if shown else (), values=(
                "%.1f" % before if before is not None else "",
                "%.1f" % after if after is not None else "", _plain(note)))
        add("Simulated ATS systems", None, None, tag="group")
        for name, score in an.profile_scores.items():
            add("   " + name, score, an2.profile_scores[name] if an2 else None)
        add("Categories", None, None, tag="group")
        for c in CATEGORIES:
            add("   " + CATEGORY_LABELS[c], an.cats[c].score, an2.cats[c].score if an2 else None,
                an.cats[c].notes)

        parts = []
        cats = ranked_tips(an)
        if not cats:
            parts.append(("Nothing major to fix. Your resume already reads well to an ATS.\n", ""))
        for c in cats:
            parts.append(("%s   (up to +%.1f points overall)\n" % (CATEGORY_LABELS[c], an.gains[c]), "h"))
            parts += [("  •  %s\n" % tip, "") for tip in an.cats[c].tips]
        self._write(self.t_tips, parts)

        parts = [("What an ATS reads from your resume\n", "h")]
        parts += [("  •  %s\n" % _plain(line), "") for line in extracted_lines(an.parsed)]
        if imp is not None:
            parts.append(("\nWhat the rewrite changed\n", "h"))
            parts += [("  •  %s\n" % n, "") for n in imp.notes]
            if imp.changes:
                parts.append(("\nBullets that were reworded (check each is still accurate)\n", "h"))
                for before, after in imp.changes[:40]:
                    parts.append(("  Before:  %s\n  After:   %s\n\n" % (before, after), ""))
            parts.append(("\nStill needs YOUR input (the tool never invents facts)\n", "h"))
            parts += [("  •  %s\n" % item, "") for item in (imp.todo or ["Nothing outstanding."])]
            if imp.dropped:
                parts.append(("\nPlease check: these original lines may not have carried over\n", "h"))
                parts += [("  !  %s\n" % line, "") for line in imp.dropped]
        self._write(self.t_changes, parts)

        self._write(self.t_preview, [(to_text(imp.struct) if imp is not None else "", "")])

        for key, btn in (("pdf", self.dl_pdf), ("docx", self.dl_docx), ("txt", self.dl_txt),
                         ("report", self.dl_report)):
            btn.state(["!disabled"] if key in res.paths else ["disabled"])
        self.fill_btn.state(["!disabled"] if imp is not None else ["disabled"])
        if res.doc.flags.get("image_only"):
            self.set_status("Warning: this PDF has no selectable text, so an ATS would see an empty resume.")
        else:
            self.set_status("Done. Download the improved PDF below. If you want to fill in the items on the "
                            "'Changes & to-do' tab first, use the Word (.docx) version, which you can edit.")

    # ---- downloading ---------------------------------------------------------------------------------

    def download(self, kind):
        res = self.result
        src = res.paths.get(kind) if res else None
        if not src or not os.path.exists(src):
            messagebox.showinfo("Nothing to download", "Upload a resume first.", parent=self.root)
            return
        ext = os.path.splitext(src)[1]
        types = {".pdf": [("PDF document", "*.pdf")], ".docx": [("Word document", "*.docx")],
                 ".txt": [("Text file", "*.txt")], ".md": [("Markdown", "*.md")]}
        kw: dict = {}
        if self.resume_path:
            kw["initialdir"] = os.path.dirname(self.resume_path)
        dest = filedialog.asksaveasfilename(
            parent=self.root, title="Save as", defaultextension=ext, initialfile=os.path.basename(src),
            filetypes=types.get(ext, [("All files", "*.*")]), **kw)
        if not dest:
            return
        try:
            shutil.copyfile(src, dest)
        except OSError as exc:
            messagebox.showerror("Couldn't save the file",
                                 "%s\n\nIf the file is open in Word, close it and try again." % exc,
                                 parent=self.root)
            return
        self.set_status("Saved: %s" % os.path.normpath(dest))

    # ---- housekeeping ---------------------------------------------------------------------------------

    def on_error(self, exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))[-1500:]
        try:
            messagebox.showerror("Something went wrong", text, parent=self.root)
        except Exception:
            show_fatal(text)

    def close(self):
        shutil.rmtree(self.workdir, ignore_errors=True)
        self.root.destroy()
