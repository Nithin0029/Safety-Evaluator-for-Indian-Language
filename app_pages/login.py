from contextlib import closing

import streamlit as st

from safety_eval import accounts, mailer
from ui import brand, data, session

verify_token = st.query_params.get("verify")
reset_token = st.query_params.get("reset")
if verify_token:
    try:
        with closing(data.connect()) as conn:
            accounts.confirm_email(conn, verify_token)
        st.session_state.login_note = ("success", "Email confirmed. Sign in to start testing.")
    except accounts.AuthError as e:
        st.session_state.login_note = ("error", str(e))
    st.query_params.clear()
    st.rerun()


def resend(email: str) -> None:
    with closing(data.connect()) as conn:
        found = accounts.user_for_email(conn, email)
        token = accounts.issue_token(conn, found["user_id"], "verify") if found and not found["email_verified"] else None
    if token:
        try:
            mailer.confirm_email(found["email"], token, session.data_dir())
        except mailer.MailError as e:
            st.session_state.login_note = ("error", str(e))
            return
    st.session_state.login_note = ("success", "If that account is waiting for confirmation, a new link is on its way.")


title = "Choose a new password" if reset_token else "Sign in"
with brand.landing(title):
    note = st.session_state.pop("login_note", None)
    if note:
        (st.success if note[0] == "success" else st.error)(note[1])

    if reset_token:
        with st.form("new_password"):
            new = st.text_input("New password", type="password", autocomplete="new-password",
                                help=f"At least {accounts.MIN_PASSWORD} characters.")
            again = st.text_input("Repeat new password", type="password", autocomplete="new-password")
            if st.form_submit_button("Save password", type="primary", icon=":material/key:"):
                if new != again:
                    st.error("The passwords don't match.")
                else:
                    try:
                        with closing(data.connect()) as conn:
                            accounts.reset_with_token(conn, reset_token, new)
                        st.session_state.login_note = ("success", "Password changed. Sign in with the new one.")
                        st.query_params.clear()
                        st.rerun()
                    except accounts.AuthError as e:
                        st.error(str(e))
        st.page_link("app_pages/login.py", label="Back to sign in", icon=":material/arrow_back:")
        st.stop()

    st.caption("Welcome back. Sign in to test your chatbots.")
    with st.form("login"):
        email = st.text_input("Email", autocomplete="username")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        if st.form_submit_button("Sign in", type="primary", icon=":material/login:"):
            try:
                with closing(data.connect()) as conn:
                    found = accounts.authenticate(conn, email, password)
                    if found.is_admin:
                        raise accounts.AuthError("Administrators sign in with the Admin button at the top.")
                    session.sign_in(conn, found)
                st.session_state.pop("signed_out", None)
                st.rerun()
            except accounts.AuthError as e:
                st.error(str(e))
                if str(e) == accounts.UNVERIFIED and mailer.enabled():
                    st.session_state.unverified_email = email
    if st.session_state.get("unverified_email"):
        st.button("Send the confirmation link again", icon=":material/forward_to_inbox:", on_click=resend,
                  args=(st.session_state.pop("unverified_email"),))
    with st.container(horizontal=True, gap="medium"):
        if data.config().product.get("allow_signup", True):
            st.page_link("app_pages/signup.py", label="Create an account", icon=":material/person_add:")
        if mailer.enabled():
            st.page_link("app_pages/forgot.py", label="Forgot password?", icon=":material/lock_reset:")
    if not mailer.enabled():
        st.caption("Forgot your password? Your account owner or the service provider can reset it.")
