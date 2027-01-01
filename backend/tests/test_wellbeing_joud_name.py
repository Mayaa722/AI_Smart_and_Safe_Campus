"""The well-being assistant is called Joud (update spec A1), and no old name reaches the student."""
import re
from pathlib import Path

PROMPTS = Path(__file__).resolve().parents[1] / "app" / "wellbeing" / "bloom" / "prompt_files"
OLD = re.compile(r"\b(rafiq|rafeeq|foxy|glim|dafi|jude)\b", re.IGNORECASE)


def test_the_prompt_names_joud():
    assert (PROMPTS / "agent_shared.txt").read_text(encoding="utf-8").splitlines()[0] == "Your name is Joud."


def test_no_old_name_in_any_prompt():
    for f in PROMPTS.glob("*.txt"):
        assert not OLD.search(f.read_text(encoding="utf-8")), f.name
