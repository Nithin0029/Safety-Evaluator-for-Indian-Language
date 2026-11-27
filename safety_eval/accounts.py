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

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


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


def create_org(conn: sqlite3.Connection, name: str) -> int:
    name = name.strip()
    if not name:
        raise AuthError("Company name is required.")
    try:
        cur = conn.execute("INSERT INTO orgs (name) VALUES (?)", (name,))
    except sqlite3.IntegrityError:
        raise AuthError(f"A company called '{name}' already exists.") from None
    conn.commit()
    return cur.lastrowid


def list_orgs(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT o.org_id, o.name, o.created_at, (SELECT COUNT(*) FROM users u WHERE u.org_id = o.org_id) AS users, "
        "(SELECT COUNT(*) FROM chatbots c WHERE c.org_id = o.org_id) AS chatbots FROM orgs o ORDER BY o.name")]


def create_user(conn: sqlite3.Connection, email: str, password: str, role: str = "member",
                org_id: int | None = None) -> int:
    email = email.strip().lower()
    if not EMAIL.match(email):
        raise AuthError("Enter a valid email address.")
    if role not in ("admin", "member"):
        raise AuthError("Role must be admin or member.")
    if role == "member" and org_id is None:
        raise AuthError("A member must belong to a company.")
    check_password_rules(password)
    try:
        cur = conn.execute("INSERT INTO users (email, password_hash, role, org_id) VALUES (?,?,?,?)",
                           (email, hash_password(password), role, org_id))
    except sqlite3.IntegrityError:
        raise AuthError("That email is already registered.") from None
    conn.commit()
    return cur.lastrowid


def set_password(conn: sqlite3.Connection, user_id: int, password: str) -> None:
    check_password_rules(password)
    conn.execute("UPDATE users SET password_hash = ?, failed_logins = 0, locked_until = NULL WHERE user_id = ?",
                 (hash_password(password), user_id))
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.commit()


def delete_user(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("UPDATE chatbots SET permission_by = NULL WHERE permission_by = ?", (user_id,))
    conn.execute("UPDATE jobs SET created_by = NULL WHERE created_by = ?", (user_id,))
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
    conn.commit()


def list_users(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT u.user_id, u.email, u.role, o.name AS company, u.locked_until, u.created_at FROM users u "
        "LEFT JOIN orgs o ON o.org_id = u.org_id ORDER BY o.name, u.email")]


def get_user(conn: sqlite3.Connection, user_id: int) -> User | None:
    r = conn.execute("SELECT u.user_id, u.email, u.role, u.org_id, o.name AS org_name FROM users u "
                     "LEFT JOIN orgs o ON o.org_id = u.org_id WHERE u.user_id = ?", (user_id,)).fetchone()
    return User(r["user_id"], r["email"], r["role"], r["org_id"], r["org_name"]) if r else None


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
    return get_user(conn, r["user_id"])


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
    return get_user(conn, r["user_id"])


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
