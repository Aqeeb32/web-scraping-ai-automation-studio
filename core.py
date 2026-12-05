"""Shared infrastructure used by every module.

* UIBridge  - thread-safe way for background threads to update Tkinter.
* DataStore - single place where scraped records live (observer pattern).
* ActivityLog - status messages shown in the Logs tab and status bar.
"""
import queue
import threading
from datetime import datetime
from typing import Callable


class UIBridge:
    """Background threads call ``bridge.call(fn, *args)``; the main thread runs it.

    Widgets are NEVER touched from worker threads - only this queue is.
    """

    def __init__(self, root, interval_ms: int = 80):
        self.root = root
        self.q: "queue.Queue[tuple]" = queue.Queue()
        self.interval = interval_ms
        self._poll()

    def call(self, fn: Callable, *args, **kwargs) -> None:
        self.q.put((fn, args, kwargs))

    def _poll(self) -> None:
        try:
            while True:
                fn, args, kwargs = self.q.get_nowait()
                try:
                    fn(*args, **kwargs)
                except Exception as exc:  # never let a bad callback kill the loop
                    print(f"[UIBridge] callback error: {exc!r}")
        except queue.Empty:
            pass
        try:
            self.root.after(self.interval, self._poll)
        except Exception:
            pass  # window destroyed


def run_in_thread(target: Callable, *args, name: str = "worker") -> threading.Thread:
    t = threading.Thread(target=target, args=args, name=name, daemon=True)
    t.start()
    return t


class DataStore:
    """Holds the scraped records (list of dicts: quote, author, tags)."""

    def __init__(self):
        self._records: list[dict] = []
        self._lock = threading.Lock()
        self._listeners: list[Callable[[], None]] = []

    def subscribe(self, fn: Callable[[], None]) -> None:
        self._listeners.append(fn)

    def set_records(self, records: list[dict]) -> None:
        with self._lock:
            self._records = [dict(r) for r in records]
        self._notify()

    def clear(self) -> None:
        self.set_records([])

    @property
    def records(self) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._records]

    def __len__(self) -> int:
        with self._lock:
            return len(self._records)

    def _notify(self) -> None:
        for fn in self._listeners:
            try:
                fn()
            except Exception as exc:
                print(f"[DataStore] listener error: {exc!r}")


class ActivityLog:
    """In-memory activity log. Must be written to from the MAIN thread
    (use ``bridge.call(log.add, ...)`` from workers)."""

    def __init__(self):
        self.entries: list[str] = []
        self._listeners: list[Callable[[str, str], None]] = []

    def subscribe(self, fn: Callable[[str, str], None]) -> None:
        self._listeners.append(fn)

    def add(self, message: str, level: str = "INFO") -> None:
        line = f"{datetime.now():%H:%M:%S} [{level}] {message}"
        self.entries.append(line)
        for fn in self._listeners:
            fn(line, message)


class AppContext:
    """Bundle passed to every tab so modules stay decoupled."""

    def __init__(self, root, settings: dict):
        self.root = root
        self.settings = settings
        self.bridge = UIBridge(root)
        self.store = DataStore()
        self.log = ActivityLog()

    def log_safe(self, message: str, level: str = "INFO") -> None:
        """Safe to call from any thread."""
        self.bridge.call(self.log.add, message, level)
