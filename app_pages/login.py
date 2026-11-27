from contextlib import closing

import streamlit as st

from safety_eval import accounts
from ui import data, session

with closing(data.connect()) as conn:
    has_users = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None

left, _ = st.columns([1, 1])
with left:
    if not has_users:
        st.caption("No accounts yet. Create the first administrator. On a server, set ADMIN_EMAIL and "
                   "ADMIN_PASSWORD instead.")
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
        st.caption("Sign in to test your chatbots. Accounts are created by your administrator.")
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
