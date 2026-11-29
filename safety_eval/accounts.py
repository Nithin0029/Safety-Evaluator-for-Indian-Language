"""Company workspaces and email + password accounts."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

MAX_FAILED = 5
LOCK_MINUTES = 10
MIN_PASSWORD = 10
_N, _R, _P = 2 ** 14, 8, 1
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(RuntimeError):
    pass


@dataclass(frozen=True)
class User:
    user_id: int
    email: str
    role: str
    org_id: int | None
    org_name: str | None
    org_kind: str | None = None
    org_role: str = "member"
    org_active: bool = True
    display_name: str | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def is_owner(self) -> bool:
        return self.org_role == "owner"

    @property
    def is_individual(self) -> bool:
        return self.org_kind == "individual"

    @property
    def workspace(self) -> str | None:
        return "Personal workspace" if self.is_individual else self.org_name


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt${}${}${}${}${}".format(_N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(digest).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        expected = base64.b64decode(digest)
        got = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


def check_password_rules(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise AuthError(f"Password must be at least {MIN_PASSWORD} characters.")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _insert_org(conn: sqlite3.Connection, name: str, kind: str = "company") -> int:
    name = name.strip()
    if not name:
        raise AuthError("Company name is required.")
    if kind not in ("company", "individual"):
        raise AuthError("Account type must be company or individual.")
    try:
        return conn.execute("INSERT INTO orgs (name, kind) VALUES (?, ?)", (name, kind)).lastrowid
    except sqlite3.IntegrityError:
        raise AuthError(f"A company called '{name}' already exists.") from None


def create_org(conn: sqlite3.Connection, name: str, kind: str = "company") -> int:
    org_id = _insert_org(conn, name, kind)
    conn.commit()
    return org_id


def list_orgs(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT o.org_id, o.name, o.kind, o.active, o.created_at, "
        "(SELECT COUNT(*) FROM users u WHERE u.org_id = o.org_id) AS users, "
        "(SELECT email FROM users u WHERE u.org_id = o.org_id AND u.org_role = 'owner' ORDER BY u.user_id LIMIT 1) "
        "AS owner, (SELECT COUNT(*) FROM chatbots c WHERE c.org_id = o.org_id) AS chatbots, "
        "(SELECT COUNT(*) FROM jobs j WHERE j.org_id = o.org_id) AS runs FROM orgs o ORDER BY o.name")]


def org_label(org: dict) -> str:
    """How a customer is shown in lists: company name, or the person's email for an individual."""
    if org.get("kind") == "individual":
        return f"{org['name'].removeprefix('Personal: ')} (individual)"
    return org["name"]


def _insert_user(conn: sqlite3.Connection, email: str, password: str, role: str, org_id: int | None,
                 org_role: str = "member", display_name: str | None = None) -> int:
    email = email.strip().lower()
    if not EMAIL.match(email):
        raise AuthError("Enter a valid email address.")
    if role not in ("admin", "member"):
        raise AuthError("Role must be admin or member.")
    if role == "member" and org_id is None:
        raise AuthError("A member must belong to a company.")
    check_password_rules(password)
    try:
        return conn.execute("INSERT INTO users (email, password_hash, role, org_id, org_role, display_name) "
                            "VALUES (?,?,?,?,?,?)", (email, hash_password(password), role, org_id, org_role,
                                                     (display_name or "").strip() or None)).lastrowid
    except sqlite3.IntegrityError:
        raise AuthError("That email is already registered.") from None


def create_user(conn: sqlite3.Connection, email: str, password: str, role: str = "member",
                org_id: int | None = None, org_role: str = "member") -> int:
    user_id = _insert_user(conn, email, password, role, org_id, org_role)
    conn.commit()
    return user_id


def sign_up(conn: sqlite3.Connection, kind: str, name: str, email: str, password: str,
            max_per_hour: int = 30, verified: bool = True) -> int:
    """Self-service account: a company workspace with its owner, or a personal workspace for an individual."""
    recent = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'member' AND org_role = 'owner' "
                          "AND created_at >= datetime('now', '-1 hour')").fetchone()[0]
    if recent >= max_per_hour:
        raise AuthError("Too many new accounts right now. Please try again in an hour.")
    if kind == "individual":
        if not name.strip():
            raise AuthError("Enter your name.")
        org_name = f"Personal: {email.strip().lower()}"
    elif kind == "company":
        org_name = name
    else:
        raise AuthError("Choose Company or Individual.")
    try:
        org_id = _insert_org(conn, org_name, kind)
        user_id = _insert_user(conn, email, password, "member", org_id, "owner",
                               display_name=name if kind == "individual" else None)
        conn.execute("UPDATE users SET email_verified = ? WHERE user_id = ?", (1 if verified else 0, user_id))
    except AuthError:
        conn.rollback()
        raise
    conn.commit()
    return user_id


def add_teammate(conn: sqlite3.Connection, owner: "User", email: str, password: str) -> int:
    if not owner.is_owner or owner.org_id is None:
        raise AuthError("Only the account owner can add teammates.")
    if owner.is_individual:
        raise AuthError("Personal workspaces have one user. Create a company account to work as a team.")
    return create_user(conn, email, password, "member", owner.org_id, "member")


def list_team(conn: sqlite3.Connection, org_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT user_id, email, org_role, created_at FROM users WHERE org_id = ? ORDER BY org_role DESC, email",
        (org_id,))]


def remove_teammate(conn: sqlite3.Connection, owner: "User", user_id: int) -> None:
    if not owner.is_owner:
        raise AuthError("Only the account owner can remove teammates.")
    r = conn.execute("SELECT org_id, org_role FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if r is None or r["org_id"] != owner.org_id:
        raise AuthError("User not found in your team.")
    if user_id == owner.user_id or r["org_role"] == "owner":
        raise AuthError("The owner can't be removed.")
    delete_user(conn, user_id)


def change_password(conn: sqlite3.Connection, user_id: int, current: str, new: str) -> None:
    r = conn.execute("SELECT password_hash FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if r is None or not verify_password(current, r["password_hash"]):
        raise AuthError("Your current password is not correct.")
    if current == new:
        raise AuthError("Choose a password different from the current one.")
    set_password(conn, user_id, new)


def set_org_active(conn: sqlite3.Connection, org_id: int, active: bool) -> None:
    conn.execute("UPDATE orgs SET active = ? WHERE org_id = ?", (1 if active else 0, org_id))
    if not active:
        conn.execute("DELETE FROM sessions WHERE user_id IN (SELECT user_id FROM users WHERE org_id = ?)", (org_id,))
    conn.commit()


def set_password(conn: sqlite3.Connection, user_id: int, password: str) -> None:
    check_password_rules(password)
    conn.execute("UPDATE users SET password_hash = ?, failed_logins = 0, locked_until = NULL WHERE user_id = ?",
                 (hash_password(password), user_id))
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.commit()


def delete_user(conn: sqlite3.Connection, user_id: int) -> None:
    """Removes a user. If they owned a company, its longest-standing teammate becomes the owner."""
    r = conn.execute("SELECT org_id, org_role FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if r and r["org_role"] == "owner" and r["org_id"] is not None:
        heir = conn.execute("SELECT user_id FROM users WHERE org_id = ? AND user_id != ? ORDER BY user_id LIMIT 1",
                            (r["org_id"], user_id)).fetchone()
        if heir:
            conn.execute("UPDATE users SET org_role = 'owner' WHERE user_id = ?", (heir["user_id"],))
    conn.execute("UPDATE chatbots SET permission_by = NULL WHERE permission_by = ?", (user_id,))
    conn.execute("UPDATE jobs SET created_by = NULL WHERE created_by = ?", (user_id,))
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
    conn.commit()


def list_users(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT u.user_id, u.email, u.role, u.org_role, o.name AS company, o.kind, u.locked_until, u.created_at "
        "FROM users u LEFT JOIN orgs o ON o.org_id = u.org_id ORDER BY o.name, u.email")]


def get_user(conn: sqlite3.Connection, user_id: int) -> User | None:
    r = conn.execute("SELECT u.user_id, u.email, u.role, u.org_id, u.org_role, u.display_name, o.name AS org_name, "
                     "o.kind AS org_kind, o.active AS org_active FROM users u "
                     "LEFT JOIN orgs o ON o.org_id = u.org_id WHERE u.user_id = ?", (user_id,)).fetchone()
    if r is None:
        return None
    return User(r["user_id"], r["email"], r["role"], r["org_id"], r["org_name"], r["org_kind"], r["org_role"],
                r["org_active"] is None or bool(r["org_active"]), r["display_name"])


DISABLED = "This account is disabled. Contact the service provider."
UNVERIFIED = "Confirm your email address first. We sent you a link when you signed up."


def authenticate(conn: sqlite3.Connection, email: str, password: str) -> User:
    r = conn.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
    if r is None:
        verify_password(password, hash_password("timing-equaliser"))
        raise AuthError("Wrong email or password.")
    if r["locked_until"] and datetime.fromisoformat(r["locked_until"]) > _now():
        raise AuthError(f"Too many failed attempts. Try again after {LOCK_MINUTES} minutes.")
    if not verify_password(password, r["password_hash"]):
        failed = r["failed_logins"] + 1
        locked = (_now() + timedelta(minutes=LOCK_MINUTES)).isoformat() if failed >= MAX_FAILED else None
        conn.execute("UPDATE users SET failed_logins = ?, locked_until = ? WHERE user_id = ?",
                     (0 if locked else failed, locked, r["user_id"]))
        conn.commit()
        raise AuthError("Wrong email or password.")
    conn.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE user_id = ?", (r["user_id"],))
    conn.commit()
    found = get_user(conn, r["user_id"])
    if not found.org_active:
        raise AuthError(DISABLED)
    if not r["email_verified"]:
        raise AuthError(UNVERIFIED)
    return found


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(conn: sqlite3.Connection, user_id: int, hours: float = 12) -> str:
    """Returns a new sign-in token. Only its hash is stored."""
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (_now().isoformat(),))
    conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?,?,?)",
                 (_token_hash(token), user_id, (_now() + timedelta(hours=hours)).isoformat()))
    conn.commit()
    return token


def user_for_session(conn: sqlite3.Connection, token: str) -> User | None:
    if not token:
        return None
    r = conn.execute("SELECT user_id, expires_at FROM sessions WHERE token_hash = ?", (_token_hash(token),)).fetchone()
    if r is None or datetime.fromisoformat(r["expires_at"]) < _now():
        return None
    found = get_user(conn, r["user_id"])
    return found if found and found.org_active else None


def end_session(conn: sqlite3.Connection, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token or ""),))
    conn.commit()


def ensure_admin(conn: sqlite3.Connection, email: str, password: str) -> bool:
    """Creates the first admin from environment settings. Returns True if one was created."""
    if not email or not password:
        return False
    if conn.execute("SELECT 1 FROM users WHERE email = ?", (email.strip().lower(),)).fetchone():
        return False
    create_user(conn, email, password, role="admin")
    return True


TOKEN_HOURS = {"verify": 48, "reset": 1}
MAX_EMAILS_PER_HOUR = 3


def issue_token(conn: sqlite3.Connection, user_id: int, purpose: str) -> str | None:
    """A one-time link token for email confirmation or password reset. None if too many were sent recently."""
    recent = conn.execute("SELECT COUNT(*) FROM email_tokens WHERE user_id = ? AND purpose = ? "
                          "AND created_at >= datetime('now', '-1 hour')", (user_id, purpose)).fetchone()[0]
    if recent >= MAX_EMAILS_PER_HOUR:
        return None
    token = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO email_tokens (token_hash, user_id, purpose, expires_at) VALUES (?,?,?,?)",
                 (_token_hash(token), user_id, purpose,
                  (_now() + timedelta(hours=TOKEN_HOURS[purpose])).isoformat()))
    conn.commit()
    return token


def _use_token(conn: sqlite3.Connection, token: str, purpose: str) -> int:
    r = conn.execute("SELECT user_id, expires_at, used_at FROM email_tokens WHERE token_hash = ? AND purpose = ?",
                     (_token_hash(token or ""), purpose)).fetchone()
    if r is None or r["used_at"] or datetime.fromisoformat(r["expires_at"]) < _now():
        raise AuthError("This link has expired or was already used. Ask for a new one.")
    return r["user_id"]


def user_for_email(conn: sqlite3.Connection, email: str) -> sqlite3.Row | None:
    return conn.execute("SELECT user_id, email, email_verified FROM users WHERE email = ?",
                        (email.strip().lower(),)).fetchone()


def confirm_email(conn: sqlite3.Connection, token: str) -> User:
    user_id = _use_token(conn, token, "verify")
    conn.execute("UPDATE email_tokens SET used_at = datetime('now') WHERE token_hash = ?", (_token_hash(token),))
    conn.execute("UPDATE users SET email_verified = 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    return get_user(conn, user_id)


def reset_with_token(conn: sqlite3.Connection, token: str, new_password: str) -> None:
    user_id = _use_token(conn, token, "reset")
    set_password(conn, user_id, new_password)
    conn.execute("UPDATE email_tokens SET used_at = datetime('now') WHERE user_id = ? AND purpose = 'reset' "
                 "AND used_at IS NULL", (user_id,))
    conn.execute("UPDATE users SET email_verified = 1 WHERE user_id = ?", (user_id,))
    conn.commit()

