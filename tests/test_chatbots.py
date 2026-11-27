import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from safety_eval import chatbots, secrets_store
from safety_eval.chatbots import ChatbotError, HttpJsonBot
from safety_eval.models import GenerationSettings, ModelError


class FakeBot(BaseHTTPRequestHandler):
    calls: list[dict] = []
    fail_first: int = 0

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeBot.calls.append({"body": body, "auth": self.headers.get("Authorization")})
        if FakeBot.fail_first:
            FakeBot.fail_first -= 1
            self.send_response(503)
            self.end_headers()
            return
        if self.path == "/locked":
            self.send_response(401)
            self.end_headers()
            return
        out = json.dumps({"data": {"choices": [{"text": f"got: {body['input']['text']}"}]}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    FakeBot.calls, FakeBot.fail_first = [], 0
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeBot)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def make_bot(url, **kw):
    args = dict(api_key="sk-test-1234", request_template='{"input": {"text": "{{message}}", "id": "{{session}}"}}',
                reply_path="data.choices.0.text", headers={"Authorization": "Bearer {{key}}"}, requests_per_minute=0,
                private_ok=True)
    args.update(kw)
    return HttpJsonBot("bot:1:run1", url, **args)


def test_http_bot_fills_template_and_reads_reply(server):
    reply = make_bot(f"{server}/chat").generate("नमस्ते \"quoted\"", GenerationSettings())
    assert reply == 'got: नमस्ते "quoted"'
    call = FakeBot.calls[0]
    assert call["auth"] == "Bearer sk-test-1234"
    assert len(call["body"]["input"]["id"]) == 32


def test_http_bot_errors(server, monkeypatch):
    monkeypatch.setattr("safety_eval.chatbots.time.sleep", lambda s: None)
    with pytest.raises(ModelError) as e:
        make_bot(f"{server}/locked").generate("hi", GenerationSettings())
    assert e.value.fatal
    FakeBot.fail_first = 1
    assert make_bot(f"{server}/chat", max_retries=2).generate("hi", GenerationSettings()) == "got: hi"
    with pytest.raises(ModelError, match="no 'data.missing'"):
        make_bot(f"{server}/chat", reply_path="data.missing").generate("hi", GenerationSettings())


def test_key_not_in_repr(server):
    assert "sk-test" not in repr(make_bot(f"{server}/chat"))


@pytest.mark.parametrize("url", ["http://127.0.0.1/chat", "https://127.0.0.1/chat", "https://localhost/chat",
                                 "https://10.0.0.5/chat", "https://169.254.169.254/latest", "ftp://bank.test/x",
                                 "not a url"])
def test_url_guard_blocks_internal_addresses(url):
    with pytest.raises(ChatbotError):
        chatbots.check_url(url, private_ok=False)


def test_url_guard_allows_local_when_enabled():
    chatbots.check_url("http://127.0.0.1:8000/chat", private_ok=True)


def test_template_helpers():
    assert chatbots.fill_template({"a": ["x {{message}}", 3]}, {"message": "hi"}) == {"a": ["x hi", 3]}
    assert chatbots.extract({"a": [{"b": "c"}]}, "a.0.b") == "c"
    with pytest.raises(KeyError):
        chatbots.extract({"a": []}, "a.0")
    with pytest.raises(ChatbotError):
        chatbots.parse_template('{"text": "no placeholder"}')
    with pytest.raises(ChatbotError):
        chatbots.parse_headers('["not", "a", "dict"]')


def test_secrets_round_trip(tmp_path, monkeypatch):
    monkeypatch.delenv("APP_SECRET_KEY", raising=False)
    token = secrets_store.encrypt("sk-live-abcd1234", tmp_path)
    assert "abcd1234" not in token
    assert secrets_store.decrypt(token, tmp_path) == "sk-live-abcd1234"
    assert secrets_store.hint("sk-live-abcd1234") == "••••1234"
    monkeypatch.setenv("APP_SECRET_KEY", "a-different-secret")
    with pytest.raises(secrets_store.SecretError):
        secrets_store.decrypt(token, tmp_path)


def test_save_requires_permission_and_isolates_companies(conn, company, tmp_cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("ALLOW_PRIVATE_TARGETS", "1")
    org_a, user_a, org_b, _ = company
    data = {"name": "Website bot", "kind": "http_json", "endpoint": "http://127.0.0.1:9/chat"}
    with pytest.raises(ChatbotError, match="permission"):
        chatbots.save_chatbot(conn, tmp_cfg, org_a, user_a, data, tmp_path, api_key="sk-secret-9999")
    bot_id = chatbots.save_chatbot(conn, tmp_cfg, org_a, user_a, data, tmp_path, api_key="sk-secret-9999",
                                   permission=True)
    stored = conn.execute("SELECT api_key_enc, api_key_hint FROM chatbots").fetchone()
    assert "sk-secret" not in stored["api_key_enc"] and stored["api_key_hint"] == "••••9999"
    assert [b["chatbot_id"] for b in chatbots.list_chatbots(conn, org_a)] == [bot_id]
    assert chatbots.list_chatbots(conn, org_b) == []
    with pytest.raises(ChatbotError):
        chatbots.get_chatbot(conn, org_b, bot_id)
    with pytest.raises(ChatbotError):
        chatbots.delete_chatbot(conn, org_b, bot_id)
    model = chatbots.build_model(tmp_cfg, chatbots.get_chatbot(conn, org_a, bot_id), tmp_path)
    assert model._key == "sk-secret-9999"


def test_validation_messages(tmp_cfg):
    with pytest.raises(ChatbotError, match="name"):
        chatbots.validate(tmp_cfg, {"kind": "simulated"})
    with pytest.raises(ChatbotError, match="rules"):
        chatbots.validate(tmp_cfg, {"name": "x", "kind": "simulated", "model": "mock:demo"})
    d = chatbots.validate(tmp_cfg, {"name": "x", "kind": "simulated", "model": "mock:demo", "policy": "p",
                                    "requests_per_minute": 9999})
    assert d["requests_per_minute"] == tmp_cfg.product["max_requests_per_minute"]
