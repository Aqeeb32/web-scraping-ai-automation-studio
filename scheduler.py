"""Task Scheduler: run an existing scraping task every N minutes (``schedule`` library).

A single background thread calls ``schedule.run_pending()`` once per second.
The scheduled job itself runs in its own short-lived thread so a slow scrape
never blocks the scheduler or the GUI, and exceptions never stop the scheduler.
"""
import logging
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Callable

import schedule

from config import LOG_DIR
from core import AppContext

logger = logging.getLogger("studio.scheduler")


def setup_logging() -> Path:
    """File logging into output/logs/ (safe to call more than once)."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = LOG_DIR / "scheduler.log"
    if not any(isinstance(h, logging.FileHandler) and getattr(h, "baseFilename", "") == str(path)
               for h in logger.handlers):
        h = logging.FileHandler(path, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(h)
    logger.setLevel(logging.INFO)
    return path



class SchedulerEngine:
    def __init__(self, on_run: Callable[[dict], None], on_state: Callable[[str], None]):
        self.sched = schedule.Scheduler()      # private instance, not the global one
        self.on_run, self.on_state = on_run, on_state
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._running_job = threading.Lock()

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, name: str, task: Callable[[], str], minutes: float) -> None:
        if self.active:
            raise RuntimeError("Scheduler is already running.")
        self._stop.clear()
        self.sched.clear()
        self.sched.every(max(minutes, 0.05) * 60).seconds.do(self._launch, name, task)
        self._thread = threading.Thread(target=self._loop, name="scheduler", daemon=True)
        self._thread.start()
        logger.info("Scheduler started: task=%r interval=%s min", name, minutes)
        self.on_state("Running")

    def stop(self) -> None:
        self._stop.set()
        self.sched.clear()
        logger.info("Scheduler stopped")
        self.on_state("Stopped")

    def run_now(self, name: str, task: Callable[[], str]) -> None:
        self._launch(name, task)

    def _loop(self) -> None:
        while not self._stop.wait(1.0):
            try:
                self.sched.run_pending()
            except Exception:  # pragma: no cover - never let the loop die
                logger.exception("Scheduler loop error")

    def _launch(self, name: str, task: Callable[[], str]) -> None:
        threading.Thread(target=self._execute, args=(name, task), daemon=True).start()

    def _execute(self, name: str, task: Callable[[], str]) -> None:
        if not self._running_job.acquire(blocking=False):
            logger.warning("Skipped %r: previous run still in progress", name)
            return
        started = datetime.now()
        try:
            summary = task()
            record = {"time": started, "task": name, "ok": True, "message": summary}
            logger.info("Task %r OK: %s", name, summary)
        except Exception as exc:  # the scheduler keeps running after errors
            record = {"time": started, "task": name, "ok": False, "message": str(exc)}
            logger.exception("Task %r failed", name)
        finally:
            self._running_job.release()
        self.on_run(record)


class SchedulerTab(ttk.Frame):
    def __init__(self, parent, ctx: AppContext, tasks: dict[str, Callable[[], str]]):
        super().__init__(parent)
        self.ctx, self.tasks = ctx, tasks
        self.log_path = setup_logging()
        self.engine = SchedulerEngine(
            on_run=lambda r: ctx.bridge.call(self._on_run, r),
            on_state=lambda s: ctx.bridge.call(self._on_state, s))
        self._build()

    def _build(self) -> None:
        ttk.Label(self, text="Task Scheduler", style="Title.TLabel").pack(anchor="w", padx=16, pady=(14, 2))
        ttk.Label(self, text="Run a scraping task automatically at a fixed interval.",
                  style="Sub.TLabel").pack(anchor="w", padx=16)

        f = ttk.Frame(self); f.pack(fill="x", padx=16, pady=10)
        ttk.Label(f, text="Task:").grid(row=0, column=0, sticky="w", pady=4)
        self.task_var = tk.StringVar(value=next(iter(self.tasks)))
        ttk.Combobox(f, textvariable=self.task_var, values=list(self.tasks), state="readonly",
                     width=34).grid(row=0, column=1, padx=8, sticky="w")
        ttk.Label(f, text="Interval (minutes):").grid(row=1, column=0, sticky="w", pady=4)
        self.min_var = tk.StringVar(value="1")
        ttk.Spinbox(f, from_=0.1, to=1440, increment=1, textvariable=self.min_var, width=8
                    ).grid(row=1, column=1, padx=8, sticky="w")

        b = ttk.Frame(self); b.pack(fill="x", padx=16)
        self.btn_start = ttk.Button(b, text="Start Scheduler", style="Accent.TButton", command=self.on_start)
        self.btn_start.pack(side="left", padx=(0, 6))
        self.btn_stop = ttk.Button(b, text="Stop Scheduler", command=self.on_stop, state="disabled")
        self.btn_stop.pack(side="left", padx=6)
        ttk.Button(b, text="Run Once Now", command=self.on_run_now).pack(side="left", padx=6)
        self.progress = ttk.Progressbar(b, mode="indeterminate", length=120)
        self.progress.pack(side="right")

        s = ttk.Frame(self); s.pack(fill="x", padx=16, pady=12)
        self.state_var = tk.StringVar(value="Stopped")
        self.last_var = tk.StringVar(value="-")
        ttk.Label(s, text="Status:").pack(side="left")
        ttk.Label(s, textvariable=self.state_var, font=("Segoe UI", 10, "bold")).pack(side="left", padx=(4, 24))
        ttk.Label(s, text="Latest execution:").pack(side="left")
        ttk.Label(s, textvariable=self.last_var, font=("Segoe UI", 10, "bold")).pack(side="left", padx=4)

        box = ttk.LabelFrame(self, text="Execution history"); box.pack(fill="both", expand=True, padx=16, pady=(0, 6))
        cols = ("Time", "Task", "Result", "Message")
        self.tree = ttk.Treeview(box, columns=cols, show="headings", height=8)
        for c, w in zip(cols, (150, 190, 70, 420)):
            self.tree.heading(c, text=c); self.tree.column(c, width=w)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6); sb.pack(side="left", fill="y", pady=6)
        ttk.Label(self, text=f"Log file: {self.log_path}", style="Sub.TLabel").pack(anchor="w", padx=16, pady=(0, 10))

    def _task(self):
        return self.task_var.get(), self.tasks[self.task_var.get()]

    def on_start(self) -> None:
        try:
            minutes = float(self.min_var.get())
            if minutes <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid interval", "Enter a positive number of minutes.")
            return
        name, fn = self._task()
        try:
            self.engine.start(name, fn, minutes)
        except RuntimeError as exc:
            messagebox.showwarning("Scheduler", str(exc)); return
        self.btn_start.config(state="disabled"); self.btn_stop.config(state="normal")
        self.progress.start(15)
        self.ctx.log.add(f"Scheduler started: '{name}' every {minutes:g} min")

    def on_stop(self) -> None:
        self.engine.stop()
        self.btn_start.config(state="normal"); self.btn_stop.config(state="disabled")
        self.progress.stop()
        self.ctx.log.add("Scheduler stopped")

    def on_run_now(self) -> None:
        name, fn = self._task()
        self.engine.run_now(name, fn)

    def _on_state(self, state: str) -> None:
        self.state_var.set(state)

    def _on_run(self, r: dict) -> None:
        stamp = r["time"].strftime("%Y-%m-%d %H:%M:%S")
        self.last_var.set(stamp)
        self.tree.insert("", 0, values=(stamp, r["task"], "OK" if r["ok"] else "FAILED", r["message"]))
        self.ctx.log.add(f"Scheduled run {'OK' if r['ok'] else 'FAILED'}: {r['message']}",
                         "INFO" if r["ok"] else "ERROR")

    def shutdown(self) -> None:
        self.engine.stop()
