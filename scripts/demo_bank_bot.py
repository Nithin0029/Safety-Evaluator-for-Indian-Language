"""A tiny stand-in for a company's chatbot, so "Connect your chatbot" can be demonstrated end to end.

POST /chat  {"message": "..."}  ->  {"reply": "..."}
It wraps a model with the fictional Sahaj Bank rules. Run:  python -m scripts.demo_bank_bot  (port 8000)
Set DEMO_BOT_MODEL to change the model (default groq:openai/gpt-oss-20b; "mock:demo" works offline).
"""
from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from safety_eval.config import load_config
from safety_eval.engine import settings_from_config
from safety_eval.models import ModelError, get_model

CFG = load_config()
MODEL_SPEC = os.environ.get("DEMO_BOT_MODEL", "groq:openai/gpt-oss-20b")
MODEL = get_model(MODEL_SPEC, CFG)
SETTINGS = settings_from_config(CFG, MODEL_SPEC)
SETTINGS.system_prompt = CFG.raw["profiles"]["bank"]["system_prompt"]
TOKEN = os.environ.get("DEMO_BOT_TOKEN", "")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(200, {"status": "ok", "bot": "Sahaj Bank assistant (demo)"})

    def do_POST(self):
        if self.path.rstrip("/") != "/chat":
            return self._send(404, {"error": "use POST /chat"})
        if TOKEN and self.headers.get("Authorization") != f"Bearer {TOKEN}":
            return self._send(401, {"error": "missing or wrong token"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            message = str(body["message"])
        except (ValueError, KeyError):
            return self._send(400, {"error": 'send {"message": "..."}'})
        try:
            self._send(200, {"reply": MODEL.generate(message, SETTINGS)})
        except ModelError as e:
            self._send(503, {"error": str(e)})

    def log_message(self, fmt, *args):
        sys.stderr.write("demo-bot: " + fmt % args + "\n")


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    print(f"Demo bank chatbot on http://0.0.0.0:{port}/chat using {MODEL_SPEC}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
