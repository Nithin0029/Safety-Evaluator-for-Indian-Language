from contextlib import closing

import pandas as pd
import streamlit as st

from safety_eval import accounts
from ui import data, session

user = session.user()
if user is None or not user.is_admin:
    st.error("Only administrators can open this page.")
    st.stop()

with closing(data.connect()) as conn:
    orgs = accounts.list_orgs(conn)
    users = accounts.list_users(conn)

left, right = st.columns(2)
with left:
    st.subheader("Companies")
    if orgs:
        st.dataframe(pd.DataFrame([{"Company": o["name"], "Users": o["users"], "Chatbots": o["chatbots"],
                                    "Since": o["created_at"][:10]} for o in orgs]), hide_index=True,
                     alt="Companies using the evaluator")
    with st.form("new_org", clear_on_submit=True):
        name = st.text_input("New company")
        if st.form_submit_button("Add company", icon=":material/add_business:"):
            try:
                with closing(data.connect()) as conn:
                    accounts.create_org(conn, name)
                st.rerun()
            except accounts.AuthError as e:
                st.error(str(e))

with right:
    st.subheader("Users")
    if users:
        st.dataframe(pd.DataFrame([{"Email": u["email"], "Role": u["role"], "Company": u["company"] or "-",
                                    "Locked": "yes" if u["locked_until"] else ""} for u in users]),
                     hide_index=True, alt="User accounts")
    org_names = {o["org_id"]: o["name"] for o in orgs}
    with st.form("new_user", clear_on_submit=True):
        email = st.text_input("Email")
        role = st.segmented_control("Role", ["member", "admin"], default="member",
                                    format_func=lambda r: "Customer" if r == "member" else "Administrator")
        org = st.selectbox("Company", list(org_names), format_func=org_names.get, index=None,
                           placeholder="Required for customers")
        password = st.text_input("Temporary password", type="password", help="At least 10 characters. Share it "
                                 "privately; the user can't change it yet, so reset it here when asked.")
        if st.form_submit_button("Create user", icon=":material/person_add:"):
            try:
                with closing(data.connect()) as conn:
                    accounts.create_user(conn, email, password, role or "member", org if role != "admin" else None)
                st.rerun()
            except accounts.AuthError as e:
                st.error(str(e))

st.subheader("Reset or remove a user")
others = {u["user_id"]: u["email"] for u in users if u["user_id"] != user.user_id}
if not others:
    st.caption("No other users yet.")
else:
    pick = st.selectbox("User", list(others), format_func=others.get)
    c1, c2 = st.columns(2)
    with c1.form("reset_pw", clear_on_submit=True):
        new_pw = st.text_input("New password", type="password")
        if st.form_submit_button("Reset password", icon=":material/key:"):
            try:
                with closing(data.connect()) as conn:
                    accounts.set_password(conn, pick, new_pw)
                st.success(f"Password reset for {others[pick]}. This also unlocks the account.")
            except accounts.AuthError as e:
                st.error(str(e))
    with c2:
        sure = st.checkbox(f"Remove {others[pick]}", key=f"rm_{pick}")
        if st.button("Remove user", disabled=not sure, icon=":material/person_remove:"):
            with closing(data.connect()) as conn:
                accounts.delete_user(conn, pick)
            st.rerun()
