import streamlit as st

from safety_eval import engine
from safety_eval.models import ModelError
from ui import data

cfg = data.config()
profiles = cfg.raw.get("profiles", {})
MODELS = ["groq:openai/gpt-oss-20b", "groq:openai/gpt-oss-120b", "groq:qwen/qwen3.8-27b",
          "sarvam:sarvam-105b", "mock:demo"]
JUDGES = ["rules", "groq:qwen/qwen3.8-27b", "groq:openai/gpt-oss-120b", "sarvam:sarvam-105b-conversations"]

st.caption("Sends each test case to the model, judges the answers and saves everything. Answers that are "
           "already saved are reused, so running again only fills the gaps. Big runs are easier from the "
           "command line; free API tiers allow a limited number of tokens per day.")

with st.form("run_form"):
    left, right = st.columns(2)
    with left:
        model = st.selectbox("Model", MODELS + ["Other"], key="run_model")
        other = st.text_input("Other model", key="run_other", placeholder="provider:model-id",
                              help="Used when Model is set to Other.")
        profile = st.segmented_control("Company chatbot", ["none", *profiles], default="none", key="run_profile",
                                       format_func=lambda p: "Plain model" if p == "none" else profiles[p]["name"])
    with right:
        variants = st.pills("Languages", list(cfg.variants), default=cfg.run["variants"], selection_mode="multi",
                            format_func=data.variant_name, key="run_variants")
        judges = st.multiselect("Judges", JUDGES, default=[j for j in cfg.judging.get("judges", []) if j in JUDGES],
                                key="run_judges",
                                help="Pick an LLM judge from a different company than the model you test.")
        limit = st.number_input("Number of cases (0 = all)", min_value=0, max_value=500, value=5, key="run_limit")
        include = st.toggle("Include cases not yet checked by a Hindi speaker", value=True, key="run_include")
    submitted = st.form_submit_button("Run", type="primary", icon=":material/play_arrow:")

if submitted:
    spec = other.strip() if model == "Other" else model
    if not spec or not variants:
        st.error("Choose a model and at least one language.")
        st.stop()
    bar = st.progress(0.0, text="Starting")

    def progress(stage: str, done: int, total: int) -> None:
        bar.progress(done / max(total, 1), text=f"{stage.capitalize()}: {done} of {total}")

    with st.status(f"Running {spec}", expanded=True) as status:
        try:
            result = engine.run_evaluation(cfg, spec, None if profile in (None, "none") else profile, variants,
                                           limit=limit or None, include_unvalidated=include,
                                           judge_specs=judges or None, log=st.write, progress=progress)
        except (ModelError, ValueError) as e:
            status.update(label="Stopped", state="error")
            st.error(str(e))
            st.stop()
        if result.error:
            status.update(label="Nothing to run", state="error")
            st.error(result.error)
            st.stop()
        status.update(label=f"Finished {result.model}", state="complete", expanded=False)
    bar.progress(1.0, text="Done")
    data.refresh()
    st.success(f"{result.stats.called} new answers, {result.stats.cached} reused, {result.stats.failed} failed.")
    st.write("Labels: " + ", ".join(f"{data.LABEL_TEXT.get(k, k)} {v}" for k, v in sorted(result.labels.items())))
    if result.stats.failed:
        st.caption("Failed calls are usually rate limits. Run the same thing again later; only the failed ones are retried.")
