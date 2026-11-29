"""Who is signed in, which company they act for, and the shared background job runner."""
from __future__ import annotations

import os
import sys
from contextlib import closing

import streamlit as st

from safety_eval import accounts, backup, jobs
from safety_eval.accounts import User
from safety_eval.config import PROJECT_ROOT
from ui import data


@st.cache_resource
def runner() -> jobs.JobRunner:
    cfg = data.config()
    return jobs.JobRunner(cfg, cfg.path("database"), int(cfg.product.get("max_parallel_jobs", 2)))


@st.cache_resource
def backups() -> backup.BackupScheduler:
    cfg = data.config()
    return backup.BackupScheduler(cfg.path("database"), float(cfg.product.get("backup_every_hours", 24)),
                                  int(cfg.product.get("backup_keep", 14)))


@st.cache_resource
def bootstrap() -> str:
    """Creates the administrator from ADMIN_EMAIL / ADMIN_PASSWORD. Returns the problem, if any, instead of
    stopping the whole site over a bad setting."""
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
    try:
        with closing(data.connect()) as conn:
            accounts.ensure_admin(conn, os.environ.get("ADMIN_EMAIL", ""), os.environ.get("ADMIN_PASSWORD", ""))
    except accounts.AuthError as e:
        sys.stderr.write(f"ADMIN_EMAIL / ADMIN_PASSWORD not used: {e}\n")
        return str(e)
    return ""


def data_dir():
    return data.config().path("database").parent


COOKIE = "sle_session"

_COOKIE_WRITER = st.components.v2.component(
    "session_cookie",
    html="<span></span>",
    js="""
export default function (component) {
  const { data } = component
  if (!data || !data.name) return
  const secure = window.location.protocol === "https:" ? "; Secure" : ""
  if (data.token) {
    document.cookie = `${data.name}=${data.token}; Path=/; Max-Age=${data.maxAge}; SameSite=Strict${secure}`
  } else {
    document.cookie = `${data.name}=; Path=/; Max-Age=0; SameSite=Strict${secure}`
  }
}
""",
)


def _cookie_token() -> str:
    try:
        value = st.context.cookies.get(COOKIE)
    except (KeyError, AttributeError, TypeError):
        return ""
    return value if isinstance(value, str) else ""


def session_hours() -> float:
    return float(data.config().product.get("session_hours", 12))


def user() -> User | None:
    uid = st.session_state.get("user_id")
    with closing(data.connect()) as conn:
        if uid is not None:
            found = accounts.get_user(conn, uid)
            if found is None or not (found.is_admin or found.org_active):
                st.session_state.pop("user_id", None)
                st.session_state.cookie_action = "clear"
                return None
            return found
        if st.session_state.get("signed_out"):
            return None
        token = _cookie_token()
        found = accounts.user_for_session(conn, token)
    if found:
        st.session_state.user_id = found.user_id
        st.session_state.token = token
    return found


def sign_in(conn, found: User) -> None:
    token = accounts.create_session(conn, found.user_id, session_hours())
    st.session_state.user_id = found.user_id
    st.session_state.token = token
    st.session_state.cookie_action = "set"


def sign_out() -> None:
    with closing(data.connect()) as conn:
        accounts.end_session(conn, st.session_state.get("token") or _cookie_token())
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.session_state.signed_out = True
    st.session_state.cookie_action = "clear"


def sync_cookie() -> None:
    """Writes or clears the sign-in cookie after a sign-in or sign-out (it can only be set from the browser)."""
    action = st.session_state.pop("cookie_action", None)
    if action == "set":
        _COOKIE_WRITER(data={"name": COOKIE, "token": st.session_state.token,
                             "maxAge": int(session_hours() * 3600)}, key="cookie_set")
    elif action == "clear":
        _COOKIE_WRITER(data={"name": COOKIE, "token": ""}, key="cookie_clear")


def org_id() -> int | None:
    """The company whose chatbots the page shows. Admins pick one in the sidebar."""
    u = user()
    if u is None:
        return None
    return st.session_state.get("acting_org") if u.is_admin else u.org_id


def require_org() -> tuple[User, int]:
    u = user()
    oid = org_id()
    if u is None:
        st.stop()
    if oid is None:
        st.info("Pick a company in the sidebar first." if u.is_admin else "Your account has no company yet. "
                "Ask your administrator.")
        st.stop()
    return u, oid
