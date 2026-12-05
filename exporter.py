"""Export scraped records to CSV, Excel (XLSX) and JSON using Pandas."""
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import pandas as pd

from config import OUTPUT_DIR
from core import AppContext

FORMATS = {
    "csv": ("CSV file", ".csv"),
    "xlsx": ("Excel workbook", ".xlsx"),
    "json": ("JSON file", ".json"),
}


class ExportError(Exception):
    pass


def to_dataframe(records: list[dict], flatten_tags: bool = True) -> pd.DataFrame:
    df = pd.DataFrame(records, columns=["quote", "author", "tags"])
    if flatten_tags:
        df["tags"] = df["tags"].apply(lambda t: ", ".join(t) if isinstance(t, list) else str(t))
    return df.rename(columns={"quote": "Quote", "author": "Author", "tags": "Tags"}) if flatten_tags else df


def default_filename(fmt: str, prefix: str = "quotes") -> str:
    return f"{prefix}_{datetime.now():%Y%m%d_%H%M%S}{FORMATS[fmt][1]}"


def export_records(records: list[dict], fmt: str, path: str | Path) -> Path:
    """Write records to ``path``. Raises ExportError if there is nothing to export."""
    if not records:
        raise ExportError("There is no data to export. Scrape some records first.")
    if fmt not in FORMATS:
        raise ExportError(f"Unknown export format: {fmt}")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "csv":
        to_dataframe(records).to_csv(path, index=False, encoding="utf-8-sig")
    elif fmt == "xlsx":
        to_dataframe(records).to_excel(path, index=False, sheet_name="Quotes", engine="openpyxl")
    else:  # JSON keeps tags as a real list so nothing is lost
        to_dataframe(records, flatten_tags=False).to_json(
            path, orient="records", indent=2, force_ascii=False)
    return path


class ExportBar(ttk.Frame):
    """Three export buttons. Reusable in any tab."""

    def __init__(self, parent, ctx: AppContext):
        super().__init__(parent)
        self.ctx = ctx
        ttk.Label(self, text="Export:").pack(side="left", padx=(0, 8))
        for fmt, text in (("csv", "Export CSV"), ("xlsx", "Export Excel"), ("json", "Export JSON")):
            ttk.Button(self, text=text, command=lambda f=fmt: self.export(f)).pack(side="left", padx=3)

    def export(self, fmt: str) -> None:
        records = self.ctx.store.records
        if not records:
            messagebox.showwarning("Nothing to export", "No data available. Scrape some records first.")
            return
        label, ext = FORMATS[fmt]
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(
            title=f"Export {label}", initialdir=str(OUTPUT_DIR),
            initialfile=default_filename(fmt), defaultextension=ext,
            filetypes=[(label, f"*{ext}"), ("All files", "*.*")])
        if not path:
            return
        try:
            saved = export_records(records, fmt, path)
        except PermissionError:
            messagebox.showerror("Export failed", "Permission denied. Is the file open in another program?")
            self.ctx.log.add(f"Export {fmt} failed: permission denied", "ERROR")
        except Exception as exc:
            messagebox.showerror("Export failed", str(exc))
            self.ctx.log.add(f"Export {fmt} failed: {exc}", "ERROR")
        else:
            messagebox.showinfo("Export complete", f"Saved {len(records)} records to:\n{saved}")
            self.ctx.log.add(f"Exported {len(records)} records to {saved.name}")


class ExportTab(ttk.Frame):
    def __init__(self, parent, ctx: AppContext):
        super().__init__(parent)
        self.ctx = ctx
        ttk.Label(self, text="Export Data", style="Title.TLabel").pack(anchor="w", padx=16, pady=(14, 2))
        ttk.Label(self, text="Save everything you have scraped as CSV, Excel or JSON.",
                  style="Sub.TLabel").pack(anchor="w", padx=16)
        self.count_var = tk.StringVar()
        ttk.Label(self, textvariable=self.count_var, font=("Segoe UI", 12)).pack(anchor="w", padx=16, pady=16)
        ExportBar(self, ctx).pack(anchor="w", padx=16)
        ttk.Label(self, text=f"Default folder: {OUTPUT_DIR}\nFile names get a timestamp automatically.",
                  style="Sub.TLabel").pack(anchor="w", padx=16, pady=16)
        ctx.store.subscribe(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        self.count_var.set(f"Records available for export: {len(self.ctx.store)}")
