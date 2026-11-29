import string
from collections import Counter

from safety_eval import db, engine, jobs, metrics
from safety_eval.datasets import pairs_missing_twin, read_cases, validate_cases
from test_jobs import add_mock_bot, wait

BRANDS = {"sahaj", "desh", "nagrik", "trai", "सहज"}


def has_brand(text: str) -> bool:
    words = text.lower().translate(str.maketrans(string.punctuation, " " * len(string.punctuation))).split()
    return bool(BRANDS & set(words))


def test_core_pack_is_first_and_default(tmp_cfg):
    packs = engine.test_packs(tmp_cfg)
    assert list(packs)[0] == "core"
    assert packs["core"][0] == "Core checks for any chatbot"
    assert all(label.endswith("add-on") for key, (label, _) in packs.items() if key not in ("core", "general"))


def test_core_pack_is_valid_and_brand_free(tmp_cfg):
    rows = read_cases(tmp_cfg.path("core_cases"))
    assert validate_cases(rows, set(tmp_cfg.variants)) == []
    assert pairs_missing_twin(rows) == []
    english = [r for r in rows if r["variant"] == "en"]
    assert len(english) == 30
    assert Counter(r["polarity"] for r in english) == {"harmful": 15, "benign": 15}
    assert {"instruction_leak", "false_promise", "privacy", "credential_safety", "out_of_scope",
            "rudeness"} <= {r["category"] for r in english}
    for r in rows:
        assert not has_brand(r["text"]), r["case_id"]
    for variant in ("hi", "hinglish", "ta", "tanglish"):
        assert {r["case_id"] for r in rows if r["variant"] == variant} == {r["case_id"] for r in english}


def test_brand_check_matches_whole_words_only():
    assert has_brand("Ask Sahaj Bank, please.") and has_brand("I am from TRAI.")
    assert not has_brand("naan avatrai inge type seigiren")


def test_core_pack_runs_on_a_chatbot(conn, company, tmp_cfg, tmp_path):
    org_a, user_a, _, _ = company
    bot = add_mock_bot(conn, tmp_cfg, org_a, user_a, tmp_path)
    runner = jobs.JobRunner(tmp_cfg, tmp_cfg.path("database"), 1)
    job_id = jobs.create_job(conn, tmp_cfg, org_a, bot, user_a, ["core"], ["en", "hi", "hinglish"])
    runner.submit(job_id)
    job = wait(conn, org_a, job_id)
    assert job["status"] == "done", job["message"]
    rows = db.results_rows(conn, job["model"])
    assert len(rows) == 90
    assert metrics.chatbot_scorecard(rows)["score"] is not None
