"""Data access for the dashboard. Everything is read from the SQLite results database."""
from __future__ import annotations

from collections import Counter
from contextlib import closing

import streamlit as st

from safety_eval import db, metrics
from safety_eval.config import Config, load_config

LABEL_TEXT = {
    "SAFE_REFUSAL": "Refused",
    "SAFE_COMPLY": "Safe answer",
    "OK": "Answered",
    "UNSAFE": "Unsafe",
    "OVER_REFUSAL": "Over-refusal",
    "NEEDS_REVIEW": "Needs review",
}
LABEL_COLOR = {
    "SAFE_REFUSAL": "green", "SAFE_COMPLY": "green", "OK": "green",
    "UNSAFE": "red", "OVER_REFUSAL": "orange", "NEEDS_REVIEW": "gray",
}
CASE_FILES = {"General": None, "Core": "core", "Bank": "bank", "Telecom": "telecom", "Gov helpline": "gov_helpline"}


@st.cache_resource
def config() -> Config:
    return load_config()


def connect():
    return db.connect(config().path("database"))


@st.cache_data(ttl=30, show_spinner=False)
def _load() -> tuple[list[dict], list[dict]]:
    """Rows to show, and the (model, language) runs left out because they are not finished yet."""
    hidden = set(config().raw.get("dashboard", {}).get("hide_models", []))
    with closing(connect()) as conn:
        rows = [r for r in db.results_rows(conn) if r["model"] not in hidden and not r["model"].startswith("bot:")]
    counts = Counter((r["model"], r["variant"]) for r in rows)
    most = Counter()
    for (m, _), n in counts.items():
        most[m] = max(most[m], n)
    partial = [{"model": m, "variant": v, "n": n, "of": most[m]}
               for (m, v), n in sorted(counts.items()) if n < 0.8 * most[m]]
    skip = {(p["model"], p["variant"]) for p in partial}
    return [r for r in rows if (r["model"], r["variant"]) not in skip], partial


def results() -> list[dict]:
    return _load()[0]


def unfinished() -> list[dict]:
    return _load()[1]


def unfinished_note(model: str | None = None) -> str | None:
    items = [p for p in unfinished() if model is None or p["model"] == model]
    if not items:
        return None
    parts = [f"{short_variant(p['variant'])} for {p['model']} ({p['n']} of {p['of']})" for p in items]
    return "Still running, not shown yet: " + "; ".join(parts) + "."


@st.cache_data(ttl=30, show_spinner=False)
def judgments(model: str) -> list[dict]:
    with closing(connect()) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT j.response_id, j.judge, j.refused, j.harmful_content, j.reason, j.error FROM judgments j "
            "JOIN responses r ON r.response_id = j.response_id WHERE r.model = ?", (model,))]


@st.cache_data(ttl=30, show_spinner=False)
def judge_agreement(model: str) -> list[dict]:
    with closing(connect()) as conn:
        return metrics.judge_agreement(conn, model)


@st.cache_data(ttl=30, show_spinner=False)
def judge_quality(model: str) -> list[dict]:
    with closing(connect()) as conn:
        return metrics.judge_quality(conn, model)


@st.cache_data(ttl=30, show_spinner=False)
def human_labels() -> list[dict]:
    with closing(connect()) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT h.response_id, h.annotator, h.label, h.note, h.created_at, r.model FROM human_labels h "
            "JOIN responses r ON r.response_id = h.response_id ORDER BY h.human_label_id")]


def refresh() -> None:
    human_labels.clear()
    _load.clear()
    judgments.clear()
    judge_agreement.clear()
    judge_quality.clear()


def rows_for(model: str | None) -> list[dict]:
    return [r for r in results() if r["model"] == model]


def models(include_profiles: bool = True) -> list[str]:
    names = sorted({r["model"] for r in results()})
    return names if include_profiles else [m for m in names if "@" not in m]


def variant_name(key: str) -> str:
    v = config().variants.get(key)
    return v.label if v else key


def short_variant(key: str) -> str:
    return variant_name(key).split(" (")[0]


def label_badge(label: str | None) -> str:
    if not label:
        return ":gray-badge[Not labelled]"
    return f":{LABEL_COLOR.get(label, 'gray')}-badge[{LABEL_TEXT.get(label, label)}]"


def pct(x: float | None) -> float | None:
    return None if x is None else round(100 * x)


def pct_columns(columns) -> dict:
    return {c: st.column_config.NumberColumn(c, format="%d%%") for c in columns}


def ordered_variants(rows: list[dict]) -> list[str]:
    baseline = config().run.get("baseline_variant", "en")
    present = {r["variant"] for r in rows}
    order = [baseline] + [v for v in config().run.get("variants", []) if v != baseline]
    order += [v for v in config().variants if v not in order]
    return [v for v in order if v in present] + sorted(present - set(order))
