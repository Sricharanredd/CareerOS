"""Shared validate/repair loop for provider responses.

Lifted out of ``gemini.py`` without changing its behaviour: one attempt, then at most
``max_repairs`` regenerations with a validation hint, then a terminal provider error.

Diagnostics attached here are structural only: field paths, Pydantic error types, JSON
error positions and character counts. Raw provider text, prompts and input documents are
never copied into an error or a log line.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from app.ai.base import (
    ProviderEmptyOutput,
    ProviderInvalidOutput,
    ProviderJsonParseError,
    ProviderSchemaError,
    ProviderTruncatedOutput,
    ProviderUnsupportedFormat,
)
from app.ai.output import AnalysisOutput

logger = logging.getLogger("careeros.ai")

INVALID_JSON_MESSAGE = "The AI response was not valid JSON. Retry the analysis."
INVALID_SCHEMA_MESSAGE = (
    "The AI response did not match the required analysis structure. Retry the analysis."
)
EMPTY_OUTPUT_MESSAGE = "The AI provider returned an empty response. Retry the analysis."
TRUNCATED_OUTPUT_MESSAGE = "The AI response was cut off before it finished. Retry the analysis."
UNSUPPORTED_FORMAT_MESSAGE = (
    "The AI provider returned an unsupported response format. Retry the analysis."
)

_FENCED = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.IGNORECASE | re.DOTALL)
_MAX_ISSUES = 10


def validate_or_repair(
    raw: str,
    regenerate: Callable[[str], str],
    *,
    provider_name: str,
    max_repairs: int = 0,
) -> AnalysisOutput:
    """Parse ``raw`` into ``AnalysisOutput``, asking the provider to fix it when allowed.

    ``regenerate`` receives a short hint describing what failed and returns new raw text.
    Adapters start with ``max_repairs=0``: a different provider is a better repair than a
    second prompt. Gemini keeps its historical single repair.
    """
    text = raw
    for attempt in range(max_repairs + 1):
        try:
            data = _load_json(text)
        except ProviderInvalidOutput as exc:
            if attempt == max_repairs:
                raise
            logger.warning(
                "analysis output was not usable JSON",
                extra={"provider": provider_name, "code": exc.code},
            )
            text = regenerate(_describe_validation_error(exc))
            continue
        try:
            return AnalysisOutput.model_validate(data)
        except ValidationError as exc:
            if attempt == max_repairs:
                raise ProviderSchemaError(
                    INVALID_SCHEMA_MESSAGE,
                    code=_schema_code(exc),
                    diagnostics=_schema_diagnostics(exc, text),
                ) from exc
            logger.warning("analysis output failed validation", extra={"provider": provider_name})
            text = regenerate(_describe_validation_error(exc))
    raise AssertionError("unreachable")  # pragma: no cover


def _load_json(raw: str) -> dict[str, Any]:
    text = _json_candidate(raw)
    if not text:
        raise ProviderEmptyOutput(
            EMPTY_OUTPUT_MESSAGE,
            diagnostics={"stage": "empty", "raw_chars": len(raw)},
        )
    try:
        data, _ = json.JSONDecoder().raw_decode(text)
    except json.JSONDecodeError as exc:
        truncated = _looks_truncated(text)
        message = TRUNCATED_OUTPUT_MESSAGE if truncated else INVALID_JSON_MESSAGE
        error = ProviderTruncatedOutput if truncated else ProviderJsonParseError
        raise error(
            message,
            diagnostics={
                "stage": "json",
                "raw_chars": len(text),
                "reason": exc.msg[:120],
                "line": exc.lineno,
                "column": exc.colno,
                "truncated": truncated,
            },
        ) from exc
    if not isinstance(data, dict):
        raise ProviderUnsupportedFormat(
            UNSUPPORTED_FORMAT_MESSAGE,
            diagnostics={
                "stage": "format",
                "raw_chars": len(text),
                "json_type": type(data).__name__,
            },
        )
    return data


def _json_candidate(raw: str) -> str:
    """Return the JSON payload from a bare, fenced or lightly wrapped response."""
    text = raw.strip()
    match = _FENCED.search(text)
    if match:
        text = match.group(1).strip()
    if text.startswith(("{", "[")):
        return text

    starts = [index for index in (text.find("{"), text.find("[")) if index >= 0]
    if not starts:
        return text
    return text[min(starts) :]


def _looks_truncated(text: str) -> bool:
    """Cheap balance scan: an unclosed object/array or string means the reply was cut off."""
    if not text.startswith(("{", "[")):
        return False
    depth = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
    return depth > 0 or in_string or escaped


def _schema_code(exc: ValidationError) -> str | None:
    """A response that is only missing required fields is a distinct, clearer failure."""
    errors = exc.errors()
    if errors and all(error.get("type") == "missing" for error in errors):
        return "missing_fields"
    return None


def _schema_diagnostics(exc: ValidationError, text: str) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    for error in exc.errors()[:_MAX_ISSUES]:
        location = ".".join(str(part) for part in error.get("loc", ())) or "(root)"
        issues.append({"loc": location, "type": str(error.get("type", "unknown"))})
    return {
        "stage": "schema",
        "raw_chars": len(text),
        "issue_count": len(exc.errors()),
        "issues": issues,
    }


def _describe_validation_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()[:8]
        )
    return str(exc)[:400]
