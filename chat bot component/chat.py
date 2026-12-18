import argparse
import json
import sys
from datetime import date

from llm_client import PROJECT_DIR, CloudflareClient, CloudflareError


PROMPT_FILES = {
    "v0": ["v0"],
    "v1": ["v1"],
    "v2": ["v1", "v2"],
}
DEFAULT_WINDOW = 48
SUMMARY_BATCH_SIZE = 6


def read_prompt(name):
    path = PROJECT_DIR / "prompts" / f"{name}.txt"
    return path.read_text(encoding="utf-8").strip()


def update_summary(client, prompt, summary, older_messages):
    summary_input = json.dumps({
        "older_messages": older_messages,
        "known_keys": list(summary),
    }, ensure_ascii=False)
    response = client.reply(prompt, summary_input)
    if response.startswith("```") and response.endswith("```"):
        response = response.partition("\n")[2].removesuffix("```").strip()

    try:
        changes = json.loads(response)
    except ValueError as error:
        raise CloudflareError("The summary update was invalid JSON.") from error

    if not isinstance(changes, dict) or not all(
        value is None or isinstance(value, str) for value in changes.values()
    ):
        raise CloudflareError("The summary update was not an object of text values.")

    return {key: value for key, value in (summary | changes).items() if value is not None}


def main():
    parser = argparse.ArgumentParser(description="University well-being chatbot")
    parser.add_argument("--version", choices=tuple(PROMPT_FILES), default="v1")
    parser.add_argument(
        "--window",
        type=int,
        default=DEFAULT_WINDOW,
        help=f"V2 only: max raw messages kept (default {DEFAULT_WINDOW}).",
    )
    parser.add_argument(
        "--no-summary",
        action="store_true",
        help="V2 only: drop the oldest messages on overflow instead of summarizing them.",
    )
    args = parser.parse_args()
    is_v2 = args.version == "v2"
    uses_summary = is_v2 and not args.no_summary

    if is_v2 and args.window <= SUMMARY_BATCH_SIZE:
        print(f"--window must be greater than {SUMMARY_BATCH_SIZE}.", file=sys.stderr)
        return 1

    try:
        system_prompt = "\n\n".join(read_prompt(name) for name in PROMPT_FILES[args.version])
        summary_prompt = read_prompt("v2_summary") if uses_summary else None
        client = CloudflareClient()
    except (OSError, CloudflareError) as error:
        print(f"Startup error: {error}", file=sys.stderr)
        return 1

    history = []
    summary = {}
    total_messages = 0
    label = args.version.upper()
    if is_v2:
        label += f", window={args.window}, summary={'on' if uses_summary else 'off'}"
    print(f"Well-being chatbot ({label}). Type /quit to exit.")
    while True:
        try:
            student_message = input("You: ").strip()
            if student_message.lower() == "/quit":
                break
            if not student_message:
                continue

            if is_v2 and len(history) >= args.window:
                if uses_summary:
                    try:
                        summary = update_summary(
                            client, summary_prompt, summary, history[:SUMMARY_BATCH_SIZE]
                        )
                    except CloudflareError as error:
                        raise CloudflareError(
                            f"Could not update the conversation summary. {error}"
                        ) from error
                del history[:SUMMARY_BATCH_SIZE]

            prompt = system_prompt
            if is_v2:
                today = date.today().strftime("%A, %Y-%m-%d")
                prompt += f"\n\nCurrent local date: {today}."
            if summary:
                summary_text = json.dumps(summary, ensure_ascii=False)
                prompt += (
                    "\n\nContext from earlier in this session "
                    f"(older messages no longer shown):\n{summary_text}"
                )

            reply = client.reply(prompt, student_message, history)
            print(f"Bot: {reply}")

            if is_v2:
                history.extend([
                    {"role": "user", "content": student_message},
                    {"role": "assistant", "content": reply},
                ])
            total_messages += 2
        except (EOFError, KeyboardInterrupt):
            print()
            break
        except CloudflareError as error:
            print(f"Request failed: {error} You can send the message again.", file=sys.stderr)

    print(f"Session length: {total_messages} messages.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())