"""Atomic JSON replacement adapted from Abdullah's LLMClient cache."""
import json
import os
import threading


def write_json(path, value):
    pending = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        pending.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
