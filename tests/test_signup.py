import sqlite3

import pytest

from safety_eval import accounts, chatbots, db, jobs
from safety_eval.accounts import AuthError
from safety_eval.jobs import JobError


def test_company_sign_up_makes_owner(conn):
    uid = accounts.sign_up(conn, "company", "Sahaj Bank", "Owner@Bank.test", "a-long-password")
    u = accounts.authenticate(conn, "owner@bank.test", "a-long-password")
    assert u.user_id == uid and u.is_owner and not u.is_individual and not u.is_admin
    assert u.org_name == "Sahaj Bank" and u.workspace == "Sahaj Bank"


def test_individual_sign_up_gets_personal_workspace(conn):
    accounts.sign_up(conn, "individual", "Asha Rao", "asha@mail.test", "a-long-password")
    u = accounts.authenticate(conn, "asha@mail.test", "a-long-password")
    assert u.is_individual and u.is_owner and u.display_name == "Asha Rao"
    assert u.org_name == "Personal: asha@mail.test" and u.workspace == "Personal workspace"
    with pytest.raises(AuthError, match="Enter your name"):
        accounts.sign_up(conn, "individual", " ", "other@mail.test", "a-long-password")
    with pytest.raises(AuthError):
        accounts.sign_up(conn, "reseller", "X", "x@mail.test", "a-long-password")


def test_failed_sign_up_leaves_no_company(conn):
    accounts.sign_up(conn, "company", "Sahaj Bank", "a@bank.test", "a-long-password")
    with pytest.raises(AuthError, match="already registered"):
        accounts.sign_up(conn, "company", "Desh Telecom", "a@bank.test", "a-long-password")
    with pytest.raises(AuthError, match="at least"):
        accounts.sign_up(conn, "company", "Desh Telecom", "d@telecom.test", "short")
    assert [o["name"] for o in accounts.list_orgs(conn)] == ["Sahaj Bank"]
    accounts.sign_up(conn, "company", "Desh Telecom", "d@telecom.test", "a-long-password")


def test_sign_up_hourly_cap(conn):
    for i in range(3):
        accounts.sign_up(conn, "individual", f"P{i}", f"p{i}@mail.test", "a-long-password", max_per_hour=3)
    with pytest.raises(AuthError, match="Too many new accounts"):
        accounts.sign_up(conn, "individual", "P3", "p3@mail.test", "a-long-password", max_per_hour=3)


def test_team(conn):
    accounts.sign_up(conn, "company", "Sahaj Bank", "owner@bank.test", "a-long-password")
    owner = accounts.authenticate(conn, "owner@bank.test", "a-long-password")
    mate_id = accounts.add_teammate(conn, owner, "mate@bank.test", "mate-password")
    mate = accounts.authenticate(conn, "mate@bank.test", "mate-password")
    assert mate.org_id == owner.org_id and not mate.is_owner
    assert [t["email"] for t in accounts.list_team(conn, owner.org_id)] == ["owner@bank.test", "mate@bank.test"]

    with pytest.raises(AuthError, match="Only the account owner"):
        accounts.add_teammate(conn, mate, "x@bank.test", "a-long-password")
    with pytest.raises(AuthError, match="Only the account owner"):
        accounts.remove_teammate(conn, mate, owner.user_id)
    with pytest.raises(AuthError, match="owner can't be removed"):
        accounts.remove_teammate(conn, owner, owner.user_id)

    accounts.sign_up(conn, "company", "Desh Telecom", "d@telecom.test", "a-long-password")
    other = accounts.authenticate(conn, "d@telecom.test", "a-long-password")
    with pytest.raises(AuthError, match="not found"):
        accounts.remove_teammate(conn, other, mate_id)

    accounts.remove_teammate(conn, owner, mate_id)
    assert accounts.get_user(conn, mate_id) is None


def test_individual_cannot_add_teammates(conn):
    accounts.sign_up(conn, "individual", "Asha", "asha@mail.test", "a-long-password")
    u = accounts.authenticate(conn, "asha@mail.test", "a-long-password")
    with pytest.raises(AuthError, match="Personal workspaces"):
        accounts.add_teammate(conn, u, "friend@mail.test", "a-long-password")


def test_change_password_needs_current(conn):
    uid = accounts.sign_up(conn, "individual", "Asha", "asha@mail.test", "a-long-password")
    token = accounts.create_session(conn, uid)
    with pytest.raises(AuthError, match="current password"):
        accounts.change_password(conn, uid, "wrong-password", "new-long-password")
    with pytest.raises(AuthError, match="different"):
        accounts.change_password(conn, uid, "a-long-password", "a-long-password")
    accounts.change_password(conn, uid, "a-long-password", "new-long-password")
    assert accounts.user_for_session(conn, token) is None
    accounts.authenticate(conn, "asha@mail.test", "new-long-password")


def test_disabled_account_is_locked_out(conn, tmp_cfg, tmp_path):
    uid = accounts.sign_up(conn, "company", "Sahaj Bank", "a@bank.test", "a-long-password")
    u = accounts.get_user(conn, uid)
    token = accounts.create_session(conn, uid)
    bot = chatbots.save_chatbot(conn, tmp_cfg, u.org_id, uid, {"name": "Bot", "kind": "simulated",
                                                                "model": "mock:demo", "policy": "Be polite."},
                                tmp_path, permission=True)
    accounts.set_org_active(conn, u.org_id, False)
    assert accounts.user_for_session(conn, token) is None
    with pytest.raises(AuthError, match="disabled"):
        accounts.authenticate(conn, "a@bank.test", "a-long-password")
    with pytest.raises(JobError, match="disabled"):
        jobs.create_job(conn, tmp_cfg, u.org_id, bot, uid, ["bank"], ["en"])
    assert not accounts.get_user(conn, uid).org_active

    accounts.set_org_active(conn, u.org_id, True)
    accounts.authenticate(conn, "a@bank.test", "a-long-password")
    assert jobs.create_job(conn, tmp_cfg, u.org_id, bot, uid, ["bank"], ["en"])


def test_migration_adds_columns_to_old_database(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE orgs (org_id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
                           created_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE users (user_id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                            password_hash TEXT NOT NULL, role TEXT NOT NULL, org_id INTEGER REFERENCES orgs(org_id),
                            failed_logins INTEGER NOT NULL DEFAULT 0, locked_until TEXT,
                            created_at TEXT NOT NULL DEFAULT (datetime('now')));
        INSERT INTO orgs (name) VALUES ('Old Bank');
    """)
    old.commit()
    old.close()
    conn = db.connect(path)
    try:
        org = conn.execute("SELECT kind, active FROM orgs").fetchone()
        assert (org["kind"], org["active"]) == ("company", 1)
        assert {"org_role", "display_name"} <= {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    finally:
        conn.close()


def test_removing_owner_hands_company_to_teammate(conn):
    accounts.sign_up(conn, "company", "Sahaj Bank", "owner@bank.test", "a-long-password")
    owner = accounts.authenticate(conn, "owner@bank.test", "a-long-password")
    mate = accounts.add_teammate(conn, owner, "mate@bank.test", "mate-password")
    accounts.delete_user(conn, owner.user_id)
    assert accounts.get_user(conn, mate).is_owner
