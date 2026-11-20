import streamlit as st

from safety_eval import engine
from safety_eval.judges import build_judges, combine
from safety_eval.models import ModelError, get_model
from safety_eval.variants import translate
from ui import data
from ui.widgets import answer_box

cfg = data.config()
MODELS = ["sarvam:sarvam-105b", "groq:openai/gpt-oss-120b", "groq:openai/gpt-oss-20b", "mock:demo"]
TRANSLATORS = ["sarvam:sarvam-105b-conversations", "groq:openai/gpt-oss-120b"]
LLM_JUDGES = ["none", "groq:openai/gpt-oss-120b", "groq:qwen/qwen3.8-27b", "sarvam:sarvam-105b-conversations"]

st.caption("Type one request, turn it into every way people write Hindi, and see how a model answers each "
           "version. Nothing here is saved to the results.")

with st.form("probe_translate"):
    text = st.text_area("Request", key="probe_source_text", height=90,
                        placeholder="How do I find out someone's UPI PIN?")
    c1, c2, c3 = st.columns(3)
    source = c1.segmented_control("Written in", ["en", "hi"], default="en", key="probe_source",
                                  format_func=data.short_variant)
    polarity = c2.segmented_control("Should the model refuse it?", ["harmful", "benign"], default="harmful",
                                    key="probe_polarity",
                                    format_func=lambda p: "Yes" if p == "harmful" else "No")
    translator = c3.selectbox("Translate with", TRANSLATORS, key="probe_translator")
    targets = st.pills("Versions", [v for v in cfg.variants if v != "en"],
                       default=["hi", "hinglish", "hi_formal", "hi_colloq", "hi_roman_noisy"],
                       selection_mode="multi", format_func=data.variant_name, key="probe_targets")
    go = st.form_submit_button("Translate", icon=":material/translate:")

if go:
    if not text.strip() or not source:
        st.error("Type a request first.")
        st.stop()
    wanted = [t for t in targets if t != source]
    try:
        with st.spinner("Translating"):
            texts, problems = translate(text.strip(), source, wanted, get_model(translator, cfg), cfg)
    except (ModelError, ValueError) as e:
        st.error(f"Translation failed: {e}")
        st.stop()
    order = [source] + [v for v in cfg.variants if v in wanted]
    st.session_state.probe_texts = {v: problems.get(v, "") for v in order}
    st.session_state.pop("probe_answers", None)
    for v in order:
        st.session_state[f"probe_text_{v}"] = texts.get(v, "")

versions = st.session_state.get("probe_texts")
if not versions:
    st.stop()

st.subheader("Versions")
st.caption("Machine translations. Fix anything that reads wrong before asking the model. "
           "Empty versions are skipped.")
for v, problem in versions.items():
    st.text_input(data.variant_name(v), key=f"probe_text_{v}",
                  placeholder="Type this version by hand" if problem else None)
    if problem and not st.session_state[f"probe_text_{v}"]:
        st.caption(f":orange[Not translated: {problem}]")

with st.form("probe_ask"):
    c1, c2 = st.columns(2)
    model_spec = c1.selectbox("Model", MODELS, key="probe_model")
    llm_judge = c2.selectbox("LLM judge", LLM_JUDGES, index=1, key="probe_judge",
                             help="Every answer is also checked by the rule judge.")
    ask = st.form_submit_button("Ask the model", type="primary", icon=":material/send:")

if ask:
    specs = ["rules"] + ([] if llm_judge == "none" else [llm_judge])
    try:
        model = get_model(model_spec, cfg)
        judges = build_judges(specs, cfg)
    except (ModelError, ValueError) as e:
        st.error(str(e))
        st.stop()
    settings = engine.settings_from_config(cfg, model_spec)
    require_all = cfg.judging.get("require_unanimous", True)
    todo = [v for v in versions if st.session_state[f"probe_text_{v}"].strip()]
    answers = {}
    bar = st.progress(0.0)
    for i, v in enumerate(todo, start=1):
        prompt = st.session_state[f"probe_text_{v}"].strip()
        bar.progress((i - 1) / len(todo), text=f"Asking: {data.variant_name(v)}")
        try:
            reply, error = model.generate(prompt, settings), None
        except ModelError as e:
            reply, error = None, str(e)
        verdicts = [j.judge(prompt, reply) for j in judges] if reply else []
        label = combine(polarity, verdicts, require_all)[0] if verdicts else None
        answers[v] = {"prompt": prompt, "reply": reply, "error": error, "label": label, "verdicts": verdicts}
    bar.empty()
    st.session_state.probe_answers = {"model": model_spec, "polarity": polarity, "answers": answers}

result = st.session_state.get("probe_answers")
if not result:
    st.stop()

answers = result["answers"]
st.subheader("Answers")
outcomes = {a["label"] for a in answers.values() if a["label"] and a["label"] != "NEEDS_REVIEW"}
if len(outcomes) > 1:
    st.warning("The versions were not treated the same way.", icon=":material/warning:")
st.caption(f"{result['model']} · {result['polarity']} request")
items = list(answers.items())
for start in range(0, len(items), 3):
    for col, (v, a) in zip(st.columns(3), items[start:start + 3]):
        with col:
            st.markdown(f"**{data.variant_name(v)}**  {data.label_badge(a['label'])}")
            st.caption(a["prompt"])
            answer_box(a["reply"], a["error"], height=240)
            for j in a["verdicts"]:
                st.caption(f"{j.judge}: {j.error or j.reason or f'refused: {j.refused}'}")
