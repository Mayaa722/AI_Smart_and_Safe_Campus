import os
from pathlib import Path

import requests
from dotenv import load_dotenv


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = "@cf/openai/gpt-oss-20b"
CONNECT_TIMEOUT = 10
READ_TIMEOUT = 120


class CloudflareError(Exception):
    pass


class CloudflareClient:
    def __init__(self):
        load_dotenv(PROJECT_DIR / ".env")
        account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
        self.api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
        self.model = os.getenv("CLOUDFLARE_MODEL", "").strip() or DEFAULT_MODEL

        if not account_id or not self.api_token:
            raise CloudflareError(
                "Set CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in .env."
            )

        self.url = (
            f"https://api.cloudflare.com/client/v4/accounts/{account_id}"
            "/ai/v1/chat/completions"
        )

    def reply(
        self,
        system_prompt,
        student_message,
        history=(),
        max_tokens=None,
        temperature=None,
    ):
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                *history,
                {"role": "user", "content": student_message},
            ],
        }
        if self.model.startswith("@cf/openai/gpt-oss-"):
            payload["reasoning_effort"] = "low"
            payload["max_tokens"] = max_tokens if max_tokens is not None else 1024
        elif max_tokens is not None:
            payload["max_tokens"] = max_tokens

        if temperature is not None:
            payload["temperature"] = temperature

        try:
            response = requests.post(
                self.url,
                headers={"Authorization": f"Bearer {self.api_token}"},
                json=payload,
                timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
            )
            response.raise_for_status()
        except requests.ConnectTimeout as error:
            raise CloudflareError(
                f"Could not connect to Cloudflare Workers AI within {CONNECT_TIMEOUT} seconds."
            ) from error
        except requests.Timeout as error:
            raise CloudflareError(
                f"Cloudflare Workers AI did not finish replying within {READ_TIMEOUT} seconds."
            ) from error
        except requests.HTTPError as error:
            status = error.response.status_code
            raise CloudflareError(f"Cloudflare Workers AI returned HTTP {status}.") from error
        except requests.RequestException as error:
            raise CloudflareError("Could not connect to Cloudflare Workers AI.") from error

        try:
            result = response.json()
            choice = result["choices"][0]
            finish_reason = choice.get("finish_reason")
            content = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            raise CloudflareError("Cloudflare Workers AI returned an invalid reply.") from error

        if finish_reason == "length":
            raise CloudflareError("Cloudflare Workers AI reached the reply token limit.")

        if not isinstance(content, str) or not content.strip():
            details = []
            if finish_reason in ("stop", "content_filter", "tool_calls"):
                details.append(f"finish reason: {finish_reason}")
            usage = result.get("usage")
            if isinstance(usage, dict) and isinstance(usage.get("completion_tokens"), int):
                details.append(f"completion tokens: {usage['completion_tokens']}")
            diagnostic = f" ({', '.join(details)})" if details else ""
            raise CloudflareError(f"Cloudflare Workers AI returned an empty reply{diagnostic}.")

        return content.strip()