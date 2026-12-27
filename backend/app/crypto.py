"""Encryption at rest for customer PII and TMS keys, plus stable one-way fingerprints."""

import hashlib
import hmac
import logging
import os
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken

from .config import settings

log = logging.getLogger("rescue.crypto")


@lru_cache(maxsize=1)
def _key() -> bytes:
    if settings.encryption_key:
        return settings.encryption_key.encode()
    if settings.store == "dynamo":
        raise RuntimeError("APP_ENCRYPTION_KEY must be set when STORE=dynamo")
    # Local development: generate once and keep it beside the database.
    path = Path(settings.sqlite_path).parent / "app.key"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        # Written in full under another name first: a second process or thread must never read half a key.
        draft = path.with_name(f"app.key.{uuid4().hex}")
        with os.fdopen(os.open(draft, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as fh:
            fh.write(Fernet.generate_key())
        try:
            os.link(draft, path)
            log.warning("APP_ENCRYPTION_KEY not set: generated a local key at %s", path)
        except FileExistsError:
            pass
        finally:
            draft.unlink()
    return path.read_bytes().strip()


def encrypt(value: str | None) -> str | None:
    return None if value is None else Fernet(_key()).encrypt(value.encode()).decode()


def decrypt(token: str | None) -> str | None:
    if token is None:
        return None
    try:
        return Fernet(_key()).decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("Stored value cannot be decrypted. Has APP_ENCRYPTION_KEY changed?") from exc


def fingerprint(value: str) -> str:
    """Keyed hash: lets us match a phone or API key without storing or logging it."""
    return hmac.new(_key(), value.encode(), hashlib.sha256).hexdigest()[:32]
