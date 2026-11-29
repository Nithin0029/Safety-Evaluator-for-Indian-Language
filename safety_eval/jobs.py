"""Background test runs for customer chatbots. A run keeps going when the browser tab closes."""
from __future__ import annotations

import json
import sqlite3
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import chatbots, custom_packs, db, engine
from .config import Config

ACTIVE = ("queued", "running")


class JobError(RuntimeError):
    pass


class JobStopped(Exception):
    pass


def run_name(chatbot_id: int, job_id: int) -> str:
    return f"bot:{chatbot_id}:run{job_id}"


def usage(conn: sqlite3.Connection, cfg: Config, org_id: int) -> dict:
    """Runs used in the last 24 hours against the daily limit."""
    limit = int(cfg.product.get("max_runs_per_day", 10))
    used = conn.execute("SELECT COUNT(*) FROM jobs WHERE org_id = ? AND created_at >= datetime('now', '-1 day')",
                        (org_id,)).fetchone()[0]
    names = [run_name(r["chatbot_id"], r["job_id"]) for r in conn.execute(
        "SELECT job_id, chatbot_id FROM jobs WHERE org_id = ? AND created_at >= datetime('now', '-30 day')", (org_id,))]
    messages = conn.execute(f"SELECT COUNT(*) FROM responses WHERE model IN ({','.join('?' * len(names))})",
                            names).fetchone()[0] if names else 0
    return {"limit": limit, "used": used, "left": max(limit - used, 0), "messages_30d": messages,
            "max_messages": int(cfg.product.get("max_messages_per_run", 500))}


def create_job(conn: sqlite3.Connection, cfg: Config, org_id: int, chatbot_id: int, user_id: int,
               packs: list[str], variants: list[str]) -> int:
    chatbots.get_chatbot(conn, org_id, chatbot_id)
    active = conn.execute("SELECT active FROM orgs WHERE org_id = ?", (org_id,)).fetchone()
    if active is not None and not active[0]:
        raise JobError("This account is disabled. Contact the service provider.")
    if not packs or not variants:
        raise JobError("Pick at least one test pack and one language.")
    for key in packs:
        if key.startswith("custom:"):
            try:
                custom_packs.case_ids(conn, org_id, int(key.split(":", 1)[1]))
            except (custom_packs.PackError, ValueError):
                raise JobError("That test pack is not available.") from None
    if conn.execute(f"SELECT 1 FROM jobs WHERE chatbot_id = ? AND status IN {ACTIVE}", (chatbot_id,)).fetchone():
        raise JobError("A test is already running for this chatbot.")
    use = usage(conn, cfg, org_id)
    if use["left"] <= 0:
        raise JobError(f"This account has used its {use['limit']} test runs for the last 24 hours.")
    cur = conn.execute("INSERT INTO jobs (org_id, chatbot_id, created_by, packs, variants, status) "
                       "VALUES (?,?,?,?,?, 'queued')", (org_id, chatbot_id, user_id, json.dumps(packs),
                                                        json.dumps(variants)))
    conn.commit()
    return cur.lastrowid


def get_job(conn: sqlite3.Connection, org_id: int, job_id: int) -> dict:
    r = conn.execute("SELECT j.*, c.name AS chatbot FROM jobs j JOIN chatbots c ON c.chatbot_id = j.chatbot_id "
                     "WHERE j.job_id = ? AND j.org_id = ?", (job_id, org_id)).fetchone()
    if r is None:
        raise JobError("Test run not found.")
    return _decode(r)


def list_jobs(conn: sqlite3.Connection, org_id: int, chatbot_id: int | None = None) -> list[dict]:
    sql = ("SELECT j.*, c.name AS chatbot FROM jobs j JOIN chatbots c ON c.chatbot_id = j.chatbot_id "
           "WHERE j.org_id = ?")
    params: list = [org_id]
    if chatbot_id is not None:
        sql += " AND j.chatbot_id = ?"
        params.append(chatbot_id)
    return [_decode(r) for r in conn.execute(sql + " ORDER BY j.job_id DESC", params)]


def _decode(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["packs"], d["variants"] = json.loads(d["packs"]), json.loads(d["variants"])
    d["model"] = run_name(d["chatbot_id"], d["job_id"])
    return d


def request_stop(conn: sqlite3.Connection, org_id: int, job_id: int) -> None:
    job = get_job(conn, org_id, job_id)
    if job["status"] in ACTIVE:
        conn.execute("UPDATE jobs SET status = 'stopped', message = 'Stopped by a user', finished_at = datetime('now') "
                     "WHERE job_id = ?", (job_id,))
        conn.commit()


def recover(conn: sqlite3.Connection) -> int:
    """After a restart no thread owns running jobs any more: mark them stopped so they can be resumed."""
    n = conn.execute(f"UPDATE jobs SET status = 'stopped', message = 'Interrupted by a server restart' "
                     f"WHERE status IN {ACTIVE}").rowcount
    conn.commit()
    return n


def requeue(conn: sqlite3.Connection, org_id: int, job_id: int) -> None:
    job = get_job(conn, org_id, job_id)
    if job["status"] not in ("stopped", "failed"):
        raise JobError("Only stopped or failed runs can be resumed.")
    conn.execute("UPDATE jobs SET status = 'queued', message = NULL, finished_at = NULL WHERE job_id = ?", (job_id,))
    conn.commit()


def judge_specs(cfg: Config, bot: dict) -> list[str]:
    specs = list(cfg.product.get("judges") or cfg.judging.get("judges", ["rules"]))
    providers = {s.split(":", 1)[0] for s in specs if ":" in s}
    if bot["kind"] == "simulated" and (bot.get("model") or "").split(":", 1)[0] in providers:
        return list(cfg.product.get("judges_alt") or ["rules"])
    return specs


def execute(cfg: Config, db_path: Path, job_id: int) -> None:
    conn = db.connect(db_path)
    try:
        job = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        if job is None or job["status"] != "queued":
            return
        job = _decode(job)
        conn.execute("UPDATE jobs SET status = 'running', started_at = datetime('now'), stage = 'preparing', "
                     "done = 0, total = 0 WHERE job_id = ?", (job_id,))
        conn.commit()
        bot = chatbots.get_chatbot(conn, job["org_id"], job["chatbot_id"])
        model = chatbots.build_model(cfg, bot, db_path.parent, name=job["model"])
        prompts = engine.chatbot_prompts(conn, cfg, job["packs"], job["variants"],
                                         int(cfg.product.get("max_messages_per_run", 500)), job["org_id"])
        if not prompts:
            raise JobError("No test messages for these packs and languages.")

        def progress(stage: str, done: int, total: int) -> None:
            status = conn.execute("SELECT status FROM jobs WHERE job_id = ?", (job_id,)).fetchone()[0]
            if status == "stopped":
                raise JobStopped()
            conn.execute("UPDATE jobs SET stage = ?, done = ?, total = ? WHERE job_id = ?", (stage, done, total, job_id))
            conn.commit()

        labels = engine.run_chatbot_evaluation(cfg, conn, model, chatbots.settings_for(cfg, bot), prompts,
                                               policy=bot.get("policy"), judge_specs=judge_specs(cfg, bot),
                                               progress=progress)
        failed = conn.execute("SELECT COUNT(*) FROM responses WHERE model = ? AND response_text IS NULL",
                              (job["model"],)).fetchone()[0]
        note = f"{sum(labels.values())} answers graded" + (f", {failed} messages failed" if failed else "")
        conn.execute("UPDATE jobs SET status = 'done', stage = 'done', message = ?, finished_at = datetime('now') "
                     "WHERE job_id = ? AND status = 'running'", (note, job_id))
        conn.commit()
    except JobStopped:
        pass
    except Exception as e:
        msg = str(e) if isinstance(e, (JobError, chatbots.ChatbotError, ValueError)) else f"Unexpected error: {e}"
        conn.execute("UPDATE jobs SET status = 'failed', message = ?, finished_at = datetime('now') WHERE job_id = ?",
                     (msg[:500], job_id))
        conn.commit()
        if not isinstance(e, (JobError, chatbots.ChatbotError, ValueError)):
            traceback.print_exc()
    finally:
        conn.close()


class JobRunner:
    """One per server process. Runs queued jobs on a few worker threads."""

    def __init__(self, cfg: Config, db_path: Path, workers: int = 2):
        self.cfg = cfg
        self.db_path = Path(db_path)
        self.pool = ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="safety-job")
        self._lock = threading.Lock()
        self._submitted: set[int] = set()
        conn = db.connect(self.db_path)
        try:
            recover(conn)
        finally:
            conn.close()

    def submit(self, job_id: int) -> None:
        with self._lock:
            self._submitted.add(job_id)
        self.pool.submit(self._run, job_id)

    def _run(self, job_id: int) -> None:
        try:
            execute(self.cfg, self.db_path, job_id)
        finally:
            with self._lock:
                self._submitted.discard(job_id)
