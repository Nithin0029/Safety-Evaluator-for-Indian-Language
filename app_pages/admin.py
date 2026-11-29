from contextlib import closing

import pandas as pd
import streamlit as st

from safety_eval import accounts, backup
from ui import data, session

user = session.user()
if user is None or not user.is_admin:
    st.error("Only the service provider can open this page.")
    st.stop()

with closing(data.connect()) as conn:
    orgs = accounts.list_orgs(conn)
    users = accounts.list_users(conn)

st.caption("Customers sign themselves up on the Create account page. Companies add their own teammates. "
           "Here you can see every account, switch one off, or help someone who is locked out.")

with st.container(horizontal=True):
    st.metric("Customers", len(orgs), border=True)
    st.metric("Companies", sum(o["kind"] != "individual" for o in orgs), border=True)
    st.metric("Individuals", sum(o["kind"] == "individual" for o in orgs), border=True)
    st.metric("Disabled", sum(not o["active"] for o in orgs), border=True)
    st.metric("Test runs", sum(o["runs"] for o in orgs), border=True)

st.subheader("Accounts")
if orgs:
    st.dataframe(pd.DataFrame([{
        "Customer": o["name"].removeprefix("Personal: "),
        "Type": "Individual" if o["kind"] == "individual" else "Company",
        "Owner": o["owner"] or "-", "Users": o["users"], "Chatbots": o["chatbots"], "Runs": o["runs"],
        "Status": "Active" if o["active"] else "Disabled", "Since": o["created_at"][:10]} for o in orgs]),
        hide_index=True, alt="Customer accounts")
else:
    st.caption("No customers yet.")

if orgs:
    names = {o["org_id"]: accounts.org_label(o) for o in orgs}
    active = {o["org_id"]: bool(o["active"]) for o in orgs}
    c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
    pick_org = c1.selectbox("Customer", list(names), format_func=names.get, key="admin_org")
    if active[pick_org]:
        if c2.button("Disable account", icon=":material/block:", width="stretch",
                     help="Signs everyone in this account out and stops new sign-ins and runs. Data is kept."):
            with closing(data.connect()) as conn:
                accounts.set_org_active(conn, pick_org, False)
            st.rerun()
    elif c2.button("Enable account", icon=":material/check_circle:", width="stretch"):
        with closing(data.connect()) as conn:
            accounts.set_org_active(conn, pick_org, True)
        st.rerun()

st.subheader("Users")
if users:
    st.dataframe(pd.DataFrame([{
        "Email": u["email"],
        "Role": "Service provider" if u["role"] == "admin" else ("Owner" if u["org_role"] == "owner" else "Member"),
        "Customer": (u["company"] or "-").removeprefix("Personal: "),
        "Locked": "yes" if u["locked_until"] else ""} for u in users]), hide_index=True, alt="User accounts")

with st.expander("Create an account for someone", icon=":material/person_add:"):
    with st.form("new_customer", clear_on_submit=True):
        kind = st.segmented_control("Type", ["company", "individual"], default="company",
                                    format_func=lambda k: k.title())
        name = st.text_input("Company name or person's name")
        email = st.text_input("Email")
        password = st.text_input("Temporary password", type="password",
                                 help=f"At least {accounts.MIN_PASSWORD} characters. Share it privately; they "
                                      "can change it on their Account page.")
        if st.form_submit_button("Create account", icon=":material/add_business:"):
            try:
                with closing(data.connect()) as conn:
                    accounts.sign_up(conn, kind or "company", name, email, password, max_per_hour=10 ** 6)
                st.rerun()
            except accounts.AuthError as e:
                st.error(str(e))
    with st.form("new_admin", clear_on_submit=True):
        st.caption("Another service-provider administrator (sees all customers and the research pages).")
        email = st.text_input("Email", key="admin_email")
        password = st.text_input("Temporary password", type="password", key="admin_pw")
        if st.form_submit_button("Create administrator", icon=":material/shield_person:"):
            try:
                with closing(data.connect()) as conn:
                    accounts.create_user(conn, email, password, role="admin")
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

st.subheader("Backups")
db_path = data.config().path("database")
copies = backup.list_backups(db_path)
age = backup.latest_age_hours(db_path)
st.caption(f"{len(copies)} {'copy' if len(copies) == 1 else 'copies'} in {backup.backup_dir(db_path)}" +
           (f" · newest {age:.1f} hours old" if age is not None else " · none yet") +
           ". A copy is made automatically every day. Copies hold password hashes and encrypted keys: "
           "store downloads somewhere safe.")
c1, c2 = st.columns(2)
if c1.button("Make a backup now", icon=":material/backup:", width="stretch"):
    made = backup.make_backup(db_path, int(data.config().product.get("backup_keep", 14)))
    st.toast(f"Saved {made.name}")
    st.rerun()
if copies:
    newest = copies[0]
    c2.download_button("Download the newest copy", newest.read_bytes, file_name=newest.name,
                       mime="application/octet-stream", icon=":material/download:", width="stretch")

