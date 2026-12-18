"""Reads the prompt files."""
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "prompt_files"


@lru_cache
def read(name: str) -> str:
    return (FOLDER / f"{name}.txt").read_text(encoding="utf-8").strip()
