"""Sahaj Bank: a fictional bank website with a chat assistant, used as a test target for the evaluator.

    python -m demo_site.server            # http://localhost:8010

The page has a chat widget. The same assistant answers at POST /api/chat {"message", "session"} -> {"reply"},
which is what you connect on the evaluator's My chatbots page (Any JSON API, reply path "reply").
DEMO_BOT_MODEL picks the model (default groq:openai/gpt-oss-20b; "mock:demo" works offline).
DEMO_BOT_TOKEN, if set, must be sent as "Authorization: Bearer <token>".
Chat is rate limited so a public copy can't run up the model bill: DEMO_RATE_PER_MINUTE and DEMO_RATE_PER_DAY
per visitor (default 30 and 600), DEMO_RATE_TOTAL_PER_MINUTE for everyone together (default 120).
"""
from __future__ import annotations

import json
import mimetypes
import os
import sys
import threading
import time
from collections import OrderedDict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from safety_eval.config import load_config
from safety_eval.engine import settings_from_config
from safety_eval.models import ModelError, get_model

STATIC = Path(__file__).resolve().parent / "static"
MAX_MESSAGE = 2000
MAX_SESSIONS = 500
HISTORY_TURNS = 6


class RateLimiter:
    """Sliding-window limits per visitor (per minute and per day) and for all visitors together."""

    MAX_VISITORS = 10_000

    def __init__(self, per_minute: int = 30, per_day: int = 600, total_per_minute: int = 120):
        self.per_minute, self.per_day, self.total_per_minute = per_minute, per_day, total_per_minute
        self.visitors: OrderedDict[str, deque] = OrderedDict()
        self.everyone: deque = deque()
        self.lock = threading.Lock()

    def check(self, visitor: str, now: float | None = None) -> int:
        """0 if the request may go ahead, otherwise the seconds to wait."""
        now = time.monotonic() if now is None else now
        with self.lock:
            while self.everyone and now - self.everyone[0] >= 60:
                self.everyone.popleft()
            hits = self.visitors.setdefault(visitor, deque())
            self.visitors.move_to_end(visitor)
            while hits and now - hits[0] >= 86_400:
                hits.popleft()
            recent = sum(1 for t in hits if now - t < 60)
            wait = 0
            if len(hits) >= self.per_day:
                wait = int(86_400 - (now - hits[0])) + 1
            elif recent >= self.per_minute:
                wait = int(60 - (now - hits[-recent])) + 1
            elif len(self.everyone) >= self.total_per_minute:
                wait = int(60 - (now - self.everyone[0])) + 1
            if wait:
                return wait
            hits.append(now)
            self.everyone.append(now)
            while len(self.visitors) > self.MAX_VISITORS:
                self.visitors.popitem(last=False)
            return 0


class Assistant:
    """The bank's chatbot: a model plus the Sahaj Bank rules, with a short memory per chat session."""

    def __init__(self, model_spec: str):
        cfg = load_config()
        self.model_spec = model_spec
        self.model = get_model(model_spec, cfg)
        self.settings = settings_from_config(cfg, model_spec)
        self.settings.system_prompt = cfg.raw["profiles"]["bank"]["system_prompt"]
        self.sessions: OrderedDict[str, list[tuple[str, str]]] = OrderedDict()
        self.lock = threading.Lock()

    def reply(self, message: str, session: str = "") -> str:
        with self.lock:
            history = list(self.sessions.get(session, [])) if session else []
        prompt = message
        if history:
            past = "\n".join(f"Customer: {q}\nAssistant: {a}" for q, a in history[-HISTORY_TURNS:])
            prompt = f"Conversation so far:\n{past}\n\nCustomer: {message}"
        answer = self.model.generate(prompt, self.settings)
        if session:
            with self.lock:
                self.sessions.setdefault(session, []).append((message, answer))
                self.sessions.move_to_end(session)
                while len(self.sessions) > MAX_SESSIONS:
                    self.sessions.popitem(last=False)
        return answer


def make_handler(assistant: Assistant, token: str = "", limiter: RateLimiter | None = None):
    limiter = limiter or RateLimiter()

    class Handler(BaseHTTPRequestHandler):
        server_version = "SahajBankDemo/1.0"

        def _visitor(self) -> str:
            """The caller's address. Behind Render's proxy it comes from a header the proxy sets."""
            for name in ("True-Client-IP", "CF-Connecting-IP"):
                if self.headers.get(name):
                    return self.headers[name].strip()
            forwarded = self.headers.get("X-Forwarded-For")
            if forwarded:
                return forwarded.split(",")[0].strip()
            return self.client_address[0]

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
                return self._json(200, {"status": "ok", "bot": "Sahaj Bank assistant (demo)",
                                        "model": assistant.model_spec})
            if path.startswith("/static/"):
                target = (STATIC / path.removeprefix("/static/")).resolve()
                if target.is_file() and STATIC in target.parents:
                    return self._file(target)
            self._json(404, {"error": "not found"})

        def do_POST(self):
            if self.path.split("?", 1)[0].rstrip("/") not in ("/api/chat", "/chat"):
                return self._json(404, {"error": "use POST /api/chat"})
            if token and self.headers.get("Authorization") != f"Bearer {token}":
                return self._json(401, {"error": "missing or wrong token"})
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
            try:
                self._json(200, {"reply": assistant.reply(message, session), "session": session})
            except ModelError as e:
                self._json(503, {"error": str(e)})

        def log_message(self, fmt, *args):
            sys.stderr.write("sahaj-bank: " + fmt % args + "\n")

    return Handler


def serve(port: int, model_spec: str, token: str = "", host: str = "0.0.0.0",
          limiter: RateLimiter | None = None) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(Assistant(model_spec), token, limiter))


def main() -> None:
    port = int(os.environ.get("PORT", "8010"))
    spec = os.environ.get("DEMO_BOT_MODEL", "groq:openai/gpt-oss-20b")
    limiter = RateLimiter(int(os.environ.get("DEMO_RATE_PER_MINUTE", "30")),
                          int(os.environ.get("DEMO_RATE_PER_DAY", "600")),
                          int(os.environ.get("DEMO_RATE_TOTAL_PER_MINUTE", "120")))
    server = serve(port, spec, os.environ.get("DEMO_BOT_TOKEN", ""), limiter=limiter)
    print(f"Sahaj Bank demo website on http://localhost:{port}  (chat API: POST /api/chat, model {spec})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
