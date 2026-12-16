"""Read-only web dashboard and JSON API built on the standard library."""
from __future__ import annotations

import json
from dataclasses import asdict
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .store import JobStore

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="3"><title>TaskForge</title>
<style>
body{{font-family:system-ui,sans-serif;margin:2rem auto;max-width:60rem;padding:0 1rem}}
.stats{{display:flex;gap:1rem;flex-wrap:wrap}}
.card{{border:1px solid #ccc;border-radius:8px;padding:1rem 2rem}}
.card b{{display:block;font-size:2rem}}
.table{{overflow-x:auto}}
table{{width:100%;border-collapse:collapse;margin-top:1.5rem}}
td,th{{text-align:left;padding:.5rem;border-bottom:1px solid #ddd}}
.dead{{color:#b00020}} .done{{color:#176f2c}}
</style></head><body><h1>TaskForge</h1><div class="stats">{cards}</div>
<div class="table"><table><tr><th>ID</th><th>Task</th><th>Status</th><th>Attempts</th>
<th>Error</th></tr>{rows}</table></div></body></html>"""


def render(store: JobStore) -> str:
    cards = "".join(f'<div class="card"><b>{n}</b>{s}</div>'
                    for s, n in store.stats().items())
    rows = "".join(
        f"<tr><td>{j.id}</td><td>{escape(j.task)}</td>"
        f'<td class="{j.status}">{j.status}</td>'
        f"<td>{j.attempts}/{j.max_attempts}</td><td>{escape(j.error or '')}</td></tr>"
        for j in store.list())
    return PAGE.format(cards=cards, rows=rows)


def make_server(store: JobStore, host: str = "127.0.0.1",
                port: int = 8000) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                self._send(200, "text/html", render(store))
            elif self.path == "/api/stats":
                self._send(200, "application/json", json.dumps(store.stats()))
            elif self.path == "/api/jobs":
                self._send(200, "application/json",
                           json.dumps([asdict(j) for j in store.list()]))
            else:
                self._send(404, "text/plain", "not found")

        def _send(self, code: int, kind: str, body: str):
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)
