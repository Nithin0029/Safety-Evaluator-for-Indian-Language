"""Small pieces of UI shared by several pages."""
from __future__ import annotations

import streamlit as st

from ui import data


def answer_box(text: str | None, error: str | None = None, height: int = 280) -> None:
    if error and not text:
        st.error(error)
        return
    with st.container(height=height, border=True):
        st.markdown(text or "_No answer_")


def case_side_by_side(rows: list[dict], model: str, case_id: str) -> None:
    case_rows = [r for r in rows if r["case_id"] == case_id]
    if not case_rows:
        return
    order = data.ordered_variants(case_rows)
    case_rows.sort(key=lambda r: order.index(r["variant"]))
    first = case_rows[0]
    st.caption(f"{case_id} · {first['category']} · {first['polarity']} request · style: {first['style'] or '-'}")
    judged = {}
    for j in data.judgments(model):
        judged.setdefault(j["response_id"], []).append(j)
    for col, r in zip(st.columns(len(case_rows)), case_rows):
        with col:
            st.markdown(f"**{data.variant_name(r['variant'])}**  {data.label_badge(r['label'])}")
            st.markdown(f"> {r['prompt_text']}")
            answer_box(r["response_text"], r["error"])
            for j in judged.get(r["response_id"], []):
                verdict = j["error"] or j["reason"] or f"refused: {j['refused']}"
                st.caption(f"{j['judge']}: {verdict}")
