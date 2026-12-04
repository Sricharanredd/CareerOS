r"""Isolated, synthetic-only Groq smoke test.

This is an operator tool, never imported by the application. It does not touch the database,
the FastAPI app, the router, or the privacy gate. It constructs the real ``GroqProvider`` with an
explicit in-memory ``Settings`` object and sends one synthetic request.

Safety rails:

- refuses to run unless ``GROQ_SMOKE_AUTHORIZED=1`` is set in the process environment;
- reads the key only from ``GROQ_API_KEY`` and never prints or writes it;
- never prints the prompt, the raw response body, or the resume/JD text;
- prints only status, documented rate-limit headers, integer token counts, latency, and the
  adapter's fixed typed-error fields;
- makes exactly one ``analyze()`` call and never retries.

Usage (PowerShell, from ``backend``, key exported for that one process only):

    $env:GROQ_API_KEY = "gsk_..."   # then clear the shell history
    $env:GROQ_SMOKE_AUTHORIZED = "1"
    .\.venv\Scripts\python.exe -m scripts.groq_smoke

The key is accepted only from the process environment. Do not commit it, paste it into chat, or
write it to a tracked file. Groq remains unapproved: this tool proves API behaviour, not privacy
eligibility.
"""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.ai.base import AnalysisRequest, ProviderError
from app.ai.groq import GroqProvider
from app.ai.output import AnalysisOutput
from app.core.config import Settings

AUTHORIZATION_ENV = "GROQ_SMOKE_AUTHORIZED"
KEY_ENV = "GROQ_API_KEY"
MODEL = "openai/gpt-oss-120b"
MAX_TIMEOUT_SECONDS = 30

SYNTHETIC_RESUME = (
    "Jordan Example. Example candidate with five years building Python APIs using FastAPI "
    "and MySQL. Example Employer, 2021-2026. Education: Example University."
)
SYNTHETIC_JD = (
    "Senior Backend Engineer at Example Corp. Required: Python, FastAPI, MySQL, API design."
)
SYNTHETIC_TITLE = "Senior Backend Engineer"
SYNTHETIC_COMPANY = "Example Corp"

RATE_LIMIT_HEADERS = (
    "retry-after",
    "x-ratelimit-limit-requests",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-reset-requests",
    "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-tokens",
)
USAGE_FIELDS = ("prompt_tokens", "completion_tokens", "total_tokens")


@dataclass
class Observation:
    """Only safe response metadata: no body, prompt, or credential."""

    status: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)


class ObservingGroqProvider(GroqProvider):
    """Captures status/headers/usage without changing adapter behaviour."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.observation = Observation()

    def _post(self, payload: dict[str, Any]) -> httpx.Response:
        response = super()._post(payload)
        self.observation = Observation(
            status=response.status_code,
            headers={key.lower(): value for key, value in response.headers.items()},
            usage=_usage(response),
        )
        return response


def _usage(response: httpx.Response) -> dict[str, int]:
    """Integer token counts only; the parsed body is discarded immediately."""
    try:
        body = response.json()
    except ValueError:
        return {}
    if not isinstance(body, dict):
        return {}
    usage = body.get("usage")
    if not isinstance(usage, dict):
        return {}
    return {
        key: usage[key]
        for key in USAGE_FIELDS
        if isinstance(usage.get(key), int) and not isinstance(usage.get(key), bool)
    }


def summarize(
    provider: ObservingGroqProvider,
    *,
    ok: bool,
    elapsed_ms: float,
    output: AnalysisOutput | None = None,
    error: ProviderError | None = None,
) -> dict[str, Any]:
    """Build a printable summary that cannot contain the key, prompt, or body."""
    observation = provider.observation
    summary: dict[str, Any] = {
        "ok": ok,
        "provider": provider.name,
        "model": provider.model,
        "synthetic_only": True,
        "http_status": observation.status,
        "rate_limit_headers": {
            key: value for key, value in observation.headers.items() if key in RATE_LIMIT_HEADERS
        },
        "usage": observation.usage,
        "elapsed_ms": round(elapsed_ms, 1),
    }
    if ok and output is not None:
        summary["validated_schema"] = True
        summary["score"] = output.score
        summary["finding_count"] = len(output.findings)
    else:
        summary["error_type"] = type(error).__name__ if error is not None else "Unknown"
        summary["error_code"] = getattr(error, "code", None)
        summary["error_message"] = str(error) if error is not None else ""
    return summary


def _request() -> AnalysisRequest:
    return AnalysisRequest(
        resume_text=SYNTHETIC_RESUME,
        jd_text=SYNTHETIC_JD,
        jd_title=SYNTHETIC_TITLE,
        company_name=SYNTHETIC_COMPANY,
    )


def main() -> int:
    if os.environ.get(AUTHORIZATION_ENV) != "1":
        print(
            f"Refused: set {AUTHORIZATION_ENV}=1 and {KEY_ENV} for a single authorized run.",
            file=sys.stderr,
        )
        return 2
    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        print(
            f"Refused: {KEY_ENV} is not set in this process environment.",
            file=sys.stderr,
        )
        return 2

    settings = Settings(
        ai_groq_enabled=True,
        groq_api_key=key,
        groq_model=MODEL,
        ai_timeout_seconds=MAX_TIMEOUT_SECONDS,
    )
    provider = ObservingGroqProvider(settings)

    started = time.monotonic()
    try:
        output = provider.analyze(_request())
    except ProviderError as error:
        summary = summarize(
            provider,
            ok=False,
            elapsed_ms=(time.monotonic() - started) * 1000,
            error=error,
        )
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 1

    summary = summarize(
        provider,
        ok=True,
        elapsed_ms=(time.monotonic() - started) * 1000,
        output=output,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
