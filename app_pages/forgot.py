from contextlib import closing

import streamlit as st

from safety_eval import accounts, mailer
from ui import brand, data, session

with brand.landing("Reset your password", sections=False):
    if not mailer.enabled():
        st.info("Email isn't set up on this server. Ask your account owner or the service provider to reset your "
                "password.")
        st.page_link("app_pages/login.py", label="Back to sign in", icon=":material/arrow_back:")
        st.stop()
    st.caption("Enter the email you sign in with. We'll send you a link to choose a new password.")
    with st.form("forgot", clear_on_submit=True):
        email = st.text_input("Email", autocomplete="username")
        if st.form_submit_button("Send reset link", type="primary", icon=":material/forward_to_inbox:"):
            with closing(data.connect()) as conn:
                found = accounts.user_for_email(conn, email) if email.strip() else None
                token = accounts.issue_token(conn, found["user_id"], "reset") if found else None
            try:
                if token:
                    mailer.reset_password(found["email"], token, session.data_dir())
                st.success("If an account uses that email, a reset link is on its way. It works for one hour.")
            except mailer.MailError as e:
                st.error(str(e))
    st.page_link("app_pages/login.py", label="Back to sign in", icon=":material/arrow_back:")
