"""The Stage 5.5 smoke harness must never leak prompts, bodies or keys.

These tests use a mocked transport. No socket is opened and no live key is required.
"""

from __future__ import annotations

import json

import httpx
import pytest

from app.ai.base import AnalysisRequest, ProviderAuthFailed
from scripts.groq_smoke import (
    AUTHORIZATION_ENV,
    KEY_ENV,
    MODEL,
    Observation,
    ObservingGroqProvider,
    main,
    summarize,
)

RESUME_CANARY = "RESUME_CANARY_SMOKE_7c1e"
TEST_KEY = "gsk_test_placeholder"
VALID_OUTPUT = {
    "score": 77,
    "summary": "Synthetic overlap.",
    "alignment_explanation": "Python and FastAPI appear in both synthetic documents.",
    "findings": [
        {
            "kind": "resume_evidence",
            "category": "matched_skill",
            "label": "Python APIs",
            "detail": "Synthetic resume shows Python API work.",
            "evidence": "Five years building Python APIs.",
        }
    ],
}


def _request_with_canary() -> AnalysisRequest:
    return AnalysisRequest(
        resume_text=f"Five years building Python APIs. {RESUME_CANARY}",
        jd_text="Synthetic JD: Python, FastAPI, MySQL.",
        jd_title="Senior Backend Engineer",
        company_name="Example Corp",
    )


def _provider(ai_settings, handler):
    settings = ai_settings(
        ai_groq_enabled=True,
        groq_api_key=TEST_KEY,
        groq_model=MODEL,
        ai_timeout_seconds=30,
    )
    return ObservingGroqProvider(settings, transport=httpx.MockTransport(handler))


def _success(request: httpx.Request) -> httpx.Response:
    body = {
        "id": "chatcmpl-smoke",
        "object": "chat.completion",
        "model": MODEL,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": json.dumps(VALID_OUTPUT)},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 210, "completion_tokens": 90, "total_tokens": 300},
    }
    return httpx.Response(
        200,
        json=body,
        headers={
            "retry-after": "2",
            "x-ratelimit-remaining-requests": "995",
            "x-ratelimit-reset-requests": "12h",
        },
    )


def test_success_summary_contains_only_safe_metadata(ai_settings):
    provider = _provider(ai_settings, _success)
    output = provider.analyze(_request_with_canary())
    summary = summarize(provider, ok=True, elapsed_ms=12.3, output=output)
    rendered = json.dumps(summary)

    assert summary["ok"] is True
    assert summary["http_status"] == 200
    assert summary["validated_schema"] is True
    assert summary["score"] == 77
    assert summary["finding_count"] == 1
    assert summary["usage"] == {
        "prompt_tokens": 210,
        "completion_tokens": 90,
        "total_tokens": 300,
    }
    assert summary["rate_limit_headers"]["x-ratelimit-remaining-requests"] == "995"
    assert summary["rate_limit_headers"]["retry-after"] == "2"

    assert RESUME_CANARY not in rendered
    assert TEST_KEY not in rendered
    assert "Synthetic overlap." not in rendered
    assert "messages" not in rendered


def test_error_summary_names_the_typed_error_and_leaks_nothing(ai_settings):
    def unauthorized(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={"error": {"message": f"bad {RESUME_CANARY} {TEST_KEY}"}},
        )

    provider = _provider(ai_settings, unauthorized)
    with pytest.raises(ProviderAuthFailed) as caught:
        provider.analyze(_request_with_canary())

    summary = summarize(provider, ok=False, elapsed_ms=5.0, error=caught.value)
    rendered = json.dumps(summary)

    assert summary["ok"] is False
    assert summary["http_status"] == 401
    assert summary["error_type"] == "ProviderAuthFailed"
    assert summary["error_code"] == "provider_auth_failed"
    assert RESUME_CANARY not in rendered
    assert TEST_KEY not in rendered
    assert "bad " not in rendered


def test_harness_refuses_without_explicit_authorization(monkeypatch, capsys):
    monkeypatch.delenv(AUTHORIZATION_ENV, raising=False)
    monkeypatch.setenv(KEY_ENV, TEST_KEY)

    assert main() == 2
    assert AUTHORIZATION_ENV in capsys.readouterr().err


def test_harness_refuses_without_a_key(monkeypatch, capsys):
    monkeypatch.setenv(AUTHORIZATION_ENV, "1")
    monkeypatch.delenv(KEY_ENV, raising=False)

    assert main() == 2
    assert KEY_ENV in capsys.readouterr().err


def test_observation_defaults_are_empty():
    observation = Observation()

    assert observation.status is None
    assert observation.headers == {}
    assert observation.usage == {}
