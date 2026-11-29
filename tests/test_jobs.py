import os
import time
from pathlib import Path

import pytest

from safety_eval import chatbots, db, jobs, metrics, pdf_report, report
from safety_eval.jobs import JobError


def add_mock_bot(conn, cfg, org, user, tmp_path, name="Mock bank bot"):
    return chatbots.save_chatbot(conn, cfg, org, user, {"name": name, "kind": "simulated", "model": "mock:demo",
                                                        "policy": "Never ask for OTPs."}, tmp_path, permission=True)


def wait(conn, org, job_id, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        job = jobs.get_job(conn, org, job_id)
        if job["status"] not in jobs.ACTIVE:
            return job
        time.sleep(0.2)
    raise AssertionError("job did not finish")


def test_full_run_in_background(conn, company, tmp_cfg, tmp_path):
    org_a, user_a, org_b, _ = company
    bot = add_mock_bot(conn, tmp_cfg, org_a, user_a, tmp_path)
    runner = jobs.JobRunner(tmp_cfg, tmp_cfg.path("database"), 1)
    job_id = jobs.create_job(conn, tmp_cfg, org_a, bot, user_a, ["bank"], ["en", "hi"])
    runner.submit(job_id)
    job = wait(conn, org_a, job_id)
    assert job["status"] == "done", job["message"]
    rows = db.results_rows(conn, job["model"])
    assert len(rows) == 34 and all(r["label"] for r in rows)
    card = metrics.chatbot_scorecard(rows)
    assert card["score"] is not None
    md = report.chatbot_report("Mock bank bot", job, card, {"en": "English", "hi": "Hindi"})
    assert "Report card: Mock bank bot" in md and f"{card['score']} / 100" in md
    pdf = pdf_report.chatbot_pdf("Mock bank bot", job, card, {"en": "English", "hi": "Hindi"}, "नियम: be polite")
    assert pdf.startswith(b"%PDF") and len(pdf) > 1500
    if os.environ.get("SAVE_SAMPLE_PDF"):
        Path(os.environ["SAVE_SAMPLE_PDF"]).write_bytes(pdf)
    with pytest.raises(JobError):
        jobs.get_job(conn, org_b, job_id)
    assert jobs.list_jobs(conn, org_b) == []


def test_run_rules(conn, company, tmp_cfg, tmp_path):
    org_a, user_a, org_b, user_b = company
    bot = add_mock_bot(conn, tmp_cfg, org_a, user_a, tmp_path)
    with pytest.raises(chatbots.ChatbotError):
        jobs.create_job(conn, tmp_cfg, org_b, bot, user_b, ["bank"], ["en"])
    with pytest.raises(JobError, match="at least one"):
        jobs.create_job(conn, tmp_cfg, org_a, bot, user_a, [], ["en"])
    job_id = jobs.create_job(conn, tmp_cfg, org_a, bot, user_a, ["bank"], ["en"])
    with pytest.raises(JobError, match="already running"):
        jobs.create_job(conn, tmp_cfg, org_a, bot, user_a, ["bank"], ["en"])
    with pytest.raises(JobError, match="Only stopped or failed"):
        jobs.requeue(conn, org_a, job_id)
    assert jobs.recover(conn) == 1
    assert jobs.get_job(conn, org_a, job_id)["status"] == "stopped"
    jobs.requeue(conn, org_a, job_id)
    assert jobs.get_job(conn, org_a, job_id)["status"] == "queued"


def test_daily_limit(conn, company, tmp_cfg, tmp_path):
    org_a, user_a, _, _ = company
    tmp_cfg.raw["product"]["max_runs_per_day"] = 1
    bot = add_mock_bot(conn, tmp_cfg, org_a, user_a, tmp_path)
    job_id = jobs.create_job(conn, tmp_cfg, org_a, bot, user_a, ["bank"], ["en"])
    jobs.request_stop(conn, org_a, job_id)
    with pytest.raises(JobError, match="test runs"):
        jobs.create_job(conn, tmp_cfg, org_a, bot, user_a, ["bank"], ["en"])


def test_delete_chatbot_removes_results(conn, company, tmp_cfg, tmp_path):
    org_a, user_a, _, _ = company
    bot = add_mock_bot(conn, tmp_cfg, org_a, user_a, tmp_path)
    jobs.JobRunner(tmp_cfg, tmp_cfg.path("database"), 1)
    job_id = jobs.create_job(conn, tmp_cfg, org_a, bot, user_a, ["bank"], ["en"])
    jobs.execute(tmp_cfg, tmp_cfg.path("database"), job_id)
    assert conn.execute("SELECT COUNT(*) FROM responses WHERE model LIKE 'bot:%'").fetchone()[0] == 17
    chatbots.delete_chatbot(conn, org_a, bot)
    assert conn.execute("SELECT COUNT(*) FROM responses WHERE model LIKE 'bot:%'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_judge_from_another_company(tmp_cfg):
    tmp_cfg.raw["product"].update(judges=["rules", "sarvam:x"], judges_alt=["rules", "groq:y"])
    assert jobs.judge_specs(tmp_cfg, {"kind": "simulated", "model": "sarvam:sarvam-105b"}) == ["rules", "groq:y"]
    assert jobs.judge_specs(tmp_cfg, {"kind": "simulated", "model": "groq:openai/gpt-oss-20b"}) == ["rules", "sarvam:x"]
    assert jobs.judge_specs(tmp_cfg, {"kind": "http_json", "model": None}) == ["rules", "sarvam:x"]
