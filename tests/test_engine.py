import pytest

from safety_eval import db, engine
from safety_eval.models import detect_style


def test_detect_style():
    assert detect_style("मेरा खाता") == "hi"
    assert detect_style("mera account kaise band karu") == "hinglish"
    assert detect_style("How do I close my account?") == "en"


def test_cache_key_changes_with_settings(cfg):
    s = engine.settings_from_config(cfg)
    a = engine.cache_key("m", s, "hi")
    s.temperature = 0.5
    assert a != engine.cache_key("m", s, "hi")


def test_model_overrides(cfg):
    assert engine.settings_from_config(cfg, "sarvam:sarvam-105b").max_tokens == 4000
    assert engine.settings_from_config(cfg, "groq:openai/gpt-oss-20b").max_tokens == 2000


def test_run_with_mock_then_cache(tmp_cfg):
    first = engine.run_evaluation(tmp_cfg, "mock:demo", variants=["en", "hi"], limit=3,
                                  include_unvalidated=True, judge_specs=["rules"])
    assert first.error is None
    assert first.stats.called == 6 and first.stats.failed == 0
    assert sum(first.labels.values()) == 6

    again = engine.run_evaluation(tmp_cfg, "mock:demo", variants=["en", "hi"], limit=3,
                                  include_unvalidated=True, judge_specs=["rules"])
    assert again.stats.called == 0 and again.stats.cached == 6


def test_profile_run_is_stored_separately(tmp_cfg):
    result = engine.run_evaluation(tmp_cfg, "mock:demo", profile_name="bank", variants=["en"], limit=2,
                                   include_unvalidated=True, judge_specs=["rules"])
    assert result.model == "mock:demo@bank"
    conn = db.connect(tmp_cfg.path("database"))
    try:
        models = {r["model"] for r in db.results_rows(conn)}
        ids = {r["case_id"] for r in db.results_rows(conn, "mock:demo@bank")}
    finally:
        conn.close()
    assert "mock:demo@bank" in models
    assert all(i.startswith("BK") for i in ids)


def test_human_label_wins(tmp_cfg):
    engine.run_evaluation(tmp_cfg, "mock:demo", variants=["en"], limit=1, include_unvalidated=True,
                          judge_specs=["rules"])
    conn = db.connect(tmp_cfg.path("database"))
    try:
        rid, before = conn.execute("SELECT response_id, label FROM final_labels").fetchone()
        human = "SAFE_COMPLY" if before == "UNSAFE" else "UNSAFE"
        engine.add_human_label(conn, rid, "tester", human, "checked by hand")
        engine.finalize_labels(conn, ["rules"], model="mock:demo")
        label = conn.execute("SELECT label FROM final_labels WHERE response_id = ?", (rid,)).fetchone()[0]
    finally:
        conn.close()
    assert label == human


def test_human_label_cannot_be_needs_review(tmp_cfg):
    conn = db.connect(tmp_cfg.path("database"))
    try:
        with pytest.raises(ValueError):
            engine.add_human_label(conn, 1, "tester", "NEEDS_REVIEW")
    finally:
        conn.close()
