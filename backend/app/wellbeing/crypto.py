"""Encrypts chats, summaries, journals, alert summaries and therapist notes before they reach the database.

The key is WELLBEING_ENCRYPTION_KEY in .env. Without it these texts cannot be read again, not even by us.
"""
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import LargeBinary
from sqlalchemy.types import TypeDecorator

from app.config import settings


class StorageNotReady(Exception):
    """No usable key, or a text was saved with another key."""


@lru_cache(maxsize=2)
def _cipher(key: str) -> Fernet:
    try:
        return Fernet(key)
    except ValueError:
        raise StorageNotReady("Private texts cannot be stored: WELLBEING_ENCRYPTION_KEY is missing or not valid.") from None


def check_key() -> None:
    _cipher(settings.wellbeing_encryption_key)


class EncryptedText(TypeDecorator):
    """Plain text in Python, encrypted bytes in the database."""
    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else _cipher(settings.wellbeing_encryption_key).encrypt(value.encode("utf-8"))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        try:
            return _cipher(settings.wellbeing_encryption_key).decrypt(value).decode("utf-8")
        except InvalidToken:
            raise StorageNotReady("A private text could not be read: it was saved with another key.") from None
