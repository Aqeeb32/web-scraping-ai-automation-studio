"""Website Change Monitoring.

Extracts content that matches a CSS selector, compares it with the previous
result stored in output/monitor_history.json and reports whether it changed.
Works with web URLs and with local files (handy for testing).
"""
import hashlib
import json
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from config import MONITOR_HISTORY_FILE, SAMPLE_PAGE
from core import AppContext

MIN_REMOTE_INTERVAL = 30   # seconds - be polite to real websites
MIN_LOCAL_INTERVAL = 1
HISTORY_LIMIT = 500
_file_lock = threading.Lock()


class MonitorError(Exception):
    pass


def is_local(source: str) -> bool:
    return source.startswith("file://") or (not source.startswith(("http://", "https://")) and Path(source).exists())


def _local_path(source: str) -> Path:
    return Path(source[7:] if source.startswith("file://") else source)


def robots_allows(url: str, user_agent: str, timeout: float = 8) -> bool:
    """Respect robots.txt. If it cannot be read, assume allowed."""
    try:
        p = urlparse(url)
        rp = RobotFileParser()
        resp = requests.get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=timeout,
                            headers={"User-Agent": user_agent})
        if resp.status_code != 200:
            return True
        rp.parse(resp.text.splitlines())
        return rp.can_fetch(user_agent, url)
    except requests.RequestException:
        return True


def extract_content(source: str, selector: str, settings: dict) -> list[str]:
    if not source:
        raise MonitorError("Please enter a URL (or a local file path).")
    if not selector.strip():
        raise MonitorError("Please enter a CSS selector.")
    if is_local(source):
        try:
            html = _local_path(source).read_text(encoding="utf-8")
        except OSError as exc:
            raise MonitorError(f"Cannot read local file: {exc}")
    else:
        if not source.startswith(("http://", "https://")):
            raise MonitorError("URL must start with http:// or https:// (or be an existing file path).")
        ua = settings["user_agent"]
        if not robots_allows(source, ua):
            raise MonitorError("robots.txt does not allow automated access to this URL.")
        try:
            resp = requests.get(source, timeout=settings["request_timeout"], headers={"User-Agent": ua})
            resp.raise_for_status()
        except requests.Timeout:
            raise MonitorError("Request timed out.")
        except requests.HTTPError as exc:
            raise MonitorError(f"HTTP error: {exc}")
        except requests.RequestException as exc:
            raise MonitorError(f"Request failed: {exc}")
        html = resp.text
    try:
        els = BeautifulSoup(html, "html.parser").select(selector)
    except Exception as exc:
        raise MonitorError(f"Invalid CSS selector: {exc}")
    return [e.get_text(" ", strip=True) for e in els]


def _digest(items: list[str]) -> str:
    return hashlib.sha256(json.dumps(items, ensure_ascii=False).encode("utf-8")).hexdigest()


def load_history(path: Path = MONITOR_HISTORY_FILE) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "snapshots" in data and "history" in data:
            return data
    except (OSError, ValueError):
        pass
    return {"snapshots": {}, "history": []}


def check_once(source: str, selector: str, settings: dict,
               history_file: Path = MONITOR_HISTORY_FILE) -> dict:
    """Run one check, update the history file and return the history entry."""
    items = extract_content(source, selector, settings)
    key = f"{source}|{selector}"
    digest = _digest(items)
    with _file_lock:
        data = load_history(history_file)
        previous = data["snapshots"].get(key)
        if previous is None:
            status, changed = "NO CHANGES (baseline saved)", False
        elif previous["hash"] != digest:
            status, changed = "NEW CHANGE DETECTED", True
        else:
            status, changed = "NO CHANGES", False
        entry = {"time": datetime.now().isoformat(timespec="seconds"), "url": source,
                 "selector": selector, "status": status, "changed": changed,
                 "item_count": len(items), "items": items,
                 "previous_items": previous["items"] if previous else []}
        data["snapshots"][key] = {"hash": digest, "items": items, "time": entry["time"]}
        data["history"] = (data["history"] + [entry])[-HISTORY_LIMIT:]
        history_file.parent.mkdir(parents=True, exist_ok=True)
        history_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return entry


class MonitorThread(threading.Thread):
    def __init__(self, source, selector, interval, settings, on_result, on_error, history_file=MONITOR_HISTORY_FILE):
        super().__init__(name="monitor", daemon=True)
        self.args = (source, selector, settings)
        self.interval, self.on_result, self.on_error = interval, on_result, on_error
        self.history_file = history_file
        self.stop_event = threading.Event()

    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                self.on_result(check_once(*self.args, history_file=self.history_file))
            except MonitorError as exc:
                self.on_error(str(exc))
            except Exception as exc:  # keep monitoring alive
                self.on_error(f"Unexpected error: {exc}")
            if self.stop_event.wait(self.interval):
                break


class MonitorTab(ttk.Frame):
    def __init__(self, parent, ctx: AppContext):
        super().__init__(parent)
        self.ctx = ctx
        self.thread: MonitorThread | None = None
        self._build()
        self._load_existing_history()

    def _build(self) -> None:
        ttk.Label(self, text="Website Change Monitor", style="Title.TLabel").pack(anchor="w", padx=16, pady=(14, 2))
        ttk.Label(self, text="Watch part of a page and get told when it changes. "
                             f"Remote sites: minimum {MIN_REMOTE_INTERVAL}s between checks, robots.txt respected.",
                  style="Sub.TLabel").pack(anchor="w", padx=16)

        f = ttk.Frame(self); f.pack(fill="x", padx=16, pady=10); f.columnconfigure(1, weight=1)
        ttk.Label(f, text="URL / file:").grid(row=0, column=0, sticky="w", pady=3)
        self.url_var = tk.StringVar(value=str(SAMPLE_PAGE))
        ttk.Entry(f, textvariable=self.url_var).grid(row=0, column=1, sticky="ew", padx=8)
        ttk.Button(f, text="Use sample page", command=lambda: self.url_var.set(str(SAMPLE_PAGE))).grid(row=0, column=2)
        ttk.Label(f, text="CSS selector:").grid(row=1, column=0, sticky="w", pady=3)
        self.sel_var = tk.StringVar(value=".price")
        ttk.Entry(f, textvariable=self.sel_var).grid(row=1, column=1, sticky="ew", padx=8)
        ttk.Label(f, text="Interval (seconds):").grid(row=2, column=0, sticky="w", pady=3)
        self.int_var = tk.StringVar(value="5")
        ttk.Spinbox(f, from_=1, to=86400, textvariable=self.int_var, width=8).grid(row=2, column=1, sticky="w", padx=8)

        b = ttk.Frame(self); b.pack(fill="x", padx=16)
        self.btn_start = ttk.Button(b, text="Start Monitoring", style="Accent.TButton", command=self.on_start)
        self.btn_start.pack(side="left", padx=(0, 6))
        self.btn_stop = ttk.Button(b, text="Stop Monitoring", command=self.on_stop, state="disabled")
        self.btn_stop.pack(side="left")
        self.progress = ttk.Progressbar(b, mode="indeterminate", length=120)
        self.progress.pack(side="right")

        self.result_var = tk.StringVar(value="Not monitoring")
        self.result_lbl = tk.Label(self, textvariable=self.result_var, font=("Segoe UI", 16, "bold"),
                                   fg="#555", anchor="w")
        self.result_lbl.pack(fill="x", padx=16, pady=(10, 0))
        self.last_var = tk.StringVar(value="Last check: -")
        ttk.Label(self, textvariable=self.last_var, style="Sub.TLabel").pack(anchor="w", padx=16)

        panes = ttk.PanedWindow(self, orient="horizontal"); panes.pack(fill="both", expand=True, padx=16, pady=10)
        hist = ttk.LabelFrame(panes, text="Monitoring history")
        cols = ("Time", "Status", "Items")
        self.tree = ttk.Treeview(hist, columns=cols, show="headings", height=8)
        for c, w in zip(cols, (150, 210, 60)):
            self.tree.heading(c, text=c); self.tree.column(c, width=w)
        sb = ttk.Scrollbar(hist, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6); sb.pack(side="left", fill="y", pady=6)
        self.tree.bind("<<TreeviewSelect>>", self._show_selected)
        det = ttk.LabelFrame(panes, text="Content of selected check")
        self.detail = scrolledtext.ScrolledText(det, height=8, wrap="word")
        self.detail.pack(fill="both", expand=True, padx=6, pady=6)
        panes.add(hist, weight=2); panes.add(det, weight=2)
        self._entries: dict[str, dict] = {}

    # ---- history display ----
    def _load_existing_history(self) -> None:
        for e in load_history()["history"][-100:]:
            self._add_row(e)

    def _add_row(self, e: dict) -> None:
        iid = self.tree.insert("", 0, values=(e["time"].replace("T", " "), e["status"], e["item_count"]))
        self._entries[iid] = e

    def _show_selected(self, _evt=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        e = self._entries[sel[0]]
        self.detail.delete("1.0", "end")
        self.detail.insert("end", f"{e['status']}\n{e['url']}  [{e['selector']}]\n\nCURRENT:\n")
        self.detail.insert("end", "\n".join(f"- {i}" for i in e["items"]) or "(no matches)")
        if e["changed"]:
            self.detail.insert("end", "\n\nPREVIOUS:\n" + ("\n".join(f"- {i}" for i in e["previous_items"]) or "(none)"))

    # ---- controls ----
    def on_start(self) -> None:
        source, selector = self.url_var.get().strip(), self.sel_var.get().strip()
        try:
            interval = float(self.int_var.get())
        except ValueError:
            messagebox.showerror("Invalid interval", "Interval must be a number of seconds.")
            return
        minimum = MIN_LOCAL_INTERVAL if is_local(source) else MIN_REMOTE_INTERVAL
        if interval < minimum:
            messagebox.showwarning("Interval too short",
                                   f"To respect website rate limits the minimum is {minimum} seconds. Using {minimum}.")
            interval = minimum
            self.int_var.set(str(minimum))
        self.thread = MonitorThread(
            source, selector, interval, self.ctx.settings,
            on_result=lambda e: self.ctx.bridge.call(self._on_result, e),
            on_error=lambda m: self.ctx.bridge.call(self._on_error, m))
        self.thread.start()
        self.btn_start.config(state="disabled"); self.btn_stop.config(state="normal")
        self.progress.start(15)
        self._set_result("Monitoring started...", "#555")
        self.ctx.log.add(f"Monitoring started: {source} [{selector}] every {interval:g}s")

    def on_stop(self) -> None:
        if self.thread:
            self.thread.stop_event.set()
            self.thread = None
        self.btn_start.config(state="normal"); self.btn_stop.config(state="disabled")
        self.progress.stop()
        self._set_result("Monitoring stopped", "#555")
        self.ctx.log.add("Monitoring stopped")

    def _set_result(self, text: str, color: str) -> None:
        self.result_var.set(text); self.result_lbl.config(fg=color)

    def _on_result(self, e: dict) -> None:
        if self.thread is None:  # stopped while a result was in flight
            return
        self._set_result(e["status"], "#c0392b" if e["changed"] else "#1e8449")
        self.last_var.set(f"Last check: {e['time'].replace('T', ' ')}")
        self._add_row(e)
        self.ctx.log.add(f"Monitor: {e['status']}", "WARN" if e["changed"] else "INFO")

    def _on_error(self, msg: str) -> None:
        if self.thread is None:
            return
        self._set_result("Error (will retry)", "#b9770e")
        self.last_var.set(f"Last error: {msg}")
        self.ctx.log.add(f"Monitor error: {msg}", "ERROR")

    def shutdown(self) -> None:
        if self.thread:
            self.thread.stop_event.set()
