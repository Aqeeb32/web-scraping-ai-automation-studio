"""HTML Element Inspector: fetch a page and test CSS selectors with BeautifulSoup."""
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

from bs4 import BeautifulSoup

from core import AppContext, run_in_thread
from scraper import ScrapeError, fetch_html, make_session

EXAMPLE_SELECTORS = [
    ("h1", "Main page heading"),
    (".quote", "Every quote block"),
    (".author", "Author names"),
    ("span.text", "Quote text only"),
    ("a.tag", "All tag links"),
    ("li.next > a", "The Next page link"),
    ("div.quote:nth-of-type(1)", "First quote only"),
]


class InspectError(Exception):
    pass


def inspect_html(html: str, selector: str) -> list:
    """Return elements matching ``selector``. Raises InspectError on bad selectors."""
    if not selector.strip():
        raise InspectError("Please enter a CSS selector.")
    soup = BeautifulSoup(html, "html.parser")
    try:
        return soup.select(selector)
    except Exception as exc:  # soupsieve raises SelectorSyntaxError (a ValueError subclass)
        raise InspectError(f"Invalid CSS selector '{selector}':\n{exc}")


def inspect_url(url: str, selector: str, settings: dict) -> list:
    status, html = fetch_html(make_session(settings), url, settings["request_timeout"])
    if status >= 400:
        raise ScrapeError(f"The website answered with HTTP {status}.")
    return inspect_html(html, selector)


class InspectorTab(ttk.Frame):
    def __init__(self, parent, ctx: AppContext):
        super().__init__(parent)
        self.ctx = ctx
        ttk.Label(self, text="HTML Element Inspector", style="Title.TLabel").pack(anchor="w", padx=16, pady=(14, 2))
        ttk.Label(self, text="Test CSS selectors on any page before you write scraping code.",
                  style="Sub.TLabel").pack(anchor="w", padx=16)

        form = ttk.Frame(self); form.pack(fill="x", padx=16, pady=10)
        form.columnconfigure(1, weight=1)
        ttk.Label(form, text="URL:").grid(row=0, column=0, sticky="w", pady=3)
        self.url_var = tk.StringVar(value=ctx.settings["default_url"])
        ttk.Entry(form, textvariable=self.url_var).grid(row=0, column=1, sticky="ew", padx=8)
        ttk.Label(form, text="CSS selector:").grid(row=1, column=0, sticky="w", pady=3)
        self.sel_var = tk.StringVar(value=".quote")
        self.sel_combo = ttk.Combobox(form, textvariable=self.sel_var,
                                      values=[s for s, _ in EXAMPLE_SELECTORS])
        self.sel_combo.grid(row=1, column=1, sticky="ew", padx=8)
        self.btn = ttk.Button(form, text="Inspect Elements", style="Accent.TButton", command=self.on_inspect)
        self.btn.grid(row=1, column=2, padx=4)

        hint = "Examples:  " + "   |   ".join(f"{s}  ({d})" for s, d in EXAMPLE_SELECTORS[:5])
        ttk.Label(self, text=hint, style="Sub.TLabel", wraplength=900).pack(anchor="w", padx=16)

        bar = ttk.Frame(self); bar.pack(fill="x", padx=16, pady=6)
        self.count_var = tk.StringVar(value="Matching elements: 0")
        ttk.Label(bar, textvariable=self.count_var, font=("Segoe UI", 10, "bold")).pack(side="left")
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=140)
        self.progress.pack(side="right")

        panes = ttk.PanedWindow(self, orient="horizontal"); panes.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        left = ttk.LabelFrame(panes, text="Extracted text")
        self.text_out = scrolledtext.ScrolledText(left, wrap="word", height=10)
        self.text_out.pack(fill="both", expand=True, padx=6, pady=6)
        right = ttk.LabelFrame(panes, text="Matching HTML")
        self.html_out = scrolledtext.ScrolledText(right, wrap="none", height=10, font=("Consolas", 9))
        self.html_out.pack(fill="both", expand=True, padx=6, pady=6)
        panes.add(left, weight=1); panes.add(right, weight=1)

    def on_inspect(self) -> None:
        url, sel = self.url_var.get().strip(), self.sel_var.get().strip()
        self.btn.config(state="disabled"); self.progress.start(12)
        self.ctx.log.add(f"Inspecting '{sel}' on {url}")

        def work():
            try:
                els = inspect_url(url, sel, self.ctx.settings)
                self.ctx.bridge.call(self._done, els)
            except (ScrapeError, InspectError) as exc:
                self.ctx.bridge.call(self._fail, str(exc))
            except Exception as exc:
                self.ctx.bridge.call(self._fail, f"Unexpected error: {exc}")
        run_in_thread(work, name="inspect")

    def _finish(self) -> None:
        self.btn.config(state="normal"); self.progress.stop()

    def _done(self, els: list) -> None:
        self._finish()
        self.text_out.delete("1.0", "end"); self.html_out.delete("1.0", "end")
        for i, el in enumerate(els, 1):
            self.text_out.insert("end", f"[{i}] {el.get_text(' ', strip=True)}\n\n")
            self.html_out.insert("end", f"<!-- {i} -->\n{el.prettify()}\n")
        self.count_var.set(f"Matching elements: {len(els)}")
        self.ctx.log.add(f"Inspector found {len(els)} element(s)")
        if not els:
            self.text_out.insert("end", "No elements matched this selector.")

    def _fail(self, msg: str) -> None:
        self._finish()
        self.ctx.log.add(msg.splitlines()[0], "ERROR")
        messagebox.showerror("Inspector error", msg)
