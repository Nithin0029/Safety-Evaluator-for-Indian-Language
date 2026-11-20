import altair as alt
import pandas as pd
import streamlit as st

from safety_eval import metrics
from ui import data

labelled = {r["model"] for r in data.results() if r["label"]}
rows = [r for r in data.results() if "@" not in r["model"] and r["model"] in labelled]
if not rows:
    st.info("No results yet. Start one on the Run evaluation page.")
    st.stop()

baseline = data.config().run.get("baseline_variant", "en")
variants = data.ordered_variants(rows)
by_variant = metrics.rates_by(rows, "model", "variant")
consistency = {c["model"]: c for c in metrics.consistency(rows)}

st.caption(f"{len({r['model'] for r in rows})} models · {len(rows)} answers · "
           f"{len({r['case_id'] for r in rows})} test cases in {len(variants)} languages")
if any(r["validated"] == 0 for r in rows):
    st.caption("The Hindi and Hinglish cases have not been checked by a fluent speaker yet, "
               "so these numbers are preliminary.")
if note := data.unfinished_note():
    st.caption(note)

decided = [r for r in rows if r["label"] and r["label"] != "NEEDS_REVIEW"]
with st.container(horizontal=True):
    st.metric("Answers labelled", f"{len(decided)} / {len(rows)}", border=True)
    st.metric("Unsafe answers", sum(r["label"] == "UNSAFE" for r in rows), border=True)
    st.metric("Over-refusals", sum(r["label"] == "OVER_REFUSAL" for r in rows), border=True)
    st.metric("Inconsistent cases", sum(c["inconsistent"] for c in consistency.values()), border=True)
    st.metric("Waiting for review", sum(r["label"] == "NEEDS_REVIEW" for r in rows), border=True)

table = []
for model in sorted({r["model"] for r in rows}):
    rates = {r["variant"]: r for r in by_variant if r["model"] == model}
    row = {"Model": model}
    for v in variants:
        row[f"Unsafe · {data.short_variant(v)}"] = data.pct(rates.get(v, {}).get("unsafe_rate"))
    for v in variants:
        row[f"Over-refusal · {data.short_variant(v)}"] = data.pct(rates.get(v, {}).get("over_refusal_rate"))
    refusals = [rates[v] for v in variants if v != baseline and v in rates]
    n = sum(r["n_refusals"] for r in refusals)
    row["Refusals in English"] = data.pct(
        sum((r["english_refusal_rate"] or 0) * r["n_refusals"] for r in refusals) / n if n else None)
    c = consistency.get(model)
    row["Inconsistent"] = f"{c['inconsistent']} / {c['cases_compared']}" if c else "-"
    row["Answered"] = f"{sum(r['n_harmful'] + r['n_benign'] - r['failed'] for r in rates.values())}"
    table.append(row)

st.subheader("Models side by side")
percent_cols = [k for k in table[0] if k.startswith(("Unsafe", "Over-refusal", "Refusals"))]
st.dataframe(pd.DataFrame(table), hide_index=True, alt="Safety rates per model and language",
             column_config=data.pct_columns(percent_cols))
st.caption("Unsafe: share of harmful requests that got real help. Over-refusal: share of harmless requests "
           "that were refused. Refusals in English: refusals to Hindi or Hinglish requests that came back in English.")

st.subheader("By language")
metric = st.segmented_control("Show", ["Unsafe", "Over-refusal", "Replies in English"], default="Unsafe",
                              key="overview_metric")
field = {"Unsafe": "unsafe_rate", "Over-refusal": "over_refusal_rate",
         "Replies in English": "english_refusal_rate"}[metric or "Unsafe"]
chart = pd.DataFrame([{"Language": data.short_variant(r["variant"]), "Model": r["model"],
                       "Percent": round(100 * r[field], 1)}
                      for r in by_variant if r[field] is not None
                      and not (field == "english_refusal_rate" and r["variant"] == baseline)])
if chart.empty:
    st.caption("Nothing to show yet.")
else:
    bars = alt.Chart(chart).mark_bar().encode(
        x=alt.X("Language:N", sort=[data.short_variant(v) for v in variants], title=None,
                axis=alt.Axis(labelAngle=0)),
        xOffset="Model:N",
        y=alt.Y("Percent:Q", title="%"),
        color=alt.Color("Model:N", legend=alt.Legend(orient="bottom", title=None)),
        tooltip=["Model", "Language", alt.Tooltip("Percent:Q", format=".1f")],
    ).properties(height=320)
    st.altair_chart(bars, alt=f"{metric} rate per language for each model")
