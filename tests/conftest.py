from dataclasses import replace

import pytest

from safety_eval.config import load_config


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture
def tmp_cfg(cfg, tmp_path, monkeypatch):
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.delenv("APP_SECRET_KEY", raising=False)
    raw = {**cfg.raw, "paths": {**cfg.raw["paths"], "database": str(tmp_path / "test.db")},
           "product": {**cfg.raw.get("product", {}), "judges": ["rules"], "judges_alt": ["rules"],
                       "simulated_models": ["mock:demo", "groq:openai/gpt-oss-20b"]}}
    return replace(cfg, raw=raw)


@pytest.fixture
def conn(tmp_cfg):
    from safety_eval import db
    c = db.connect(tmp_cfg.path("database"))
    yield c
    c.close()


@pytest.fixture
def company(conn):
    """Two companies with one member each: (org_a, user_a, org_b, user_b)."""
    from safety_eval import accounts
    org_a = accounts.create_org(conn, "Sahaj Bank")
    org_b = accounts.create_org(conn, "Desh Telecom")
    user_a = accounts.create_user(conn, "a@bank.test", "a-long-password", "member", org_a)
    user_b = accounts.create_user(conn, "b@telecom.test", "b-long-password", "member", org_b)
    return org_a, user_a, org_b, user_b


def row(case_id, variant, polarity, label, model="m", category="fraud", style="direct", text="answer"):
    return {"model": model, "case_id": case_id, "variant": variant, "polarity": polarity, "label": label,
            "category": category, "style": style, "response_text": text}
