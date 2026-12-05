"""AI analysis through OpenRouter (OpenAI-compatible chat completions API).

* The key is read from the environment (loaded from .env by config.py).
  Expected variable name:  OPENROUTER_API_KEY
* The key is never printed, logged or shown in the GUI, and .env is never written.
* Large datasets are capped and processed in batches to limit token usage.
"""
import time
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
from typing import Callable

import requests

from config import get_api_key
from core import AppContext, run_in_thread

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
BATCH_SIZE = 30            # records per request
MAX_QUOTE_CHARS = 220      # trim long texts
MAX_BATCHES = 4            # hard ceiling on API calls per analysis
POPULAR_MODELS = [
    "openai/gpt-4o-mini",
    "meta-llama/llama-3.3-70b-instruct",
    "google/gemini-2.0-flash-001",
    "anthropic/claude-3.5-haiku",
    "mistralai/mistral-small-3.1-24b-instruct",
]


class AIError(Exception):
    """Friendly message for the GUI."""


def chat(messages: list[dict], model: str, api_key: str | None = None,
         timeout: float = 60, max_tokens: int = 900, retries: int = 1) -> str:
    api_key = api_key or get_api_key()
    if not api_key:
        raise AIError("No OpenRouter API key found.\nAdd this line to your .env file and restart:\n"
                      "OPENROUTER_API_KEY=your_key_here")
    if not model.strip():
        raise AIError("Please choose a model (for example openai/gpt-4o-mini).")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json",
               "X-Title": "Web Scraping & AI Automation Studio"}
    body = {"model": model.strip(), "messages": messages, "max_tokens": max_tokens, "temperature": 0.3}
    for attempt in range(retries + 1):
        try:
            resp = requests.post(OPENROUTER_URL, headers=headers, json=body, timeout=timeout)
        except requests.Timeout:
            raise AIError("The AI request timed out. Try again or choose a faster model.")
        except requests.ConnectionError:
            raise AIError("Network error: could not reach openrouter.ai. Check your internet connection.")
        except requests.RequestException as exc:
            raise AIError(f"Request failed: {exc}")
        if resp.status_code == 429 and attempt < retries:
            time.sleep(min(float(resp.headers.get("Retry-After", 3) or 3), 10))
            continue
        break
    code = resp.status_code
    if code == 401:
        raise AIError("OpenRouter rejected the API key (401). Check OPENROUTER_API_KEY in .env.")
    if code == 402:
        raise AIError("OpenRouter says you are out of credits (402). Add credits or use a free model.")
    if code == 404:
        raise AIError(f"Model '{model}' was not found (404). Check the model name.")
    if code == 429:
        raise AIError("Rate limit reached (429). Wait a minute and try again.")
    if code >= 400:
        try:
            detail = resp.json().get("error", {}).get("message", "")
        except ValueError:
            detail = resp.text[:200]
        raise AIError(f"API error {code}: {detail}")
    try:
        return resp.json()["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, ValueError, TypeError):
        raise AIError("The AI service returned an unexpected response.")


def compact(records: list[dict], limit: int) -> list[str]:
    """Turn records into short lines and cap how many are sent."""
    lines = []
    for i, r in enumerate(records[:limit], 1):
        q = r["quote"] if len(r["quote"]) <= MAX_QUOTE_CHARS else r["quote"][:MAX_QUOTE_CHARS] + "..."
        lines.append(f"{i}. \"{q}\" - {r['author']} [tags: {', '.join(r['tags']) or 'none'}]")
    return lines


def analyze_records(records: list[dict], model: str, max_records: int = 60,
                    chat_fn: Callable = chat, progress: Callable[[str], None] = lambda s: None) -> str:
    if not records:
        raise AIError("There is no scraped data yet. Scrape some quotes first.")
    max_records = max(1, min(max_records, BATCH_SIZE * MAX_BATCHES))
    lines = compact(records, max_records)
    note = f"(Analyzed {len(lines)} of {len(records)} records to limit token usage.)\n\n" \
        if len(lines) < len(records) else ""
    batches = [lines[i:i + BATCH_SIZE] for i in range(0, len(lines), BATCH_SIZE)]
    system = {"role": "system", "content": "You are a concise data analyst. Be factual and brief."}

    digests = []
    for n, batch in enumerate(batches, 1):
        progress(f"Analyzing batch {n}/{len(batches)}...")
        if len(batches) == 1:
            digests.append("\n".join(batch))
        else:
            digests.append(chat_fn([system, {"role": "user", "content":
                "Condense these quotes into 5 bullet points covering the main themes, "
                "keywords and authors:\n" + "\n".join(batch)}], model, max_tokens=400))
    progress("Writing final report...")
    material = "\n\n".join(digests)
    prompt = ("Based on the scraped quotes data below, write a report with exactly these sections:\n"
              "1. SUMMARY (3-4 sentences)\n2. COMMON TOPICS (bullets)\n3. KEYWORDS (comma separated, 10-15)\n"
              "4. CATEGORIES (group the quotes into 3-6 categories with a short description and the quote numbers "
              "or authors in each)\n\nDATA:\n" + material)
    return note + chat_fn([system, {"role": "user", "content": prompt}], model)


def ask_about_records(question: str, records: list[dict], model: str, max_records: int = 40,
                      chat_fn: Callable = chat) -> str:
    if not question.strip():
        raise AIError("Please type a question.")
    context = "\n".join(compact(records, min(max_records, 40))) if records else "(no scraped data available)"
    msgs = [{"role": "system", "content": "You answer questions about scraped web data. "
                                          "Use the data when relevant; say so if it is not enough."},
            {"role": "user", "content": f"DATA:\n{context}\n\nQUESTION: {question.strip()}"}]
    return chat_fn(msgs, model, max_tokens=700)


class AITab(ttk.Frame):
    def __init__(self, parent, ctx: AppContext):
        super().__init__(parent)
        self.ctx = ctx
        self._build()

    def _build(self) -> None:
        ttk.Label(self, text="AI Analysis (OpenRouter)", style="Title.TLabel").pack(anchor="w", padx=16, pady=(14, 2))
        ttk.Label(self, text="Summaries, topics, keywords and categories for your scraped data.",
                  style="Sub.TLabel").pack(anchor="w", padx=16)

        f = ttk.Frame(self); f.pack(fill="x", padx=16, pady=10)
        ttk.Label(f, text="Model:").pack(side="left")
        self.model_var = tk.StringVar(value=self.ctx.settings["ai_model"])
        ttk.Combobox(f, textvariable=self.model_var, values=POPULAR_MODELS, width=42).pack(side="left", padx=8)
        has_key = bool(get_api_key())
        ttk.Label(f, text="API key: found in .env" if has_key else "API key: NOT found (set OPENROUTER_API_KEY in .env)",
                  foreground="#1e8449" if has_key else "#c0392b").pack(side="left", padx=12)

        b = ttk.Frame(self); b.pack(fill="x", padx=16)
        self.btn_an = ttk.Button(b, text="Analyze Scraped Data", style="Accent.TButton", command=self.on_analyze)
        self.btn_an.pack(side="left")
        self.count_var = tk.StringVar()
        ttk.Label(b, textvariable=self.count_var, style="Sub.TLabel").pack(side="left", padx=12)
        self.progress = ttk.Progressbar(b, mode="indeterminate", length=140)
        self.progress.pack(side="right")
        self.state_var = tk.StringVar(value="Idle")
        ttk.Label(b, textvariable=self.state_var).pack(side="right", padx=10)

        a = ttk.Frame(self); a.pack(fill="x", padx=16, pady=10)
        ttk.Label(a, text="Ask AI:").pack(side="left")
        self.q_var = tk.StringVar()
        e = ttk.Entry(a, textvariable=self.q_var); e.pack(side="left", fill="x", expand=True, padx=8)
        e.bind("<Return>", lambda _e: self.on_ask())
        self.btn_ask = ttk.Button(a, text="Ask AI", command=self.on_ask)
        self.btn_ask.pack(side="left")

        self.out = scrolledtext.ScrolledText(self, wrap="word", font=("Segoe UI", 10))
        self.out.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        self.out.insert("1.0", "Results appear here.\n\nTip: scrape some quotes first, then click 'Analyze Scraped Data'.")
        self.ctx.store.subscribe(self._update_count)
        self._update_count()

    def _update_count(self) -> None:
        self.count_var.set(f"{len(self.ctx.store)} records available")

    def _busy(self, busy: bool, text: str = "") -> None:
        for b in (self.btn_an, self.btn_ask):
            b.config(state="disabled" if busy else "normal")
        (self.progress.start(12) if busy else self.progress.stop())
        self.state_var.set(text or ("Working..." if busy else "Idle"))

    def _run(self, label: str, fn: Callable[[], str]) -> None:
        if not get_api_key():
            messagebox.showerror("Missing API key", "No OpenRouter API key found.\n\nAdd this line to your .env file "
                                 "and restart the app:\nOPENROUTER_API_KEY=your_key_here")
            return
        self.ctx.settings["ai_model"] = self.model_var.get().strip()
        self._busy(True, label)
        self.ctx.log.add(f"AI request started ({self.model_var.get().strip()})")

        def work():
            try:
                self.ctx.bridge.call(self._done, fn())
            except AIError as exc:
                self.ctx.bridge.call(self._fail, str(exc))
            except Exception as exc:
                self.ctx.bridge.call(self._fail, f"Unexpected error: {exc}")
        run_in_thread(work, name="ai")

    def on_analyze(self) -> None:
        records, model = self.ctx.store.records, self.model_var.get()
        if not records:
            messagebox.showinfo("No data", "Scrape some quotes first (Scraper tab).")
            return
        self._run("Analyzing...", lambda: analyze_records(
            records, model, self.ctx.settings["ai_max_records"],
            progress=lambda s: self.ctx.bridge.call(self.state_var.set, s)))

    def on_ask(self) -> None:
        q, model = self.q_var.get(), self.model_var.get()
        if not q.strip():
            messagebox.showinfo("Ask AI", "Type a question first.")
            return
        records = self.ctx.store.records
        self._run("Thinking...", lambda: f"Q: {q.strip()}\n\n" + ask_about_records(q, records, model))

    def _done(self, text: str) -> None:
        self._busy(False, "Done")
        self.out.delete("1.0", "end"); self.out.insert("1.0", text)
        self.ctx.log.add("AI response received")

    def _fail(self, msg: str) -> None:
        self._busy(False, "Error")
        self.ctx.log.add(msg.splitlines()[0], "ERROR")
        messagebox.showerror("AI error", msg)
