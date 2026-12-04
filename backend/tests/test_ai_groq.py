"""Groq adapter behaviour against mocked HTTP. No live call, key or quota is used."""

from __future__ import annotations

import json

import httpx
import pytest

from app.ai.base import (
    AnalysisRequest,
    ProviderAuthFailed,
    ProviderBlocked,
    ProviderError,
    ProviderInvalidModel,
    ProviderInvalidOutput,
    ProviderJsonParseError,
    ProviderNetworkError,
    ProviderPermissionDenied,
    ProviderQuotaExhausted,
    ProviderRateLimited,
    ProviderSchemaError,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUnsupportedCapability,
)
from app.ai.groq import (
    AUTH_MESSAGE,
    CONFIGURED_MESSAGE,
    DISABLED_MESSAGE,
    NETWORK_MESSAGE,
    PERMISSION_MESSAGE,
    GroqProvider,
    parse_groq_quota_headers,
)
from app.ai.health import InMemoryHealthStore
from app.ai.quota import quota_store
from app.ai.retry import analyze_with_retry
from app.ai.router import build_decision, classify_failover

MODEL = "openai/gpt-oss-120b"
RESUME_MARKER = "RESUME_CANARY_GROQ_9a4f"
TEST_KEY = "gsk_test_placeholder"

VALID_OUTPUT = {
    "score": 81,
    "summary": "Strong backend overlap.",
    "alignment_explanation": "Python and FastAPI appear in both documents.",
    "findings": [
        {
            "kind": "resume_evidence",
            "category": "matched_skill",
            "label": "Python APIs",
            "detail": "The resume shows production Python API work.",
            "evidence": "Five years building Python APIs with FastAPI.",
        }
    ],
}


def _request(**overrides) -> AnalysisRequest:
    values = {
        "resume_text": "Five years building Python APIs with FastAPI. " + RESUME_MARKER,
        "jd_text": "Senior backend role. Required: Python, FastAPI, MySQL.",
        "jd_title": "Senior Backend Engineer",
        "company_name": "Northstar Labs",
    }
    values.update(overrides)
    return AnalysisRequest(**values)


def _provider(ai_settings, handler, **overrides):
    calls: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    values = {
        "ai_groq_enabled": True,
        "groq_api_key": TEST_KEY,
        "groq_model": MODEL,
    }
    values.update(overrides)
    provider = GroqProvider(ai_settings(**values), transport=httpx.MockTransport(record))
    return provider, calls


def _body(content: object, *, usage: dict | None = None, finish: str = "stop") -> dict:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "model": MODEL,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": finish,
            }
        ],
        "usage": usage
        or {"prompt_tokens": 120, "completion_tokens": 80, "total_tokens": 200},
    }


def _respond(payload: dict, status: int = 200, headers: dict | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=payload, headers=headers)

    return handler


def test_disabled_provider_fails_before_any_http_call(ai_settings):
    with pytest.raises(ProviderUnavailable) as error:
        GroqProvider(
            ai_settings(ai_groq_enabled=False, groq_api_key=TEST_KEY),
            transport=httpx.MockTransport(_respond({})),
        )
    assert str(error.value) == DISABLED_MESSAGE


@pytest.mark.parametrize("key", [None, "", "not-a-groq-key", " gsk_test_placeholder "])
def test_missing_or_malformed_key_fails_before_any_http_call(ai_settings, key):
    with pytest.raises(ProviderUnavailable) as error:
        GroqProvider(
            ai_settings(ai_groq_enabled=True, groq_api_key=key),
            transport=httpx.MockTransport(_respond({})),
        )
    assert str(error.value) == CONFIGURED_MESSAGE


def test_successful_json_response_is_validated(ai_settings):
    provider, calls = _provider(ai_settings, _respond(_body(json.dumps(VALID_OUTPUT))))
    output = provider.analyze(_request())

    assert output.score == 81
    assert output.findings[0].label == "Python APIs"
    assert len(calls) == 1


def test_request_uses_documented_endpoint_and_structured_output(ai_settings):
    provider, calls = _provider(ai_settings, _respond(_body(json.dumps(VALID_OUTPUT))))
    provider.analyze(_request())

    request = calls[0]
    payload = json.loads(request.content)
    assert request.method == "POST"
    assert request.url.scheme == "https"
    assert request.url.host == "api.groq.com"
    assert request.url.path == "/openai/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {TEST_KEY}"
    assert request.headers["content-type"] == "application/json"
    assert payload["model"] == MODEL
    assert payload["max_completion_tokens"] == 4096
    assert payload["temperature"] == 0.2
    assert payload["response_format"]["type"] == "json_schema"
    assert payload["response_format"]["json_schema"]["strict"] is False
    assert "properties" in payload["response_format"]["json_schema"]["schema"]
    assert RESUME_MARKER in payload["messages"][0]["content"]


def test_authentication_failure_is_not_retried_and_does_not_leak(ai_settings):
    provider, calls = _provider(
        ai_settings,
        _respond({"error": {"message": f"bad key {TEST_KEY}"}}, status=401),
    )
    with pytest.raises(ProviderAuthFailed) as error:
        provider.analyze(_request())
    assert str(error.value) == AUTH_MESSAGE
    assert TEST_KEY not in str(error.value)
    assert len(calls) == 1


def test_forbidden_is_permission_not_authentication(ai_settings):
    provider, _ = _provider(
        ai_settings, _respond({"error": {"message": "not allowed"}}, status=403)
    )
    with pytest.raises(ProviderPermissionDenied) as error:
        provider.analyze(_request())
    assert not isinstance(error.value, ProviderAuthFailed)
    assert str(error.value) == PERMISSION_MESSAGE


def test_missing_model_is_typed(ai_settings):
    provider, calls = _provider(ai_settings, _respond({"error": {}}, status=404))
    with pytest.raises(ProviderInvalidModel):
        provider.analyze(_request())
    assert len(calls) == 1


def test_rate_limit_preserves_retry_after(ai_settings):
    provider, _ = _provider(
        ai_settings,
        _respond({"error": {"type": "rate_limit_exceeded"}}, status=429, headers={"retry-after": "30"}),
    )
    with pytest.raises(ProviderRateLimited) as error:
        provider.analyze(_request())
    assert error.value.retry_after_seconds == 30.0
    assert error.value.code == "provider_rate_limited"


def test_rate_limit_without_header_leaves_retry_after_unknown(ai_settings):
    provider, _ = _provider(ai_settings, _respond({"error": {}}, status=429))
    with pytest.raises(ProviderRateLimited) as error:
        provider.analyze(_request())
    assert error.value.retry_after_seconds is None


def test_daily_request_quota_exhaustion_is_distinct_from_a_short_rate_limit(ai_settings):
    headers = {
        "retry-after": "30",
        "x-ratelimit-remaining-requests": "0",
        "x-ratelimit-limit-requests": "1000",
        "x-ratelimit-reset-requests": "2m59.56s",
    }
    provider, _ = _provider(
        ai_settings,
        _respond({"error": {"type": "rate_limit_exceeded"}}, status=429, headers=headers),
    )
    with pytest.raises(ProviderQuotaExhausted) as error:
        provider.analyze(_request())
    assert error.value.code == "provider_quota_exhausted"
    assert error.value.retry_after_seconds == pytest.approx(179.56)
    assert quota_store.get("groq", MODEL, "account").state == "exhausted"


def test_zero_remaining_without_a_reset_is_not_permanent_exhaustion(ai_settings):
    provider, _ = _provider(
        ai_settings,
        _respond(
            {"error": {"type": "rate_limit_exceeded"}},
            status=429,
            headers={"x-ratelimit-remaining-requests": "0", "retry-after": "10"},
        ),
    )
    with pytest.raises(ProviderRateLimited) as error:
        provider.analyze(_request())
    assert not isinstance(error.value, ProviderQuotaExhausted)
    assert error.value.retry_after_seconds == 10.0


def test_token_per_minute_limit_is_not_daily_quota_exhaustion(ai_settings):
    # ``remaining-tokens`` is TPM and resets in seconds; only ``remaining-requests`` is RPD.
    provider, _ = _provider(
        ai_settings,
        _respond(
            {"error": {"type": "tokens"}},
            status=429,
            headers={
                "retry-after": "7.66",
                "x-ratelimit-remaining-requests": "900",
                "x-ratelimit-remaining-tokens": "0",
                "x-ratelimit-reset-tokens": "7.66s",
                "x-ratelimit-reset-requests": "2h",
            },
        ),
    )
    with pytest.raises(ProviderRateLimited) as error:
        provider.analyze(_request())
    assert not isinstance(error.value, ProviderQuotaExhausted)
    assert error.value.retry_after_seconds == 7.66
    assert quota_store.get("groq", MODEL, "account").state != "exhausted"


def test_success_records_the_documented_daily_remaining_count(ai_settings):
    headers = {"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "30s"}
    provider, _ = _provider(
        ai_settings, _respond(_body(json.dumps(VALID_OUTPUT)), headers=headers)
    )
    provider.analyze(_request())

    assert quota_store.get("groq", MODEL, "account").state == "exhausted"


def test_malformed_json_fails_without_a_repair_attempt(ai_settings):
    provider, calls = _provider(ai_settings, _respond(_body("this is not json")))
    with pytest.raises(ProviderJsonParseError) as error:
        provider.analyze(_request())
    assert error.value.code == "invalid_json"
    assert len(calls) == 1


def test_missing_fields_fail_validation(ai_settings):
    provider, calls = _provider(ai_settings, _respond(_body('{"score": 81}')))
    with pytest.raises(ProviderSchemaError) as error:
        provider.analyze(_request())
    assert error.value.code == "missing_fields"
    assert RESUME_MARKER not in str(error.value)
    assert len(calls) == 1


def test_empty_response_is_rejected(ai_settings):
    provider, _ = _provider(ai_settings, _respond(_body("   ")))
    with pytest.raises(ProviderInvalidOutput):
        provider.analyze(_request())


def test_content_filter_is_blocked(ai_settings):
    provider, _ = _provider(
        ai_settings,
        _respond(_body(None, finish="content_filter")),
    )
    with pytest.raises(ProviderBlocked):
        provider.analyze(_request())


def test_usage_metadata_is_logged_without_content(ai_settings, caplog):
    caplog.set_level("INFO", logger="careeros.ai")
    provider, _ = _provider(ai_settings, _respond(_body(json.dumps(VALID_OUTPUT))))
    provider.analyze(_request())

    usage = [record for record in caplog.records if record.getMessage() == "provider usage"]
    assert usage
    assert usage[0].provider == "groq"
    assert usage[0].prompt_tokens == 120
    assert usage[0].completion_tokens == 80
    assert usage[0].total_tokens == 200
    assert RESUME_MARKER not in caplog.text
    assert TEST_KEY not in caplog.text


def test_timeout_is_typed_and_fixed_text(ai_settings):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    provider, _ = _provider(ai_settings, handler)
    with pytest.raises(ProviderTimeout) as error:
        provider.analyze(_request())
    assert RESUME_MARKER not in str(error.value)


def test_network_failure_is_typed_and_fixed_text(ai_settings):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"connect failed {RESUME_MARKER} {TEST_KEY}", request=request)

    provider, calls = _provider(ai_settings, handler)
    with pytest.raises(ProviderNetworkError) as error:
        provider.analyze(_request())
    assert error.value.code == "provider_network_error"
    assert str(error.value) == NETWORK_MESSAGE
    assert RESUME_MARKER not in str(error.value)
    assert TEST_KEY not in str(error.value)
    assert len(calls) == 1


@pytest.mark.parametrize("status", [498, 500, 502, 503, 504])
def test_capacity_and_server_errors_are_unavailable(ai_settings, status):
    provider, _ = _provider(ai_settings, _respond({"error": {}}, status=status))
    with pytest.raises(ProviderUnavailable):
        provider.analyze(_request())


def test_bad_request_does_not_echo_the_provider_body(ai_settings):
    provider, _ = _provider(
        ai_settings,
        _respond(
            {"error": {"message": f"invalid {RESUME_MARKER} {TEST_KEY}"}},
            status=400,
        ),
    )
    with pytest.raises(ProviderError) as error:
        provider.analyze(_request())
    assert error.value.code == "provider_rejected"
    assert RESUME_MARKER not in str(error.value)
    assert TEST_KEY not in str(error.value)


def test_request_too_large_is_a_capability_failure(ai_settings):
    provider, _ = _provider(ai_settings, _respond({"error": {}}, status=413))
    with pytest.raises(ProviderError) as error:
        provider.analyze(_request())
    assert error.value.code == "resume_too_large_for_provider"
    assert classify_failover(error.value) == "capability"


def test_oversized_input_fails_before_any_http_call(ai_settings):
    provider, calls = _provider(ai_settings, _respond(_body(json.dumps(VALID_OUTPUT))))
    with pytest.raises(ProviderError) as error:
        provider.analyze(_request(resume_text="r" * 600_000))
    assert error.value.code == "resume_too_large_for_provider"
    assert calls == []


def test_unregistered_model_is_refused_before_any_http_call(ai_settings):
    provider, calls = _provider(
        ai_settings,
        _respond(_body(json.dumps(VALID_OUTPUT))),
        groq_model="openai/not-registered",
    )
    with pytest.raises(ProviderUnsupportedCapability) as error:
        provider.analyze(_request())
    assert error.value.code == "provider_unsupported_capability"
    assert calls == []


@pytest.mark.parametrize("status", [400, 401, 403, 404, 413, 429, 500, 503])
def test_one_http_request_per_analyze(ai_settings, status):
    provider, calls = _provider(ai_settings, _respond({"error": {}}, status=status))
    with pytest.raises(ProviderError):
        provider.analyze(_request())
    assert len(calls) == 1


def test_health_opens_after_repeated_transient_failures(ai_settings):
    health = InMemoryHealthStore()
    settings = ai_settings(ai_max_attempts=3, ai_breaker_failures=3)
    provider, calls = _provider(
        ai_settings,
        _respond({"error": {}}, status=503),
        ai_max_attempts=3,
        ai_breaker_failures=3,
    )

    with pytest.raises(ProviderUnavailable):
        analyze_with_retry(provider, _request(), settings, sleep=lambda _s: None, health=health)

    assert len(calls) == 3
    assert health.get("groq").state == "open"


def test_privacy_gate_still_denies_groq_despite_the_adapter(ai_settings):
    settings = ai_settings(
        ai_provider_order="groq",
        ai_approved_providers="groq",
        ai_groq_enabled=True,
        groq_api_key=TEST_KEY,
    )
    decision = build_decision(settings)

    assert decision.candidates == ()
    reasons = {skip.reason for skip in decision.skips}
    assert "data_class_not_approved" in reasons
    assert "privacy_unverified" in reasons


def test_routing_chain_never_selects_groq_even_when_listed_and_approved(ai_settings):
    settings = ai_settings(
        ai_provider_order="cloudflare,groq",
        ai_approved_providers="cloudflare,groq",
        ai_groq_enabled=True,
        groq_api_key=TEST_KEY,
    )
    decision = build_decision(settings)

    assert [candidate.provider for candidate in decision.candidates] == ["cloudflare"]


def test_rate_limit_and_quota_exhaustion_have_distinct_failover_reasons(ai_settings):
    limited, _ = _provider(
        ai_settings,
        _respond({"error": {}}, status=429, headers={"retry-after": "10"}),
    )
    with pytest.raises(ProviderRateLimited) as rate_error:
        limited.analyze(_request())
    assert classify_failover(rate_error.value) == "rate_limited"

    exhausted, _ = _provider(
        ai_settings,
        _respond(
            {"error": {}},
            status=429,
            headers={
                "x-ratelimit-remaining-requests": "0",
                "x-ratelimit-reset-requests": "1m",
            },
        ),
    )
    with pytest.raises(ProviderQuotaExhausted) as quota_error:
        exhausted.analyze(_request())
    assert classify_failover(quota_error.value) == "quota_exhausted"


def test_quota_recorder_failure_never_fails_an_analysis(ai_settings, monkeypatch):
    class BrokenStore:
        def now(self) -> float:
            return 1_000.0

        def observe(self, *args, **kwargs) -> None:
            raise RuntimeError("shared state is down")

    monkeypatch.setattr("app.ai.groq.quota_store", BrokenStore())
    provider, _ = _provider(
        ai_settings,
        _respond(
            _body(json.dumps(VALID_OUTPUT)),
            headers={"x-ratelimit-remaining-requests": "5"},
        ),
    )

    assert provider.analyze(_request()).score == 81


def test_quota_header_parser_ignores_malformed_values():
    observation = parse_groq_quota_headers(
        {
            "x-ratelimit-remaining-requests": "not-a-number",
            "x-ratelimit-limit-requests": "-1",
            "x-ratelimit-reset-requests": "soon",
            "retry-after": "later",
        },
        1_000.0,
    )

    assert observation.source == "unknown"
    assert observation.remaining is None
    assert observation.retry_after_seconds is None
