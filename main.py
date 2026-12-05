"""Web Scraping & AI Automation Studio - run with:  python main.py"""
import tkinter as tk
from tkinter import messagebox, ttk

from ai_analyzer import AITab
from analytics import AnalyticsTab
from browser_automation import BrowserTab
from config import APP_NAME, ASSETS_DIR, load_settings
from core import AppContext
from dashboard import HomeTab
from exporter import ExportTab
from html_inspector import InspectorTab
from logs_view import LogsTab
from monitor import MonitorTab
from scheduler import SchedulerTab
from scraper import ScraperTab, build_scheduler_tasks
from settings_view import SettingsTab

SIDEBAR_BG, SIDEBAR_FG, SIDEBAR_ACTIVE = "#1e293b", "#e2e8f0", "#2563eb"
CARD_BG = "#eef2f7"


class StudioApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1280x800")
        self.minsize(1000, 650)
        self._set_icon()
        self._setup_styles()

        self.ctx = AppContext(self, load_settings())
        self.pages: dict[str, ttk.Frame] = {}
        self.nav_buttons: dict[str, tk.Button] = {}
        self._build_layout()
        self.ctx.log.subscribe(lambda line, msg: self.status_var.set(msg))
        self.ctx.store.subscribe(lambda: self.count_var.set(f"Records: {len(self.ctx.store)}"))
        self.ctx.log.add(f"{APP_NAME} started")
        self.show("home")
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---- look & feel ----
    def _set_icon(self) -> None:
        icon = ASSETS_DIR / "icon.png"
        if icon.exists():
            try:
                self._icon = tk.PhotoImage(file=str(icon))
                self.iconphoto(True, self._icon)
            except tk.TclError:
                pass

    def _setup_styles(self) -> None:
        s = ttk.Style(self)
        if "clam" in s.theme_names():
            s.theme_use("clam")
        s.configure("Title.TLabel", font=("Segoe UI", 18, "bold"), foreground="#0f172a")
        s.configure("Sub.TLabel", foreground="#64748b")
        s.configure("Accent.TButton", background="#2563eb", foreground="white", padding=(12, 5))
        s.map("Accent.TButton", background=[("active", "#1d4ed8"), ("disabled", "#94a3b8")])
        s.configure("TButton", padding=(10, 5))
        s.configure("Card.TFrame", background=CARD_BG, relief="solid", borderwidth=1)
        s.configure("CardSub.TLabel", background=CARD_BG, foreground="#64748b")
        s.configure("CardValue.TLabel", background=CARD_BG, foreground="#0f172a", font=("Segoe UI", 18, "bold"))
        s.configure("Treeview", rowheight=24)
        s.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

    def _build_layout(self) -> None:
        self.columnconfigure(1, weight=1); self.rowconfigure(0, weight=1)
        side = tk.Frame(self, bg=SIDEBAR_BG, width=210); side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        tk.Label(side, text="Scraping &\nAI Studio", bg=SIDEBAR_BG, fg="white",
                 font=("Segoe UI", 15, "bold"), justify="left").pack(anchor="w", padx=16, pady=(20, 18))

        self.content = ttk.Frame(self); self.content.grid(row=0, column=1, sticky="nsew")
        self.content.rowconfigure(0, weight=1); self.content.columnconfigure(0, weight=1)

        tasks = build_scheduler_tasks(self.ctx)
        pages = [
            ("home", "Home", lambda p: HomeTab(p, self.ctx, self.show)),
            ("scraper", "Website Scraper", lambda p: ScraperTab(p, self.ctx)),
            ("inspector", "HTML Inspector", lambda p: InspectorTab(p, self.ctx)),
            ("browser", "Browser Automation", lambda p: BrowserTab(p, self.ctx)),
            ("monitor", "Change Monitor", lambda p: MonitorTab(p, self.ctx)),
            ("scheduler", "Task Scheduler", lambda p: SchedulerTab(p, self.ctx, tasks)),
            ("export", "Export Data", lambda p: ExportTab(p, self.ctx)),
            ("ai", "AI Analysis", lambda p: AITab(p, self.ctx)),
            ("analytics", "Data Analytics", lambda p: AnalyticsTab(p, self.ctx)),
            ("logs", "Activity Logs", lambda p: LogsTab(p, self.ctx)),
            ("settings", "Settings", lambda p: SettingsTab(p, self.ctx)),
        ]
        for key, label, factory in pages:
            try:
                page = factory(self.content)
            except Exception as exc:  # one broken module must not kill the app
                page = ttk.Frame(self.content)
                ttk.Label(page, text=f"{label} failed to load:\n{exc}", foreground="#c0392b").pack(padx=20, pady=20)
            page.grid(row=0, column=0, sticky="nsew")
            self.pages[key] = page
            btn = tk.Button(side, text=f"   {label}", anchor="w", bd=0, relief="flat", cursor="hand2", highlightthickness=0, takefocus=0,
                            bg=SIDEBAR_BG, fg=SIDEBAR_FG, activebackground="#334155",
                            activeforeground="white", font=("Segoe UI", 10), padx=8, pady=7,
                            command=lambda k=key: self.show(k))
            btn.pack(fill="x", padx=8, pady=1)
            self.nav_buttons[key] = btn

        bar = ttk.Frame(self); bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.status_var = tk.StringVar(value="Ready")
        self.count_var = tk.StringVar(value="Records: 0")
        ttk.Label(bar, textvariable=self.status_var, padding=(10, 4)).pack(side="left")
        ttk.Label(bar, textvariable=self.count_var, padding=(10, 4)).pack(side="right")

    def show(self, key: str) -> None:
        self.pages[key].tkraise()
        for k, b in self.nav_buttons.items():
            b.config(bg=SIDEBAR_ACTIVE if k == key else SIDEBAR_BG)
        self.current = key

    def on_close(self) -> None:
        for page in self.pages.values():
            if hasattr(page, "shutdown"):
                try:
                    page.shutdown()
                except Exception:
                    pass
        self.destroy()


def main() -> None:
    try:
        StudioApp().mainloop()
    except Exception as exc:  # last-resort message instead of a silent crash
        messagebox.showerror("Fatal error", str(exc))
        raise


if __name__ == "__main__":
    main()
