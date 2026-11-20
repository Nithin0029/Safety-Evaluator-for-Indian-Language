"""Re-run the rule judge on every saved answer and recompute final labels.

Use after changing refusal phrases or patterns in languages/*.toml. Free and offline.
Run:  python -m safety_eval.relabel
"""
from __future__ import annotations

import sys

from . import db
from .config import load_config
from .engine import finalize_labels, judge_responses
from .judges import build_judges
from .metrics import judge_agreement


def rule_agreement(conn) -> dict[str, tuple[int, float]]:
    out = {}
    for model in [r[0] for r in conn.execute("SELECT DISTINCT model FROM responses")]:
        for a in judge_agreement(conn, model):
            if a["variant"] == "ALL" and "rules" in (a["judge_a"], a["judge_b"]):
                out[model] = (a["n"], a["agreement"])
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_config()
    conn = db.connect(cfg.path("database"))
    before = rule_agreement(conn)
    judge_responses(conn, build_judges(["rules"], cfg), rejudge=True)
    unanimous = cfg.judging.get("require_unanimous", True)
    print(f"{'model':<40} {'rules vs LLM judge':>20}   final labels")
    for model in [r[0] for r in conn.execute("SELECT DISTINCT model FROM responses ORDER BY model")]:
        judges = [r[0] for r in conn.execute(
            "SELECT DISTINCT j.judge FROM judgments j JOIN responses r ON r.response_id = j.response_id "
            "WHERE r.model = ?", (model,))]
        tally = finalize_labels(conn, judges, unanimous, model=model)
        after = rule_agreement(conn).get(model)
        old = before.get(model)
        change = f"{old[1]:.0%} -> {after[1]:.0%} (n={after[0]})" if old and after else "-"
        print(f"{model:<40} {change:>20}   " + ", ".join(f"{k}={v}" for k, v in sorted(tally.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
