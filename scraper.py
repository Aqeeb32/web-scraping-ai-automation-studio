"""Website scraper: Fetch Website (Task 1), Scrape Quotes (Task 2),
Scrape All Pages with pagination + Stop (Task 3).

Backend functions are plain Python (no Tkinter) so they are easy to test
and reusable by the Scheduler. ``ScraperTab`` is the GUI.
"""
import re
import threading
import time
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
from typing import Callable
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from core import AppContext, run_in_thread
from exporter import ExportBar


# --------------------------------------------------------------------------
# Backend
# --------------------------------------------------------------------------
class ScrapeError(Exception):
    """Friendly error shown to the user."""


def make_session(settings: dict) -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": settings.get("user_agent", "WebScrapingStudio/1.0")})
    return s


def fetch_html(session: requests.Session, url: str, timeout: float = 15) -> tuple[int, str]:
    """GET a URL. Returns (status_code, html). Raises ScrapeError on failures."""
    if not re.match(r"^https?://", url or "", re.I):
        raise ScrapeError("Please enter a full URL starting with http:// or https://")
    try:
        resp = session.get(url, timeout=timeout)
    except requests.Timeout:
        raise ScrapeError(f"The request timed out after {timeout} seconds.")
    except requests.ConnectionError as exc:
        raise ScrapeError(f"Could not connect to the website.\n{exc}")
    except requests.RequestException as exc:
        raise ScrapeError(f"Request failed: {exc}")
    return resp.status_code, resp.text


def get_title(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    return soup.title.get_text(strip=True) if soup.title else "(no <title> found)"


def parse_quotes(html: str, base_url: str = "") -> tuple[list[dict], str | None]:
    """Extract quotes from one page. Missing elements never crash the parser.

    Returns (records, absolute_url_of_next_page_or_None).
    """
    soup = BeautifulSoup(html, "html.parser")
    records = []
    for block in soup.select("div.quote"):
        text_el = block.select_one("span.text")
        author_el = block.select_one("small.author")
        records.append({
            "quote": text_el.get_text(strip=True) if text_el else "(missing quote)",
            "author": author_el.get_text(strip=True) if author_el else "(unknown)",
            "tags": [a.get_text(strip=True) for a in block.select("div.tags a.tag")],
        })
    nxt = soup.select_one("li.next > a[href]")
    next_url = urljoin(base_url, nxt["href"]) if nxt else None
    return records, next_url


def scrape_single_page(session, url, timeout=15) -> list[dict]:
    status, html = fetch_html(session, url, timeout)
    if status >= 400:
        raise ScrapeError(f"The website answered with HTTP {status}.")
    records, _ = parse_quotes(html, url)
    return records


def scrape_all_pages(session, start_url: str, cancel: threading.Event,
                     timeout: float = 15, delay: float = 1.0, max_pages: int = 50,
                     on_progress: Callable[[int, int, list[dict]], None] | None = None,
                     ) -> tuple[list[dict], int, str]:
    """Follow the Next link until none exists (or Stop / max_pages).

    Returns (records, pages_scraped, reason). ``reason`` is one of
    'finished', 'stopped', 'max_pages', or 'error: ...' (partial results kept).
    """
    records: list[dict] = []
    url: str | None = start_url
    pages = 0
    seen = set()
    while url:
        if cancel.is_set():
            return records, pages, "stopped"
        if url in seen or pages >= max_pages:
            return records, pages, "max_pages" if pages >= max_pages else "finished"
        seen.add(url)
        try:
            status, html = fetch_html(session, url, timeout)
            if status >= 400:
                raise ScrapeError(f"HTTP {status} on {url}")
        except ScrapeError as exc:
            if pages == 0:
                raise
            return records, pages, f"error: {exc}"
        page_records, url = parse_quotes(html, url)
        records.extend(page_records)
        pages += 1
        if on_progress:
            on_progress(pages, len(records), page_records)
        if url:
            # polite delay, but wake up immediately if Stop is pressed
            if cancel.wait(timeout=delay):
                return records, pages, "stopped"
    return records, pages, "finished"


def build_scheduler_tasks(ctx: AppContext) -> dict[str, Callable[[], str]]:
    """Existing scraping tasks that the Scheduler can run (worker thread)."""
    def task_single() -> str:
        s = make_session(ctx.settings)
        recs = scrape_single_page(s, ctx.settings["default_url"], ctx.settings["request_timeout"])
        ctx.bridge.call(ctx.store.set_records, recs)
        return f"Scraped {len(recs)} quotes (1 page)"

    def task_all() -> str:
        s = make_session(ctx.settings)
        recs, pages, reason = scrape_all_pages(
            s, ctx.settings["default_url"], threading.Event(),
            ctx.settings["request_timeout"], ctx.settings["request_delay"],
            ctx.settings["max_pages"])
        ctx.bridge.call(ctx.store.set_records, recs)
        return f"Scraped {len(recs)} quotes from {pages} pages ({reason})"

    return {"Scrape Quotes (first page)": task_single, "Scrape All Pages": task_all}


# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------
class ScraperTab(ttk.Frame):
    def __init__(self, parent, ctx: AppContext):
        super().__init__(parent)
        self.ctx = ctx
        self.cancel_event = threading.Event()
        self.busy = False
        self._build()
        ctx.store.subscribe(self.refresh_table)

    # ---- layout ----
    def _build(self) -> None:
        ttk.Label(self, text="Website Scraper", style="Title.TLabel").pack(anchor="w", padx=16, pady=(14, 2))
        ttk.Label(self, text="Fetch raw HTML, scrape quotes, or crawl every page automatically.",
                  style="Sub.TLabel").pack(anchor="w", padx=16)

        row = ttk.Frame(self); row.pack(fill="x", padx=16, pady=10)
        ttk.Label(row, text="URL:").pack(side="left")
        self.url_var = tk.StringVar(value=self.ctx.settings["default_url"])
        ttk.Entry(row, textvariable=self.url_var).pack(side="left", fill="x", expand=True, padx=8)
        self.btn_fetch = ttk.Button(row, text="Fetch Website", command=self.on_fetch)
        self.btn_fetch.pack(side="left", padx=2)
        ttk.Button(row, text="Clear", command=self.on_clear).pack(side="left", padx=2)

        row2 = ttk.Frame(self); row2.pack(fill="x", padx=16)
        self.btn_scrape = ttk.Button(row2, text="Scrape Quotes", style="Accent.TButton", command=self.on_scrape_one)
        self.btn_scrape.pack(side="left", padx=(0, 6))
        self.btn_all = ttk.Button(row2, text="Scrape All Pages", style="Accent.TButton", command=self.on_scrape_all)
        self.btn_all.pack(side="left", padx=6)
        self.btn_stop = ttk.Button(row2, text="Stop Scraping", command=self.on_stop, state="disabled")
        self.btn_stop.pack(side="left", padx=6)

        info = ttk.Frame(self); info.pack(fill="x", padx=16, pady=(10, 0))
        self.status_var = tk.StringVar(value="HTTP status: -")
        self.title_var = tk.StringVar(value="Title: -")
        ttk.Label(info, textvariable=self.status_var).pack(side="left", padx=(0, 20))
        ttk.Label(info, textvariable=self.title_var).pack(side="left")

        prog = ttk.Frame(self); prog.pack(fill="x", padx=16, pady=8)
        self.progress = ttk.Progressbar(prog, mode="indeterminate", length=220)
        self.progress.pack(side="left")
        self.page_var = tk.StringVar(value="Current page: -")
        self.pages_var = tk.StringVar(value="Pages scraped: 0")
        self.total_var = tk.StringVar(value="Total records: 0")
        for v in (self.page_var, self.pages_var, self.total_var):
            ttk.Label(prog, textvariable=v).pack(side="left", padx=14)
        self.state_var = tk.StringVar(value="Ready")
        ttk.Label(prog, textvariable=self.state_var, style="Sub.TLabel").pack(side="right")

        ExportBar(self, self.ctx).pack(side="bottom", anchor="w", padx=16, pady=(0, 10))
        paned = ttk.PanedWindow(self, orient="vertical"); paned.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        html_box = ttk.LabelFrame(paned, text="HTML preview (first 1000 characters)")
        self.html_text = scrolledtext.ScrolledText(html_box, height=6, wrap="none", font=("Consolas", 9))
        self.html_text.pack(fill="both", expand=True, padx=6, pady=6)
        paned.add(html_box, weight=1)

        table_box = ttk.LabelFrame(paned, text="Scraped records")
        cols = ("Quote", "Author", "Tags")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings")
        for c, w in zip(cols, (520, 160, 220)):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, minwidth=80, stretch=(c == "Quote"))
        vs = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        hs = ttk.Scrollbar(table_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        table_box.rowconfigure(0, weight=1); table_box.columnconfigure(0, weight=1)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=(6, 0), pady=(6, 0))
        vs.grid(row=0, column=1, sticky="ns", pady=(6, 0))
        hs.grid(row=1, column=0, sticky="ew", padx=(6, 0))
        paned.add(table_box, weight=3)

    # ---- helpers ----
    def _set_busy(self, busy: bool, text: str = "") -> None:
        self.busy = busy
        for b in (self.btn_fetch, self.btn_scrape, self.btn_all):
            b.config(state="disabled" if busy else "normal")
        if busy:
            self.progress.start(12)
        else:
            self.progress.stop()
        self.state_var.set(text or ("Working..." if busy else "Ready"))

    def refresh_table(self) -> None:
        self.tree.delete(*self.tree.get_children())
        recs = self.ctx.store.records
        for r in recs:
            self.tree.insert("", "end", values=(r["quote"], r["author"], ", ".join(r["tags"])))
        self.total_var.set(f"Total records: {len(recs)}")

    def _error(self, msg: str) -> None:
        self._set_busy(False, "Error")
        self.ctx.log.add(msg.splitlines()[0], "ERROR")
        self.btn_stop.config(state="disabled")
        messagebox.showerror("Scraper error", msg)

    # ---- Fetch Website ----
    def on_fetch(self) -> None:
        url = self.url_var.get().strip()
        self._set_busy(True, "Fetching...")
        self.ctx.log.add(f"Fetching {url}")
        timeout = self.ctx.settings["request_timeout"]

        def work():
            try:
                status, html = fetch_html(make_session(self.ctx.settings), url, timeout)
                self.ctx.bridge.call(self._fetch_done, status, html)
            except ScrapeError as exc:
                self.ctx.bridge.call(self._error, str(exc))
            except Exception as exc:  # safety net
                self.ctx.bridge.call(self._error, f"Unexpected error: {exc}")
        run_in_thread(work, name="fetch")

    def _fetch_done(self, status: int, html: str) -> None:
        self.status_var.set(f"HTTP status: {status}")
        self.title_var.set(f"Title: {get_title(html)}")
        self.html_text.delete("1.0", "end")
        self.html_text.insert("1.0", html[:1000])
        self._set_busy(False, "Fetch complete")
        self.ctx.log.add(f"Fetched page, HTTP {status}")
        if status >= 400:
            messagebox.showwarning("HTTP error", f"The server returned status {status}.")

    def on_clear(self) -> None:
        self.html_text.delete("1.0", "end")
        self.status_var.set("HTTP status: -")
        self.title_var.set("Title: -")
        self.url_var.set(self.ctx.settings["default_url"])
        self.state_var.set("Cleared")

    # ---- Scrape Quotes (single page) ----
    def on_scrape_one(self) -> None:
        url = self.url_var.get().strip()
        self._set_busy(True, "Scraping page...")
        self.ctx.log.add(f"Scraping quotes from {url}")
        timeout = self.ctx.settings["request_timeout"]

        def work():
            try:
                recs = scrape_single_page(make_session(self.ctx.settings), url, timeout)
                self.ctx.bridge.call(self._one_done, recs)
            except ScrapeError as exc:
                self.ctx.bridge.call(self._error, str(exc))
            except Exception as exc:
                self.ctx.bridge.call(self._error, f"Unexpected error: {exc}")
        run_in_thread(work, name="scrape-one")

    def _one_done(self, recs: list[dict]) -> None:
        self.ctx.store.set_records(recs)
        self.pages_var.set("Pages scraped: 1")
        self.page_var.set("Current page: 1")
        self._set_busy(False, f"Done - {len(recs)} quotes")
        self.ctx.log.add(f"Scraped {len(recs)} quotes (single page)")
        if not recs:
            messagebox.showinfo("No quotes found", "No quote elements were found on this page.")

    # ---- Scrape All Pages ----
    def on_scrape_all(self) -> None:
        url = self.url_var.get().strip()
        self.cancel_event.clear()
        self._set_busy(True, "Scraping all pages...")
        self.btn_stop.config(state="normal")
        self.ctx.store.set_records([])
        self.pages_var.set("Pages scraped: 0")
        self.page_var.set("Current page: 1")
        self.ctx.log.add(f"Started full pagination scrape from {url}")
        s = self.ctx.settings

        def progress(pages, total, _page_recs):
            self.ctx.bridge.call(self._progress, pages, total)

        def work():
            try:
                recs, pages, reason = scrape_all_pages(
                    make_session(s), url, self.cancel_event, s["request_timeout"],
                    s["request_delay"], s["max_pages"], progress)
                self.ctx.bridge.call(self._all_done, recs, pages, reason)
            except ScrapeError as exc:
                self.ctx.bridge.call(self._error, str(exc))
            except Exception as exc:
                self.ctx.bridge.call(self._error, f"Unexpected error: {exc}")
        run_in_thread(work, name="scrape-all")

    def _progress(self, pages: int, total: int) -> None:
        self.pages_var.set(f"Pages scraped: {pages}")
        self.page_var.set(f"Current page: {pages + 1}")
        self.total_var.set(f"Total records: {total}")
        self.state_var.set(f"Scraped page {pages}...")

    def on_stop(self) -> None:
        self.cancel_event.set()
        self.state_var.set("Stopping...")
        self.ctx.log.add("Stop requested", "WARN")

    def _all_done(self, recs, pages, reason) -> None:
        self.ctx.store.set_records(recs)  # keeps partial data when stopped / errored
        self.btn_stop.config(state="disabled")
        self.pages_var.set(f"Pages scraped: {pages}")
        self.page_var.set(f"Current page: {pages}")
        self._set_busy(False, f"Finished ({reason})")
        self.ctx.log.add(f"Pagination scrape {reason}: {len(recs)} records / {pages} pages")
        if reason.startswith("error"):
            messagebox.showwarning("Stopped by an error",
                                   f"{reason}\n\nThe {len(recs)} records collected so far were kept.")
