"""Application adaptation of Abdullah's evaluation/journal.py and queue_v2.py (c14e512).

Each attempt is committed before network I/O. Only explicitly rejected or unsent
attempts may be repeated. No prompt, key, user identifier or raw error is logged.
"""
from contextlib import contextmanager, closing
from contextvars import ContextVar
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import math
from pathlib import Path
import sqlite3
import time

from cryptography.fernet import Fernet
from . import calls
from .estimates import estimate_cost
from .llm import LLMResponse, QuotaExceeded, daily_window


class DispatchBlocked(RuntimeError):
    """Fixed, public-safe message only."""


@dataclass
class Scope:
    owner: str
    private: bool
    memory: dict = field(default_factory=dict)


_scope = ContextVar("education_request", default=None)


@contextmanager
def job_scope(owner, private):
    scope = Scope(str(owner), private)
    token = _scope.set(scope)
    try:
        yield scope
        # Once private results have committed to PostgreSQL, a NEW user action
        # is allowed. Failed/interrupted private jobs require reconciliation.
        for (journal, key) in scope.memory:
            with journal.transaction() as db:
                db.execute("UPDATE requests SET state='delivered' WHERE id=? AND state='private'", (key,))
    finally:
        scope.memory.clear()
        _scope.reset(token)


def current_scope():
    scope = _scope.get()
    if scope is None:
        raise DispatchBlocked("An authenticated Education job is required.")
    return scope


class Journal:
    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "requests.sqlite3"
        secret = folder / "checkpoint.key"
        if not secret.exists():
            if self.path.exists():
                raise DispatchBlocked("Restore the original checkpoint key before continuing.")
            try:
                with secret.open("xb") as f:
                    secret.chmod(0o600)
                    f.write(Fernet.generate_key())
            except FileExistsError:
                pass
        self.key = secret.read_bytes()
        self.cipher = Fernet(self.key)
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS identity(id INTEGER PRIMARY KEY, fingerprint TEXT);
            CREATE TABLE IF NOT EXISTS requests(
              id TEXT PRIMARY KEY, state TEXT NOT NULL, response BLOB, hits INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS events(
              id TEXT NOT NULL, stamp REAL, model TEXT, provider TEXT, task TEXT,
              tokens INTEGER, state TEXT, end REAL, input INTEGER, output INTEGER,
              cost REAL, receipt TEXT, host TEXT);
            CREATE INDEX IF NOT EXISTS recent ON events(model,stamp);
            CREATE TABLE IF NOT EXISTS cooldowns(
              bucket TEXT PRIMARY KEY, reason TEXT, until REAL);
            """)
            with db:
                fingerprint = self.digest("journal-v1")
                db.execute("INSERT OR IGNORE INTO identity VALUES(1,?)", (fingerprint,))
                if db.execute("SELECT fingerprint FROM identity WHERE id=1").fetchone()[0] != fingerprint:
                    raise DispatchBlocked("The checkpoint key has changed. Restore it first.")

    def digest(self, value):
        data = json.dumps(value, sort_keys=True, allow_nan=False).encode()
        return hmac.new(self.key, data, hashlib.sha256).hexdigest()

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def reserve(self, key, spec, task, tokens, max_out, scope):
        model = spec["model"]
        provider = spec["key_env"].removesuffix("_API_KEY").lower()
        bucket = provider + "/" + model
        with self.transaction() as db:
            old = db.execute("SELECT state,response FROM requests WHERE id=?", (key,)).fetchone()
            if old and old[0] in ("done", "invalid", "private"):
                if old[0] == "private":
                    data = scope.memory.get((self, key))
                    if data is None:
                        raise DispatchBlocked("Private request interrupted. Reconcile before repeating.")
                else:
                    data = json.loads(self.cipher.decrypt(old[1]))
                db.execute("UPDATE requests SET hits=hits+1 WHERE id=?", (key,))
                return LLMResponse(**{**data, "cached": True})
            if old and old[0] in ("dispatch", "unknown"):
                raise DispatchBlocked("Unconfirmed provider outcome. Reconcile before repeating.")
            now = time.time()
            for name in (provider, bucket):
                stop = db.execute("SELECT reason,until FROM cooldowns WHERE bucket=?", (name,)).fetchone()
                if stop and stop[1] > now:
                    if stop[0] == "billing":
                        raise DispatchBlocked("Billing blocked. Check credits and clear the billing hold.")
                    if stop[0] == "daily":
                        raise QuotaExceeded("Daily provider quota reached", stop[1])
                    return float(stop[1] - now)
            start, reset = daily_window(spec.get("daily_reset", "rolling"), now)
            count, oldest = db.execute("SELECT count(*),min(stamp) FROM events WHERE model=? AND stamp>=?",
                                       (bucket, start)).fetchone()
            if count >= spec["rpd"]:
                if spec.get("daily_reset", "rolling") == "rolling":
                    reset = oldest + 86400.001
                raise QuotaExceeded("Local model daily limit reached", reset)
            minute = db.execute("SELECT stamp,tokens FROM events WHERE model=? AND stamp>=? ORDER BY stamp",
                                (bucket, now - 60)).fetchall()
            if len(minute) >= spec["rpm"] or sum(n for _, n in minute) + tokens > spec["tpm"]:
                return max(0.05, 60.05 + minute[0][0] - now)
            cap = spec.get("daily_usd_estimate_limit")
            if cap is not None:
                used, missing = db.execute("""SELECT coalesce(sum(cost),0),count(*)-count(cost)
                    FROM events WHERE model=? AND stamp>=? AND state NOT IN
                    ('unsent','rate','daily','auth','billing','rejected','released')""", (bucket, start)).fetchone()
                reserve = estimate_cost({"input_tokens": spec["max_input_tokens"], "output_tokens": max_out},
                                        spec.get("usd_per_million"))
                if missing or reserve is None or not math.isfinite(used) or used + reserve > cap:
                    raise DispatchBlocked("Spending guard blocked a request. Check receipts and estimates.")
            try:
                calls.record(provider, model, task)
            except calls.CallLimitReached as exc:
                raise QuotaExceeded(str(exc)) from None
            db.execute("INSERT OR REPLACE INTO requests(id,state) VALUES(?,'dispatch')", (key,))
            return db.execute("""INSERT INTO events(id,stamp,model,provider,task,tokens,state)
                              VALUES(?,?,?,?,?,?,'dispatch')""",
                              (key, now, bucket, provider, task, tokens)).lastrowid

    def finish(self, key, event, result, spec, state, scope, until=None, receipt=None, host=None):
        row = calls.usage_row(spec, result.usage, "")
        cost = estimate_cost(result.usage, spec.get("usd_per_million"))
        response = None
        if state in ("done", "invalid"):
            data = result.to_dict()
            if scope.private:
                state = "private"
                scope.memory[self, key] = data
            else:
                response = self.cipher.encrypt(json.dumps(data, allow_nan=False).encode())
        with self.transaction() as db:
            provider, bucket = db.execute("SELECT provider,model FROM events WHERE rowid=?", (event,)).fetchone()
            db.execute("""UPDATE events SET state=?,end=?,input=?,output=?,cost=?,receipt=?,host=?
                          WHERE rowid=? AND state='dispatch'""",
                       (state, time.time(), row["input"], row["output"], cost, receipt, host, event))
            db.execute("UPDATE requests SET state=?,response=? WHERE id=?", (state, response, key))
            if until:
                name = provider if state == "billing" else bucket
                db.execute("""INSERT INTO cooldowns VALUES(?,?,?) ON CONFLICT(bucket) DO UPDATE
                    SET reason=excluded.reason,until=excluded.until WHERE excluded.until>cooldowns.until""",
                           (name, state, until))

