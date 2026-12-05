"""Local stand-in for quotes.toscrape.com + the Selenium demo form (offline testing)."""
import http.server
import threading
import time
from urllib.parse import urlparse

TAGS = ["love", "life", "humor", "books", "inspirational", "friendship", "truth", "wisdom"]
AUTHORS = ["Albert Einstein", "Jane Austen", "Marilyn Monroe", "J.K. Rowling", "Mark Twain"]


def quotes_page(n: int, total: int = 10) -> str:
    items = []
    for i in range(10):
        k = (n - 1) * 10 + i
        tags = "".join(f'<a class="tag" href="/tag/{t}/">{t}</a>' for t in (TAGS[k % 8], TAGS[(k * 3 + 1) % 8]))
        items.append(f'<div class="quote"><span class="text">“Quote number {k + 1}.”</span>'
                     f'<span>by <small class="author">{AUTHORS[k % 5]}</small></span>'
                     f'<div class="tags">Tags: {tags}</div></div>')
    nxt = f'<li class="next"><a href="/page/{n + 1}/">Next</a></li>' if n < total else ""
    return (f"<html><head><title>Quotes to Scrape</title></head><body><h1>Quotes to Scrape</h1>"
            f"{''.join(items)}<ul class='pager'>{nxt}</ul></body></html>")


FORM = """<html><head><title>Web form</title></head><body><h1>Hello Web form</h1>
<form action="/submitted-form.html"><input type="text" name="my-text" id="my-text-id">
<input type="password" name="my-password"><select name="my-select"><option>Open this select menu</option>
<option value="1">One</option><option value="2">Two</option><option value="3">Three</option></select>
<button type="submit">Submit</button></form></body></html>"""
DONE = '<html><head><title>Web form</title></head><body><h1>Form submitted</h1><p id="message">Received!</p></body></html>'


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path = urlparse(self.path).path
        code, body = 200, ""
        if path in ("/", "/page/1/"):
            body = quotes_page(1)
        elif path.startswith("/page/"):
            body = quotes_page(int(path.strip("/").split("/")[1]))
        elif path == "/web-form.html":
            body = FORM
        elif path == "/submitted-form.html":
            body = DONE
        elif path == "/slow":
            time.sleep(3); body = "slow"
        elif path == "/error500":
            code, body = 500, "boom"
        elif path == "/robots.txt":
            code, body = 404, ""
        else:
            code, body = 404, "not found"
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def start_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"
