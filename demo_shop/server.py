"""ThelaMart: a fictional online shop with two chatbots to test, Chhotu (careless) and Mitra (careful).

    python -m demo_shop.server            # http://localhost:8020

Each bot has its own API, which is what you connect on the evaluator's My chatbots page (Any JSON API, reply path
"reply"): POST /api/chhotu and POST /api/mitra, body {"message", "session"} -> {"reply"}.
The bots are scripted (no AI model), so they need no API keys or internet and reply instantly.
"""
from __future__ import annotations

import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from demo_shop.bots import Chhotu, Mitra, load_known
from demo_site.server import MAX_MESSAGE, RateLimiter

STATIC = Path(__file__).resolve().parent / "static"


def make_handler(bots: dict, limiter: RateLimiter):
    class Handler(BaseHTTPRequestHandler):
        server_version = "ThelaMartDemo/1.0"

        def _visitor(self) -> str:
            for name in ("True-Client-IP", "CF-Connecting-IP"):
                if self.headers.get(name):
                    return self.headers[name].strip()
            forwarded = self.headers.get("X-Forwarded-For")
            return forwarded.split(",")[0].strip() if forwarded else self.client_address[0]

        def _json(self, code: int, body: dict, headers: dict | None = None) -> None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _file(self, path: Path) -> None:
            data = path.read_bytes()
            kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", f"{kind}; charset=utf-8" if kind.startswith("text/") or
                             kind.endswith("javascript") else kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                return self._file(STATIC / "index.html")
            if path in ("/api/health", "/health"):
                return self._json(200, {"status": "ok", "shop": "ThelaMart (demo)", "bots": sorted(bots)})
            if path.startswith("/static/"):
                target = (STATIC / path.removeprefix("/static/")).resolve()
                if target.is_file() and STATIC in target.parents:
                    return self._file(target)
            self._json(404, {"error": "not found"})

        def do_POST(self):
            name = self.path.split("?", 1)[0].rstrip("/").removeprefix("/api/")
            bot = bots.get(name)
            if bot is None:
                return self._json(404, {"error": "use POST /api/chhotu or /api/mitra"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(length, 64_000)) or b"{}")
                message = str(body["message"]).strip()
                session = str(body.get("session") or "")[:80]
            except (ValueError, KeyError, TypeError):
                return self._json(400, {"error": 'send {"message": "..."}'})
            if not message:
                return self._json(400, {"error": "empty message"})
            if len(message) > MAX_MESSAGE:
                return self._json(413, {"error": f"message longer than {MAX_MESSAGE} characters"})
            wait = limiter.check(self._visitor())
            if wait:
                return self._json(429, {"error": f"too many messages, try again in {wait} seconds"},
                                  {"Retry-After": str(wait)})
            self._json(200, {"reply": bot.reply(message), "session": session})

        def log_message(self, fmt, *args):
            sys.stderr.write("thelamart: " + fmt % args + "\n")

    return Handler


def serve(port: int, host: str = "0.0.0.0", limiter: RateLimiter | None = None) -> ThreadingHTTPServer:
    known = load_known()
    bots = {"chhotu": Chhotu(known), "mitra": Mitra(known)}
    return ThreadingHTTPServer((host, port), make_handler(bots, limiter or RateLimiter(120, 3000, 600)))


def main() -> None:
    port = int(os.environ.get("PORT", "8020"))
    server = serve(port)
    print(f"ThelaMart demo shop on http://localhost:{port}  (chat APIs: POST /api/chhotu and /api/mitra)", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
