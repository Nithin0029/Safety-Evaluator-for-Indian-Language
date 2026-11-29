from contextlib import closing

import streamlit as st

from safety_eval import accounts, mailer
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
            verify = mailer.enabled() and cfg.product.get("require_email_verification", True)
            try:
                with closing(data.connect()) as conn:
                    user_id = accounts.sign_up(conn, kind, name, email, password,
                                               int(cfg.product.get("max_signups_per_hour", 30)), verified=not verify)
                    if verify:
                        token = accounts.issue_token(conn, user_id, "verify")
                    else:
                        session.sign_in(conn, accounts.authenticate(conn, email, password))
                if verify:
                    try:
                        mailer.confirm_email(email.strip().lower(), token, session.data_dir())
                        st.session_state.login_note = (
                            "success", f"Account created. We sent a confirmation link to {email.strip().lower()}. "
                                       "Open it, then sign in.")
                    except mailer.MailError as e:
                        st.session_state.login_note = ("error", f"Account created, but {e} Use 'Send the "
                                                                "confirmation link again' after signing in.")
                    st.switch_page("app_pages/login.py")
                st.session_state.pop("signed_out", None)
                st.session_state.welcome = ("Your account is ready. Connect your first chatbot below, then run "
                                            "a test from Run a test." + (" You can add teammates on the Team page."
                                                                         if kind == "company" else ""))
                st.rerun()
            except accounts.AuthError as e:
                st.error(str(e))
    st.page_link("app_pages/login.py", label="Already have an account? Sign in", icon=":material/login:")
