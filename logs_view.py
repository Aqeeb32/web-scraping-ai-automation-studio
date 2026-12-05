"""Activity log page. Also appends every message to output/logs/activity.log."""
from datetime import datetime
from tkinter import filedialog, messagebox, scrolledtext, ttk

from config import LOG_DIR
from core import AppContext


class LogsTab(ttk.Frame):
    def __init__(self, parent, ctx: AppContext):
        super().__init__(parent)
        self.ctx = ctx
        head = ttk.Frame(self); head.pack(fill="x", padx=16, pady=(14, 6))
        ttk.Label(head, text="Activity Logs", style="Title.TLabel").pack(side="left")
        ttk.Button(head, text="Save Log As...", command=self.save_as).pack(side="right")
        ttk.Button(head, text="Clear", command=self.clear).pack(side="right", padx=6)
        self.text = scrolledtext.ScrolledText(self, state="disabled", font=("Consolas", 9), wrap="word")
        self.text.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        self.text.tag_config("ERROR", foreground="#c0392b")
        self.text.tag_config("WARN", foreground="#b9770e")
        self.file = LOG_DIR / "activity.log"
        ctx.log.subscribe(self._on_entry)
        for line in ctx.log.entries:
            self._append(line)

    def _on_entry(self, line: str, _msg: str) -> None:
        self._append(line)
        try:
            with open(self.file, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass

    def _append(self, line: str) -> None:
        tag = "ERROR" if "[ERROR]" in line else "WARN" if "[WARN]" in line else ""
        self.text.config(state="normal")
        self.text.insert("end", line + "\n", tag)
        self.text.see("end")
        self.text.config(state="disabled")

    def clear(self) -> None:
        self.text.config(state="normal"); self.text.delete("1.0", "end"); self.text.config(state="disabled")

    def save_as(self) -> None:
        path = filedialog.asksaveasfilename(
            initialdir=str(LOG_DIR), initialfile=f"activity_{datetime.now():%Y%m%d_%H%M%S}.log",
            defaultextension=".log", filetypes=[("Log files", "*.log"), ("Text", "*.txt")])
        if path:
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write("\n".join(self.ctx.log.entries))
                messagebox.showinfo("Saved", f"Log saved to:\n{path}")
            except OSError as exc:
                messagebox.showerror("Save failed", str(exc))
