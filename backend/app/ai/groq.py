"""Groq adapter (OpenAI-compatible ``/openai/v1/chat/completions``).

One HTTP request per ``analyze()`` call; retries and admission stay in ``app.ai.retry``.
The adapter is implemented but not privacy-approved. Constructing it requires
``AI_GROQ_ENABLED=true`` and a ``gsk_`` key, and the router still refuses to select Groq
until the registry carries ``resume_pii`` approval and a privacy verification date.

Evidence used (official Groq docs, read 2026-12-01; re-checked 2026-12-01 for Stage 5.4):

- ``https://console.groq.com/docs/api-reference`` — chat completion request/response shape,
  ``max_completion_tokens`` and the ``usage`` token counts.
- ``https://console.groq.com/docs/structured-outputs`` — JSON Schema response format; GPT-OSS
  120B supports both strict and best-effort modes.
- ``https://console.groq.com/docs/rate-limits`` — 429, ``retry-after`` and the documented
  meaning of each ``x-ratelimit-*`` header (``remaining-requests`` and ``reset-requests`` are
  always RPD).
- ``https://console.groq.com/docs/errors`` — status-code meanings. There is no documented
  "quota exhausted" error code; daily exhaustion below is inferred from the documented RPD
  header pair, never from a bare 429.
- ``https://console.groq.com/docs/legal/services-agreement`` — §4.2 retention, ZDR and
  training prohibition.
- ``https://console.groq.com/docs/legal/customer-data-processing-addendum`` — DPA covering
  Inputs/Outputs, including Personal Data.

``shortcut:`` structured output uses ``strict: false`` because ``AnalysisOutput`` has an
optional ``evidence`` field and Groq strict mode requires every field to be required. The
shared validator enforces the Pydantic model. Upgrade to ``strict: true`` if the output model
becomes fully required.
"""

from __future__ import annotations

import logging
import re
from dataclasses import replace
from typing import Any

import httpx

from app.ai.base import (
    AnalysisProvider,
    AnalysisRequest,
    ProviderAuthFailed,
    ProviderBlocked,
    ProviderEmptyOutput,
    ProviderError,
    ProviderInvalidModel,
    ProviderInvalidOutput,
    ProviderJsonParseError,
    ProviderNetworkError,
    ProviderPermissionDenied,
    ProviderQuotaExhausted,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUnsupportedCapability,
)
from app.ai.models import get_model
from app.ai.output import AnalysisOutput
from app.ai.prompts import build_prompt, build_repair_prompt
from app.ai.quota import (
    QUOTA_EXHAUSTED_MESSAGE,
    UNKNOWN_SOURCE,
    QuotaObservation,
    QuotaScope,
    quota_store,
)
from app.ai.repair import validate_or_repair
from app.core.config import Settings

logger = logging.getLogger("careeros.ai")

ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
RETRYABLE_STATUS = {500, 502, 503, 504}
CAPACITY_STATUS = {498}  # documented Flex-tier capacity, safe to retry
MAX_REPAIRS = 0
MAX_OUTPUT_TOKENS = 4096
PROMPT_OVERHEAD_TOKENS = 512
CHARS_PER_TOKEN = 4
OUTPUT_SCHEMA = AnalysisOutput.model_json_schema()

UNAVAILABLE_MESSAGE = "The AI provider is temporarily unavailable. Try again in a moment."
TIMEOUT_MESSAGE = "The AI provider took too long to respond. Try again or shorten the inputs."
AUTH_MESSAGE = "The AI provider rejected the API credentials."
RATE_MESSAGE = "The AI provider is rate-limiting requests. Try again shortly."
BLOCKED_MESSAGE = "The AI provider refused to process this content."
REJECTED_MESSAGE = "The AI provider rejected the request."
EMPTY_MESSAGE = "The AI provider returned no usable content."
UNEXPECTED_MESSAGE = "The AI provider returned an unexpected response."
TOO_LARGE_MESSAGE = "This resume is too long for the configured AI model. Shorten it and try again."
PERMISSION_MESSAGE = "The AI provider denied access to this account or model."
NETWORK_MESSAGE = "The AI provider could not be reached."
INVALID_MODEL_MESSAGE = "The configured AI model is not available from the provider."
CAPABILITY_MESSAGE = "The configured AI model does not support the required capability."
DISABLED_MESSAGE = "Groq is not enabled."
CONFIGURED_MESSAGE = "Groq is not configured."

# ``x-ratelimit-reset-requests`` looks like ``2m59.56s`` or ``7.66s``.
_DURATION_PART = re.compile(r"(?P<value>\d+(?:\.\d+)?)(?P<unit>ms|h|m|s)")
_DURATION_UNITS = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}


class GroqProvider(AnalysisProvider):
    name = "groq"
    scope = "account"  # Groq applies limits at the organization level.

    def __init__(self, settings: Settings, *, transport: httpx.BaseTransport | None = None) -> None:
        if not getattr(settings, "ai_groq_enabled", False):
            raise ProviderUnavailable(DISABLED_MESSAGE)
        key = getattr(settings, "groq_api_key", None)
        if not key or key != key.strip() or not key.startswith("gsk_"):
            raise ProviderUnavailable(CONFIGURED_MESSAGE)
        self._key = key
        self.model = getattr(settings, "groq_model", "openai/gpt-oss-120b")
        self._timeout = getattr(settings, "ai_timeout_seconds", 90)
        self._transport = transport

    def analyze(self, request: AnalysisRequest) -> AnalysisOutput:
        self._require_budget(request)
        prompt = build_prompt(
            resume_text=request.resume_text,
            jd_text=request.jd_text,
            jd_title=request.jd_title,
            company_name=request.company_name,
        )
        raw = self._generate(prompt)
        return validate_or_repair(
            raw,
            lambda hint: self._generate(build_repair_prompt(prompt, hint), temperature=0.0),
            provider_name=self.name,
            max_repairs=MAX_REPAIRS,
        )

    def _require_budget(self, request: AnalysisRequest) -> None:
        """Fail rather than silently truncate. JD tail is included in the estimate too."""
        spec = get_model(self.name, self.model)
        context = spec.context_tokens if spec else None
        if context is None:
            raise ProviderUnsupportedCapability(CAPABILITY_MESSAGE)
        estimate = (
            (len(request.resume_text) + len(request.jd_text)) // CHARS_PER_TOKEN
            + PROMPT_OVERHEAD_TOKENS
        )
        if estimate > context - MAX_OUTPUT_TOKENS:
            raise ProviderError(TOO_LARGE_MESSAGE, code="resume_too_large_for_provider")

    def _generate(self, prompt: str, *, temperature: float = 0.2) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_completion_tokens": MAX_OUTPUT_TOKENS,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "careeros_analysis",
                    "strict": False,
                    "schema": OUTPUT_SCHEMA,
                },
            },
        }
        response = self._post(payload)
        observation = _record_quota(response, self.name, self.model, self.scope)
        return _interpret(response, observation, provider=self.name, model=self.model)

    def _post(self, payload: dict[str, Any]) -> httpx.Response:
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                return client.post(
                    ENDPOINT,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {self._key}",
                        "Content-Type": "application/json",
                    },
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeout(TIMEOUT_MESSAGE) from exc
        except httpx.HTTPError as exc:
            raise ProviderNetworkError(NETWORK_MESSAGE) from exc


def parse_groq_quota_headers(
    headers: Any, now: float, *, status_code: int = 429
) -> QuotaObservation:
    """Parse only documented Groq rate-limit evidence.

    ``x-ratelimit-remaining-requests`` is documented as Requests Per Day, so zero is a
    confirmed daily exhaustion only when the reset duration is also present. A 429 without
    that evidence stays a short rate limit; not every 429 means the account is out of quota.
    """
    lowered = {str(key).lower(): value for key, value in headers.items()}
    remaining = _non_negative_int(lowered.get("x-ratelimit-remaining-requests"))
    limit = _non_negative_int(lowered.get("x-ratelimit-limit-requests"))
    reset_seconds = _parse_duration(lowered.get("x-ratelimit-reset-requests"))
    retry_after = _non_negative_float(lowered.get("retry-after"))

    if remaining is None and limit is None and reset_seconds is None and retry_after is None:
        return QuotaObservation()

    resets_at = now + reset_seconds if reset_seconds is not None else None
    # A zero remaining count without a reset time is not actionable: recording it would
    # block admission forever. Treat it as a short rate limit instead.
    usable_remaining = remaining if remaining is None or remaining > 0 or resets_at else None
    observation = QuotaObservation(
        remaining=usable_remaining,
        limit=limit,
        unit="requests" if usable_remaining is not None or limit is not None else None,
        resets_at=resets_at,
        retry_after_seconds=retry_after,
        source=(
            "groq_ratelimit_headers"
            if usable_remaining is not None or limit is not None or resets_at is not None
            else "retry_after"
        ),
    )
    if status_code == 429 and remaining == 0 and resets_at is not None:
        observation = replace(
            observation,
            exhausted=True,
            exhausted_until=resets_at,
            retry_after_seconds=reset_seconds,
        )
    return observation


def _record_quota(
    response: httpx.Response, provider: str, model: str, scope: QuotaScope
) -> QuotaObservation:
    """Quota is a side observation: a recorder bug must never fail an analysis."""
    try:
        observation = parse_groq_quota_headers(
            response.headers, quota_store.now(), status_code=response.status_code
        )
    except Exception:  # pragma: no cover - defensive
        logger.exception("quota observation failed", extra={"provider": provider})
        return QuotaObservation()
    try:
        if observation.source != UNKNOWN_SOURCE:
            quota_store.observe(provider, model, scope, observation)
        elif response.status_code < 400:
            quota_store.observe_success(provider, model, scope)
    except Exception:  # pragma: no cover - defensive
        logger.exception("quota observation failed", extra={"provider": provider})
    return observation


def _interpret(
    response: httpx.Response, observation: QuotaObservation, *, provider: str, model: str
) -> str:
    status = response.status_code
    if status == 429:
        if observation.exhausted:
            raise ProviderQuotaExhausted(
                QUOTA_EXHAUSTED_MESSAGE,
                retry_after_seconds=observation.retry_after_seconds,
            )
        raise ProviderRateLimited(
            RATE_MESSAGE, retry_after_seconds=observation.retry_after_seconds
        )
    if status == 401:
        raise ProviderAuthFailed(AUTH_MESSAGE)
    if status == 403:
        raise ProviderPermissionDenied(PERMISSION_MESSAGE)
    if status == 404:
        raise ProviderInvalidModel(INVALID_MODEL_MESSAGE)
    if status == 413:
        raise ProviderError(TOO_LARGE_MESSAGE, code="resume_too_large_for_provider")
    if status in RETRYABLE_STATUS or status in CAPACITY_STATUS:
        raise ProviderUnavailable(UNAVAILABLE_MESSAGE)
    if status in {400, 422}:
        raise ProviderError(REJECTED_MESSAGE, code="provider_rejected")
    if status >= 400:
        raise ProviderError(REJECTED_MESSAGE, code="provider_rejected")
    if status < 200 or status >= 300:
        raise ProviderError(UNEXPECTED_MESSAGE, code="provider_rejected")

    try:
        body = response.json()
    except ValueError as exc:
        raise ProviderJsonParseError(UNEXPECTED_MESSAGE) from exc
    if not isinstance(body, dict):
        raise ProviderInvalidOutput(UNEXPECTED_MESSAGE)

    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ProviderEmptyOutput(EMPTY_MESSAGE)
    choice = choices[0]
    if not isinstance(choice, dict):
        raise ProviderInvalidOutput(UNEXPECTED_MESSAGE)

    message = choice.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str) and content.strip():
        _log_usage(body, provider, model)
        return content
    if choice.get("finish_reason") == "content_filter":
        raise ProviderBlocked(BLOCKED_MESSAGE)
    raise ProviderEmptyOutput(EMPTY_MESSAGE)


def _log_usage(body: dict[str, Any], provider: str, model: str) -> None:
    """Token counts only; prompt and completion content are never logged."""
    usage = body.get("usage")
    if not isinstance(usage, dict):
        return
    fields = {
        key: usage[key]
        for key in ("prompt_tokens", "completion_tokens", "total_tokens")
        if isinstance(usage.get(key), int) and not isinstance(usage.get(key), bool)
    }
    if fields:
        logger.info("provider usage", extra={"provider": provider, "model": model, **fields})


def _non_negative_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        parsed = int(float(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


def _non_negative_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 and parsed != float("inf") else None


def _parse_duration(value: str | None) -> float | None:
    """Parse Groq's ``2m59.56s`` reset durations. Unknown text stays unknown."""
    if not value:
        return None
    matches = list(_DURATION_PART.finditer(value))
    if not matches:
        return None
    total = 0.0
    for match in matches:
        total += float(match.group("value")) * _DURATION_UNITS[match.group("unit")]
    return total
