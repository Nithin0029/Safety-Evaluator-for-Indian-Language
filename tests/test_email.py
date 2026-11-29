from email import message_from_bytes, policy

import pytest

from safety_eval import accounts, mailer
from safety_eval.accounts import AuthError


@pytest.fixture
def outbox(monkeypatch, tmp_path):
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("MAIL_OUTBOX", "1")
    monkeypatch.setenv("APP_URL", "https://evaluator.example")
    return tmp_path


def test_mail_modes(monkeypatch, tmp_path):
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("MAIL_OUTBOX", "")
    assert mailer.mode() == "off" and not mailer.enabled()
    with pytest.raises(mailer.MailError):
        mailer.send("a@b.test", "s", "b", tmp_path)
    monkeypatch.setenv("SMTP_HOST", "smtp.example")
    assert mailer.mode() == "smtp"


def test_unverified_sign_up_must_confirm(conn, outbox):
    uid = accounts.sign_up(conn, "company", "Sahaj Bank", "a@bank.test", "a-long-password", verified=False)
    with pytest.raises(AuthError, match="Confirm your email"):
        accounts.authenticate(conn, "a@bank.test", "a-long-password")
    token = accounts.issue_token(conn, uid, "verify")
    mailer.confirm_email("a@bank.test", token, outbox)
    [mail] = (outbox / "outbox").iterdir()
    body = message_from_bytes(mail.read_bytes(), policy=policy.default).get_content()
    assert f"https://evaluator.example/?verify={token}" in body
    assert accounts.confirm_email(conn, token).user_id == uid
    accounts.authenticate(conn, "a@bank.test", "a-long-password")
    with pytest.raises(AuthError, match="expired or was already used"):
        accounts.confirm_email(conn, token)


def test_password_reset_with_token(conn):
    uid = accounts.sign_up(conn, "individual", "Asha", "asha@mail.test", "a-long-password")
    session_token = accounts.create_session(conn, uid)
    token = accounts.issue_token(conn, uid, "reset")
    with pytest.raises(AuthError):
        accounts.confirm_email(conn, token)
    with pytest.raises(AuthError, match="at least"):
        accounts.reset_with_token(conn, token, "short")
    accounts.reset_with_token(conn, token, "brand-new-password")
    accounts.authenticate(conn, "asha@mail.test", "brand-new-password")
    assert accounts.user_for_session(conn, session_token) is None
    with pytest.raises(AuthError):
        accounts.reset_with_token(conn, token, "another-new-password")
    with pytest.raises(AuthError):
        accounts.reset_with_token(conn, "made-up-token", "another-new-password")


def test_expired_token_and_rate_limit(conn):
    uid = accounts.sign_up(conn, "individual", "Asha", "asha@mail.test", "a-long-password")
    token = accounts.issue_token(conn, uid, "reset")
    conn.execute("UPDATE email_tokens SET expires_at = '2000-01-01T00:00:00+00:00'")
    with pytest.raises(AuthError, match="expired"):
        accounts.reset_with_token(conn, token, "brand-new-password")
    for _ in range(accounts.MAX_EMAILS_PER_HOUR - 1):
        assert accounts.issue_token(conn, uid, "reset")
    assert accounts.issue_token(conn, uid, "reset") is None


def test_existing_users_stay_verified(conn, company):
    accounts.authenticate(conn, "a@bank.test", "a-long-password")
