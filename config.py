"""Central configuration: paths, settings persistence and .env loading.

The .env file is only READ (never written) so your API keys stay safe.
"""
import json
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
SCREENSHOT_DIR = ASSETS_DIR / "screenshots"
OUTPUT_DIR = BASE_DIR / "output"
LOG_DIR = OUTPUT_DIR / "logs"
SETTINGS_FILE = OUTPUT_DIR / "settings.json"
MONITOR_HISTORY_FILE = OUTPUT_DIR / "monitor_history.json"
SAMPLE_PAGE = ASSETS_DIR / "sample_page.html"

APP_NAME = "Web Scraping & AI Automation Studio"
DEFAULT_URL = "https://quotes.toscrape.com/"

for _d in (ASSETS_DIR, SCREENSHOT_DIR, OUTPUT_DIR, LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Read-only: load_dotenv never modifies the file.
load_dotenv(BASE_DIR / ".env")

DEFAULT_SETTINGS = {
    "default_url": DEFAULT_URL,
    "request_timeout": 15,
    "request_delay": 1.0,
    "max_pages": 50,
    "user_agent": "WebScrapingStudio/1.0 (educational project)",
    "ai_model": "openai/gpt-4o-mini",
    "ai_max_records": 60,
    "headless": True,
}


def load_settings() -> dict:
    data = dict(DEFAULT_SETTINGS)
    try:
        if SETTINGS_FILE.exists():
            data.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return data


def save_settings(settings: dict) -> None:
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def get_api_key() -> str | None:
    """Return the OpenRouter key from the environment (never print it)."""
    for name in ("OPENROUTER_API_KEY", "OPEN_ROUTER_API_KEY", "OPENROUTER_KEY"):
        value = os.getenv(name)
        if value and value.strip():
            return value.strip()
    return None
