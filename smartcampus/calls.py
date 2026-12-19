"""Counts every real AI request, retries included, and stops at our own daily limit.

The log holds time, provider, model and task only: never a key, a question or an answer.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone

from .config import RUNS_DIR

LOG = RUNS_DIR / "ai_calls.jsonl"
_lock = threading.Lock()
_limit = 0  # 0 = no limit of our own


class CallLimitReached(RuntimeError):
    pass


def set_limit(limit: int) -> None:
    global _limit
    _limit = limit


def recent() -> list[dict]:
    """Calls of the last 24 hours."""
    if not LOG.exists():
        return []
    start = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    rows = [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [r for r in rows if r["time"] >= start]


def record(provider: str, model: str, task: str) -> None:
    """Called just before a request leaves this computer."""
    with _lock:
        if _limit and len(recent()) >= _limit:
            raise CallLimitReached(f"Our own limit of {_limit} AI calls in 24 hours is reached.")
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as log:
            log.write(json.dumps({"time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                  "provider": provider, "model": model, "task": task}) + "\n")


def usage_row(spec, usage, task):
    """USD estimate for standard uncached billing. Unknown prices stay null."""
    inp = usage.get("promptTokenCount", usage.get("prompt_tokens", usage.get("input_tokens")))
    out = usage.get("completion_tokens", usage.get("output_tokens"))
    if "candidatesTokenCount" in usage:
        out = usage["candidatesTokenCount"] + (usage.get("thoughtsTokenCount") or 0)
    rates = spec.get("usd_per_million")
    cost = None
    if rates and type(inp) is int and type(out) is int:
        cost = round((rates[0]*inp + rates[1]*out)/1_000_000, 10)
    return {"time": datetime.now(timezone.utc).isoformat(), "model": spec["model"],
            "provider": spec["provider"], "task": task, "input": inp, "output": out, "usd_estimate": cost}


def record_usage(spec, usage, task):
    # Accounting errors must not trigger another billable request.
    import warnings
    try:
        row = usage_row(spec, usage or {}, task)
        with _lock, LOG.with_name("ai_usage.jsonl").open("a", encoding="utf8") as log:
            log.write(json.dumps(row) + "\n")
    except (OSError, KeyError, ValueError, TypeError, IndexError, AttributeError):
        warnings.warn("AI usage unavailable for this call", RuntimeWarning)
