import pytest

from safety_eval import accounts, chatbots
from safety_eval.accounts import AuthError


def test_password_hash_round_trip():
    stored = accounts.hash_password("correct horse battery")
    assert stored.startswith("scrypt$") and "correct" not in stored
    assert accounts.verify_password("correct horse battery", stored)
    assert not accounts.verify_password("wrong horse battery", stored)
    assert not accounts.verify_password("anything", "not-a-hash")
    assert accounts.hash_password("same") != accounts.hash_password("same")


def test_user_rules(conn):
    org = accounts.create_org(conn, "Sahaj Bank")
    with pytest.raises(AuthError):
        accounts.create_org(conn, "Sahaj Bank")
    with pytest.raises(AuthError):
        accounts.create_user(conn, "not-an-email", "a-long-password", "member", org)
    with pytest.raises(AuthError):
        accounts.create_user(conn, "a@bank.test", "short", "member", org)
    with pytest.raises(AuthError):
        accounts.create_user(conn, "a@bank.test", "a-long-password", "member", None)
    accounts.create_user(conn, "A@Bank.test", "a-long-password", "member", org)
    with pytest.raises(AuthError):
        accounts.create_user(conn, "a@bank.test", "another-password", "member", org)


def test_sign_in_and_lockout(conn, company):
    org_a, user_a, _, _ = company
    u = accounts.authenticate(conn, " A@BANK.test ", "a-long-password")
    assert (u.user_id, u.org_id, u.org_name, u.is_admin) == (user_a, org_a, "Sahaj Bank", False)
    with pytest.raises(AuthError, match="Wrong email or password"):
        accounts.authenticate(conn, "nobody@bank.test", "a-long-password")
    for _ in range(accounts.MAX_FAILED):
        with pytest.raises(AuthError):
            accounts.authenticate(conn, "a@bank.test", "wrong-password!")
    with pytest.raises(AuthError, match="Too many failed attempts"):
        accounts.authenticate(conn, "a@bank.test", "a-long-password")
    accounts.set_password(conn, user_a, "a-new-long-password")
    assert accounts.authenticate(conn, "a@bank.test", "a-new-long-password").user_id == user_a


def test_sign_in_sessions(conn, company):
    _, user_a, _, _ = company
    token = accounts.create_session(conn, user_a)
    assert token not in str(conn.execute("SELECT * FROM sessions").fetchall()[0]["token_hash"])
    assert accounts.user_for_session(conn, token).user_id == user_a
    assert accounts.user_for_session(conn, "made-up-token") is None
    assert accounts.user_for_session(conn, "") is None
    accounts.end_session(conn, token)
    assert accounts.user_for_session(conn, token) is None
    token = accounts.create_session(conn, user_a)
    accounts.set_password(conn, user_a, "another-long-password")
    assert accounts.user_for_session(conn, token) is None
    expired = accounts.create_session(conn, user_a, hours=-1)
    assert accounts.user_for_session(conn, expired) is None


def test_first_admin_created_once(conn):
    assert accounts.ensure_admin(conn, "admin@site.test", "admin-password-1")
    assert not accounts.ensure_admin(conn, "admin@site.test", "admin-password-1")
    assert not accounts.ensure_admin(conn, "", "")
    assert accounts.authenticate(conn, "admin@site.test", "admin-password-1").is_admin


def test_delete_user_who_added_a_chatbot(conn, company, tmp_cfg, tmp_path):
    org_a, user_a, _, _ = company
    chatbots.save_chatbot(conn, tmp_cfg, org_a, user_a, {"name": "Bot", "kind": "simulated", "model": "mock:demo",
                                                          "policy": "Be safe."}, tmp_path, permission=True)
    accounts.delete_user(conn, user_a)
    assert accounts.get_user(conn, user_a) is None
    assert len(chatbots.list_chatbots(conn, org_a)) == 1
