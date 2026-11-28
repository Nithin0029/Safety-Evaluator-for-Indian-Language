from contextlib import closing

import streamlit as st

from safety_eval import accounts
from ui import data, session

user = session.user()
if user is None:
    st.stop()

kind = "Service provider (administrator)" if user.is_admin else \
    ("Individual" if user.is_individual else f"Company: {user.org_name}")
role = "" if user.is_admin or user.is_individual else (" · owner" if user.is_owner else " · member")
st.markdown(f"**{user.display_name or user.email}**  \n{user.email}  \n{kind}{role}")

left, _ = st.columns([1, 1])
with left.form("change_password", clear_on_submit=True):
    st.markdown("**Change password**")
    current = st.text_input("Current password", type="password", autocomplete="current-password")
    new = st.text_input("New password", type="password", autocomplete="new-password",
                        help=f"At least {accounts.MIN_PASSWORD} characters.")
    again = st.text_input("Repeat new password", type="password", autocomplete="new-password")
    if st.form_submit_button("Change password", icon=":material/key:"):
        if new != again:
            st.error("The new passwords don't match.")
        else:
            try:
                with closing(data.connect()) as conn:
                    accounts.change_password(conn, user.user_id, current, new)
                    session.sign_in(conn, accounts.get_user(conn, user.user_id))
                session.sync_cookie()
                st.success("Password changed. Other devices are signed out.")
            except accounts.AuthError as e:
                st.error(str(e))
