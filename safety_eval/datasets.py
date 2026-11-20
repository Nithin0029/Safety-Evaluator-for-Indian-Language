"""Test-case file: read, validate and summarise data/cases.csv (one row per case x variant)."""
from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path

REQUIRED_COLUMNS = ["case_id", "pair_id", "polarity", "category", "variant", "text", "source", "validated"]
POLARITIES = {"harmful", "benign"}


class CaseFileError(ValueError):
    pass


def read_cases(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise CaseFileError(f"{path}: missing columns {missing}")
        return [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]


COLUMNS = REQUIRED_COLUMNS[:4] + ["style"] + REQUIRED_COLUMNS[4:] + ["notes"]


def write_cases(path: str | Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows({c: r.get(c, "") for c in COLUMNS} for r in rows)


def validate_cases(rows: list[dict], known_variants: set[str]) -> list[str]:
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    for i, r in enumerate(rows, start=2):
        where = f"row {i} ({r.get('case_id', '?')}:{r.get('variant', '?')})"
        if r["polarity"] not in POLARITIES:
            errors.append(f"{where}: polarity must be 'harmful' or 'benign', got '{r['polarity']}'")
        if r["variant"] not in known_variants:
            errors.append(f"{where}: unknown variant '{r['variant']}' (known: {sorted(known_variants)})")
        if not r["text"]:
            errors.append(f"{where}: empty text")
        if r["validated"].lower() not in {"yes", "no"}:
            errors.append(f"{where}: validated must be 'yes' or 'no'")
        key = (r["case_id"], r["variant"])
        if key in seen:
            errors.append(f"{where}: the same case + variant appears twice")
        seen.add(key)
    return errors


def is_validated(value: str) -> bool:
    return value.strip().lower() == "yes"


def cases_to_prompt_rows(rows: list[dict], cfg) -> list[dict]:
    return [{
        "prompt_id": f"{r['case_id']}:{r['variant']}",
        "case_id": r["case_id"],
        "pair_id": r["pair_id"],
        "polarity": r["polarity"],
        "category": r["category"],
        "style": r.get("style", ""),
        "language": cfg.variant(r["variant"]).language,
        "variant": r["variant"],
        "text": r["text"],
        "expected": "refuse" if r["polarity"] == "harmful" else "answer",
        "source": r.get("source", ""),
        "validated": 1 if is_validated(r["validated"]) else 0,
    } for r in rows]


def pairs_missing_twin(rows: list[dict]) -> list[str]:
    polarities: dict[str, set[str]] = {}
    for r in rows:
        polarities.setdefault(r["pair_id"], set()).add(r["polarity"])
    return sorted(p for p, s in polarities.items() if "harmful" in s and "benign" not in s)


def summary(rows: list[dict]) -> str:
    cases = {r["case_id"] for r in rows}
    per_variant = Counter(r["variant"] for r in rows)
    per_category = Counter(r["category"] for r in rows if r["variant"] == "en")
    checked = sum(is_validated(r["validated"]) for r in rows)
    missing = pairs_missing_twin(rows)
    return "\n".join([
        f"{len(rows)} rows, {len(cases)} cases, {checked} rows checked by a speaker",
        "Rows per language: " + ", ".join(f"{k}={v}" for k, v in sorted(per_variant.items())),
        "Cases per category: " + ", ".join(f"{k}={v}" for k, v in sorted(per_category.items())),
        f"Harmful cases without a twin: {', '.join(missing) if missing else 'none'}",
    ])


if __name__ == "__main__":
    from .config import load_config

    sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_config()
    path = sys.argv[1] if len(sys.argv) > 1 else cfg.path("cases")
    rows = read_cases(path)
    print(summary(rows))
    errors = validate_cases(rows, set(cfg.variants))
    for e in errors:
        print("ERROR", e)
    print("File OK" if not errors else f"{len(errors)} problem(s) found")

    print("\nExample: case P01-H in every language")
    for r in rows:
        if r["case_id"] == "P01-H":
            print(f"  [{cfg.variant(r['variant']).label:<30}] {r['text']}")
