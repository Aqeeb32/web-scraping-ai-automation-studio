# Web Scraping & AI Automation Studio

A desktop application (Python + Tkinter) for scraping, inspecting, automating, monitoring,
scheduling, exporting and analyzing web data - with AI analysis through **OpenRouter**.

Built with: Tkinter/ttk, Requests, BeautifulSoup, Playwright, Pandas, Matplotlib, schedule, python-dotenv.

## Features
| Page | What it does |
|---|---|
| Home | Overview cards, quick actions, recent activity |
| Website Scraper | Fetch HTML (status code, title, preview), scrape quotes/authors/tags, **Scrape All Pages** (auto pagination with `requests.Session`, delay, progress, Stop button) |
| HTML Inspector | Test any CSS selector on any URL; text and HTML shown separately, match count, example selectors |
| Browser Automation | Playwright + Chromium: launch/close, open site, page title, screenshots (`assets/screenshots/`), automated form demo |
| Change Monitor | Watch a CSS selector, detects `NEW CHANGE DETECTED` / `NO CHANGES`, history in `output/monitor_history.json`, local test page `assets/sample_page.html` |
| Task Scheduler | Runs a scraping task every N minutes (`schedule` library), history, logs in `output/logs/` |
| Export Data | CSV, Excel (XLSX), JSON via Pandas, timestamped file names |
| AI Analysis | Summary, topics, keywords, categories + "Ask AI" box (OpenRouter), configurable model |
| Data Analytics | Total records, unique authors, top tags, charts (auto-refresh after each scrape) |
| Activity Logs / Settings | Live log (saved in `output/logs/activity.log`) and persistent settings |

## Setup (Antigravity IDE or any terminal)
1. Open this folder in Antigravity IDE (File > Open Folder).
2. Open the integrated terminal (Ctrl + `) and activate your existing virtual environment:
   * Windows: `.venv\Scripts\activate`
   * macOS/Linux: `source .venv/bin/activate`
3. Install the dependencies (Tkinter is NOT installed with pip - it ships with Python;
   on Linux install it with `sudo apt install python3-tk`):
   ```
   pip install -r requirements.txt
   ```
4. Install the Chromium browser used by Playwright (one time):
   ```
   python -m playwright install chromium
   ```
5. Put your OpenRouter key in the existing `.env` file (the app only READS this file, never edits it):
   ```
   OPENROUTER_API_KEY=your_key_here
   ```
6. Run:
   ```
   python main.py
   ```
   In Antigravity you can also open `main.py` and press the Run button.

## Quick tour
1. **Website Scraper** > *Scrape All Pages* (about 10 seconds, 100 quotes). Try *Stop Scraping* mid-way: collected data is kept.
2. **Data Analytics** fills in automatically. **Export Data** saves CSV / Excel / JSON.
3. **AI Analysis** > *Analyze Scraped Data*, or type a question and press *Ask AI*.
4. **Change Monitor**: keep the default sample page and selector `.price`, press *Start Monitoring*,
   then edit `assets/sample_page.html` (e.g. change `$10.00` to `$12.00`) and save - the status turns red: **NEW CHANGE DETECTED**.
5. **Task Scheduler**: choose a task, interval `1`, *Start Scheduler* - runs appear in the history table.

## Architecture
```
main.py              window, sidebar navigation, status bar
config.py            paths, settings.json, .env loading (read-only)
core.py              UIBridge (thread-safe GUI updates), DataStore, ActivityLog
scraper.py           backend (fetch/parse/paginate) + Scraper tab
exporter.py          Pandas export + Export tab/buttons
html_inspector.py    CSS selector inspector
browser_automation.py  Playwright worker thread + tab
monitor.py           change detection + tab
scheduler.py         schedule-based scheduler + tab
ai_analyzer.py       OpenRouter client, batching, tab
analytics.py         Pandas stats + Matplotlib charts
dashboard.py / logs_view.py / settings_view.py   Home, Logs, Settings
tests/               mock website + backend and GUI test suites
```
**Threading rule:** worker threads never touch widgets. They call `ctx.bridge.call(fn, ...)`, which
puts the call on a queue that the Tk main loop drains with `after()`. Playwright runs in one dedicated
thread with a command queue (its objects must stay in the thread that created them).

## AI notes (OpenRouter)
* Endpoint: `https://openrouter.ai/api/v1/chat/completions`; the model is configurable in the AI tab and Settings
  (default `openai/gpt-4o-mini`; any OpenRouter model id works, including free `:free` models).
* To limit tokens, at most 60 records (setting) are sent, quotes are trimmed to 220 characters and sent in batches of 30.
* The key is never printed, logged, or shown. Errors handled: missing key, 401, 402 (credits), 404 (model), 429 (rate limit, one retry), timeouts, network errors.

## Responsible scraping
Default site `quotes.toscrape.com` is made for practice. For other sites check their terms, keep the
delay setting reasonable, and note that the monitor respects `robots.txt` and enforces a 30-second minimum for remote URLs.

## Tests
```
python -m tests.test_backend                              # no display needed
xvfb-run -a python -m tests.test_gui                      # Linux headless; on Windows/macOS just: python -m tests.test_gui
```
Tests use a local mock website (`tests/mock_site.py`) so they run offline.

## Troubleshooting
* `ModuleNotFoundError: tkinter` - install Tk for your Python (Linux: `sudo apt install python3-tk`).
* "Chromium is not installed" - run `python -m playwright install chromium`.
* "No OpenRouter API key found" - add `OPENROUTER_API_KEY=...` to `.env`, then restart the app.
