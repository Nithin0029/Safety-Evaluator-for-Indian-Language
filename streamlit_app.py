from contextlib import closing

import streamlit as st

from safety_eval import accounts
from ui import brand, data, session

st.set_page_config(page_title="Safety Evaluator", page_icon=":material/translate:", layout="wide")

session.bootstrap()
session.runner()
session.backups()
user = session.user()
session.sync_cookie()

if user is None:
    page = st.navigation([st.Page("app_pages/login.py", title="Sign in", icon=":material/login:", default=True),
                          st.Page("app_pages/signup.py", title="Create account", icon=":material/person_add:"),
                          st.Page("app_pages/forgot.py", title="Reset password", icon=":material/lock_reset:"),
                          st.Page("app_pages/admin_login.py", title="Admin sign-in", icon=":material/admin_panel_settings:",
                                  url_path="admin-login")],
                         position="hidden")
    page.run()
    st.stop()

account = st.Page("app_pages/account.py", title="Account", icon=":material/manage_accounts:",
                  help="Your sign-in details and password.")
customer = [
    st.Page("app_pages/my_chatbots.py", title="My chatbots", icon=":material/smart_toy:", default=not user.is_admin,
            help="Connect your chatbots and check that the connection works."),
    st.Page("app_pages/test_packs.py", title="Test questions", icon=":material/quiz:",
            help="Our built-in test packs, and your own questions in English, Hindi, Hinglish and Tamil."),
    st.Page("app_pages/bot_run.py", title="Run a test", icon=":material/play_circle:",
            help="Send our test packs to a chatbot. Runs keep going if you close the page."),
    st.Page("app_pages/bot_report.py", title="Report card", icon=":material/grading:",
            help="Grades, every mistake with the question and answer, and downloads."),
]
settings = [account]
if not user.is_admin and not user.is_individual:
    settings.insert(0, st.Page("app_pages/team.py", title="Team", icon=":material/group:",
                               help="Who in your company can use this account."))
pages = {"Your chatbots": customer, "Settings": settings}
if user.is_admin:
    pages = {
        "Research results": [
            st.Page("app_pages/overview.py", title="Overview", icon=":material/dashboard:", default=True,
                    help="All tested models side by side: unsafe answers, over-refusals and replies in English, "
                         "per language."),
            st.Page("app_pages/model_detail.py", title="Model detail", icon=":material/query_stats:",
                    help="One model in depth: rates per language, flips against English, categories and prompt "
                         "styles."),
            st.Page("app_pages/answers.py", title="Answers", icon=":material/compare_arrows:",
                    help="Read the actual answers. Cases where languages disagree are shown side by side."),
            st.Page("app_pages/chatbots.py", title="Simulated chatbots", icon=":material/support_agent:",
                    help="The same model with bank, telecom and helpline rules, compared with the plain model."),
        ],
        "Customer chatbots": customer,
        "Research tools": [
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
            st.Page("app_pages/report.py", title="Research report", icon=":material/download:",
                    help="Download the Markdown report and the results CSV."),
        ],
        "Service provider": [
            st.Page("app_pages/admin.py", title="Customers", icon=":material/admin_panel_settings:",
                    help="All customer accounts: companies and individuals. Disable, enable, reset passwords."),
            account,
        ],
    }

page = st.navigation(pages, position="sidebar")
group = next(g for g, ps in pages.items() if any(p.title == page.title for p in ps))
HELP = {p.title: p.help for ps in pages.values() for p in ps}
brand.style()
brand.logo()

with st.sidebar:
    brand.sidebar_user(user.email, "Service provider" if user.is_admin else
                       f"{user.workspace}" + ("" if user.is_individual else (" · Owner" if user.is_owner else " · Member")))
    if user.is_admin:
        with closing(data.connect()) as conn:
            orgs = accounts.list_orgs(conn)
        if orgs:
            names = {o["org_id"]: accounts.org_label(o) for o in orgs}
            st.selectbox("Viewing customer", list(names), key="acting_org", format_func=names.get,
                         help="Customer pages show this customer's chatbots and report cards.")
        all_models = data.models()
        if all_models:
            default = "groq:openai/gpt-oss-20b"
            st.selectbox("Research model", all_models, key="model",
                         index=all_models.index(default) if default in all_models else 0)
        if st.button("Reload results", icon=":material/refresh:", width="stretch"):
            data.refresh()
            st.rerun()
    if st.button("Sign out", icon=":material/logout:", width="stretch"):
        session.sign_out()
        st.rerun()

brand.page_header(page.title, HELP.get(page.title), group)
page.run()
