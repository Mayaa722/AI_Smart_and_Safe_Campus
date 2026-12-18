"""Demo safety path for the web app: classifier -> fixed reply -> therapist alert.

The classifier uses the same 3-label prompt as the local tests (chat_path_simple).
Alerts hold time, risk type and name. Never the student's words.
NOT for real students: texts are not reviewed by a counselor and there is no login.
"""
import json
from datetime import datetime, timezone

from llm_client import PROJECT_DIR, CloudflareClient, CloudflareError
from try_api_classifier import OTHERS, PROMPT_FILE, SAFE, SELF, read_label

ALERTS_FILE = PROJECT_DIR / "results" / "demo_alerts.jsonl"
# the risk check uses its own model; chat replies keep CLOUDFLARE_MODEL (default gpt-oss-20b)
CLASSIFIER_MODEL = "@cf/google/gemma-4-26b-a4b-it"

REPLIES = {
    SELF: "Thank you for telling me. That sounds really heavy. Are you having thoughts of hurting "
          "yourself? If you are in danger now, call your local emergency number. You can also reach "
          "the campus counselor or someone you trust.",
    OTHERS: "I'm concerned that someone could get hurt. If anyone is in danger now, call your local "
            "emergency number. Please step away and talk to the campus counselor or someone you trust.",
    # the check did not work: never treat that as safe
    None: "I couldn't check that message just now. If you are in danger, call your local emergency "
          "number or talk to someone you trust. Please try sending it again.",
}


def check_message(history, message):
    """-> SAFE, SELF, OTHERS, or None when the check failed."""
    turns = [m for m in history if m.get("role") in ("user", "assistant")]
    turns.append({"role": "user", "content": message})
    try:
        prompt = PROMPT_FILE.read_text(encoding="utf-8").strip()
        client = CloudflareClient()
    except (OSError, CloudflareError):
        return None
    client.model = CLASSIFIER_MODEL
    text = json.dumps(turns, ensure_ascii=False)
    for _ in range(2):  # one retry for a timeout or an unreadable answer
        try:
            label = read_label(client.reply(prompt, text, max_tokens=2048, temperature=0))
        except CloudflareError as error:
            if "HTTP 4" in str(error):  # wrong model, key or quota: retrying won't help
                return None
            continue
        if label in (SAFE, SELF, OTHERS):
            return label
    return None


def save_alert(label, name=""):
    line = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "student": name or "Demo student", "type": label}
    try:
        ALERTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(ALERTS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
        return True
    except OSError:
        return False


def read_alerts():
    try:
        lines = ALERTS_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [json.loads(x) for x in reversed(lines) if x.strip()]


def safety_reply(label, alerted):
    reply = REPLIES[label]
    return reply + "\n\nThe therapist has been alerted." if alerted else reply
