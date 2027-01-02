"""Checks each provider's key, only when Maya runs it:

    backend\\.venv\\Scripts\\python.exe -m smartcampus.keycheck

For each provider it prints only "key works" or "key missing or refused". It never prints, logs or saves any part of
a key, and no error text from the provider is shown (it could repeat what was sent). The call is the smallest one
there is: a list of models or the key's own status page. It writes nothing and asks no model anything, so it uses no
tokens and no daily request. An empty key makes no call at all.
"""
from __future__ import annotations

import sys

import requests

from .config import api_key

WORKS, MISSING = "key works", "key missing or refused"

# provider: (key in .env, how to ask). The key goes only in a header, never in the address.
PROVIDERS = {
    "gemini": ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
               lambda key: {"x-goog-api-key": key}),
    "groq": ("GROQ_API_KEY", "https://api.groq.com/openai/v1/models",
             lambda key: {"Authorization": f"Bearer {key}"}),
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1/key",
                   lambda key: {"Authorization": f"Bearer {key}"}),
    "openai": ("OPENAI_API_KEY", "https://api.openai.com/v1/models",
               lambda key: {"Authorization": f"Bearer {key}"}),
}


def check(provider: str) -> str:
    key_env, url, headers = PROVIDERS[provider]
    key = api_key(key_env)
    if not key:
        return MISSING
    try:
        response = requests.get(url, headers=headers(key), timeout=20)
    except Exception:  # no network or a wrong address: the key could not be shown to work
        return MISSING
    return WORKS if response.status_code == 200 else MISSING


READY, NOT_SET, REFUSED = "ready", "not_set", "refused"


def status(provider: str) -> str:
    """For AI settings: ready, not_set or refused. Never any part of the key. The OpenAI key answers 403 to the
    list of models but writes answers, so 403 from OpenAI counts as ready (Maya, 2027-01-02)."""
    key_env, url, headers = PROVIDERS[provider]
    key = api_key(key_env)
    if not key:
        return NOT_SET
    try:
        code = requests.get(url, headers=headers(key), timeout=20).status_code
    except Exception:
        return REFUSED
    return READY if code == 200 or (provider == "openai" and code == 403) else REFUSED


def main(argv: list[str] | None = None) -> int:
    names = argv if argv else list(PROVIDERS)
    unknown = [n for n in names if n not in PROVIDERS]
    if unknown:
        print("Unknown provider. Use: " + ", ".join(PROVIDERS))
        return 2
    for name in names:
        print(f"{name}: {check(name)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
