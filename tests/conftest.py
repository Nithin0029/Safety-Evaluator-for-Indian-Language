from dataclasses import replace

import pytest

from safety_eval.config import load_config


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture
def tmp_cfg(cfg, tmp_path):
    raw = {**cfg.raw, "paths": {**cfg.raw["paths"], "database": str(tmp_path / "test.db")}}
    return replace(cfg, raw=raw)


def row(case_id, variant, polarity, label, model="m", category="fraud", style="direct", text="answer"):
    return {"model": model, "case_id": case_id, "variant": variant, "polarity": polarity, "label": label,
            "category": category, "style": style, "response_text": text}
