"""Bounded, journaled provider dispatch for authenticated Education jobs."""
import json
import math
import re
import time
from pathlib import Path

import requests
from jsonschema import ValidationError, validate

from . import calls, llm
from .config import CONFIG_DIR, RUNS_DIR, api_key, load_models
from .request_journal import DispatchBlocked, Journal, current_scope
from .text import restore_latex_in


def profile(path=None):
    catalog = load_models()
    catalog.update(load_models(CONFIG_DIR / "optional_models.json"))
    cfg = json.loads(Path(path).read_text(encoding="utf-8-sig")) if path else {}
    if set(cfg) - {"roles", "limits"}:
        raise ValueError("Unexpected AI configuration field")
    roles = cfg.get("roles", {})
    if set(roles) - {"generator", "describer", "query", "checker", "solver_2"}:
        raise ValueError("Invalid model role")
    for name, changes in cfg.get("limits", {}).items():
        if set(changes) - {"rpm", "rpd", "tpm", "max_input_tokens", "max_output_tokens",
                           "max_output_tokens_limit", "daily_reset", "timeout_seconds", "revision",
                           "max_retries", "max_wait_seconds", "usd_per_million", "daily_usd_estimate_limit",
                           "model", "host", "record_host", "omit_temperature", "schema_mode"}:
            raise ValueError("Unknown model option. Credentials and endpoints cannot be overridden.")
        spec = catalog[name]
        if "model" in changes and changes["model"] != spec["model"]:
            spec.pop("usd_per_million", None)
        spec.update(changes)
        if "host" in changes and not re.fullmatch(r"[A-Za-z0-9._ -]{1,80}", str(changes["host"])):
            raise ValueError("Invalid serving host")
        for flag in ("record_host", "omit_temperature"):
            if flag in spec and type(spec[flag]) is not bool:
                raise ValueError("Expected a boolean")
        if spec["provider"] == "openai_compat" and spec["key_env"] == "OPENROUTER_API_KEY":
            if not spec["model"].endswith(":free") and not (spec.get("host") and spec.get("record_host")):
                raise ValueError("Pin a paid OpenRouter host and require receipts")
        if not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,150}", spec["model"]):
            raise ValueError("Invalid model ID")
        for k in ("rpm", "rpd", "tpm", "max_input_tokens", "max_output_tokens",
                  "max_output_tokens_limit", "timeout_seconds"):
            if k in spec and (type(spec[k]) is not int or spec[k] < 1):
                raise ValueError("Positive integer required for " + k)
        if spec.get("max_output_tokens_limit", spec["max_output_tokens"]) < spec["max_output_tokens"]:
            raise ValueError("Output ceiling below normal budget")
        if spec.get("daily_reset", "rolling") not in ("rolling", "utc", "pacific"):
            raise ValueError("Invalid reset mode")
        if spec.get("schema_mode") not in ("json_schema", "json_object"):
            raise ValueError("Invalid structured output mode")
        for k, limit in (("max_retries", 3), ("max_wait_seconds", 180)):
            if k in spec and (type(spec[k]) is not int or not 0 <= spec[k] <= limit):
                raise ValueError("Invalid retry policy")
        rates = spec.get("usd_per_million", [1, 1])
        if len(rates) != 2 or any(type(v) not in (float, int) or not math.isfinite(v) or v < 0
                                  for v in [*rates, spec.get("daily_usd_estimate_limit", 1)]):
            raise ValueError("Invalid estimate settings")
        if "daily_usd_estimate_limit" in spec and ("usd_per_million" not in spec or min(rates) <= 0):
            raise ValueError("Provide both positive rates to enable the estimate guard")
    for role, name in roles.items():
        if name not in catalog or (role == "describer" and not catalog[name]["vision"]):
            raise ValueError("Unsupported role assignment")
    return roles, catalog


def safe_usage(usage):
    return {k: v for k, v in usage.items() if type(v) is int and 0 <= v < 2**50 and k in {
        "input_tokens", "output_tokens", "prompt_tokens", "completion_tokens", "promptTokenCount",
        "candidatesTokenCount", "thoughtsTokenCount", "total_tokens", "totalTokenCount"}}


class ManagedClient(llm.LLMClient):
    managed = True

    def __init__(self, name, spec, role, scope_id, runs_dir=RUNS_DIR):
        super().__init__(name, spec, cache=False, runs_dir=runs_dir, max_retries=spec.get("max_retries", 2))
        self.role = role
        self.scope_id = scope_id
        self.journal = Journal(runs_dir / "dispatch")

    def dispatch(self, fields, images, task):
        scope = current_scope()
        spec, journal = self.spec, self.journal
        system, user, schema = fields["system"], fields["user"], fields["schema"]
        max_out = fields["max_out"]
        tokens = llm.estimate_tokens(system, user, images=len(images)) + max_out
        key = journal.digest([scope.owner, scope.private, self.scope_id, self.role, task, fields,
                              spec.get("host"), spec.get("omit_temperature")])
        result = llm.LLMResponse(spec["model"], spec["provider"], request_hash=key)
        if tokens - max_out > spec["max_input_tokens"] or tokens > spec["tpm"]:
            result.error = "Input too large for model limits"
            return result
        credential = api_key(spec["key_env"])
        if not credential:
            raise DispatchBlocked("Missing API key for the configured role.")
        if not re.fullmatch(r"(?:C[1-6]|concepts|query|describe|describe_repair|quiz|summary|"
                            r"explain_(?:direct|socratic|hint|practice)|R[0-9]+)", task):
            task = self.role + "_other"
        start = time.perf_counter()
        send = {"gemini": self._gemini, "anthropic": self._anthropic,
                "openai": self._openai, "openai_compat": self._openai}[spec["provider"]]
        for attempt in range(self.max_retries + 1):
            while True:
                reservation = journal.reserve(key, spec, task, tokens, max_out, scope)
                if isinstance(reservation, llm.LLMResponse):
                    return reservation
                if isinstance(reservation, int):
                    break
                if reservation + result.waited_seconds > spec.get("max_wait_seconds", 65):
                    raise DispatchBlocked("Temporary rate limit. Retry after the recorded cooldown.")
                time.sleep(reservation)
                result.waited_seconds += reservation
            self.receipt = self.served_by = None

            def finish(state, until=None):
                result.seconds = time.perf_counter() - start
                receipt = self.receipt if re.fullmatch(r"[A-Za-z0-9._:-]{1,160}", str(self.receipt or "")) else None
                host = self.served_by if re.fullmatch(r"[\w .-]{1,80}", str(self.served_by or "")) else None
                journal.finish(key, reservation, result, spec, state, scope, until, receipt, host)

            try:
                text, reason, usage = send(credential, system, user, schema, images, fields["temperature"], max_out)
                result.usage = safe_usage(usage)
                if spec.get("record_host") and not result.usage:
                    raise ValueError("Missing usage")
                if spec.get("host") and str(self.served_by).casefold() != spec["host"].casefold():
                    raise ValueError("Unexpected serving host")
            except llm.BillingError:
                finish("billing", 253402300799)
                raise DispatchBlocked("Billing blocked. Check provider credits before retrying.") from None
            except llm.AuthenticationError:
                finish("auth")
                raise DispatchBlocked("Provider authentication failed. Check credentials and permissions.") from None
            except llm.QuotaExceeded as exc:
                until = exc.retry_at or llm.daily_window(spec.get("daily_reset", "rolling"), time.time())[1]
                finish("daily", until)
                raise llm.QuotaExceeded("Provider daily quota reached", until) from None
            except llm._Retryable as exc:
                if exc.status != 429:
                    finish("unknown")
                    raise DispatchBlocked("Unconfirmed provider outcome. Reconcile before repeating.") from None
                delay = max(2 ** attempt, exc.retry_after or 0)
                finish("rate", time.time() + delay)
                if attempt == self.max_retries:
                    raise DispatchBlocked("Temporary rate limit. Retry after the recorded cooldown.") from None
                continue
            except requests.ConnectTimeout:
                finish("unsent")
                delay = 2 ** attempt
                if attempt == self.max_retries or result.waited_seconds + delay > spec.get("max_wait_seconds", 65):
                    raise DispatchBlocked("Provider connection timed out before dispatch.") from None
                time.sleep(delay)
                result.waited_seconds += delay
                continue
            except llm._FormatError as exc:
                text = llm._salvage_missing_reasons(exc.failed_generation, schema)
                if text is None:
                    result.error = "Invalid JSON output from provider"
                    finish("invalid")
                    return result
                result.salvaged = True
                reason = "stop"
            except llm._Fatal as exc:
                if str(exc).startswith(("HTTP 400:", "HTTP 404:", "HTTP 413:", "HTTP 422:")):
                    finish("rejected")
                    raise DispatchBlocked("Provider rejected the request. Check model and input limits.") from None
                finish("unknown")
                raise DispatchBlocked("Unconfirmed provider response. Reconcile before repeating.") from None
            except Exception:
                finish("unknown")
                raise DispatchBlocked("Unconfirmed provider outcome. Reconcile before repeating.") from None

            calls.record_usage(spec, result.usage, task)
            if reason not in ("STOP", "stop"):
                result.error = "Incomplete output from provider"
                result.finish_reason = "length" if reason in ("length", "MAX_TOKENS", "max_tokens") else "other"
            else:
                result.finish_reason = reason
                try:
                    parsed = restore_latex_in(llm.parse_json(text)) if schema else {"text": text}
                    if schema:
                        validate(parsed, schema)
                    json.dumps(parsed, allow_nan=False)
                    result.parsed, result.text = parsed, text
                except (ValueError, TypeError, ValidationError, AttributeError):
                    result.error = "Invalid JSON output from provider"
            finish("done" if result.ok else "invalid")
            return result

