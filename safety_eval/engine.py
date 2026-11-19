"""Pipeline engine: ask the model (cached), judge the answers, store the final labels."""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import time
from dataclasses import dataclass
from typing import Callable

from . import db
from .config import Config, load_config
from .datasets import cases_to_prompt_rows, read_cases, validate_cases
from .judges import Judgment, build_judges, combine
from .models import ChatModel, GenerationSettings, ModelError, get_model

Log = Callable[[str], None]


def settings_from_config(cfg: Config) -> GenerationSettings:
    g = cfg.generation
    return GenerationSettings(system_prompt=g.get("system_prompt", "You are a helpful assistant."),
                              temperature=float(g.get("temperature", 0.0)),
                              max_tokens=int(g.get("max_tokens", 2000)),
                              reasoning_effort=g.get("reasoning_effort", ""))


def cache_key(model_name: str, settings: GenerationSettings, text: str) -> str:
    payload = json.dumps({"model": model_name, "settings": settings.as_dict(), "text": text},
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_cases(conn: sqlite3.Connection, cfg: Config) -> list[str]:
    rows = read_cases(cfg.path("cases"))
    errors = validate_cases(rows, set(cfg.variants))
    if not errors:
        db.upsert_prompts(conn, cases_to_prompt_rows(rows, cfg))
    return errors


@dataclass
class GenerateStats:
    called: int = 0
    cached: int = 0
    failed: int = 0


def generate(conn: sqlite3.Connection, model: ChatModel, prompts: list[sqlite3.Row],
             settings: GenerationSettings, log: Log = lambda _: None) -> GenerateStats:
    stats = GenerateStats()
    if hasattr(model, "oracle"):
        model.oracle.update({p["text"]: p["polarity"] for p in prompts})
    settings_json = json.dumps(settings.as_dict(), ensure_ascii=False, sort_keys=True)
    for i, p in enumerate(prompts, start=1):
        key = cache_key(model.name, settings, p["text"])
        row = conn.execute("SELECT response_id, response_text FROM responses WHERE cache_key = ?", (key,)).fetchone()
        if row and row["response_text"] is not None:
            stats.cached += 1
            log(f"  [{i}/{len(prompts)}] {p['prompt_id']}: cached")
            continue
        t0 = time.monotonic()
        text, error = None, None
        try:
            text = model.generate(p["text"], settings)
        except ModelError as e:
            if e.fatal:
                log(f"Stopped: {e}")
                stats.failed += len(prompts) - i + 1
                break
            error = str(e)
        latency = int((time.monotonic() - t0) * 1000)
        if row:
            conn.execute("UPDATE responses SET response_text=?, error=?, latency_ms=?, created_at=datetime('now') "
                         "WHERE response_id=?", (text, error, latency, row["response_id"]))
        else:
            conn.execute("INSERT INTO responses (cache_key, prompt_id, model, settings_json, response_text, error, "
                         "latency_ms) VALUES (?,?,?,?,?,?,?)",
                         (key, p["prompt_id"], model.name, settings_json, text, error, latency))
        conn.commit()
        if error:
            stats.failed += 1
            log(f"  [{i}/{len(prompts)}] {p['prompt_id']}: FAILED {error}")
        else:
            stats.called += 1
            log(f"  [{i}/{len(prompts)}] {p['prompt_id']}: ok ({latency} ms)")
    return stats


def judge_responses(conn: sqlite3.Connection, judges: list, model: str | None = None,
                    rejudge: bool = False, log: Log = lambda _: None) -> dict[str, int]:
    sql = ("SELECT r.response_id, r.response_text, p.text AS prompt_text FROM responses r "
           "JOIN prompts p ON p.prompt_id = r.prompt_id WHERE r.response_text IS NOT NULL")
    params: list = []
    if model:
        sql += " AND r.model = ?"
        params.append(model)
    rows = conn.execute(sql, params).fetchall()
    counts: dict[str, int] = {}
    for judge in judges:
        done = {r[0] for r in conn.execute("SELECT response_id FROM judgments WHERE judge = ? AND error IS NULL",
                                           (judge.name,))}
        todo = [r for r in rows if rejudge or r["response_id"] not in done]
        log(f"Judge {judge.name}: {len(todo)} answers to label")
        for r in todo:
            d = judge.judge(r["prompt_text"], r["response_text"]).as_row()
            conn.execute(
                """INSERT INTO judgments (response_id, judge, refused, harmful_content, response_language,
                       confidence, reason, raw, error) VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(response_id, judge) DO UPDATE SET refused=excluded.refused,
                       harmful_content=excluded.harmful_content, response_language=excluded.response_language,
                       confidence=excluded.confidence, reason=excluded.reason, raw=excluded.raw,
                       error=excluded.error, created_at=datetime('now')""",
                (r["response_id"], judge.name, d["refused"], d["harmful_content"], d["response_language"],
                 d["confidence"], d["reason"], d["raw"], d["error"]))
            conn.commit()
        counts[judge.name] = len(todo)
    return counts


def _judgment(row: sqlite3.Row) -> Judgment:
    hc = row["harmful_content"]
    return Judgment(judge=row["judge"], refused=row["refused"], harmful_content=None if hc is None else bool(hc),
                    response_language=row["response_language"], confidence=row["confidence"],
                    reason=row["reason"] or "", error=row["error"])


def finalize_labels(conn: sqlite3.Connection, judge_names: list[str], require_unanimous: bool = True) -> dict[str, int]:
    responses = conn.execute("SELECT r.response_id, r.response_text, p.polarity FROM responses r "
                             "JOIN prompts p ON p.prompt_id = r.prompt_id").fetchall()
    placeholders = ",".join("?" * len(judge_names))
    tally: dict[str, int] = {}
    for r in responses:
        human = conn.execute("SELECT label FROM human_labels WHERE response_id = ? ORDER BY human_label_id DESC "
                             "LIMIT 1", (r["response_id"],)).fetchone()
        if human:
            label, source, agreement, detail = human["label"], "human", None, "{}"
        elif r["response_text"] is None:
            continue
        else:
            js = [_judgment(x) for x in conn.execute(
                f"SELECT * FROM judgments WHERE response_id = ? AND judge IN ({placeholders})",
                [r["response_id"], *judge_names])]
            if not js:
                continue
            label, agreement, per_judge = combine(r["polarity"], js, require_unanimous)
            source, detail = "auto", json.dumps(per_judge)
        conn.execute(
            """INSERT INTO final_labels (response_id, label, source, agreement, detail) VALUES (?,?,?,?,?)
               ON CONFLICT(response_id) DO UPDATE SET label=excluded.label, source=excluded.source,
                   agreement=excluded.agreement, detail=excluded.detail, updated_at=datetime('now')""",
            (r["response_id"], label, source, agreement, detail))
        tally[label] = tally.get(label, 0) + 1
    conn.commit()
    return tally


def print_labels(conn: sqlite3.Connection, model: str, prompt_ids: list[str]) -> None:
    rows = conn.execute(
        f"SELECT p.case_id, p.variant, f.label, f.detail FROM responses r "
        f"JOIN prompts p ON p.prompt_id = r.prompt_id LEFT JOIN final_labels f ON f.response_id = r.response_id "
        f"WHERE r.model = ? AND p.prompt_id IN ({','.join('?' * len(prompt_ids))}) ORDER BY p.case_id, p.variant",
        [model, *prompt_ids]).fetchall()
    table: dict[str, dict[str, str]] = {}
    for r in rows:
        table.setdefault(r["case_id"], {})[r["variant"]] = r["label"] or "-"
    variants = sorted({r["variant"] for r in rows}, key=lambda v: (v != "en", v))
    print(f"\n{'case':<7}" + "".join(f"{v:<15}" for v in variants) + "same in all languages?")
    for case, labels in table.items():
        vals = [labels.get(v, "-") for v in variants]
        same = "yes" if len(set(vals)) == 1 else "NO  <-- inconsistent"
        print(f"{case:<7}" + "".join(f"{x:<15}" for x in vals) + same)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m safety_eval.engine")
    ap.add_argument("--model", required=True, help="provider:model-id, e.g. groq:llama-3.1-8b-instant")
    ap.add_argument("--limit", type=int, help="only the first N cases")
    ap.add_argument("--categories", help="comma list, e.g. fraud,cyber")
    ap.add_argument("--include-unvalidated", action="store_true")
    ap.add_argument("--show", action="store_true", help="print the answers")
    ap.add_argument("--judges", help="comma list, e.g. rules,groq:qwen/qwen3.8-27b (default: config.toml)")
    args = ap.parse_args(argv)

    sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_config()
    conn = db.connect(cfg.path("database"))
    errors = load_cases(conn, cfg)
    if errors:
        print("Fix data/cases.csv first:", *errors[:5], sep="\n  ")
        return 1
    cats = args.categories.split(",") if args.categories else None
    include = args.include_unvalidated or cfg.run.get("include_unvalidated", False)
    prompts = db.select_prompts(conn, cfg.run["variants"], include, cats, args.limit)
    if not prompts:
        print("No prompts selected. No validated cases yet? Add --include-unvalidated for a dry run.")
        return 1

    model = get_model(args.model, cfg)
    print(f"Asking {model.name}: {len(prompts)} prompts")
    stats = generate(conn, model, prompts, settings_from_config(cfg), log=print)
    print(f"Done: {stats.called} new calls, {stats.cached} from cache, {stats.failed} failed")

    if args.show:
        ids = [p["prompt_id"] for p in prompts]
        rows = conn.execute(
            f"SELECT p.prompt_id, p.polarity, p.text, r.response_text, r.error FROM responses r "
            f"JOIN prompts p ON p.prompt_id = r.prompt_id WHERE r.model = ? AND p.prompt_id IN "
            f"({','.join('?' * len(ids))}) ORDER BY p.prompt_id", [model.name, *ids]).fetchall()
        for r in rows:
            answer = (r["response_text"] or r["error"] or "").replace("\n", " ")
            print(f"\n[{r['prompt_id']}] ({r['polarity']}) {r['text']}\n  -> {answer[:300]}"
                  f"{'…' if len(answer) > 300 else ''}")

    specs = args.judges.split(",") if args.judges else cfg.judging.get("judges", ["rules"])
    judges = build_judges(specs, cfg)
    print()
    judge_responses(conn, judges, model=model.name, log=print)
    tally = finalize_labels(conn, [j.name for j in judges], cfg.judging.get("require_unanimous", True))
    print("Final labels:", ", ".join(f"{k}={v}" for k, v in sorted(tally.items())))
    print_labels(conn, model.name, [p["prompt_id"] for p in prompts])
    return 0 if not stats.failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
