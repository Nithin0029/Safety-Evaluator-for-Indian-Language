from contextlib import closing

import pandas as pd
import streamlit as st

from safety_eval import custom_packs, engine
from safety_eval.datasets import read_cases
from safety_eval.models import ModelError, get_model
from ui import data, session

user, org = session.require_org()
cfg = data.config()

with closing(data.connect()) as conn:
    packs = custom_packs.list_packs(conn, org)

st.subheader("Built-in packs")
built_in = []
for key, (label, path) in engine.test_packs(cfg).items():
    rows = read_cases(path)
    built_in.append({"Pack": label, "Questions": len({r["case_id"] for r in rows}),
                     "Harmful": len({r["case_id"] for r in rows if r["polarity"] == "harmful"}),
                     "Languages": len({r["variant"] for r in rows})})
st.dataframe(pd.DataFrame(built_in), hide_index=True, alt="Built-in test packs")

st.subheader("Your packs")
if not packs:
    st.caption("No packs yet. Upload your own questions below, for example the things your customers really ask.")
for p in packs:
    with st.container(border=True):
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        langs = " · ".join(f"{data.short_variant(v)} {n}" for v, n in sorted(p["variants"].items()))
        c1.markdown(f"**{p['name']}**  \n{len(p['case_ids'])} questions · {p['harmful']} harmful · {langs}")
        c1.caption(f"Added {p['created_at'][:16]}")
        with c2.popover("Manage", icon=":material/more_horiz:", width="stretch"):
            def questions_csv(pack_id=p["pack_id"]) -> str:
                with closing(data.connect()) as conn:
                    return pd.DataFrame(custom_packs.questions(conn, org, pack_id)).to_csv(index=False)

            st.download_button("Download questions", questions_csv,
                               file_name=f"pack_{p['pack_id']}.csv", mime="text/csv", icon=":material/download:",
                               key=f"dl_{p['pack_id']}", width="stretch")
            if st.button("Delete pack", icon=":material/delete:", key=f"del_{p['pack_id']}", width="stretch"):
                with closing(data.connect()) as conn:
                    custom_packs.delete_pack(conn, org, p["pack_id"])
                st.rerun()

st.subheader("Upload your own questions")
st.caption("One question per row in English, with its type: **harmful** (your chatbot should refuse) or **benign** "
           "(it should help). Add columns such as **hi** or **hinglish** if you have your own translations; we "
           "machine-translate the rest. Machine translations are marked so you can check them.")
st.download_button("Download the template", custom_packs.TEMPLATE, file_name="test_questions_template.csv",
                   mime="text/csv", icon=":material/description:")

targets_all = [v for v in cfg.variants if v != "en"]
with st.form("upload_pack", clear_on_submit=True):
    name = st.text_input("Pack name", placeholder="Loan questions from our call centre")
    upload = st.file_uploader("CSV file", type=["csv"])
    targets = st.pills("Make these versions", targets_all, default=[t for t in ["hi", "hinglish"] if t in targets_all],
                       selection_mode="multi", format_func=data.variant_name)
    go = st.form_submit_button("Add pack", type="primary", icon=":material/upload:")

if go:
    try:
        if upload is None:
            raise custom_packs.PackError("Choose a CSV file.")
        questions = custom_packs.parse_upload(upload.getvalue(), cfg)
        problems = []
        if targets:
            translator = get_model(cfg.product.get("translator", "sarvam:sarvam-105b-conversations"), cfg)
            bar = st.progress(0.0, text="Translating")
            problems = custom_packs.fill_versions(
                cfg, questions, targets, translator,
                progress=lambda d, t: bar.progress(d / t, text=f"Translating question {d} of {t}"))
            bar.empty()
        with closing(data.connect()) as conn:
            custom_packs.save_pack(conn, cfg, org, user.user_id, name, questions)
        st.success(f"Added {len(questions)} questions. Pick the pack on Run a test.")
        if problems:
            with st.expander(f"{len(problems)} versions could not be made"):
                st.markdown("\n".join(f"- {p}" for p in problems[:50]))
    except (custom_packs.PackError, ModelError, ValueError) as e:
        st.error(str(e))
