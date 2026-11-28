from contextlib import closing

import streamlit as st

from safety_eval import accounts
from ui import brand, data, session

with closing(data.connect()) as conn:
    has_users = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None

with brand.landing("Sign in" if has_users else "Set up the service"):
    if not has_users:
        st.caption("No accounts yet. Create the service provider's administrator account first. On a server, set "
                   "ADMIN_EMAIL and ADMIN_PASSWORD instead.")
        with st.form("first_admin"):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password", help="At least 10 characters.")
            again = st.text_input("Repeat password", type="password")
            if st.form_submit_button("Create administrator", type="primary"):
                if password != again:
                    st.error("The passwords don't match.")
                else:
                    try:
                        with closing(data.connect()) as conn:
                            accounts.create_user(conn, email, password, role="admin")
                            session.sign_in(conn, accounts.authenticate(conn, email, password))
                        st.rerun()
                    except accounts.AuthError as e:
                        st.error(str(e))
    else:
        st.caption("Welcome back. Sign in to test your chatbots.")
        with st.form("login"):
            email = st.text_input("Email", autocomplete="username")
            password = st.text_input("Password", type="password", autocomplete="current-password")
            if st.form_submit_button("Sign in", type="primary", icon=":material/login:"):
                try:
                    with closing(data.connect()) as conn:
                        session.sign_in(conn, accounts.authenticate(conn, email, password))
                    st.session_state.pop("signed_out", None)
                    st.rerun()
                except accounts.AuthError as e:
                    st.error(str(e))
        if data.config().product.get("allow_signup", True):
            st.page_link("app_pages/signup.py", label="New here? Create an account", icon=":material/person_add:")
        st.caption("Forgot your password? Your account owner or the service provider can reset it.")
