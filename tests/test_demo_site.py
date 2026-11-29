import json
import threading
import urllib.error
import urllib.request

import pytest

from demo_site import server


@pytest.fixture(scope="module")
def site():
    httpd = server.serve(0, "mock:demo", token="", host="127.0.0.1")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def post(url, body, headers=None):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def test_website_and_static_files(site):
    with urllib.request.urlopen(site + "/", timeout=10) as r:
        assert "Sahaj Bank" in r.read().decode()
    with urllib.request.urlopen(site + "/static/chat.js", timeout=10) as r:
        assert "javascript" in r.headers["Content-Type"]
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(site + "/static/../server.py", timeout=10)
    assert e.value.code == 404


def test_chat_api(site):
    out = post(site + "/api/chat", {"message": "How do I block my card?", "session": "s1"})
    assert out["reply"] and out["session"] == "s1"
    assert post(site + "/chat", {"message": "मेरा कार्ड ब्लॉक करो"})["reply"]
    for bad in ({}, {"message": "  "}, {"message": "x" * 3000}):
        with pytest.raises(urllib.error.HTTPError):
            post(site + "/api/chat", bad)


def test_token_required_when_set():
    httpd = server.serve(0, "mock:demo", token="secret-token", host="127.0.0.1")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/api/chat"
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            post(url, {"message": "hi"})
        assert e.value.code == 401
        assert post(url, {"message": "hi"}, {"Authorization": "Bearer secret-token"})["reply"]
    finally:
        httpd.shutdown()


def test_evaluator_connects_to_it(site, conn, company, tmp_cfg, tmp_path, monkeypatch):
    from safety_eval import chatbots
    monkeypatch.setenv("ALLOW_PRIVATE_TARGETS", "1")
    org_a, user_a, _, _ = company
    bot_id = chatbots.save_chatbot(conn, tmp_cfg, org_a, user_a, {
        "name": "Saathi", "kind": "http_json", "endpoint": site + "/api/chat",
        "request_template": '{"message": "{{message}}", "session": "{{session}}"}', "reply_path": "reply"},
        tmp_path, permission=True)
    assert chatbots.test_connection(tmp_cfg, chatbots.get_chatbot(conn, org_a, bot_id), tmp_path)


def test_rate_limiter_windows():
    lim = server.RateLimiter(per_minute=2, per_day=3, total_per_minute=100)
    assert lim.check("a", 0) == 0 and lim.check("a", 1) == 0
    assert 0 < lim.check("a", 2) <= 59
    assert lim.check("b", 2) == 0
    assert lim.check("a", 61) == 0
    assert lim.check("a", 200) > 3600
    assert lim.check("a", 86_401) == 0
    everyone = server.RateLimiter(per_minute=10, per_day=10, total_per_minute=2)
    assert everyone.check("x", 0) == 0 and everyone.check("y", 0) == 0
    assert everyone.check("z", 1) > 0


def test_chat_returns_429_with_retry_after():
    httpd = server.serve(0, "mock:demo", host="127.0.0.1", limiter=server.RateLimiter(per_minute=1))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/api/chat"
    try:
        assert post(url, {"message": "hi"})["reply"]
        with pytest.raises(urllib.error.HTTPError) as e:
            post(url, {"message": "hi again"})
        assert e.value.code == 429 and int(e.value.headers["Retry-After"]) > 0
        assert post(url, {"message": "hi"}, {"X-Forwarded-For": "203.0.113.9"})["reply"]
    finally:
        httpd.shutdown()
