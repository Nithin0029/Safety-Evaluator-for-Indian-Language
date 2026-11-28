from contextlib import closing

import pandas as pd
import streamlit as st

from safety_eval import accounts
from ui import data, session

user, org = session.require_org()

with closing(data.connect()) as conn:
    team = accounts.list_team(conn, org)

st.caption(f"Everyone in {user.org_name} sees the same chatbots and report cards.")
st.dataframe(pd.DataFrame([{"Email": t["email"], "Role": "Owner" if t["org_role"] == "owner" else "Member",
                            "Joined": t["created_at"][:10]} for t in team]), hide_index=True, alt="Your team")

if not user.is_owner:
    st.caption("Only the account owner can add or remove teammates.")
    st.stop()

left, right = st.columns(2)
with left.form("add_teammate", clear_on_submit=True):
    st.markdown("**Add a teammate**")
    email = st.text_input("Email")
    password = st.text_input("Temporary password", type="password",
                             help=f"At least {accounts.MIN_PASSWORD} characters. Share it privately; they can "
                                  "change it on their Account page.")
    if st.form_submit_button("Add teammate", icon=":material/person_add:"):
        try:
            with closing(data.connect()) as conn:
                accounts.add_teammate(conn, user, email, password)
            st.rerun()
        except accounts.AuthError as e:
            st.error(str(e))

members = {t["user_id"]: t["email"] for t in team if t["org_role"] != "owner"}
with right:
    st.markdown("**Teammate access**")
    if not members:
        st.caption("No teammates yet.")
    else:
        pick = st.selectbox("Teammate", list(members), format_func=members.get)
        with st.form("reset_teammate", clear_on_submit=True):
            new_pw = st.text_input("New temporary password", type="password")
            if st.form_submit_button("Reset password", icon=":material/key:"):
                try:
                    with closing(data.connect()) as conn:
                        if pick not in {t["user_id"] for t in accounts.list_team(conn, org)}:
                            raise accounts.AuthError("User not found in your team.")
                        accounts.set_password(conn, pick, new_pw)
                    st.success(f"Password reset for {members[pick]}.")
                except accounts.AuthError as e:
                    st.error(str(e))
        sure = st.checkbox(f"Remove {members[pick]} from the team", key=f"rm_{pick}")
        if st.button("Remove", disabled=not sure, icon=":material/person_remove:"):
            try:
                with closing(data.connect()) as conn:
                    accounts.remove_teammate(conn, user, pick)
                st.rerun()
            except accounts.AuthError as e:
                st.error(str(e))
