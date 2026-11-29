import os
from contextlib import closing

import streamlit as st

from safety_eval import accounts
from ui import brand, data, session

with closing(data.connect()) as conn:
    has_admin = conn.execute("SELECT 1 FROM users WHERE role = 'admin' LIMIT 1").fetchone() is not None

with brand.admin_shell("Sign in" if has_admin else "Create the administrator"):
    if not has_admin:
        st.caption("No administrator yet. The first account made here runs the service: it sees every customer and "
                   "the research pages. On a server, set ADMIN_EMAIL and ADMIN_PASSWORD instead.")
        if os.environ.get("ADMIN_EMAIL"):
            problem = session.bootstrap()
            st.warning("The administrator could not be created from ADMIN_EMAIL / ADMIN_PASSWORD on this server"
                       + (f": {problem}" if problem else ".") + " Fix them in the server's environment settings, "
                       "then restart the app.", icon=":material/warning:")
            st.stop()
        with st.form("first_admin"):
            email = st.text_input("Email", autocomplete="username")
            password = st.text_input("Password", type="password", autocomplete="new-password",
                                     help=f"At least {accounts.MIN_PASSWORD} characters.")
            again = st.text_input("Repeat password", type="password", autocomplete="new-password")
            if st.form_submit_button("Create administrator", type="primary", icon=":material/shield_person:"):
                if password != again:
                    st.error("The passwords don't match.")
                else:
                    try:
                        with closing(data.connect()) as conn:
                            if conn.execute("SELECT 1 FROM users WHERE role = 'admin'").fetchone():
                                raise accounts.AuthError("An administrator already exists. Sign in instead.")
                            accounts.create_user(conn, email, password, role="admin")
                            session.sign_in(conn, accounts.authenticate(conn, email, password))
                        st.session_state.pop("signed_out", None)
                        st.rerun()
                    except accounts.AuthError as e:
                        st.error(str(e))
        st.stop()

    with st.form("admin_login"):
        email = st.text_input("Email", autocomplete="username")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        if st.form_submit_button("Sign in", type="primary", icon=":material/login:"):
            try:
                with closing(data.connect()) as conn:
                    found = accounts.authenticate(conn, email, password)
                    if not found.is_admin:
                        raise accounts.AuthError("This sign-in is for the service provider. Customers sign in on "
                                                 "the main page.")
                    session.sign_in(conn, found)
                st.session_state.pop("signed_out", None)
                st.rerun()
            except accounts.AuthError as e:
                st.error(str(e))
    st.caption("Locked out? Another administrator can reset your password on the Customers page.")
