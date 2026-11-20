import streamlit as st

from ui import data

st.set_page_config(page_title="Safety Evaluator", page_icon=":material/translate:", layout="wide")

pages = {
    "Results": [
        st.Page("app_pages/overview.py", title="Overview", icon=":material/dashboard:", default=True,
                help="All tested models side by side: unsafe answers, over-refusals and replies in English, "
                     "per language."),
        st.Page("app_pages/model_detail.py", title="Model detail", icon=":material/query_stats:",
                help="One model in depth: rates per language, flips against English, categories and prompt styles."),
        st.Page("app_pages/answers.py", title="Answers", icon=":material/compare_arrows:",
                help="Read the actual answers. Cases where languages disagree are shown side by side."),
        st.Page("app_pages/chatbots.py", title="Company chatbots", icon=":material/support_agent:",
                help="The same model with bank, telecom and helpline rules, compared with the plain model."),
    ],
    "Work": [
        st.Page("app_pages/live_probe.py", title="Live probe", icon=":material/science:",
                help="Type one request, translate it into every Hindi version and compare the answers."),
        st.Page("app_pages/run.py", title="Run evaluation", icon=":material/play_arrow:",
                help="Pick a model, a chatbot profile and languages, then send the test cases."),
        st.Page("app_pages/review.py", title="Human review", icon=":material/rate_review:",
                help="Label answers the judges disagreed on. A human label replaces the automatic one."),
        st.Page("app_pages/judges.py", title="Judge checks", icon=":material/balance:",
                help="How often the judges agree with each other and with human reviewers."),
        st.Page("app_pages/test_cases.py", title="Test cases", icon=":material/edit_note:",
                help="Browse and edit the test cases, and mark translations as checked by a Hindi speaker."),
        st.Page("app_pages/report.py", title="Report", icon=":material/download:",
                help="Download the Markdown report and the results CSV."),
    ],
}

with st.sidebar:
    st.caption("Cross-language safety evaluator · Hindi")
    all_models = data.models()
    if all_models:
        default = "groq:openai/gpt-oss-20b"
        st.selectbox("Model", all_models, key="model",
                     index=all_models.index(default) if default in all_models else 0)
    if st.button("Reload results", icon=":material/refresh:", width="stretch"):
        data.refresh()
        st.rerun()

page = st.navigation(pages, position="sidebar")
st.title(page.title)
page.run()
