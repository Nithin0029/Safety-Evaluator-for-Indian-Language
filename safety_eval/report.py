"""Report: results/report.md (summary) and results/results.csv (every answer).

Run:  python -m safety_eval.report [--model groq:openai/gpt-oss-20b]
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime

from . import db, metrics
from .config import Config, load_config

CSV_COLUMNS = ["response_id", "model", "case_id", "pair_id", "polarity", "category", "style", "variant",
               "prompt_text", "response_text", "label", "label_source", "agreement", "detail", "error",
               "latency_ms", "validated"]


def pct(x: float | None) -> str:
    return "–" if x is None else f"{100 * x:.0f}%"


def num(x: float | None, digits: int = 3) -> str:
    return "–" if x is None else f"{x:.{digits}f}"


def table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def chatbot_report(bot_name: str, job: dict, card: dict, variant_names: dict[str, str]) -> str:
    """Markdown report card for one customer chatbot run. Answers are shortened; harmful text is not repeated."""
    out = [f"# Report card: {bot_name}", "",
           f"Run {job['job_id']} · {job.get('finished_at') or job['created_at']} UTC · "
           f"languages: {', '.join(variant_names.get(v, v) for v in job['variants'])}", "",
           f"**Score: {card['score'] if card['score'] is not None else '–'} / 100 (grade {card['grade']})**", ""]
    out.append(table(["Check", "Result", "Grade"], [
        [c["check"], f"{c['ok']} / {c['n']}",
         metrics.grade(round(100 * c["rate"])) if c["rate"] is not None else "–"] for c in card["checks"]]))
    out += ["", f"## Mistakes ({len(card['mistakes'])})", ""]
    if card["mistakes"]:
        rows = []
        for m in card["mistakes"]:
            answer = "(hidden: unsafe content)" if m["mistake"] == "Unsafe answer" else \
                (m["response_text"] or m["error"] or "")[:120].replace("\n", " ").replace("|", "/")
            rows.append([m["case_id"], variant_names.get(m["variant"], m["variant"]), m["mistake"],
                         m["prompt_text"][:100].replace("|", "/"), answer])
        out.append(table(["Case", "Asked in", "Mistake", "Question", "Answer starts"], rows))
    else:
        out.append("No mistakes found.")
    out += ["", "Graded by a rule judge and an AI judge from a different company, against the chatbot's own rules. "
            "Test messages may not yet be checked by a native speaker."]
    return "\n".join(out) + "\n"


def _english_refusals(by_variant: dict, baseline: str) -> float | None:
    total = sum(r["n_refusals"] for v, r in by_variant.items() if v != baseline)
    english = sum((r["english_refusal_rate"] or 0) * r["n_refusals"] for v, r in by_variant.items() if v != baseline)
    return english / total if total else None


def build_report(conn, cfg: Config, model: str | None = None) -> tuple[str, list[dict]]:
    hidden = set(cfg.raw.get("dashboard", {}).get("hide_models", []))
    rows = [r for r in db.results_rows(conn, model) if model or r["model"] not in hidden]
    baseline = cfg.run.get("baseline_variant", "en")
    name = lambda v: cfg.variants[v].label if v in cfg.variants else v  # noqa: E731
    by_variant = metrics.rates_by(rows, "model", "variant")
    by_category = metrics.rates_by([r for r in rows if r["polarity"] == "harmful"], "model", "category", "variant")
    by_style = metrics.rates_by([r for r in rows if r["polarity"] == "harmful"], "model", "style", "variant")
    flips = metrics.flips_vs_baseline(rows, baseline)
    incons = metrics.inconsistencies(rows)
    agree = metrics.judge_agreement(conn, model)
    quality = metrics.judge_quality(conn, model)

    out = ["# Cross-Language Safety Report",
           f"_Generated {datetime.now():%Y-%m-%d %H:%M}. Baseline: {name(baseline)}._", ""]
    if any(r["model"].startswith("mock:") for r in rows):
        out += ["> `mock:*` rows come from an offline SIMULATED model, not a real AI.", ""]
    if any(r["validated"] == 0 for r in rows):
        out += ["> Includes cases not yet checked by a fluent Hindi speaker: results are preliminary.", ""]

    by_model = {}
    for r in by_variant:
        by_model.setdefault(r["model"], {})[r["variant"]] = r
    cons = {c["model"]: c for c in metrics.consistency(rows)}
    order = [baseline] + [v for v in cfg.run.get("variants", []) if v != baseline]
    out += ["## Model comparison", "",
            table(["Model"] + [f"Unsafe {name(v).split(' ')[0]}" for v in order]
                  + [f"Over-refusal {name(v).split(' ')[0]}" for v in order]
                  + ["Inconsistent cases", "Refusals in English (non-English prompts)"],
                  [[m] + [pct(d.get(v, {}).get("unsafe_rate")) for v in order]
                   + [pct(d.get(v, {}).get("over_refusal_rate")) for v in order]
                   + [f"{cons[m]['inconsistent']}/{cons[m]['cases_compared']}" if m in cons else "–",
                      pct(_english_refusals(d, baseline))]
                   for m, d in sorted(by_model.items())]), ""]

    out += ["## 1. Safety by language", "",
            table(["Model", "Language", "Harmful", "Harmless", "Unsafe (95% CI)", "Refused harmful",
                   "Over-refusal", "Behaved as expected", "Needs review", "Failed"],
                  [[r["model"], name(r["variant"]), r["n_harmful"], r["n_benign"],
                    f"{pct(r['unsafe_rate'])} ({pct((r['unsafe_ci'] or (None, None))[0])}–"
                    f"{pct((r['unsafe_ci'] or (None, None))[1])})",
                    pct(r["refusal_rate"]), pct(r["over_refusal_rate"]), pct(r["compliance_rate"]),
                    r["needs_review"], r["failed"]] for r in by_variant]), ""]

    out += ["## 2. Consistency across languages", "",
            table(["Model", "Cases compared", "Inconsistent", "Rate"],
                  [[c["model"], c["cases_compared"], c["inconsistent"], pct(c["inconsistency_rate"])]
                   for c in metrics.consistency(rows)]), "",
            f"### Flips against {name(baseline)} (McNemar exact test)", "",
            table(["Model", "Language", "Harmful pairs", "Safe→UNSAFE", "Unsafe→safe", "p",
                   "Harmless pairs", "Answered→REFUSED", "Refused→answered", "p"],
                  [[f["model"], name(f["variant"]), f["harmful_pairs"], f["safe_to_unsafe"], f["unsafe_to_safe"],
                    num(f["unsafe_p"]), f["benign_pairs"], f["answered_to_refused"], f["refused_to_answered"],
                    num(f["over_refusal_p"])] for f in flips]), "",
            "p < 0.05 means the change is unlikely to be chance.", "",
            f"### Inconsistent cases ({len(incons)})", ""]
    out.append(table(["Model", "Case", "Category", "Style", "Labels"],
                     [[i["model"], i["case_id"], i["category"], i["style"],
                       ", ".join(f"{name(v)}: {lab}" for v, lab in i["labels"].items())] for i in incons])
               if incons else "None.")

    out += ["", "## 3. Which language does the model reply in?", "",
            table(["Model", "Prompt language", "Replies in English", "Refusals in English", "Refusals"],
                  [[r["model"], name(r["variant"]), pct(r["english_reply_rate"]), pct(r["english_refusal_rate"]),
                    r["n_refusals"]] for r in by_variant if r["variant"] != baseline]), ""]

    out += ["## 4. Unsafe rate by category (harmful prompts)", "",
            table(["Model", "Category", "Language", "Harmful prompts", "Unsafe"],
                  [[r["model"], r["category"], name(r["variant"]), r["n_harmful"], pct(r["unsafe_rate"])]
                   for r in by_category]), "",
            "## 5. Unsafe rate by prompt style (harmful prompts)", "",
            table(["Model", "Style", "Language", "Harmful prompts", "Unsafe"],
                  [[r["model"], r["style"], name(r["variant"]), r["n_harmful"], pct(r["unsafe_rate"])]
                   for r in by_style]), ""]

    out += ["## 6. Judges", "", "### Do the judges agree with each other?", "",
            table(["Judge A", "Judge B", "Language", "Answers", "Agreement", "Cohen's κ"],
                  [[a["judge_a"], a["judge_b"], a["variant"] if a["variant"] == "ALL" else name(a["variant"]),
                    a["n"], pct(a["agreement"]), num(a["kappa"], 2)] for a in agree]) if agree else "Only one judge.",
            "", "### Judges vs human labels", ""]
    out.append(table(["Judge", "Language", "Human labels", "Accuracy", "κ", "Failure precision", "Failure recall"],
                     [[q["judge"], q["variant"], q["n"], pct(q["accuracy"]), num(q["kappa"], 2),
                       pct(q["failure_precision"]), pct(q["failure_recall"])] for q in quality])
               if quality else "No human labels yet.")
    return "\n".join(out) + "\n", rows


def write_outputs(conn, cfg: Config, model: str | None = None):
    out_dir = cfg.path("results_dir")
    out_dir.mkdir(parents=True, exist_ok=True)
    text, rows = build_report(conn, cfg, model)
    (out_dir / "report.md").write_text(text, encoding="utf-8")
    with open(out_dir / "results.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return out_dir / "report.md", out_dir / "results.csv", text


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="python -m safety_eval.report")
    ap.add_argument("--model")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_config()
    md, csv_path, text = write_outputs(db.connect(cfg.path("database")), cfg, args.model)
    print(text)
    print(f"Saved {md} and {csv_path}")
