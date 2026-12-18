"""Sends requests to Cloudflare Workers AI. Everything Bloom asks an AI goes through complete(), so the tests
replace that one function and need no keys and no internet.

The call log holds time, model and task only: never a key, a message or an answer.
"""
import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx2

from app.config import settings

logger = logging.getLogger(__name__)
logging.getLogger("httpx2").setLevel(logging.WARNING)  # it would log the address, which holds the account id

CHAT_MODEL = "@cf/openai/gpt-oss-20b"
RISK_MODEL = "@cf/google/gemma-4-26b-a4b-it"
CONNECT_TIMEOUT = 10
RISK_TASK = "risk_check"
_lock = threading.Lock()


class CloudflareError(Exception):
    """retry=False: asking again cannot help (wrong key or model, limit reached)."""

    def __init__(self, message: str, retry: bool = True):
        super().__init__(message)
        self.retry = retry


def call_log() -> Path:
    return Path(settings.wellbeing_dir) / "ai_calls.jsonl"


def _count(model: str, task: str) -> None:
    """Logs one real request. Our own limit stops Bloom's replies, but never the risk check."""
    moment = datetime.now(timezone.utc)
    with _lock:
        log = call_log()
        if task != RISK_TASK and settings.chat_daily_call_limit and log.exists():
            start = (moment - timedelta(hours=24)).isoformat()
            rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
            if sum(r["time"] >= start for r in rows) >= settings.chat_daily_call_limit:
                raise CloudflareError("Our own daily limit of AI calls is reached.", retry=False)
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as out:
            out.write(json.dumps({"time": moment.isoformat(timespec="seconds"), "model": model, "task": task}) + "\n")


def complete(system: str, message: str, history=(), *, task: str, max_tokens: int | None = None,
             temperature: float | None = None) -> str:
    """One request, one text answer. Raises CloudflareError."""
    risk = task == RISK_TASK
    model = (settings.cloudflare_risk_model or RISK_MODEL) if risk else (settings.cloudflare_model or CHAT_MODEL)
    if not settings.cloudflare_account_id or not settings.cloudflare_api_token:
        raise CloudflareError("Cloudflare is not set up in .env.", retry=False)
    body = {"model": model, "messages": [{"role": "system", "content": system}, *history,
                                         {"role": "user", "content": message}]}
    if model.startswith("@cf/openai/gpt-oss-"):
        body["reasoning_effort"] = "low"
        body["max_tokens"] = max_tokens or 1024
    elif max_tokens:
        body["max_tokens"] = max_tokens
    if temperature is not None:
        body["temperature"] = temperature

    _count(model, task)
    read = settings.risk_check_timeout_seconds if risk else settings.chat_timeout_seconds
    try:
        response = httpx2.post(
            f"https://api.cloudflare.com/client/v4/accounts/{settings.cloudflare_account_id}/ai/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.cloudflare_api_token}"}, json=body,
            timeout=httpx2.Timeout(read, connect=CONNECT_TIMEOUT))
    except httpx2.HTTPError as error:  # "from None": the original holds the address and the account id
        raise CloudflareError(f"No answer from Cloudflare ({type(error).__name__}).") from None
    if response.status_code != 200:
        raise CloudflareError(f"Cloudflare returned HTTP {response.status_code}.", retry=response.status_code >= 500)
    try:
        choice = response.json()["choices"][0]
        text, finish = choice["message"]["content"], choice.get("finish_reason")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise CloudflareError("Cloudflare returned an unreadable answer.") from None
    if finish == "length":
        raise CloudflareError("The answer was cut off at the token limit.")
    if not isinstance(text, str) or not text.strip():
        raise CloudflareError("Cloudflare returned an empty answer.")
    return text.strip()
