"""Backend tests (no GUI): run with  python -m tests.test_backend"""
import json
import shutil
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

import pandas as pd
import requests

import ai_analyzer
import analytics
import exporter
import html_inspector
import monitor
import scraper
from config import DEFAULT_SETTINGS, SAMPLE_PAGE
from scheduler import SchedulerEngine
from tests.mock_site import start_server

S = dict(DEFAULT_SETTINGS)
passed = failed = 0


def check(name, cond, extra=""):
    global passed, failed
    if cond:
        passed += 1; print(f"  PASS  {name}")
    else:
        failed += 1; print(f"  FAIL  {name} {extra}")


srv, base = start_server()
sess = scraper.make_session(S)

print("[scraper]")
st, html = scraper.fetch_html(sess, base + "/", 5)
check("fetch returns 200 + title", st == 200 and scraper.get_title(html) == "Quotes to Scrape")
recs, nxt = scraper.parse_quotes(html, base + "/")
check("page 1 has 10 quotes with tags", len(recs) == 10 and all(r["tags"] for r in recs))
check("next link detected + absolute", nxt == base + "/page/2/")
broken = "<div class='quote'><small class='author'>X</small></div><div class='quote'></div>"
r2, n2 = scraper.parse_quotes(broken)
check("missing elements handled", len(r2) == 2 and r2[0]["quote"] == "(missing quote)" and n2 is None)
allr, pages, why = scraper.scrape_all_pages(sess, base + "/", threading.Event(), 5, 0.0, 50)
check("pagination: 100 records / 10 pages / finished", (len(allr), pages, why) == (100, 10, "finished"), (len(allr), pages, why))
ev = threading.Event()
res = scraper.scrape_all_pages(sess, base + "/", ev, 5, 0.3, 50, lambda p, t, _: ev.set() if p == 3 else None)
check("Stop button logic keeps partial data", res[1] == 3 and res[2] == "stopped" and len(res[0]) == 30, res[1:])
_, p, why = scraper.scrape_all_pages(sess, base + "/", threading.Event(), 5, 0, 4)
check("max_pages honoured", p == 4 and why == "max_pages")
for label, url, tmo in (("timeout", base + "/slow", 1), ("HTTP 500", base + "/error500", 5), ("bad url", "ftp://x", 5)):
    try:
        scraper.scrape_single_page(sess, url, tmo); ok = False
    except scraper.ScrapeError:
        ok = True
    check(f"error handled: {label}", ok)
try:
    scraper.fetch_html(sess, "http://127.0.0.1:1/", 3); ok = False
except scraper.ScrapeError:
    ok = True
check("error handled: connection refused", ok)

print("[exporter]")
tmp = Path(tempfile.mkdtemp())
for fmt in ("csv", "xlsx", "json"):
    p = exporter.export_records(allr, fmt, tmp / "sub" / f"data.{fmt}")
    if fmt == "csv":
        n = len(pd.read_csv(p))
    elif fmt == "xlsx":
        n = len(pd.read_excel(p))
    else:
        data = json.loads(p.read_text(encoding="utf-8")); n = len(data) if isinstance(data[0]["tags"], list) else -1
    check(f"export {fmt}: 100 rows readable", n == 100, n)
try:
    exporter.export_records([], "csv", tmp / "x.csv"); ok = False
except exporter.ExportError:
    ok = True
check("export blocked when empty", ok)
check("timestamped filename", exporter.default_filename("csv").startswith("quotes_") and exporter.default_filename("json").endswith(".json"))

print("[inspector]")
for sel, expect in (("h1", 1), (".quote", 10), (".author", 10)):
    check(f"selector {sel!r} -> {expect}", len(html_inspector.inspect_html(html, sel)) == expect)
try:
    html_inspector.inspect_html(html, "div[["); ok = False
except html_inspector.InspectError:
    ok = True
check("invalid selector reported", ok)

print("[monitor]")
page = tmp / "page.html"; shutil.copy(SAMPLE_PAGE, page)
hist = tmp / "monitor_history.json"
e1 = monitor.check_once(str(page), ".price", S, hist)
e2 = monitor.check_once(str(page), ".price", S, hist)
page.write_text(page.read_text().replace("$10.00", "$12.50"), encoding="utf-8")
e3 = monitor.check_once(str(page), ".price", S, hist)
check("first check = baseline, no change", e1["status"].startswith("NO CHANGES") and not e1["changed"])
check("unchanged page -> NO CHANGES", e2["status"] == "NO CHANGES")
check("edited page -> NEW CHANGE DETECTED", e3["status"] == "NEW CHANGE DETECTED" and e3["previous_items"] == ["Price: $10.00"])
check("history persisted with 3 entries", len(json.loads(hist.read_text())["history"]) == 3)
check("remote fetch via requests works", monitor.extract_content(base + "/", "h1", S) == ["Quotes to Scrape"])
for label, args in (("bad selector", (str(page), "a[[")), ("HTTP 500", (base + "/error500", "h1")), ("missing file", (str(tmp / "nope.html"), "h1"))):
    try:
        monitor.extract_content(*args, S); ok = False
    except monitor.MonitorError:
        ok = True
    check(f"monitor error handled: {label}", ok)
t = monitor.MonitorThread(str(page), ".price", 1, S, lambda e: results.append(e), lambda m: None, hist)
results = []; t.start(); time.sleep(2.5); t.stop_event.set(); t.join(3)
check("monitor thread loops and stops", len(results) >= 2 and not t.is_alive(), len(results))

print("[scheduler @ 0.05 min]")
runs = []
eng = SchedulerEngine(runs.append, lambda s: None)
calls = {"n": 0}
def flaky():
    calls["n"] += 1
    if calls["n"] == 1:
        raise RuntimeError("simulated failure")
    return "ok"
eng.start("flaky", flaky, 0.05)   # 3 seconds
time.sleep(8)
eng.stop(); time.sleep(1.2)
n_after = len(runs); time.sleep(3.5)
check("scheduler ran repeatedly", len(runs) >= 2, len(runs))
check("exception did not stop scheduler", runs and not runs[0]["ok"] and any(r["ok"] for r in runs[1:]))
check("stop is safe (no more runs)", len(runs) == n_after and not eng.active)

print("[ai_analyzer]")
fake = lambda msgs, model, **kw: "FAKE:" + msgs[-1]["content"][:20]
big = [{"quote": "x" * 500, "author": "A", "tags": ["t"]}] * 500
sent = []
def spy(msgs, model, **kw):
    sent.append(msgs[-1]["content"]); return "ok"
out = ai_analyzer.analyze_records(big, "m", 500, chat_fn=spy)
check("large dataset capped & batched (<=5 calls)", len(sent) <= ai_analyzer.MAX_BATCHES + 1 and "of 500 records" in out, len(sent))
check("long quotes trimmed", all(len(l) < 300 for l in ai_analyzer.compact(big, 5)))
check("ask_about_records works", ai_analyzer.ask_about_records("hi?", allr, "m", chat_fn=fake).startswith("FAKE"))
for label, fn in (("empty data", lambda: ai_analyzer.analyze_records([], "m", chat_fn=fake)),
                  ("empty question", lambda: ai_analyzer.ask_about_records(" ", allr, "m", chat_fn=fake)),
                  ("missing key", lambda: ai_analyzer.chat([], "m", api_key=None))):
    with mock.patch.object(ai_analyzer, "get_api_key", return_value=None):
        try:
            fn(); ok = False
        except ai_analyzer.AIError:
            ok = True
    check(f"AI error handled: {label}", ok)
def fake_post(code, body=None, exc=None):
    def post(*a, **k):
        if exc: raise exc
        r = mock.Mock(status_code=code, headers={}, text="x"); r.json.return_value = body or {}; return r
    return post
cases = [("401 bad key", fake_post(401)), ("402 credits", fake_post(402)), ("429 rate limit", fake_post(429)),
         ("500 api error", fake_post(500, {"error": {"message": "oops"}})), ("timeout", fake_post(0, exc=requests.Timeout())),
         ("network", fake_post(0, exc=requests.ConnectionError()))]
for label, post in cases:
    with mock.patch("ai_analyzer.requests.post", post), mock.patch("ai_analyzer.time.sleep"):
        try:
            ai_analyzer.chat([{"role": "user", "content": "hi"}], "m", api_key="SECRET-KEY-123"); ok = False; msg = ""
        except ai_analyzer.AIError as exc:
            ok = True; msg = str(exc)
    check(f"AI error handled: {label} (key not leaked)", ok and "SECRET-KEY-123" not in msg)
good = {"choices": [{"message": {"content": " hello "}}]}
with mock.patch("ai_analyzer.requests.post", fake_post(200, good)):
    check("AI success parsed", ai_analyzer.chat([], "m", api_key="k") == "hello")

print("[analytics]")
st = analytics.compute_stats(allr)
check("stats: totals", st["total"] == 100 and st["unique_authors"] == 5 and len(st["top_tags"]) == 8)
check("stats: empty dataset", analytics.compute_stats([])["total"] == 0)

shutil.rmtree(tmp, ignore_errors=True)
print(f"\nBACKEND RESULT: {passed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
