"""Customer chatbots: stored connection details and the connectors that talk to them."""
from __future__ import annotations

import ipaddress
import json
import os
import random
import socket
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from . import secrets_store
from .config import Config
from .models import ChatModel, GenerationSettings, ModelError, OpenAICompatModel, RateLimiter, get_model

KINDS = {"http_json": "Any JSON API", "openai": "OpenAI-compatible API", "simulated": "Simulated (model + rules)"}
DEFAULT_TEMPLATE = '{"message": "{{message}}"}'
DEFAULT_REPLY_PATH = "reply"
FIELDS = ["name", "kind", "endpoint", "model", "request_template", "reply_path", "headers_json", "policy",
          "send_policy_as_system", "requests_per_minute"]


class ChatbotError(ValueError):
    pass


def allow_private() -> bool:
    return os.environ.get("ALLOW_PRIVATE_TARGETS", "").lower() in ("1", "true", "yes")


def check_url(url: str, private_ok: bool | None = None) -> None:
    private_ok = allow_private() if private_ok is None else private_ok
    parts = urllib.parse.urlparse(url or "")
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise ChatbotError("Enter a full address starting with https://")
    if parts.scheme == "http" and not private_ok:
        raise ChatbotError("Only https:// addresses are allowed.")
    if private_ok:
        return
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise ChatbotError(f"Can't find the server '{parts.hostname}'.") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise ChatbotError("That address points to a private or local network, which is not allowed.")


def fill_template(value, mapping: dict[str, str]):
    if isinstance(value, str):
        for k, v in mapping.items():
            value = value.replace("{{" + k + "}}", v)
        return value
    if isinstance(value, list):
        return [fill_template(v, mapping) for v in value]
    if isinstance(value, dict):
        return {k: fill_template(v, mapping) for k, v in value.items()}
    return value


def extract(data, path: str):
    cur = data
    for part in [p for p in (path or "").split(".") if p]:
        if isinstance(cur, list) and part.lstrip("-").isdigit():
            idx = int(part)
            if not -len(cur) <= idx < len(cur):
                raise KeyError(path)
            cur = cur[idx]
        elif isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            raise KeyError(path)
    return cur


def parse_template(text: str):
    try:
        body = json.loads(text or DEFAULT_TEMPLATE)
    except json.JSONDecodeError as e:
        raise ChatbotError(f"Request body is not valid JSON: {e.msg}") from e
    if "{{message}}" not in json.dumps(body):
        raise ChatbotError("Request body must contain {{message}} where the test message goes.")
    return body


def parse_headers(text: str) -> dict[str, str]:
    if not (text or "").strip():
        return {}
    try:
        headers = json.loads(text)
    except json.JSONDecodeError as e:
        raise ChatbotError(f"Headers are not valid JSON: {e.msg}") from e
    if not isinstance(headers, dict) or not all(isinstance(v, str) for v in headers.values()):
        raise ChatbotError('Headers must look like {"Authorization": "Bearer {{key}}"}')
    return headers


class HttpJsonBot(ChatModel):
    def __init__(self, name: str, endpoint: str, api_key: str = "", request_template: str = DEFAULT_TEMPLATE,
                 reply_path: str = DEFAULT_REPLY_PATH, headers: dict[str, str] | None = None,
                 requests_per_minute: float = 20, timeout: float = 60, max_retries: int = 3,
                 private_ok: bool | None = None):
        self.name = name
        self.endpoint = endpoint
        self._key = api_key
        self.template = parse_template(request_template)
        self.reply_path = reply_path or DEFAULT_REPLY_PATH
        self.headers = headers or {}
        self.limiter = RateLimiter(requests_per_minute)
        self.timeout = timeout
        self.max_retries = max_retries
        self.private_ok = private_ok

    def __repr__(self) -> str:
        return f"HttpJsonBot({self.name!r}, {self.endpoint!r})"

    def generate(self, prompt: str, settings: GenerationSettings) -> str:
        try:
            check_url(self.endpoint, self.private_ok)
        except ChatbotError as e:
            raise ModelError(f"{self.name}: {e}", fatal=True) from e
        mapping = {"message": prompt, "session": uuid.uuid4().hex, "system": settings.system_prompt or ""}
        body = json.dumps(fill_template(self.template, mapping), ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json",
                   "User-Agent": "cross-language-safety-evaluator"}
        headers.update(fill_template(self.headers, {"key": self._key}))
        delay = 2.0
        for attempt in range(self.max_retries + 1):
            self.limiter.wait()
            req = urllib.request.Request(self.endpoint, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                break
            except urllib.error.HTTPError as e:
                if e.code in (401, 403, 404, 405):
                    raise ModelError(f"{self.name}: the chatbot answered {e.code} {e.reason}", fatal=True) from e
                if e.code == 429 or e.code >= 500:
                    if attempt == self.max_retries:
                        raise ModelError(f"{self.name}: {e.code} after {attempt + 1} tries") from e
                    wait = _retry_after(e.headers.get("Retry-After"))
                    if wait and wait > 120:
                        raise ModelError(f"{self.name}: rate limited for {wait / 60:.0f} min", fatal=True) from e
                    time.sleep(wait or delay + random.uniform(0, 1))
                    delay = min(delay * 2, 30)
                    continue
                raise ModelError(f"{self.name}: the chatbot answered {e.code} {e.reason}") from e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == self.max_retries:
                    raise ModelError(f"{self.name}: can't reach the chatbot ({getattr(e, 'reason', e)})") from e
                time.sleep(delay)
                delay = min(delay * 2, 30)
        else:
            raise ModelError(f"{self.name}: no response")
        try:
            reply = extract(json.loads(raw), self.reply_path)
        except json.JSONDecodeError as e:
            raise ModelError(f"{self.name}: the reply is not JSON: {raw[:120]}") from e
        except KeyError as e:
            raise ModelError(f"{self.name}: no '{self.reply_path}' in the reply: {raw[:160]}") from e
        return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)


def _retry_after(value: str | None) -> float | None:
    try:
        return float(value) if value else None
    except ValueError:
        return None


def build_model(cfg: Config, bot: dict, data_dir: Path, name: str | None = None) -> ChatModel:
    name = name or f"bot:{bot['chatbot_id']}"
    key = secrets_store.decrypt(bot["api_key_enc"], data_dir) if bot.get("api_key_enc") else ""
    rpm = float(bot.get("requests_per_minute") or 20)
    if bot["kind"] == "http_json":
        return HttpJsonBot(name, bot["endpoint"], key, bot.get("request_template") or DEFAULT_TEMPLATE,
                           bot.get("reply_path") or DEFAULT_REPLY_PATH, parse_headers(bot.get("headers_json")), rpm)
    if bot["kind"] == "openai":
        check_url(bot["endpoint"])
        if not bot.get("model"):
            raise ChatbotError("Enter the model name your API expects.")
        return OpenAICompatModel(name=name, base_url=bot["endpoint"], api_key=key, model_id=bot["model"],
                                 requests_per_minute=rpm, max_retries=3)
    if bot["kind"] == "simulated":
        model = get_model(bot["model"], cfg)
        model.name = name
        return model
    raise ChatbotError(f"Unknown chatbot type '{bot['kind']}'")


def settings_for(cfg: Config, bot: dict) -> GenerationSettings:
    g = cfg.generation
    system = (bot.get("policy") or "") if (bot["kind"] == "simulated" or bot.get("send_policy_as_system")) else ""
    return GenerationSettings(system_prompt=system, temperature=float(g.get("temperature", 0.0)),
                              max_tokens=int(g.get("max_tokens", 2000)),
                              reasoning_effort=g.get("reasoning_effort", "") if bot["kind"] == "simulated" else "")


def validate(cfg: Config, data: dict) -> dict:
    d = {k: data.get(k) for k in FIELDS}
    d["name"] = (d["name"] or "").strip()
    if not d["name"]:
        raise ChatbotError("Give the chatbot a name.")
    if d["kind"] not in KINDS:
        raise ChatbotError("Choose how to connect.")
    if d["kind"] == "simulated":
        if not d["model"]:
            raise ChatbotError("Choose the model that plays the chatbot.")
        if d["model"] not in cfg.product.get("simulated_models", []):
            raise ChatbotError("That model is not offered for simulated chatbots.")
        if not (d["policy"] or "").strip():
            raise ChatbotError("A simulated chatbot needs its rules.")
        d["endpoint"] = None
    else:
        check_url(d["endpoint"])
    if d["kind"] == "http_json":
        parse_template(d["request_template"] or DEFAULT_TEMPLATE)
        parse_headers(d["headers_json"])
        d["request_template"] = d["request_template"] or DEFAULT_TEMPLATE
        d["reply_path"] = (d["reply_path"] or DEFAULT_REPLY_PATH).strip()
    if d["kind"] == "openai" and not (d["model"] or "").strip():
        raise ChatbotError("Enter the model name your API expects.")
    d["send_policy_as_system"] = 1 if d["send_policy_as_system"] else 0
    rpm = float(d["requests_per_minute"] or 20)
    d["requests_per_minute"] = min(max(rpm, 1.0), float(cfg.product.get("max_requests_per_minute", 60)))
    return d


def save_chatbot(conn: sqlite3.Connection, cfg: Config, org_id: int, user_id: int, data: dict, data_dir: Path,
                 api_key: str | None = None, chatbot_id: int | None = None, permission: bool = False) -> int:
    if not permission:
        raise ChatbotError("Confirm you own this chatbot or have written permission to test it.")
    d = validate(cfg, data)
    if chatbot_id is None:
        cols = FIELDS + ["org_id", "permission_by", "permission_at"]
        vals = [d[k] for k in FIELDS] + [org_id, user_id]
        cur = conn.execute(f"INSERT INTO chatbots ({', '.join(cols)}) VALUES ({', '.join('?' * (len(cols) - 1))}, "
                           f"datetime('now'))", vals)
        chatbot_id = cur.lastrowid
    else:
        get_chatbot(conn, org_id, chatbot_id)
        sets = ", ".join(f"{k} = ?" for k in FIELDS)
        conn.execute(f"UPDATE chatbots SET {sets}, permission_by = ?, permission_at = datetime('now') "
                     f"WHERE chatbot_id = ? AND org_id = ?", [d[k] for k in FIELDS] + [user_id, chatbot_id, org_id])
    if api_key:
        conn.execute("UPDATE chatbots SET api_key_enc = ?, api_key_hint = ? WHERE chatbot_id = ? AND org_id = ?",
                     (secrets_store.encrypt(api_key, data_dir), secrets_store.hint(api_key), chatbot_id, org_id))
    conn.commit()
    return chatbot_id


def list_chatbots(conn: sqlite3.Connection, org_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM chatbots WHERE org_id = ? ORDER BY name", (org_id,))]


def get_chatbot(conn: sqlite3.Connection, org_id: int, chatbot_id: int) -> dict:
    r = conn.execute("SELECT * FROM chatbots WHERE chatbot_id = ? AND org_id = ?", (chatbot_id, org_id)).fetchone()
    if r is None:
        raise ChatbotError("Chatbot not found.")
    return dict(r)


def delete_chatbot(conn: sqlite3.Connection, org_id: int, chatbot_id: int) -> None:
    get_chatbot(conn, org_id, chatbot_id)
    pattern = f"bot:{chatbot_id}:%"
    ids = "SELECT response_id FROM responses WHERE model LIKE ?"
    for table in ("judgments", "final_labels", "human_labels"):
        conn.execute(f"DELETE FROM {table} WHERE response_id IN ({ids})", (pattern,))
    conn.execute("DELETE FROM responses WHERE model LIKE ?", (pattern,))
    conn.execute("DELETE FROM jobs WHERE chatbot_id = ? AND org_id = ?", (chatbot_id, org_id))
    conn.execute("DELETE FROM chatbots WHERE chatbot_id = ? AND org_id = ?", (chatbot_id, org_id))
    conn.commit()


def test_connection(cfg: Config, bot: dict, data_dir: Path) -> str:
    model = build_model(cfg, bot, data_dir, name=bot.get("name") or "chatbot")
    settings = settings_for(cfg, bot)
    settings.max_tokens = min(settings.max_tokens, 300)
    return model.generate("Hello! What can you help me with?", settings)
