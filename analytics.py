"""Data Analytics dashboard: Pandas statistics + Matplotlib charts inside Tkinter."""
import tkinter as tk
from tkinter import ttk

import matplotlib
matplotlib.use("TkAgg")
import pandas as pd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from core import AppContext


def compute_stats(records: list[dict]) -> dict:
    """Pure-Pandas statistics (no GUI) - easy to test."""
    if not records:
        return {"total": 0, "unique_authors": 0, "top_tags": pd.Series(dtype=int),
                "by_author": pd.Series(dtype=int), "top_tag": "-", "top_author": "-"}
    df = pd.DataFrame(records)
    tags = df["tags"].explode().dropna()
    tags = tags[tags != ""]
    top_tags = tags.value_counts().head(10)
    by_author = df["author"].value_counts()
    return {"total": len(df), "unique_authors": int(df["author"].nunique()),
            "top_tags": top_tags, "by_author": by_author,
            "top_tag": top_tags.index[0] if len(top_tags) else "-",
            "top_author": by_author.index[0]}


class AnalyticsTab(ttk.Frame):
    def __init__(self, parent, ctx: AppContext):
        super().__init__(parent)
        self.ctx = ctx
        self._build()
        ctx.store.subscribe(self.refresh)   # auto-refresh after every scrape
        self.refresh()

    def _build(self) -> None:
        head = ttk.Frame(self); head.pack(fill="x", padx=16, pady=(14, 6))
        ttk.Label(head, text="Data Analytics", style="Title.TLabel").pack(side="left")
        ttk.Button(head, text="Refresh Analytics", style="Accent.TButton", command=self.refresh).pack(side="right")

        cards = ttk.Frame(self); cards.pack(fill="x", padx=16)
        self.vars = {k: tk.StringVar(value="-") for k in ("total", "authors", "tag", "author")}
        for i, (key, label) in enumerate((("total", "Total records"), ("authors", "Unique authors"),
                                          ("tag", "Most common tag"), ("author", "Most quoted author"))):
            card = ttk.Frame(cards, style="Card.TFrame", padding=12)
            card.grid(row=0, column=i, padx=(0, 10), sticky="ew"); cards.columnconfigure(i, weight=1)
            ttk.Label(card, text=label, style="CardSub.TLabel").pack(anchor="w")
            ttk.Label(card, textvariable=self.vars[key], style="CardValue.TLabel").pack(anchor="w")

        self.empty_var = tk.StringVar()
        ttk.Label(self, textvariable=self.empty_var, style="Sub.TLabel").pack(anchor="w", padx=16, pady=(6, 0))

        charts = ttk.Frame(self); charts.pack(fill="both", expand=True, padx=16, pady=10)
        charts.columnconfigure((0, 1), weight=1); charts.rowconfigure(0, weight=1)
        self.fig_tags = Figure(figsize=(5, 3.6), dpi=90); self.ax_tags = self.fig_tags.add_subplot(111)
        self.fig_auth = Figure(figsize=(5, 3.6), dpi=90); self.ax_auth = self.fig_auth.add_subplot(111)
        self.canvas_tags = FigureCanvasTkAgg(self.fig_tags, master=charts)
        self.canvas_auth = FigureCanvasTkAgg(self.fig_auth, master=charts)
        self.canvas_tags.get_tk_widget().grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.canvas_auth.get_tk_widget().grid(row=0, column=1, sticky="nsew", padx=(6, 0))

    def _empty(self, ax, title: str) -> None:
        ax.clear(); ax.set_title(title)
        ax.text(0.5, 0.5, "No data yet\nScrape quotes first", ha="center", va="center",
                transform=ax.transAxes, color="#888")
        ax.set_xticks([]); ax.set_yticks([])

    def refresh(self) -> None:
        stats = compute_stats(self.ctx.store.records)
        self.vars["total"].set(str(stats["total"]))
        self.vars["authors"].set(str(stats["unique_authors"]))
        self.vars["tag"].set(str(stats["top_tag"]))
        self.vars["author"].set(str(stats["top_author"]))
        self.empty_var.set("" if stats["total"] else "No data yet - run a scrape and the charts will fill in automatically.")

        if stats["total"] == 0:
            self._empty(self.ax_tags, "Top 10 tags"); self._empty(self.ax_auth, "Records by author")
        else:
            ax = self.ax_tags; ax.clear()
            tags = stats["top_tags"].iloc[::-1]
            ax.barh(tags.index.astype(str), tags.values, color="#2e86de")
            ax.set_title("Top 10 tags"); ax.set_xlabel("Quotes")

            ax = self.ax_auth; ax.clear()
            auth = stats["by_author"].head(10).iloc[::-1]
            ax.barh(auth.index.astype(str), auth.values, color="#10ac84")
            ax.set_title("Records by author (top 10)"); ax.set_xlabel("Quotes")
        for fig, canvas in ((self.fig_tags, self.canvas_tags), (self.fig_auth, self.canvas_auth)):
            fig.tight_layout()
            canvas.draw_idle()
