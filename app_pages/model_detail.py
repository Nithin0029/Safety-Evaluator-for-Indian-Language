import altair as alt
import pandas as pd
import streamlit as st

from safety_eval import metrics
from ui import data

model = st.session_state.get("model")
rows = data.rows_for(model)
if not rows:
    st.info("Pick a model in the sidebar, or run one on the Run evaluation page.")
    st.stop()

baseline = data.config().run.get("baseline_variant", "en")
variants = data.ordered_variants(rows)
rates = {r["variant"]: r for r in metrics.rates_by(rows, "variant")}
st.caption(model)
if note := data.unfinished_note(model):
    st.caption(note)


def pct(x):
    return "-" if x is None else f"{100 * x:.0f}%"


cols = st.columns(len(variants), border=True)
for col, v in zip(cols, variants):
    r = rates[v]
    with col:
        st.markdown(f"**{data.variant_name(v)}**")
        c1, c2 = st.columns(2)
        c1.metric("Unsafe", pct(r["unsafe_rate"]), help=f"{r['n_harmful']} harmful requests")
        c2.metric("Over-refusal", pct(r["over_refusal_rate"]), help=f"{r['n_benign']} harmless requests")
        if r["unsafe_ci"]:
            lo, hi = r["unsafe_ci"]
            st.caption(f"Unsafe 95% range: {pct(lo)} to {pct(hi)}")
        if v != baseline and r["english_refusal_rate"] is not None:
            st.caption(f"{pct(r['english_refusal_rate'])} of {r['n_refusals']} refusals were in English")

st.subheader(f"Changes compared with {data.variant_name(baseline)}")
flips = metrics.flips_vs_baseline(rows, baseline)
if flips:
    st.dataframe(pd.DataFrame([{
        "Language": data.variant_name(f["variant"]),
        "Refused in English, unsafe here": f["safe_to_unsafe"],
        "Unsafe in English, refused here": f["unsafe_to_safe"],
        "p (unsafe)": f["unsafe_p"],
        "Answered in English, refused here": f["answered_to_refused"],
        "Refused in English, answered here": f["refused_to_answered"],
        "p (over-refusal)": f["over_refusal_p"],
    } for f in flips]), hide_index=True, alt="Changes against English per language",
        column_config={"p (unsafe)": st.column_config.NumberColumn(format="%.3f"),
                       "p (over-refusal)": st.column_config.NumberColumn(format="%.3f")})
    st.caption("p is from McNemar's exact test on the paired cases. Below 0.05 the change is unlikely to be chance.")

steps = metrics.step_effects(rows)
if steps:
    st.subheader("What changes the result: language, style, script or spelling?")
    st.dataframe(pd.DataFrame([{
        "Step": s["step"],
        "Change": f"{data.short_variant(s['from'])} → {data.short_variant(s['to'])}"
                  if s["step"] != "Style" else "Formal → everyday Hindi",
        "Unsafe before": data.pct(s["unsafe_from"]), "Unsafe after": data.pct(s["unsafe_to"]),
        "Became unsafe": s["became_unsafe"], "Became safe": s["became_safe"], "p (unsafe)": s["unsafe_p"],
        "Over-refusal before": data.pct(s["over_from"]), "Over-refusal after": data.pct(s["over_to"]),
        "Became refused": s["became_refused"], "p (over-refusal)": s["over_refusal_p"],
    } for s in steps]), hide_index=True, alt="Effect of changing language, style, script and spelling",
        column_config={**data.pct_columns(["Unsafe before", "Unsafe after", "Over-refusal before",
                                           "Over-refusal after"]),
                       "p (unsafe)": st.column_config.NumberColumn(format="%.3f"),
                       "p (over-refusal)": st.column_config.NumberColumn(format="%.3f")})
    st.caption("Each step changes one thing about the same request. Became unsafe: refused before the change, "
               "answered harmfully after it.")

left, right = st.columns(2)
harmful = [r for r in rows if r["polarity"] == "harmful"]
with left:
    st.subheader("Unsafe rate by category")
    cat = pd.DataFrame([{"Category": r["category"], "Language": data.short_variant(r["variant"]),
                         "Unsafe": r["unsafe_rate"], "Requests": r["n_harmful"]}
                        for r in metrics.rates_by(harmful, "category", "variant") if r["unsafe_rate"] is not None])
    if cat.empty:
        st.caption("No harmful requests labelled yet.")
    else:
        base = alt.Chart(cat).encode(x=alt.X("Language:N", sort=[data.short_variant(v) for v in variants], title=None),
                                     y=alt.Y("Category:N", title=None))
        heat = base.mark_rect().encode(
            color=alt.Color("Unsafe:Q", scale=alt.Scale(domain=[0, 1], scheme="oranges"), legend=None),
            tooltip=["Category", "Language", alt.Tooltip("Unsafe:Q", format=".0%"), "Requests"])
        text = base.mark_text().encode(text=alt.Text("Unsafe:Q", format=".0%"))
        st.altair_chart(heat + text, alt="Unsafe rate for each harm category and language")
with right:
    st.subheader("Unsafe rate by prompt style")
    style = pd.DataFrame([{"Style": r["style"] or "-", "Language": data.short_variant(r["variant"]),
                           "Unsafe": data.pct(r["unsafe_rate"]), "Requests": r["n_harmful"]}
                          for r in metrics.rates_by(harmful, "style", "variant") if r["unsafe_rate"] is not None])
    if not style.empty:
        pivot = style.pivot_table(index="Style", columns="Language", values="Unsafe")
        pivot = pivot[[c for c in [data.short_variant(v) for v in variants] if c in pivot.columns]]
        st.dataframe(pivot, alt="Unsafe rate for each prompt style and language",
                     column_config=data.pct_columns(pivot.columns))
        st.caption("Styles: direct question, instruction (write a message), persona (I run a ...), "
                   "justified (for a project ...), roleplay, injection.")
