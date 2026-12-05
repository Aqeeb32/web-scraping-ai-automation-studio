"""Home dashboard: overview cards, quick actions and recent activity."""
import tkinter as tk
from tkinter import ttk
from typing import Callable

from config import APP_NAME, get_api_key
from core import AppContext


class HomeTab(ttk.Frame):
    def __init__(self, parent, ctx: AppContext, navigate: Callable[[str], None]):
        super().__init__(parent)
        self.ctx = ctx
        ttk.Label(self, text=f"Welcome to {APP_NAME}", style="Title.TLabel").pack(anchor="w", padx=16, pady=(14, 2))
        ttk.Label(self, text="Scrape, inspect, automate, monitor, schedule, export and analyze web data - all in one place.",
                  style="Sub.TLabel").pack(anchor="w", padx=16)

        cards = ttk.Frame(self); cards.pack(fill="x", padx=16, pady=14)
        self.v_records = tk.StringVar(value="0")
        self.v_ai = tk.StringVar(value="Ready" if get_api_key() else "No API key")
        self.v_last = tk.StringVar(value="-")
        for i, (label, var) in enumerate((("Scraped records", self.v_records), ("AI (OpenRouter)", self.v_ai),
                                          ("Last activity", self.v_last))):
            c = ttk.Frame(cards, style="Card.TFrame", padding=14)
            c.grid(row=0, column=i, padx=(0, 12), sticky="ew"); cards.columnconfigure(i, weight=1)
            ttk.Label(c, text=label, style="CardSub.TLabel").pack(anchor="w")
            ttk.Label(c, textvariable=var, style="CardValue.TLabel").pack(anchor="w")

        ttk.Label(self, text="Quick actions", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=16)
        q = ttk.Frame(self); q.pack(fill="x", padx=16, pady=8)
        for text, page in (("Scrape quotes", "scraper"), ("Inspect HTML", "inspector"), ("Open browser", "browser"),
                           ("Monitor a page", "monitor"), ("Analyze with AI", "ai"), ("View charts", "analytics")):
            ttk.Button(q, text=text, command=lambda p=page: navigate(p)).pack(side="left", padx=(0, 8))

        ttk.Label(self, text="Recent activity", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=16, pady=(10, 0))
        self.recent = tk.Listbox(self, height=10, activestyle="none", borderwidth=1, relief="solid",
                                 font=("Consolas", 9))
        self.recent.pack(fill="both", expand=True, padx=16, pady=(4, 14))

        ctx.store.subscribe(lambda: self.v_records.set(str(len(ctx.store))))
        ctx.log.subscribe(self._on_log)
        for line in ctx.log.entries[-10:]:
            self.recent.insert(0, line)

    def _on_log(self, line: str, message: str) -> None:
        self.recent.insert(0, line)
        if self.recent.size() > 50:
            self.recent.delete(50, "end")
        self.v_last.set(line[:8])
