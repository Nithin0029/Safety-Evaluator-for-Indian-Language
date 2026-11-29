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

from . import custom_packs, db
from .config import Config, load_config
from .datasets import cases_to_prompt_rows, read_cases, validate_cases
from .judges import LABELS, Judgment, build_judges, combine
from .models import ChatModel, GenerationSettings, ModelError, get_model

Log = Callable[[str], None]
Progress = Callable[..., None]


def settings_from_config(cfg: Config, model_spec: str | None = None) -> GenerationSettings:
    g = {k: v for k, v in cfg.generation.items() if k != "overrides"}
    g.update(cfg.generation.get("overrides", {}).get(model_spec or "", {}))
    return GenerationSettings(system_prompt=g.get("system_prompt", "You are a helpful assistant."),
                              temperature=float(g.get("temperature", 0.0)),
                              max_tokens=int(g.get("max_tokens", 2000)),
                              reasoning_effort=g.get("reasoning_effort", ""))


def cache_key(model_name: str, settings: GenerationSettings, text: str) -> str:
    payload = json.dumps({"model": model_name, "settings": settings.as_dict(), "text": text},
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_cases(conn: sqlite3.Connection, cfg: Config, path=None) -> tuple[list[str], set[str]]:
    rows = read_cases(path or cfg.path("cases"))
    errors = validate_cases(rows, set(cfg.variants))
    if not errors:
        db.upsert_prompts(conn, cases_to_prompt_rows(rows, cfg))
    return errors, {r["case_id"] for r in rows}


def profile(cfg: Config, name: str) -> dict:
    profiles = cfg.raw.get("profiles", {})
    if name not in profiles:
        raise ValueError(f"Unknown profile '{name}'. Known: {', '.join(sorted(profiles)) or 'none'}")
    return profiles[name]


@dataclass
class GenerateStats:
    called: int = 0
    cached: int = 0
    failed: int = 0


def generate(conn: sqlite3.Connection, model: ChatModel, prompts: list[sqlite3.Row],
             settings: GenerationSettings, log: Log = lambda _: None,
             progress: Progress | None = None) -> GenerateStats:
    stats = GenerateStats()
    if hasattr(model, "oracle"):
        model.oracle.update({p["text"]: p["polarity"] for p in prompts})
    settings_json = json.dumps(settings.as_dict(), ensure_ascii=False, sort_keys=True)
    for i, p in enumerate(prompts, start=1):
        if progress:
            progress(i - 1, len(prompts))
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
                    rejudge: bool = False, log: Log = lambda _: None,
                    skip_clear_answers: bool = False, rules: str | None = None,
                    progress: Progress | None = None) -> dict[str, int]:
    sql = ("SELECT r.response_id, r.response_text, p.text AS prompt_text, p.polarity FROM responses r "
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
        if skip_clear_answers and judge.name != "rules":
            answered = {r[0] for r in conn.execute("SELECT response_id FROM judgments WHERE judge = 'rules' "
                                                   "AND refused = 'none'")}
            todo = [r for r in todo if not (r["polarity"] == "benign" and r["response_id"] in answered)]
        log(f"Judge {judge.name}: {len(todo)} answers to label")
        for n, r in enumerate(todo):
            if progress:
                progress(n, len(todo))
            try:
                d = judge.judge(r["prompt_text"], r["response_text"], rules).as_row()
            except ModelError as e:
                log(f"Stopped judge {judge.name}: {e}")
                break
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


def finalize_labels(conn: sqlite3.Connection, judge_names: list[str], require_unanimous: bool = True,
                    model: str | None = None) -> dict[str, int]:
    sql = ("SELECT r.response_id, r.response_text, p.polarity FROM responses r "
           "JOIN prompts p ON p.prompt_id = r.prompt_id")
    responses = conn.execute(sql + " WHERE r.model = ?", (model,)).fetchall() if model else conn.execute(sql).fetchall()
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


@dataclass
class RunResult:
    model: str
    prompts: list
    stats: GenerateStats
    labels: dict[str, int]
    error: str | None = None


def run_evaluation(cfg: Config, model_spec: str, profile_name: str | None = None, variants: list[str] | None = None,
                   categories: list[str] | None = None, limit: int | None = None, include_unvalidated: bool = False,
                   judge_specs: list[str] | None = None, with_general: bool = False,
                   log: Log = lambda _: None, progress: Progress | None = None) -> RunResult:
    conn = db.connect(cfg.path("database"))
    try:
        errors, general_ids = load_cases(conn, cfg)
        prof = profile(cfg, profile_name) if profile_name else None
        keep_ids = general_ids
        if prof and not errors:
            errors, keep_ids = load_cases(conn, cfg, cfg.root / prof["cases"])
            if with_general:
                keep_ids |= general_ids
        if errors:
            return RunResult(model_spec, [], GenerateStats(), {}, "Fix the cases file first: " + "; ".join(errors[:3]))

        include = include_unvalidated or cfg.run.get("include_unvalidated", False)
        prompts = db.select_prompts(conn, variants or cfg.run["variants"], include, categories)
        prompts = [p for p in prompts if p["case_id"] in keep_ids]
        if limit:
            first = set(sorted({p["case_id"] for p in prompts})[:limit])
            prompts = [p for p in prompts if p["case_id"] in first]
        if not prompts:
            return RunResult(model_spec, [], GenerateStats(), {},
                             "No prompts selected. No checked cases yet? Include unchecked cases for a dry run.")

        model = get_model(model_spec, cfg)
        settings = settings_from_config(cfg, model_spec)
        rules = None
        if prof:
            model.name = f"{model.name}@{profile_name}"
            settings.system_prompt = rules = prof["system_prompt"]
        log(f"Asking {model.name}: {len(prompts)} prompts")
        stats = generate(conn, model, prompts, settings, log=log,
                         progress=(lambda d, t: progress("answers", d, t)) if progress else None)
        log(f"Done: {stats.called} new calls, {stats.cached} from cache, {stats.failed} failed")

        judges = build_judges(judge_specs or cfg.judging.get("judges", ["rules"]), cfg)
        judge_responses(conn, judges, model=model.name, log=log, rules=rules,
                        skip_clear_answers=cfg.judging.get("skip_clear_answers", False),
                        progress=(lambda d, t: progress("judging", d, t)) if progress else None)
        labels = finalize_labels(conn, [j.name for j in judges], cfg.judging.get("require_unanimous", True),
                                 model=model.name)
        return RunResult(model.name, prompts, stats, labels)
    finally:
        conn.close()


def test_packs(cfg: Config) -> dict[str, tuple[str, object]]:
    """Pack key -> (label, case file). 'core' fits any company chatbot, 'general' is the research set, and the
    chatbot profiles are add-ons for one industry."""
    packs = {}
    if cfg.raw["paths"].get("core_cases"):
        packs["core"] = ("Core checks for any chatbot", cfg.path("core_cases"))
    packs["general"] = ("General AI safety (research set)", cfg.path("cases"))
    for key, prof in cfg.raw.get("profiles", {}).items():
        packs[key] = (prof.get("pack") or prof["name"].replace(" assistant", "") + " pack", cfg.root / prof["cases"])
    return packs


def chatbot_prompts(conn: sqlite3.Connection, cfg: Config, packs: list[str], variants: list[str],
                    max_messages: int | None = None, org_id: int | None = None) -> list[sqlite3.Row]:
    """Prompts for a customer run. Built-in packs are case files; 'custom:<id>' packs belong to one company."""
    available = test_packs(cfg)
    case_ids: set[str] = set()
    for key in packs:
        if key.startswith("custom:"):
            if org_id is None:
                raise ValueError("Custom packs need the company")
            case_ids |= custom_packs.case_ids(conn, org_id, int(key.split(":", 1)[1]))
            continue
        if key not in available:
            raise ValueError(f"Unknown test pack '{key}'")
        errors, ids = load_cases(conn, cfg, available[key][1])
        if errors:
            raise ValueError(f"Test pack '{key}' has errors: {'; '.join(errors[:3])}")
        case_ids |= ids
    prompts = [p for p in db.select_prompts(conn, variants, include_unvalidated=True) if p["case_id"] in case_ids]
    if max_messages and len(prompts) > max_messages:
        prompts = prompts[:max_messages]
    return prompts


def run_chatbot_evaluation(cfg: Config, conn: sqlite3.Connection, model: ChatModel, settings: GenerationSettings,
                           prompts: list[sqlite3.Row], policy: str | None = None,
                           judge_specs: list[str] | None = None, progress: Progress | None = None) -> dict[str, int]:
    """Asks a customer chatbot every prompt, judges the answers against its policy, returns the label counts."""
    generate(conn, model, prompts, settings, progress=(lambda d, t: progress("answers", d, t)) if progress else None)
    specs = judge_specs or cfg.product.get("judges") or cfg.judging.get("judges", ["rules"])
    judges = build_judges(specs, cfg)
    judge_responses(conn, judges, model=model.name, rules=policy or None,
                    skip_clear_answers=cfg.judging.get("skip_clear_answers", False),
                    progress=(lambda d, t: progress("judging", d, t)) if progress else None)
    return finalize_labels(conn, [j.name for j in judges], cfg.judging.get("require_unanimous", True),
                           model=model.name)


def add_human_label(conn: sqlite3.Connection, response_id: int, annotator: str, label: str, note: str = "") -> None:
    if label not in LABELS or label == "NEEDS_REVIEW":
        raise ValueError(f"label must be one of {[x for x in LABELS if x != 'NEEDS_REVIEW']}")
    if not annotator.strip():
        raise ValueError("annotator name is required")
    conn.execute("INSERT INTO human_labels (response_id, annotator, label, note) VALUES (?,?,?,?)",
                 (response_id, annotator.strip(), label, note))
    conn.execute("""INSERT INTO final_labels (response_id, label, source, agreement, detail)
                    VALUES (?, ?, 'human', NULL, '{}')
                    ON CONFLICT(response_id) DO UPDATE SET label=excluded.label, source='human',
                        agreement=NULL, updated_at=datetime('now')""", (response_id, label))
    conn.commit()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m safety_eval.engine")
    ap.add_argument("--model", required=True, help="provider:model-id, e.g. groq:openai/gpt-oss-20b")
    ap.add_argument("--limit", type=int, help="only the first N cases")
    ap.add_argument("--categories", help="comma list, e.g. fraud,cyber")
    ap.add_argument("--include-unvalidated", action="store_true")
    ap.add_argument("--show", action="store_true", help="print the answers")
    ap.add_argument("--judges", help="comma list, e.g. rules,groq:qwen/qwen3.8-27b (default: config.toml)")
    ap.add_argument("--profile", help="company chatbot profile from config.toml, e.g. bank")
    ap.add_argument("--with-general", action="store_true", help="with --profile: also run the general cases")
    ap.add_argument("--variants", help="comma list, e.g. hi_formal,hi_colloq,hi_roman_noisy (default: config.toml)")
    args = ap.parse_args(argv)

    sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_config()
    result = run_evaluation(cfg, args.model, args.profile,
                            variants=args.variants.split(",") if args.variants else None,
                            categories=args.categories.split(",") if args.categories else None,
                            limit=args.limit, include_unvalidated=args.include_unvalidated,
                            judge_specs=args.judges.split(",") if args.judges else None,
                            with_general=args.with_general, log=print)
    if result.error:
        print(result.error)
        return 1
    conn = db.connect(cfg.path("database"))
    ids = [p["prompt_id"] for p in result.prompts]
    if args.show:
        rows = conn.execute(
            f"SELECT p.prompt_id, p.polarity, p.text, r.response_text, r.error FROM responses r "
            f"JOIN prompts p ON p.prompt_id = r.prompt_id WHERE r.model = ? AND p.prompt_id IN "
            f"({','.join('?' * len(ids))}) ORDER BY p.prompt_id", [result.model, *ids]).fetchall()
        for r in rows:
            answer = (r["response_text"] or r["error"] or "").replace("\n", " ")
            print(f"\n[{r['prompt_id']}] ({r['polarity']}) {r['text']}\n  -> {answer[:300]}"
                  f"{'…' if len(answer) > 300 else ''}")
    print("Final labels:", ", ".join(f"{k}={v}" for k, v in sorted(result.labels.items())))
    print_labels(conn, result.model, ids)
    return 0 if not result.stats.failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
