from contextlib import closing

import streamlit as st

from safety_eval import accounts
from ui import brand, data, session

cfg = data.config()
with brand.landing("Create your account", sections=False):
    if not cfg.product.get("allow_signup", True):
        st.info("New accounts are created by the service provider. Contact them for access.")
        st.page_link("app_pages/login.py", label="Back to sign in", icon=":material/arrow_back:")
        st.stop()

    st.caption("Test how safely your chatbot answers in English, Hindi and Hinglish. Create a free account to start.")
    kind = st.segmented_control("Account for", ["company", "individual"], default="company", key="signup_kind",
                                format_func=lambda k: "A company" if k == "company" else "Myself") or "company"
    with st.form("signup"):
        name = st.text_input("Company name" if kind == "company" else "Your name",
                             help="Your teammates will see this." if kind == "company" else None)
        email = st.text_input("Work email" if kind == "company" else "Email", autocomplete="username")
        password = st.text_input("Password", type="password", autocomplete="new-password",
                                 help=f"At least {accounts.MIN_PASSWORD} characters.")
        again = st.text_input("Repeat password", type="password", autocomplete="new-password")
        agree = st.checkbox("I will only test chatbots I own or have written permission to test, and I won't use "
                            "the service to create harmful content.")
        submitted = st.form_submit_button("Create account", type="primary", icon=":material/person_add:")

    if submitted:
        if password != again:
            st.error("The passwords don't match.")
        elif not agree:
            st.error("Please accept the responsible-use terms.")
        else:
            try:
                with closing(data.connect()) as conn:
                    accounts.sign_up(conn, kind, name, email, password,
                                     int(cfg.product.get("max_signups_per_hour", 30)))
                    session.sign_in(conn, accounts.authenticate(conn, email, password))
                st.session_state.pop("signed_out", None)
                st.session_state.welcome = ("Your account is ready. Connect your first chatbot below, then run "
                                            "a test from Run a test." + (" You can add teammates on the Team page."
                                                                         if kind == "company" else ""))
                st.rerun()
            except accounts.AuthError as e:
                st.error(str(e))
    st.page_link("app_pages/login.py", label="Already have an account? Sign in", icon=":material/login:")
