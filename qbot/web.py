"""Tiny local web server for HTML tools.

Browsers can't call q512d's RPC directly (it isn't CORS-enabled and it has no
password, which is exactly why it must stay private). QBot serves the
``tools/`` folder and a small read-only JSON API built on the same
``ToolRegistry`` the AI uses:

    GET /tools/<file>         static files from the tools/ folder
    GET /api/tools            names and descriptions of the available tools
    GET /api/<tool>?arg=val   run one read tool, e.g. /api/node_status

Rules: binds to 127.0.0.1 only; GET and HEAD only; requests whose Host header
isn't 127.0.0.1/localhost are refused (blocks DNS-rebinding pages); no CORS
headers, so other websites can't read the answers; only tools in the
registry (read-only) can run; no file outside tools/ is served.
"""
from __future__ import annotations

import html as htmlmod
import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .tools.base import ToolRegistry

ALLOWED_HOSTS = ("127.0.0.1", "localhost")
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def _coerce(value: str):
    """Query-string values arrive as text; turn plain integers into ints."""
    if value.lstrip("-").isdigit():
        return int(value)
    if value in ("true", "false"):
        return value == "true"
    return value


class ToolServer:
    def __init__(self, registry: ToolRegistry, tools_dir: Path, port: int, log=None):
        self.registry, self.tools_dir = registry, tools_dir.resolve()
        self.log = log or (lambda msg: None)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), self._handler())
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def url(self, page: str = "") -> str:
        return "http://127.0.0.1:%d/%s" % (self.port, page.lstrip("/"))

    def start(self) -> "ToolServer":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "QBot"
            sys_version = ""

            def log_message(self, fmt, *args):
                server.log("web: " + fmt % args)

            def _send(self, code: int, body: bytes, ctype: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in SECURITY_HEADERS.items():
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def _json(self, code: int, obj) -> None:
                self._send(code, json.dumps(obj).encode(), "application/json")

            def _host_ok(self) -> bool:
                host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
                return host in ALLOWED_HOSTS

            def do_HEAD(self):  # noqa: N802
                self.do_GET()

            def do_GET(self):  # noqa: N802
                if not self._host_ok():
                    return self._json(403, {"ok": False, "error": "forbidden host"})
                parts = urlsplit(self.path)
                path = unquote(parts.path)
                if path in ("/", "/tools", "/tools/"):
                    return self._index()
                if path == "/api/tools":
                    return self._json(200, {"ok": True, "result": [
                        {"name": t.name, "description": t.description}
                        for t in server.registry.available()]})
                if path.startswith("/api/"):
                    name = path[len("/api/"):]
                    args = {k: _coerce(v[-1]) for k, v in parse_qs(parts.query).items()}
                    outcome = server.registry.call(name, args)
                    return self._json(200 if outcome["ok"] else 400, outcome)
                if path.startswith("/tools/"):
                    return self._static(path[len("/tools/"):])
                return self._json(404, {"ok": False, "error": "not found"})

            def do_POST(self):  # noqa: N802
                self._json(405, {"ok": False, "error": "read-only: GET only"})

            do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_POST  # noqa: N815

            def _static(self, rel: str) -> None:
                target = (server.tools_dir / rel).resolve()
                if server.tools_dir not in target.parents or not target.is_file():
                    return self._json(404, {"ok": False, "error": "not found"})
                ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype in ("application/javascript",):
                    ctype += "; charset=utf-8"
                self._send(200, target.read_bytes(), ctype)

            def _index(self) -> None:
                pages = sorted(p.name for p in server.tools_dir.glob("*.html"))
                cards = []
                for name in pages:
                    href = "/tools/" + htmlmod.escape(name, quote=True)
                    label = htmlmod.escape(name)
                    sub = "dashboard" if name.lower() == "q512.html" else "HTML tool"
                    cards.append(
                        '<a class="card" href="%s"><div class="k">%s</div>'
                        '<div class="v">%s</div></a>' % (href, sub, label))
                if not cards:
                    grid = ('<p class="hint">No HTML tools in the tools/ folder yet. '
                            "Ask QBot to make one and save it with /save.</p>")
                else:
                    grid = '<div class="grid">%s</div>' % "".join(cards)
                html = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>QBot tools</title>
<style>
  :root { --bg:#0f1419; --card:#1a2129; --line:#2a333d; --text:#e6e9ec;
          --muted:#8b96a3; --link:#58a6ff; }
  * { box-sizing: border-box; }
  body { margin:0; font:15px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif;
         background:var(--bg); color:var(--text); }
  header { display:flex; flex-wrap:wrap; align-items:baseline; gap:12px;
           padding:18px 22px; border-bottom:1px solid var(--line); }
  h1 { font-size:20px; margin:0; }
  header .sub { color:var(--muted); font-size:13px; }
  main { padding:18px 22px; max-width:1100px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(210px, 1fr)); gap:12px; }
  a.card { display:block; background:var(--card); border:1px solid var(--line);
           border-radius:10px; padding:12px 14px; color:var(--text); text-decoration:none; }
  a.card:hover { border-color:var(--link); }
  .k { color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.04em; }
  .v { font-size:18px; margin-top:4px; word-break:break-all; }
  .hint { color:var(--muted); font-size:13px; margin-top:22px; }
  a { color:var(--link); text-decoration:none; } a:hover { text-decoration:underline; }
  footer { padding:14px 22px 30px; color:var(--muted); font-size:12px; }
</style>
</head>
<body>
<header>
  <h1>QBot tools</h1>
  <span class="sub">pages in this QBot folder, served only on this computer</span>
</header>
<main>
  %s
  <p class="hint"><a href="/tools/Q512.html">Q512 dashboard</a> &middot;
     <a href="/api/tools">API list</a></p>
</main>
<footer>These pages talk to your node through QBot's read-only API on 127.0.0.1.</footer>
</body>
</html>""" % grid
                self._send(200, html.encode(), "text/html; charset=utf-8")

        return Handler
