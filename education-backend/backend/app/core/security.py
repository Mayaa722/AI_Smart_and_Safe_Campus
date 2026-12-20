"""Password hashing, session tokens and the failed-login limit."""
import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque

from pwdlib import PasswordHash

# Argon2: the password hashing method recommended by the FastAPI docs.
_hasher = PasswordHash.recommended()

# A hash of a random value. When an email does not exist we still check the
# password against this, so the answer takes the same time as for a real account.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Checks a password. With password_hash=None it checks against the dummy hash
    (always False) so unknown emails cost the same time as known ones."""
    if password_hash is None:
        _hasher.verify(password, _DUMMY_HASH)
        return False
    return _hasher.verify(password, password_hash)


def new_session_token() -> tuple[str, str]:
    """Returns (token for the browser, hash to store). Only the hash goes in the database."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class LoginLimiter:
    """Counts failed logins per (email, IP) in a time window, in memory.
    Unknown emails are counted too. Resets when the server restarts."""

    def __init__(self, max_failures: int, window_seconds: int):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures: dict[tuple[str, str], deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _recent(self, key) -> deque:
        times = self._failures[key]
        cutoff = time.monotonic() - self.window_seconds
        while times and times[0] < cutoff:
            times.popleft()
        return times

    def is_blocked(self, email: str, ip: str) -> bool:
        with self._lock:
            return len(self._recent((email, ip))) >= self.max_failures

    def record_failure(self, email: str, ip: str) -> None:
        with self._lock:
            self._recent((email, ip)).append(time.monotonic())

    def reset(self, email: str, ip: str) -> None:
        with self._lock:
            self._failures.pop((email, ip), None)

    def clear_all(self) -> None:
        with self._lock:
            self._failures.clear()
