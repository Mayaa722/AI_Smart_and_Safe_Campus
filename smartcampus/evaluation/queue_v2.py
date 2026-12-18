"""Serialized job coordination. No API keys, paid routes or automatic start."""
import os
import time
from contextlib import contextmanager
from ..llm import QuotaExceeded
from .journal import StopRun


@contextmanager
def exclusive(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "worker.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise StopRun("An experiment is already running") from exc
        yield


def drain(folder, tasks, *, now=time.time, wait=time.sleep, max_deferrals=3):
    """Tasks are idempotent, independent journal-backed stages. Wait only for known quotas."""
    import sqlite3
    from contextlib import closing
    with exclusive(folder), closing(sqlite3.connect(folder / "cooldowns.db")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS cooldowns (provider TEXT PRIMARY KEY, until REAL)")
        pending = list(tasks)
        deferrals = {}
        while pending:
            ready = dict(db.execute("SELECT provider,until FROM cooldowns"))
            for i,(provider, task) in enumerate(pending):
                if ready.get(provider, 0) <= now():
                    break
            else:
                delay = min(ready[p] for p, _ in pending)-now()
                wait(max(0, min(60, delay)))
                continue
            try:
                task()
            except QuotaExceeded as exc:
                until = max(now()+1, exc.retry_at or now()+3600)
                with db:
                    db.execute("INSERT OR REPLACE INTO cooldowns VALUES (?,?)", (provider, until))
                deferrals[provider] = deferrals.get(provider, 0)+1
                if deferrals[provider] >= max_deferrals:
                    raise StopRun("Repeated quota failures. Check provider limits.") from None
            else:
                pending.pop(i)
