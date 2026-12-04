"""Stage 5.1: intelligent routing and controlled cross-provider failover.

Every adapter here is scripted. No socket is opened and no live provider is called. A mocked
failover proves the routing state machine, not that a second provider is privacy-approved.
"""

from __future__ import annotations

import threading

import pytest
from sqlalchemy.exc import OperationalError

from app.ai.base import (
    AnalysisRequest,
    ProviderAuthFailed,
    ProviderBlocked,
    ProviderCircuitOpen,
    ProviderError,
    ProviderNetworkError,
    ProviderNoEligibleCandidate,
    ProviderPrivacyDenied,
    ProviderQuotaExhausted,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)
from app.ai.health import BreakerPolicy, InMemoryHealthStore
from app.ai.models import RESUME_DATA_CLASS, ModelSpec
from app.ai.output import AnalysisOutput, Finding
from app.ai.quota import InMemoryQuotaStore, QuotaObservation
from app.ai.router import (
    Candidate,
    build_decision,
    classify_failover,
    rank_candidates,
    route_and_run_chain,
)
from app.ai.shared import MysqlHealthStore, MysqlQuotaStore
from tests.test_ai_integration import _setup

ALPHA = "alpha"
BETA = "beta"
ALPHA_MODEL = "alpha-1"
BETA_MODEL = "beta-1"


class FakeClock:
    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _output(score: int = 80) -> AnalysisOutput:
    return AnalysisOutput(
        score=score,
        summary="Strong overlap.",
        alignment_explanation="The requested skills appear in both documents.",
        findings=[
            Finding(
                kind="resume_evidence",
                category="matched_skill",
                label="Python",
                detail="The resume shows production Python work.",
                evidence="Python APIs",
            )
        ],
    )


def _spec(provider: str, model_id: str, *, context_tokens: int | None = 24_000) -> ModelSpec:
    return ModelSpec(
        provider=provider,
        model_id=model_id,
        free_tier=True,
        json_output=True,
        context_tokens=context_tokens,
        scope="model",
        retention="zero",
        trains_on_content=False,
        approved_data_classes=frozenset({RESUME_DATA_CLASS}),
        privacy_verified_on="2026-11-22",
    )


MODELS = {ALPHA: ALPHA_MODEL, BETA: BETA_MODEL}
SPECS = {
    (ALPHA, ALPHA_MODEL): _spec(ALPHA, ALPHA_MODEL),
    (BETA, BETA_MODEL): _spec(BETA, BETA_MODEL),
}


@pytest.fixture
def synthetic(monkeypatch):
    """Register two synthetic providers without touching the real privacy registry."""
    monkeypatch.setattr("app.ai.router.configured_model", lambda provider, settings: MODELS.get(provider))
    monkeypatch.setattr("app.ai.router.get_model", lambda provider, model: SPECS.get((provider, model)))


@pytest.fixture
def settings_factory(ai_settings):
    def make(order: str = f"{ALPHA},{BETA}", **overrides):
        values = {
            "ai_provider_order": order,
            "ai_approved_providers": order,
            "ai_routing_enabled": True,
            "ai_allow_cross_provider_fallback": True,
            "ai_max_attempts": 2,
            "ai_max_total_attempts": 4,
        }
        values.update(overrides)
        return ai_settings(**values)

    return make


def _request() -> AnalysisRequest:
    return AnalysisRequest(
        resume_text="Python APIs",
        jd_text="Python required",
        jd_title="Engineer",
    )


class ScriptedAdapter:
    scope = "model"

    def __init__(self, name: str, model: str, *steps: object) -> None:
        self.name = name
        self.model = model
        self.steps = list(steps)
        self.calls = 0

    def analyze(self, request: AnalysisRequest) -> AnalysisOutput:
        self.calls += 1
        step = self.steps.pop(0) if self.steps else ProviderUnavailable("script exhausted")
        if isinstance(step, Exception):
            raise step
        return step


def _factory(*adapters: ScriptedAdapter):
    mapping = {adapter.name: adapter for adapter in adapters}
    return lambda provider, model: mapping.get(provider)


# ---------------------------------------------------------------- routing decisions


def test_single_eligible_provider_is_selected(settings_factory, synthetic):
    settings = settings_factory(order=ALPHA)
    decision = build_decision(settings)

    assert [candidate.provider for candidate in decision.candidates] == [ALPHA]


def test_multiple_eligible_providers_follow_configured_priority(settings_factory, synthetic):
    settings = settings_factory(order=f"{ALPHA},{BETA}")
    decision = build_decision(settings)

    assert [candidate.provider for candidate in decision.candidates] == [ALPHA, BETA]


def test_deterministic_priority_across_repeated_decisions(settings_factory, synthetic):
    settings = settings_factory()
    assert build_decision(settings) == build_decision(settings)


def test_provider_outside_the_chain_is_never_attempted(settings_factory, synthetic):
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, _output())
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    settings = settings_factory(order=ALPHA, ai_approved_providers=f"{ALPHA},{BETA}")

    outcome = route_and_run_chain(
        _request(),
        settings,
        sleep=lambda _s: None,
        adapter_factory=_factory(alpha, beta),
    )

    assert outcome.provider == ALPHA
    assert beta.calls == 0


def test_privacy_rejection_removes_the_provider(settings_factory, synthetic):
    settings = settings_factory(ai_approved_providers=BETA)
    decision = build_decision(settings)

    assert [candidate.provider for candidate in decision.candidates] == [BETA]
    assert "not_approved" in {skip.reason for skip in decision.skips}


def test_capability_filter_removes_a_small_context_model(settings_factory, large_request, synthetic):
    settings = settings_factory()
    decision = build_decision(settings, request=large_request)

    assert decision.candidates == ()
    assert "context_insufficient" in {skip.reason for skip in decision.skips}


@pytest.fixture
def large_request() -> AnalysisRequest:
    return AnalysisRequest(
        resume_text="x" * 100_000,
        jd_text="y" * 100_000,
        jd_title="Engineer",
    )


def test_confirmed_quota_exhaustion_removes_the_provider(settings_factory, synthetic):
    clock = FakeClock()
    quota = InMemoryQuotaStore(clock=clock)
    quota.observe(
        ALPHA,
        ALPHA_MODEL,
        "model",
        QuotaObservation(exhausted=True, exhausted_until=clock.now + 3_600),
    )
    settings = settings_factory()

    decision = build_decision(settings, quota=quota)

    assert [candidate.provider for candidate in decision.candidates] == [BETA]
    assert "quota_exhausted" in {skip.reason for skip in decision.skips}


def test_open_breaker_removes_the_provider(settings_factory, synthetic):
    clock = FakeClock()
    health = InMemoryHealthStore(clock=clock)
    settings = settings_factory()
    policy = BreakerPolicy.from_settings(settings)
    for _ in range(policy.failure_threshold):
        health.record_failure(ALPHA, ALPHA_MODEL, ProviderUnavailable("down"), 10.0, policy=policy)

    decision = build_decision(settings, health=health)

    assert [candidate.provider for candidate in decision.candidates] == [BETA]
    assert "circuit_open" in {skip.reason for skip in decision.skips}


def test_ranking_uses_reliability_and_latency_as_tie_breakers():
    def candidate(provider: str, *, failures: int, latency: float, priority: int = 0) -> Candidate:
        return Candidate(
            provider,
            f"{provider}-1",
            priority,
            _spec(provider, f"{provider}-1"),
            "healthy",
            "unknown",
            consecutive_failures=failures,
            latency_ms_ewma=latency,
        )

    flaky = candidate(ALPHA, failures=2, latency=50.0)
    clean = candidate(BETA, failures=0, latency=900.0)
    fast = candidate("gamma", failures=0, latency=20.0)

    assert [item.provider for item in rank_candidates([flaky, clean, fast])] == [
        "gamma",
        BETA,
        ALPHA,
    ]


# ---------------------------------------------------------------- failure classification


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (ProviderQuotaExhausted("empty"), "quota_exhausted"),
        (ProviderRateLimited("busy"), "rate_limited"),
        (ProviderAuthFailed("no"), "auth_failed"),
        (ProviderTimeout("slow"), "timeout"),
        (ProviderNetworkError("down"), "unavailable"),
        (ProviderUnavailable("down"), "unavailable"),
        (ProviderCircuitOpen("open"), "circuit_open"),
        (ProviderError("bad", code="resume_too_large_for_provider"), "capability"),
    ],
)
def test_failover_eligible_failures(error, reason):
    assert classify_failover(error) == reason


@pytest.mark.parametrize(
    "error",
    [
        ProviderPrivacyDenied("no"),
        ProviderBlocked("no"),
        ProviderNoEligibleCandidate("no"),
        ProviderError("bad", code="provider_rejected"),
    ],
)
def test_terminal_failures_do_not_fail_over(error):
    assert classify_failover(error) is None


# ---------------------------------------------------------------- failover execution


def test_quota_exhausted_provider_is_skipped_without_an_http_call(settings_factory, synthetic):
    clock = FakeClock()
    quota = InMemoryQuotaStore(clock=clock)
    quota.observe(
        ALPHA,
        ALPHA_MODEL,
        "model",
        QuotaObservation(exhausted=True, exhausted_until=clock.now + 3_600),
    )
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, _output())
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    settings = settings_factory()

    outcome = route_and_run_chain(
        _request(),
        settings,
        quota=quota,
        clock=clock,
        sleep=lambda _s: None,
        adapter_factory=_factory(alpha, beta),
    )

    assert outcome.provider == BETA
    assert alpha.calls == 0
    assert beta.calls == 1


def test_rate_limit_fails_over_to_the_next_provider(settings_factory, synthetic):
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderRateLimited("busy"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    settings = settings_factory(ai_max_attempts=1)

    outcome = route_and_run_chain(
        _request(),
        settings,
        sleep=lambda _s: None,
        adapter_factory=_factory(alpha, beta),
    )

    assert outcome.provider == BETA
    assert alpha.calls == 1
    assert beta.calls == 1
    assert outcome.providers_tried == (f"{ALPHA}/{ALPHA_MODEL}", f"{BETA}/{BETA_MODEL}")


def test_5xx_retries_the_same_provider_then_fails_over(settings_factory, synthetic):
    alpha = ScriptedAdapter(
        ALPHA, ALPHA_MODEL, ProviderUnavailable("503"), ProviderUnavailable("503")
    )
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    settings = settings_factory(ai_max_attempts=2)

    outcome = route_and_run_chain(
        _request(),
        settings,
        sleep=lambda _s: None,
        adapter_factory=_factory(alpha, beta),
    )

    assert outcome.provider == BETA
    assert alpha.calls == 2
    assert beta.calls == 1


def test_timeout_retries_then_fails_over(settings_factory, synthetic):
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderTimeout("slow"), ProviderTimeout("slow"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    settings = settings_factory(ai_max_attempts=2)

    outcome = route_and_run_chain(
        _request(),
        settings,
        sleep=lambda _s: None,
        adapter_factory=_factory(alpha, beta),
    )

    assert outcome.provider == BETA
    assert alpha.calls == 2
    assert beta.calls == 1


def test_auth_failure_fails_over_without_retrying(settings_factory, synthetic):
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderAuthFailed("no"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    health = InMemoryHealthStore()
    settings = settings_factory(ai_max_attempts=3)

    outcome = route_and_run_chain(
        _request(),
        settings,
        health=health,
        sleep=lambda _s: None,
        adapter_factory=_factory(alpha, beta),
    )

    assert outcome.provider == BETA
    assert alpha.calls == 1
    assert health.get(ALPHA).disabled_reason == "auth"


def test_privacy_denial_is_terminal_and_calls_no_adapter(settings_factory, synthetic):
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, _output())
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    settings = settings_factory(ai_approved_providers="")

    with pytest.raises(ProviderPrivacyDenied):
        route_and_run_chain(
            _request(),
            settings,
            sleep=lambda _s: None,
            adapter_factory=_factory(alpha, beta),
        )

    assert alpha.calls == 0
    assert beta.calls == 0


def test_blocked_content_is_terminal(settings_factory, synthetic):
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderBlocked("no"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())

    with pytest.raises(ProviderBlocked):
        route_and_run_chain(
            _request(),
            settings_factory(),
            sleep=lambda _s: None,
            adapter_factory=_factory(alpha, beta),
        )

    assert beta.calls == 0


def test_invalid_request_is_terminal(settings_factory, synthetic):
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderError("bad", code="provider_rejected"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())

    with pytest.raises(ProviderError):
        route_and_run_chain(
            _request(),
            settings_factory(),
            sleep=lambda _s: None,
            adapter_factory=_factory(alpha, beta),
        )

    assert beta.calls == 0


def test_all_providers_failing_returns_the_controlled_error(settings_factory, synthetic):
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderUnavailable("down"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, ProviderUnavailable("down"))
    settings = settings_factory(ai_max_attempts=1)

    with pytest.raises(ProviderNoEligibleCandidate) as exc:
        route_and_run_chain(
            _request(),
            settings,
            sleep=lambda _s: None,
            adapter_factory=_factory(alpha, beta),
        )

    assert exc.value.code == "ai_unavailable"
    assert "temporarily unavailable" in str(exc.value)
    assert alpha.calls == 1
    assert beta.calls == 1


def test_global_attempt_budget_stops_the_chain(settings_factory, synthetic):
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderUnavailable("down"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    settings = settings_factory(ai_max_attempts=3, ai_max_total_attempts=1)

    with pytest.raises(ProviderNoEligibleCandidate):
        route_and_run_chain(
            _request(),
            settings,
            sleep=lambda _s: None,
            adapter_factory=_factory(alpha, beta),
        )

    assert alpha.calls == 1
    assert beta.calls == 0


def test_a_failed_provider_is_not_selected_twice(settings_factory, synthetic):
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderQuotaExhausted("empty"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    settings = settings_factory()

    outcome = route_and_run_chain(
        _request(),
        settings,
        sleep=lambda _s: None,
        adapter_factory=_factory(alpha, beta),
    )

    assert outcome.provider == BETA
    assert alpha.calls == 1
    assert beta.calls == 1


def test_failover_logs_are_structured_and_content_free(settings_factory, synthetic, caplog):
    caplog.set_level("INFO", logger="careeros.ai")
    canary = "RESUME_CANARY_FAILOVER_7a2d"
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderUnavailable("down"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    settings = settings_factory(ai_max_attempts=1)

    route_and_run_chain(
        AnalysisRequest(resume_text=canary, jd_text="Python required", jd_title="Engineer"),
        settings,
        sleep=lambda _s: None,
        job_id="job-canary",
        adapter_factory=_factory(alpha, beta),
    )

    failover = [record for record in caplog.records if record.getMessage() == "route failover"]
    success = [record for record in caplog.records if record.getMessage() == "route success"]
    assert failover and success
    assert failover[0].job_id == "job-canary"
    assert failover[0].provider == ALPHA
    assert failover[0].reason == "unavailable"
    assert success[0].provider == BETA
    assert canary not in caplog.text


# ---------------------------------------------------------------- shared M7 state


def test_shared_quota_exhaustion_excludes_the_provider(settings_factory, synthetic):
    store = MysqlQuotaStore()
    store.observe(
        ALPHA,
        ALPHA_MODEL,
        "model",
        QuotaObservation(exhausted=True, exhausted_until=store.now() + 3_600),
    )

    decision = build_decision(settings_factory(), quota=store)

    assert [candidate.provider for candidate in decision.candidates] == [BETA]


def test_shared_health_open_breaker_excludes_the_provider(settings_factory, synthetic):
    settings = settings_factory()
    store = MysqlHealthStore()
    policy = BreakerPolicy.from_settings(settings)
    for _ in range(policy.failure_threshold):
        store.record_failure(ALPHA, ALPHA_MODEL, ProviderUnavailable("down"), 10.0, policy=policy)

    decision = build_decision(settings, health=store)

    assert [candidate.provider for candidate in decision.candidates] == [BETA]


def test_shared_state_database_failure_fails_closed(settings_factory, synthetic):
    class BrokenEngine:
        def connect(self):
            raise OperationalError("SELECT 1", {}, RuntimeError("down"))

        def begin(self):
            raise OperationalError("SELECT 1", {}, RuntimeError("down"))

    settings = settings_factory()
    health = MysqlHealthStore(BrokenEngine())  # type: ignore[arg-type]
    decision = build_decision(settings, health=health)
    from app.ai.router import no_eligible_error

    error = no_eligible_error(decision)
    assert isinstance(error, ProviderNoEligibleCandidate)
    assert "state" in str(error).lower()

    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, _output())
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    with pytest.raises(ProviderNoEligibleCandidate):
        route_and_run_chain(
            _request(),
            settings,
            health=health,
            sleep=lambda _s: None,
            adapter_factory=_factory(alpha, beta),
        )

    assert alpha.calls == 0
    assert beta.calls == 0


def test_concurrent_shared_decisions_are_consistent(settings_factory, synthetic):
    settings = settings_factory()
    health = MysqlHealthStore()
    quota = MysqlQuotaStore()
    results: list[tuple[str, ...]] = []
    lock = threading.Lock()

    def decide() -> None:
        names = tuple(candidate.provider for candidate in build_decision(settings, health=health, quota=quota).candidates)
        with lock:
            results.append(names)

    threads = [threading.Thread(target=decide) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results and all(item == (ALPHA, BETA) for item in results)


# ---------------------------------------------------------------- job integration


def _job_body(auth_client, response):
    assert response.status_code == 201, response.text
    return auth_client.get(f"/api/v1/analyses/{response.json()['id']}").json()


def _patch_job(monkeypatch, settings, adapters):
    from app.services import analysis as analysis_service

    mapping = {adapter.name: adapter for adapter in adapters}
    monkeypatch.setattr(analysis_service, "get_settings", lambda: settings)
    monkeypatch.setattr(analysis_service, "get_provider", lambda: adapters[0])
    monkeypatch.setattr("app.ai.router.build_adapter", lambda provider, settings: mapping.get(provider))


def test_job_failover_persists_the_actual_provider_and_stays_idempotent(
    auth_client, company, ai_settings, monkeypatch, synthetic
):
    settings = ai_settings(
        ai_provider_order=f"{ALPHA},{BETA}",
        ai_approved_providers=f"{ALPHA},{BETA}",
        ai_routing_enabled=True,
        ai_allow_cross_provider_fallback=True,
        ai_max_attempts=1,
        ai_max_total_attempts=4,
    )
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderUnavailable("down"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output(91))
    _patch_job(monkeypatch, settings, [alpha, beta])
    version_id, jd_id = _setup(auth_client, company)

    body = _job_body(
        auth_client,
        auth_client.post("/api/v1/analyses", json={"resume_version_id": version_id, "jd_id": jd_id}),
    )

    assert body["status"] == "succeeded"
    assert body["provider"] == BETA
    assert body["model"] == BETA_MODEL
    assert body["attempts"] == 1
    assert body["result"]["score"] == 91
    assert alpha.calls == 1
    assert beta.calls == 1

    again = auth_client.post(
        "/api/v1/analyses", json={"resume_version_id": version_id, "jd_id": jd_id}
    )
    assert again.status_code == 200
    assert again.json()["id"] == body["id"]
    assert auth_client.get("/api/v1/analyses").json()["total"] == 1


def test_job_with_failover_disabled_keeps_the_single_provider_path(
    auth_client, company, ai_settings, monkeypatch, synthetic
):
    settings = ai_settings(
        ai_provider_order=f"{ALPHA},{BETA}",
        ai_approved_providers=f"{ALPHA},{BETA}",
        ai_routing_enabled=True,
        ai_allow_cross_provider_fallback=False,
        ai_max_attempts=1,
    )
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderUnavailable("down"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    _patch_job(monkeypatch, settings, [alpha, beta])
    version_id, jd_id = _setup(auth_client, company)

    body = _job_body(
        auth_client,
        auth_client.post("/api/v1/analyses", json={"resume_version_id": version_id, "jd_id": jd_id}),
    )

    assert body["status"] == "failed"
    assert body["error_code"] == "provider_unavailable"
    assert beta.calls == 0


def test_job_all_providers_failing_reports_the_controlled_error(
    auth_client, company, ai_settings, monkeypatch, synthetic
):
    settings = ai_settings(
        ai_provider_order=f"{ALPHA},{BETA}",
        ai_approved_providers=f"{ALPHA},{BETA}",
        ai_routing_enabled=True,
        ai_allow_cross_provider_fallback=True,
        ai_max_attempts=1,
        ai_max_total_attempts=4,
    )
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, ProviderUnavailable("down"))
    beta = ScriptedAdapter(BETA, BETA_MODEL, ProviderUnavailable("down"))
    _patch_job(monkeypatch, settings, [alpha, beta])
    version_id, jd_id = _setup(auth_client, company)

    body = _job_body(
        auth_client,
        auth_client.post("/api/v1/analyses", json={"resume_version_id": version_id, "jd_id": jd_id}),
    )

    assert body["status"] == "failed"
    assert body["error_code"] == "ai_unavailable"
    assert "temporarily unavailable" in body["error_message"]
    assert alpha.calls == 1
    assert beta.calls == 1


def test_job_privacy_denial_never_calls_an_adapter(
    auth_client, company, ai_settings, monkeypatch, synthetic
):
    settings = ai_settings(
        ai_provider_order=f"{ALPHA},{BETA}",
        ai_approved_providers="",
        ai_routing_enabled=True,
        ai_allow_cross_provider_fallback=True,
    )
    alpha = ScriptedAdapter(ALPHA, ALPHA_MODEL, _output())
    beta = ScriptedAdapter(BETA, BETA_MODEL, _output())
    _patch_job(monkeypatch, settings, [alpha, beta])
    version_id, jd_id = _setup(auth_client, company)

    body = _job_body(
        auth_client,
        auth_client.post("/api/v1/analyses", json={"resume_version_id": version_id, "jd_id": jd_id}),
    )

    assert body["status"] == "failed"
    assert body["error_code"] == "provider_privacy_denied"
    assert alpha.calls == 0
    assert beta.calls == 0
