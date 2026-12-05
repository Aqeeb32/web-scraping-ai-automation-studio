"""Browser automation with Playwright (Chromium).

Design: Playwright's sync API objects must live in ONE thread, so a dedicated
``BrowserWorker`` thread owns the browser and receives commands through a
queue. It reports back with ``emit(...)``; the GUI passes an ``emit`` that
goes through the UIBridge, so Tkinter widgets are only touched on the main
thread.

Install Chromium once with:   python -m playwright install chromium
"""
import queue
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, scrolledtext, ttk
from typing import Callable

from config import SCREENSHOT_DIR
from core import AppContext

INSTALL_CMD = "python -m playwright install chromium"
FORM_URL = "https://www.selenium.dev/selenium/web/web-form.html"
DUMMY_PASSWORD = "DummyPassw0rd!"  # fake test value - never use real credentials
DROPDOWN_OPTIONS = ["One", "Two", "Three"]


class BrowserWorker(threading.Thread):
    """Owns the Playwright browser. Talk to it with ``submit``."""

    def __init__(self, emit: Callable[[str, str, object], None], headless: bool = True):
        super().__init__(name="browser-worker", daemon=True)
        self.emit = emit
        self.headless = headless
        self.cmds: "queue.Queue[tuple[str, dict]]" = queue.Queue()
        self._pw = self._browser = self._page = None

    def submit(self, cmd: str, **kwargs) -> None:
        self.cmds.put((cmd, kwargs))

    # ---- thread loop ----
    def run(self) -> None:
        while True:
            cmd, kw = self.cmds.get()
            if cmd == "quit":
                self._close(silent=True)
                return
            try:
                getattr(self, f"_do_{cmd}")(**kw)
            except Exception as exc:
                self.emit("error", self._friendly(exc), None)
                self.emit("status", "Error", None)

    @staticmethod
    def _friendly(exc: Exception) -> str:
        text = str(exc)
        if "Executable doesn't exist" in text or "playwright install" in text:
            return f"Chromium is not installed.\nRun this command once:\n  {INSTALL_CMD}"
        if "ERR_NAME_NOT_RESOLVED" in text or "ERR_INTERNET_DISCONNECTED" in text:
            return "Could not reach that website (DNS / network problem)."
        if "Timeout" in text:
            return "The page took too long to respond (timeout)."
        return text.splitlines()[0] if text else repr(exc)

    def _require_page(self):
        if self._page is None:
            raise RuntimeError("The browser is not running. Click 'Launch Browser' first.")
        return self._page

    # ---- commands ----
    def _do_launch(self) -> None:
        if self._browser:
            self.emit("log", "Browser is already running.", None)
            self.emit("status", "Running", None)
            return
        self.emit("status", "Launching...", None)
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise RuntimeError("Playwright is not installed.\nRun: pip install playwright\nthen: " + INSTALL_CMD)
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(headless=self.headless)
        except Exception:
            self._pw.stop(); self._pw = None
            raise
        self._page = self._browser.new_page(viewport={"width": 1280, "height": 800})
        self._page.set_default_timeout(20000)
        self.emit("log", f"Chromium launched ({'headless' if self.headless else 'visible'}).", None)
        self.emit("status", "Running", None)

    def _do_open(self, url: str) -> None:
        page = self._require_page()
        self.emit("status", "Loading page...", None)
        page.goto(url, wait_until="domcontentloaded")
        self.emit("log", f"Opened {url}", None)
        self.emit("status", "Running", None)

    def _do_title(self) -> None:
        title = self._require_page().title()
        self.emit("title", f"Page title: {title}", title)

    def _do_screenshot(self, prefix: str = "screenshot") -> None:
        page = self._require_page()
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        path = SCREENSHOT_DIR / f"{prefix}_{datetime.now():%Y%m%d_%H%M%S}.png"
        page.screenshot(path=str(path))
        self.emit("screenshot", f"Screenshot saved: {path}", str(path))

    def _do_form(self, text: str, option: str) -> None:
        """Fill the Selenium demo form, submit it, read the confirmation."""
        if self._page is None:
            self._do_launch()
        page = self._require_page()
        self.emit("progress", "1/6 Opening the demo form...", None)
        page.goto(FORM_URL, wait_until="domcontentloaded")
        self.emit("progress", "2/6 Filling the text field...", None)
        page.fill("#my-text-id", text)
        self.emit("progress", "3/6 Filling the password field (dummy value)...", None)
        page.fill("input[name='my-password']", DUMMY_PASSWORD)
        self.emit("progress", f"4/6 Selecting dropdown option '{option}'...", None)
        page.select_option("select[name='my-select']", label=option)
        self.emit("progress", "5/6 Clicking Submit...", None)
        page.click("button[type='submit']")
        page.wait_for_url("**/submitted-form.html*")
        self.emit("progress", "6/6 Reading the confirmation...", None)
        heading = page.inner_text("h1").strip()
        message = page.inner_text("#message").strip()
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        shot = SCREENSHOT_DIR / f"form_result_{datetime.now():%Y%m%d_%H%M%S}.png"
        page.screenshot(path=str(shot))
        self.emit("form_result", f"{heading}\n{message}\nURL: {page.url}\nScreenshot: {shot}", str(shot))
        self.emit("status", "Running", None)

    def _close(self, silent: bool = False) -> None:
        for obj, meth in ((self._page, "close"), (self._browser, "close"), (self._pw, "stop")):
            try:
                if obj:
                    getattr(obj, meth)()
            except Exception:
                pass
        self._page = self._browser = self._pw = None

    def _do_close(self) -> None:
        self._close()
        self.emit("log", "Browser closed.", None)
        self.emit("status", "Closed", None)


class BrowserTab(ttk.Frame):
    def __init__(self, parent, ctx: AppContext):
        super().__init__(parent)
        self.ctx = ctx
        self.worker: BrowserWorker | None = None
        self._build()

    def _build(self) -> None:
        ttk.Label(self, text="Browser Automation", style="Title.TLabel").pack(anchor="w", padx=16, pady=(14, 2))
        ttk.Label(self, text="Control a real Chromium browser with Playwright.",
                  style="Sub.TLabel").pack(anchor="w", padx=16)

        row = ttk.Frame(self); row.pack(fill="x", padx=16, pady=10)
        ttk.Label(row, text="URL:").pack(side="left")
        self.url_var = tk.StringVar(value=self.ctx.settings["default_url"])
        ttk.Entry(row, textvariable=self.url_var).pack(side="left", fill="x", expand=True, padx=8)
        self.show_var = tk.BooleanVar(value=not self.ctx.settings.get("headless", True))
        ttk.Checkbutton(row, text="Show browser window", variable=self.show_var).pack(side="left")

        row2 = ttk.Frame(self); row2.pack(fill="x", padx=16)
        for text, cmd in (("Launch Browser", self.on_launch), ("Open Website", self.on_open),
                          ("Extract Page Title", self.on_title), ("Take Screenshot", self.on_shot),
                          ("Close Browser", self.on_close)):
            ttk.Button(row2, text=text, command=cmd).pack(side="left", padx=(0, 6))

        st = ttk.Frame(self); st.pack(fill="x", padx=16, pady=8)
        ttk.Label(st, text="Browser status:").pack(side="left")
        self.status_var = tk.StringVar(value="Not started")
        ttk.Label(st, textvariable=self.status_var, font=("Segoe UI", 10, "bold")).pack(side="left", padx=6)
        self.progress = ttk.Progressbar(st, mode="indeterminate", length=140)
        self.progress.pack(side="right")

        ttk.Label(self, text=f"First time only - install Chromium:  {INSTALL_CMD}",
                  style="Sub.TLabel").pack(anchor="w", padx=16)

        form = ttk.LabelFrame(self, text="Form Automation (selenium.dev demo form - dummy data only)")
        form.pack(fill="x", padx=16, pady=10)
        ttk.Label(form, text="Test text:").grid(row=0, column=0, padx=8, pady=6, sticky="w")
        self.text_var = tk.StringVar(value="Hello from Web Scraping Studio")
        ttk.Entry(form, textvariable=self.text_var, width=36).grid(row=0, column=1, padx=4)
        ttk.Label(form, text="Dropdown:").grid(row=0, column=2, padx=8)
        self.opt_var = tk.StringVar(value=DROPDOWN_OPTIONS[1])
        ttk.Combobox(form, textvariable=self.opt_var, values=DROPDOWN_OPTIONS,
                     state="readonly", width=10).grid(row=0, column=3)
        self.btn_form = ttk.Button(form, text="Run Form Automation", style="Accent.TButton", command=self.on_form)
        self.btn_form.grid(row=0, column=4, padx=12, pady=6)
        self.prog_var = tk.StringVar(value="Progress: idle")
        ttk.Label(form, textvariable=self.prog_var).grid(row=1, column=0, columnspan=5, sticky="w", padx=8, pady=(0, 6))

        ttk.Label(self, text="Output:").pack(anchor="w", padx=16)
        self.out = scrolledtext.ScrolledText(self, height=9, wrap="word", state="disabled")
        self.out.pack(fill="both", expand=True, padx=16, pady=(2, 14))

    # ---- worker plumbing ----
    def _emit(self, kind: str, msg: str, data) -> None:
        """Called from the worker thread -> hop to the main thread."""
        self.ctx.bridge.call(self._on_event, kind, msg, data)

    def _ensure_worker(self) -> BrowserWorker:
        if self.worker is None or not self.worker.is_alive():
            self.worker = BrowserWorker(self._emit, headless=not self.show_var.get())
            self.worker.start()
        return self.worker

    def _print(self, text: str) -> None:
        self.out.config(state="normal")
        self.out.insert("end", f"{datetime.now():%H:%M:%S}  {text}\n")
        self.out.see("end")
        self.out.config(state="disabled")

    def _on_event(self, kind: str, msg: str, data) -> None:  # main thread
        if kind == "status":
            self.status_var.set(msg)
            busy = msg.endswith("...")
            (self.progress.start(12) if busy else self.progress.stop())
            if not busy:
                self.btn_form.config(state="normal")
        elif kind == "error":
            self._print(f"ERROR: {msg}")
            self.ctx.log.add(msg.splitlines()[0], "ERROR")
            self.prog_var.set("Progress: failed")
            self.btn_form.config(state="normal")
            messagebox.showerror("Browser error", msg)
        elif kind == "progress":
            self.prog_var.set(f"Progress: {msg}")
            self._print(msg)
        elif kind == "form_result":
            self.prog_var.set("Progress: complete")
            self._print("FORM RESULT:\n" + msg)
            self.ctx.log.add("Form automation completed")
        else:
            self._print(msg)
            self.ctx.log.add(msg.splitlines()[0])

    # ---- buttons ----
    def _send(self, cmd: str, **kw) -> None:
        self._ensure_worker().submit(cmd, **kw)

    def on_launch(self) -> None:
        self._send("launch")

    def on_open(self) -> None:
        url = self.url_var.get().strip()
        if not url.startswith(("http://", "https://", "file://")):
            messagebox.showwarning("Invalid URL", "URL must start with http:// or https://")
            return
        self._send("open", url=url)

    def on_title(self) -> None:
        self._send("title")

    def on_shot(self) -> None:
        self._send("screenshot")

    def on_close(self) -> None:
        if self.worker and self.worker.is_alive():
            self.worker.submit("close")
        else:
            self.status_var.set("Closed")

    def on_form(self) -> None:
        text = self.text_var.get().strip()
        if not text:
            messagebox.showwarning("Missing text", "Please enter some test text.")
            return
        self.btn_form.config(state="disabled")
        self.status_var.set("Running form...")
        self.progress.start(12)
        self._send("form", text=text, option=self.opt_var.get())

    def shutdown(self) -> None:
        if self.worker and self.worker.is_alive():
            self.worker.submit("quit")
            self.worker.join(timeout=5)
