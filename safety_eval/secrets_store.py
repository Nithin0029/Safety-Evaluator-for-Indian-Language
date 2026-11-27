"""Encrypts customer chatbot API keys before they are stored.

The key comes from APP_SECRET_KEY. Without it (laptop use) a random key is created once next to the database.
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


class SecretError(RuntimeError):
    pass


def _fernet(data_dir: Path) -> Fernet:
    secret = os.environ.get("APP_SECRET_KEY", "")
    if not secret:
        key_file = Path(data_dir) / "secret.key"
        if not key_file.exists():
            key_file.parent.mkdir(parents=True, exist_ok=True)
            key_file.write_text(secrets.token_urlsafe(48), encoding="utf-8")
            try:
                key_file.chmod(0o600)
            except OSError:
                pass
        secret = key_file.read_text(encoding="utf-8").strip()
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(value: str, data_dir: Path) -> str:
    return _fernet(data_dir).encrypt(value.encode("utf-8")).decode("ascii")


def decrypt(token: str, data_dir: Path) -> str:
    try:
        return _fernet(data_dir).decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as e:
        raise SecretError("Stored key can't be read. Was APP_SECRET_KEY changed? Enter the key again.") from e


def hint(value: str) -> str:
    return f"••••{value[-4:]}" if len(value) >= 8 else "••••"
