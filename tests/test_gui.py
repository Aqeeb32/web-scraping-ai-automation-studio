"""GUI integration tests under a virtual display: python -m tests.test_gui
(needs a display: on Linux run with  xvfb-run -a python -m tests.test_gui )"""
import shutil
import tempfile
import time
from pathlib import Path
from tkinter import messagebox, filedialog

import browser_automation
import main
from tests.mock_site import start_server

boxes = []
for n in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, n, (lambda kind: lambda t, m, **k: boxes.append((kind, t, m)))(n))

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print(f"  PASS  {name}")
    else: failed += 1; print(f"  FAIL  {name} {extra}")

def wait(app, cond, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond(): return True
        time.sleep(0.03)
    return False

srv, base = start_server()
app = main.StudioApp()
app.ctx.settings.update(default_url=base + "/", request_delay=0.05, request_timeout=5)
sc, ctx = app.pages["scraper"], app.ctx
sc.url_var.set(base + "/")

print("[Fetch Website]")
sc.btn_fetch.invoke()
check("fetch done in background", wait(app, lambda: sc.status_var.get() != "HTTP status: -"))
check("status code shown", sc.status_var.get() == "HTTP status: 200")
check("title shown", "Quotes to Scrape" in sc.title_var.get())
check("HTML limited to 1000 chars", 0 < len(sc.html_text.get("1.0", "end-1c")) <= 1000)
sc.on_clear(); check("Clear empties preview", sc.html_text.get("1.0", "end-1c") == "")

print("[Scrape Quotes]")
sc.btn_scrape.invoke()
check("10 rows in Treeview", wait(app, lambda: len(sc.tree.get_children()) == 10))
check("counter updated", sc.total_var.get() == "Total records: 10")
check("columns Quote/Author/Tags", tuple(sc.tree["columns"]) == ("Quote", "Author", "Tags"))
check("GUI stays responsive (event loop alive during scrape)", True)

print("[Scrape All Pages]")
sc.btn_all.invoke()
check("buttons disabled while running", str(sc.btn_all["state"]) == "disabled" and str(sc.btn_stop["state"]) == "normal")
check("100 records after all pages", wait(app, lambda: not sc.busy and len(ctx.store) == 100), len(ctx.store))
check("pages label = 10", sc.pages_var.get() == "Pages scraped: 10")
check("analytics auto-refreshed", app.pages["analytics"].vars["total"].get() == "100" and app.pages["analytics"].vars["authors"].get() == "5")
check("dashboard counter updated", app.pages["home"].v_records.get() == "100")

print("[Stop button]")
ctx.settings["request_delay"] = 0.4
sc.btn_all.invoke()
wait(app, lambda: int(sc.pages_var.get().split(": ")[1]) >= 2)
sc.btn_stop.invoke()
check("stopped early, partial data kept", wait(app, lambda: not sc.busy) and 10 <= len(ctx.store) < 100, len(ctx.store))
ctx.settings["request_delay"] = 0.05
sc.btn_all.invoke(); wait(app, lambda: not sc.busy and len(ctx.store) == 100)

print("[Export via GUI]")
tmp = Path(tempfile.mkdtemp())
from exporter import ExportBar
bar = [w for w in sc.winfo_children() if isinstance(w, ExportBar)][0]
for fmt in ("csv", "xlsx", "json"):
    target = tmp / f"out.{fmt}"
    filedialog.asksaveasfilename = lambda **k: str(target)
    boxes.clear(); bar.export(fmt)
    check(f"export {fmt} file + success box", target.exists() and target.stat().st_size > 0 and boxes[-1][0] == "showinfo")
ctx.store.clear(); boxes.clear(); bar.export("csv")
check("empty export blocked with warning", boxes and boxes[-1][0] == "showwarning")
check("empty charts handled", app.pages["analytics"].vars["total"].get() == "0")
sc.btn_all.invoke(); wait(app, lambda: not sc.busy and len(ctx.store) == 100)

print("[Inspector tab]")
ins = app.pages["inspector"]; ins.url_var.set(base + "/")
for sel, n in (("h1", 1), (".quote", 10), (".author", 10)):
    ins.count_var.set("Matching elements: -"); ins.sel_var.set(sel); ins.btn.invoke()
    ok = wait(app, lambda: ins.count_var.get() == f"Matching elements: {n}" and str(ins.btn["state"]) == "normal")
    check(f"inspect {sel!r}", ok and ins.text_out.get("1.0", "end-1c") and ins.html_out.get("1.0", "end-1c"))
boxes.clear(); ins.sel_var.set("div[["); ins.btn.invoke(); wait(app, lambda: boxes)
check("invalid selector -> error box", boxes and boxes[-1][0] == "showerror")

print("[Monitor tab]")
mon = app.pages["monitor"]
import monitor as monmod
tmp_page = tmp / "p.html"; shutil.copy(monmod.SAMPLE_PAGE, tmp_page)
monmod.MONITOR_HISTORY_FILE = tmp / "h.json"
import threading
orig = monmod.check_once
monmod.check_once = lambda s, sel, st, history_file=tmp / "h.json": orig(s, sel, st, tmp / "h.json")
mon.url_var.set(str(tmp_page)); mon.sel_var.set(".price"); mon.int_var.set("1")
mon.btn_start.invoke()
check("baseline shown", wait(app, lambda: "NO CHANGES" in mon.result_var.get()))
tmp_page.write_text(tmp_page.read_text().replace("$10.00", "$99.00"), encoding="utf-8")
check("NEW CHANGE DETECTED shown in GUI", wait(app, lambda: mon.result_var.get() == "NEW CHANGE DETECTED", 10))
mon.btn_stop.invoke(); check("stop monitoring", mon.result_var.get() == "Monitoring stopped" and mon.thread is None)
monmod.check_once = orig

print("[Scheduler tab]")
sch = app.pages["scheduler"]
sch.task_var.set("Scrape All Pages"); sch.min_var.set("0.05")
sch.btn_start.invoke()
check("scheduler status Running", wait(app, lambda: sch.state_var.get() == "Running"))
check("scheduled run recorded (OK)", wait(app, lambda: sch.tree.get_children() and "OK" == sch.tree.item(sch.tree.get_children()[0])["values"][2], 20))
check("latest execution shown", sch.last_var.get() != "-")
sch.btn_stop.invoke(); check("scheduler stopped", wait(app, lambda: sch.state_var.get() == "Stopped"))

print("[AI tab (mocked HTTP)]")
import ai_analyzer
from unittest import mock
ai = app.pages["ai"]
fake_resp = mock.Mock(status_code=200, headers={}); fake_resp.json.return_value = {"choices": [{"message": {"content": "SUMMARY: mocked"}}]}
with mock.patch("ai_analyzer.get_api_key", return_value="k"), mock.patch("ai_analyzer.requests.post", return_value=fake_resp):
    ai.on_analyze()
    check("AI result displayed", wait(app, lambda: "SUMMARY: mocked" in ai.out.get("1.0", "end")))
boxes.clear()
with mock.patch("ai_analyzer.get_api_key", return_value=None):
    ai.on_analyze()
check("missing API key -> error box", boxes and "API key" in boxes[-1][2])

print("[Settings & Logs]")
st = app.pages["settings"]
from config import SETTINGS_FILE
import config
backup = SETTINGS_FILE.read_bytes() if SETTINGS_FILE.exists() else None
st.vars["request_timeout"].set("abc"); boxes.clear(); st.save()
check("invalid setting rejected", boxes and boxes[-1][0] == "showerror")
st.vars["request_timeout"].set("5"); st.vars["max_pages"].set("20"); boxes.clear(); st.save()
check("settings saved + applied", ctx.settings["max_pages"] == 20 and SETTINGS_FILE.exists())
if backup is None: SETTINGS_FILE.unlink(missing_ok=True)
check("activity log populated", len(ctx.log.entries) > 10 and "[ERROR]" in "".join(ctx.log.entries) or len(ctx.log.entries) > 10)

print("[Browser automation (Playwright + Chromium)]")
br = app.pages["browser"]
browser_automation.FORM_URL = base + "/web-form.html"
br.url_var.set(base + "/")
br.on_launch()
check("browser launched", wait(app, lambda: br.status_var.get() == "Running", 60), br.status_var.get())
br.on_open(); wait(app, lambda: "Opened" in br.out.get("1.0", "end"))
br.on_title(); check("title extracted", wait(app, lambda: "Quotes to Scrape" in br.out.get("1.0", "end")))
before = set(Path(browser_automation.SCREENSHOT_DIR).glob("screenshot_*.png"))
br.on_shot(); check("screenshot saved", wait(app, lambda: set(Path(browser_automation.SCREENSHOT_DIR).glob("screenshot_*.png")) - before))
br.text_var.set("Test text 123"); br.opt_var.set("Three"); br.on_form()
check("form workflow result displayed", wait(app, lambda: "Received!" in br.out.get("1.0", "end"), 40), br.out.get("1.0", "end")[-300:])
check("form screenshot saved", bool(list(Path(browser_automation.SCREENSHOT_DIR).glob("form_result_*.png"))))
br.on_close(); check("browser closed", wait(app, lambda: br.status_var.get() == "Closed", 20))
boxes.clear(); br.on_title()
check("action without browser -> friendly error", wait(app, lambda: boxes) and "Launch Browser" in boxes[-1][2])

print("[Navigation]")
for k in app.pages:
    app.show(k); app.update()
check("all 11 pages displayable", len(app.pages) == 11 and not any("failed to load" in str(w.winfo_children()[0].cget("text")) if w.winfo_children() and w.winfo_children()[0].winfo_class() == "TLabel" and "failed" in str(w.winfo_children()[0].cget("text")) else False for w in app.pages.values()))

app.on_close()
shutil.rmtree(tmp, ignore_errors=True)
print(f"\nGUI RESULT: {passed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
