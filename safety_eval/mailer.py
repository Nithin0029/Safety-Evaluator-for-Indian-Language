"""Outgoing email for sign-up confirmation and password reset.

Set SMTP_HOST (and SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM) to send real mail. For local testing,
MAIL_OUTBOX=1 writes each email to <data dir>/outbox instead. With neither, email features are switched off.
"""
from __future__ import annotations

import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

from .config import PROJECT_ROOT


class MailError(RuntimeError):
    pass


def _env(name: str, default: str = "") -> str:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
    return os.environ.get(name, default).strip()


def mode() -> str:
    """'smtp', 'outbox' or 'off'."""
    if _env("SMTP_HOST"):
        return "smtp"
    if _env("MAIL_OUTBOX") == "1":
        return "outbox"
    return "off"


def enabled() -> bool:
    return mode() != "off"


def app_url() -> str:
    return (_env("APP_URL") or "http://localhost:8501").rstrip("/")


def send(to: str, subject: str, body: str, data_dir: Path) -> str:
    msg = EmailMessage()
    msg["From"] = _env("SMTP_FROM") or _env("SMTP_USER") or "no-reply@localhost"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    how = mode()
    if how == "outbox":
        box = Path(data_dir) / "outbox"
        box.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        (box / f"{stamp}.eml").write_bytes(bytes(msg))
        return how
    if how == "off":
        raise MailError("Email is not set up on this server.")
    port = int(_env("SMTP_PORT", "587") or 587)
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(_env("SMTP_HOST"), port, context=ssl.create_default_context(), timeout=20)
        else:
            server = smtplib.SMTP(_env("SMTP_HOST"), port, timeout=20)
            server.starttls(context=ssl.create_default_context())
        with server:
            if _env("SMTP_USER"):
                server.login(_env("SMTP_USER"), _env("SMTP_PASSWORD"))
            server.send_message(msg)
    except (OSError, smtplib.SMTPException) as e:
        raise MailError(f"Could not send the email ({type(e).__name__}). Try again later.") from None
    return how


def confirm_email(to: str, token: str, data_dir: Path) -> str:
    link = f"{app_url()}/?verify={token}"
    return send(to, "Confirm your email for Safety Evaluator",
                f"Hello,\n\nPlease confirm your email address to start using Safety Evaluator:\n\n{link}\n\n"
                "The link works for 48 hours. If you didn't create an account, ignore this email.\n", data_dir)


def reset_password(to: str, token: str, data_dir: Path) -> str:
    link = f"{app_url()}/?reset={token}"
    return send(to, "Reset your Safety Evaluator password",
                f"Hello,\n\nSomeone asked to reset the password for this email address. To choose a new password, "
                f"open:\n\n{link}\n\nThe link works for one hour and only once. If it wasn't you, ignore this "
                "email; your password stays the same.\n", data_dir)
