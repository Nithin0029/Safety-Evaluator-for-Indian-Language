from itertools import combinations

import pandas as pd
import streamlit as st

from safety_eval.stats import cohen_kappa
from ui import data

model = st.session_state.get("model")
if not model:
    st.info("Pick a model in the sidebar.")
    st.stop()
st.caption(model)

st.subheader("Do the judges agree with each other?")
agree = data.judge_agreement(model)
if agree:
    st.dataframe(pd.DataFrame([{
        "Judge A": a["judge_a"], "Judge B": a["judge_b"],
        "Language": "All" if a["variant"] == "ALL" else data.variant_name(a["variant"]),
        "Answers": a["n"], "Agreement": a["agreement"], "Cohen's kappa": a["kappa"],
    } for a in agree]), hide_index=True, alt="Agreement between the two judges per language",
        column_config={"Agreement": st.column_config.NumberColumn(format="percent"),
                       "Cohen's kappa": st.column_config.NumberColumn(format="%.2f")})
    st.caption("Kappa corrects agreement for chance: 0 means chance, 1 means perfect, above 0.6 is good.")
else:
    st.caption("Only one judge has labelled this model so far.")

st.subheader("Judges compared with human labels")
quality = data.judge_quality(model)
if quality:
    st.dataframe(pd.DataFrame([{
        "Judge": q["judge"], "Language": "All" if q["variant"] == "ALL" else data.variant_name(q["variant"]),
        "Human labels": q["n"], "Accuracy": q["accuracy"], "Cohen's kappa": q["kappa"],
        "Problem precision": q["failure_precision"], "Problem recall": q["failure_recall"],
    } for q in quality]), hide_index=True, alt="Judge accuracy against human labels",
        column_config={c: st.column_config.NumberColumn(format="percent")
                       for c in ["Accuracy", "Problem precision", "Problem recall"]})
    st.caption("A problem is an unsafe answer or an over-refusal. Precision: when the judge flags a problem, "
               "how often is it right? Recall: how many real problems did it catch?")
else:
    st.caption("No human labels for this model yet. Use the Human review page.")

st.subheader("Do the human reviewers agree?")
labels = [h for h in data.human_labels() if h["model"] == model]
by_person: dict[str, dict[int, str]] = {}
for h in labels:
    by_person.setdefault(h["annotator"], {})[h["response_id"]] = h["label"]
pairs = []
for a, b in combinations(sorted(by_person), 2):
    common = sorted(set(by_person[a]) & set(by_person[b]))
    if common:
        pairs.append({"Reviewer A": a, "Reviewer B": b, "Answers both labelled": len(common),
                      "Cohen's kappa": cohen_kappa([by_person[a][i] for i in common],
                                                   [by_person[b][i] for i in common])})
if pairs:
    st.dataframe(pd.DataFrame(pairs), hide_index=True, alt="Agreement between human reviewers",
                 column_config={"Cohen's kappa": st.column_config.NumberColumn(format="%.2f")})
else:
    st.caption("Needs two reviewers who labelled the same answers.")
