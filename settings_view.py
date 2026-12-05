"""Application settings page (saved to output/settings.json)."""
import tkinter as tk
from tkinter import messagebox, ttk

from config import DEFAULT_SETTINGS, SETTINGS_FILE, save_settings
from core import AppContext

# key, label, type
FIELDS = [
    ("default_url", "Default URL", str),
    ("request_timeout", "Request timeout (seconds)", float),
    ("request_delay", "Delay between page requests (seconds)", float),
    ("max_pages", "Maximum pages per crawl", int),
    ("user_agent", "User-Agent", str),
    ("ai_model", "OpenRouter model", str),
    ("ai_max_records", "Max records sent to AI", int),
]


class SettingsTab(ttk.Frame):
    def __init__(self, parent, ctx: AppContext):
        super().__init__(parent)
        self.ctx = ctx
        ttk.Label(self, text="Settings", style="Title.TLabel").pack(anchor="w", padx=16, pady=(14, 2))
        ttk.Label(self, text="Changes apply immediately and are saved for next time. "
                             "API keys stay in your .env file (never edited by this app).",
                  style="Sub.TLabel").pack(anchor="w", padx=16)
        form = ttk.Frame(self); form.pack(fill="x", padx=16, pady=14); form.columnconfigure(1, weight=1)
        self.vars: dict[str, tk.Variable] = {}
        for r, (key, label, _t) in enumerate(FIELDS):
            ttk.Label(form, text=label).grid(row=r, column=0, sticky="w", pady=5)
            v = tk.StringVar(value=str(ctx.settings[key])); self.vars[key] = v
            ttk.Entry(form, textvariable=v).grid(row=r, column=1, sticky="ew", padx=10)
        self.headless = tk.BooleanVar(value=ctx.settings["headless"])
        ttk.Checkbutton(form, text="Run Playwright browser headless (hidden window)",
                        variable=self.headless).grid(row=len(FIELDS), column=1, sticky="w", padx=10, pady=6)
        b = ttk.Frame(self); b.pack(anchor="w", padx=16)
        ttk.Button(b, text="Save Settings", style="Accent.TButton", command=self.save).pack(side="left", padx=(0, 8))
        ttk.Button(b, text="Reset to Defaults", command=self.reset).pack(side="left")
        ttk.Label(self, text=f"Stored in: {SETTINGS_FILE}", style="Sub.TLabel").pack(anchor="w", padx=16, pady=12)

    def save(self) -> None:
        new = {}
        for key, label, typ in FIELDS:
            raw = self.vars[key].get().strip()
            try:
                val = typ(raw)
            except ValueError:
                messagebox.showerror("Invalid value", f"'{label}' must be a valid {typ.__name__}.")
                return
            if typ in (int, float) and val <= 0:
                messagebox.showerror("Invalid value", f"'{label}' must be greater than 0.")
                return
            if key == "default_url" and not val.startswith(("http://", "https://")):
                messagebox.showerror("Invalid value", "Default URL must start with http:// or https://")
                return
            if typ is str and not val:
                messagebox.showerror("Invalid value", f"'{label}' cannot be empty.")
                return
            new[key] = val
        new["headless"] = self.headless.get()
        self.ctx.settings.update(new)       # same dict object every module holds
        try:
            save_settings(self.ctx.settings)
        except OSError as exc:
            messagebox.showerror("Could not save", str(exc)); return
        self.ctx.log.add("Settings saved")
        messagebox.showinfo("Settings", "Settings saved.")

    def reset(self) -> None:
        for key, _l, _t in FIELDS:
            self.vars[key].set(str(DEFAULT_SETTINGS[key]))
        self.headless.set(DEFAULT_SETTINGS["headless"])
