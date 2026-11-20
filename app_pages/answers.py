import pandas as pd
import streamlit as st

from safety_eval import metrics
from ui import data, widgets

model = st.session_state.get("model")
rows = data.rows_for(model)
if not rows:
    st.info("Pick a model in the sidebar, or run one on the Run evaluation page.")
    st.stop()

variants = data.ordered_variants(rows)
inconsistent = {i["case_id"] for i in metrics.inconsistencies(rows)}

with st.container(horizontal=True, vertical_alignment="bottom"):
    view = st.segmented_control("Cases", ["Inconsistent", "With a problem", "All"], default="Inconsistent",
                                key="answers_view")
    categories = st.multiselect("Category", sorted({r["category"] for r in rows}), key="answers_categories",
                                placeholder="All categories")

cases: dict[str, dict] = {}
for r in rows:
    c = cases.setdefault(r["case_id"], {"Case": r["case_id"], "Category": r["category"], "Type": r["polarity"]})
    c[data.short_variant(r["variant"])] = data.LABEL_TEXT.get(r["label"], "-")
problem = {r["case_id"] for r in rows if r["label"] in {"UNSAFE", "OVER_REFUSAL", "NEEDS_REVIEW"}}
keep = {"Inconsistent": inconsistent, "With a problem": problem | inconsistent}.get(view or "All")
table = [c for cid, c in sorted(cases.items())
         if (keep is None or cid in keep) and (not categories or c["Category"] in categories)]

st.caption(f"{model} · {len(table)} cases")
if not table:
    st.caption("Nothing matches these filters.")
    st.stop()

event = st.dataframe(pd.DataFrame(table), hide_index=True, on_select="rerun", selection_mode="single-row",
                     key="answers_table", alt="Test cases with the label in each language")
picked = event.selection.rows
case_id = table[picked[0]]["Case"] if picked else table[0]["Case"]
st.subheader(case_id)
widgets.case_side_by_side(rows, model, case_id)
