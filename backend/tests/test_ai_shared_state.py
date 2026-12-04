"""M7 shared MySQL state: cross-connection behaviour, leasing and fail-closed admission."""

from __future__ import annotations

import threading
import time

import pytest
from sqlalchemy.exc import OperationalError

from app.ai.base import (
    ProviderAuthFailed,
    ProviderCircuitOpen,
    ProviderNoEligibleCandidate,
    ProviderQuotaExhausted,
    ProviderUnavailable,
)
from app.ai.health import BreakerPolicy
from app.ai.quota import ACCOUNT_SCOPE, QuotaObservation, QuotaPolicy
from app.ai.shared import MysqlHealthStore, MysqlQuotaStore

PROVIDER = "cloudflare"
MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"


class _BrokenEngine:
    """Every connection attempt fails, as a stopped or unreachable MySQL would."""

    def connect(self):
        raise OperationalError("SELECT 1", {}, RuntimeError("down"))

    def begin(self):
        raise OperationalError("SELECT 1", {}, RuntimeError("down"))


def test_health_survives_a_new_store_instance():
    first = MysqlHealthStore()
    first.record_failure(
        PROVIDER,
        MODEL,
        ProviderUnavailable("down"),
        100.0,
        policy=BreakerPolicy(failure_threshold=5),
    )

    restarted = MysqlHealthStore()
    assert restarted.get(PROVIDER, MODEL).consecutive_failures == 1
    assert restarted.get(PROVIDER).failures == 1
    assert restarted.get(PROVIDER, MODEL).state == "degraded"


def test_half_open_probe_is_exclusive_across_connections():
    policy = BreakerPolicy(failure_threshold=2, cooldown_seconds=0.0)
    first, second = MysqlHealthStore(), MysqlHealthStore()
    for _ in range(2):
        first.record_failure(PROVIDER, MODEL, ProviderUnavailable("down"), 10.0, policy=policy)

    routable, state, _ = second.routing_status(PROVIDER, MODEL, policy)
    assert routable and state == "half_open"

    first.admit(PROVIDER, MODEL, policy)
    with pytest.raises(ProviderCircuitOpen):
        second.admit(PROVIDER, MODEL, policy)

    first.record_success(PROVIDER, MODEL, 5.0)
    routable, state, _ = second.routing_status(PROVIDER, MODEL, policy)
    assert routable and state == "healthy"


def test_expired_probe_lease_is_reclaimed_and_stale_result_is_fenced():
    policy = BreakerPolicy(failure_threshold=1, cooldown_seconds=0.0, probe_lease_seconds=0.0)
    stale, owner = MysqlHealthStore(), MysqlHealthStore()
    stale.record_failure(PROVIDER, MODEL, ProviderUnavailable("down"), 10.0, policy=policy)

    stale.admit(PROVIDER, MODEL, policy)
    owner.admit(PROVIDER, MODEL, policy)  # the zero-second lease is already expired

    stale.record_success(PROVIDER, MODEL, 5.0)
    assert owner.get(PROVIDER).successes == 0  # a newer owner exists, so the result is ignored
    assert owner.routing_status(PROVIDER, MODEL, policy)[1] == "half_open"

    owner.record_success(PROVIDER, MODEL, 5.0)
    assert owner.get(PROVIDER).successes == 1


def test_stale_result_cannot_close_a_breaker_reopened_by_the_new_owner():
    claim_policy = BreakerPolicy(failure_threshold=1, cooldown_seconds=0.0, probe_lease_seconds=0.0)
    stale, owner = MysqlHealthStore(), MysqlHealthStore()
    stale.record_failure(PROVIDER, MODEL, ProviderUnavailable("down"), 10.0, policy=claim_policy)

    stale.admit(PROVIDER, MODEL, claim_policy)
    owner.admit(PROVIDER, MODEL, claim_policy)
    owner.record_failure(
        PROVIDER,
        MODEL,
        ProviderUnavailable("down"),
        10.0,
        policy=BreakerPolicy(failure_threshold=1, cooldown_seconds=60.0),
    )

    stale.record_success(PROVIDER, MODEL, 5.0)

    record = stale.get(PROVIDER)
    assert record.successes == 0
    assert record.opened_at is not None
    routable, state, reason = stale.routing_status(PROVIDER, MODEL, claim_policy)
    assert not routable and state == "open" and reason == "circuit_open"


def test_3036_exhaustion_survives_success_until_its_reset():
    store = MysqlQuotaStore()
    until = store.now() + 0.3
    store.observe(
        PROVIDER,
        MODEL,
        ACCOUNT_SCOPE,
        QuotaObservation(exhausted=True, exhausted_until=until, source="error_3036"),
    )
    store.observe_success(PROVIDER, MODEL, ACCOUNT_SCOPE)
    assert MysqlQuotaStore().get(PROVIDER, MODEL, ACCOUNT_SCOPE).state == "exhausted"

    with pytest.raises(ProviderQuotaExhausted):
        store.admit(PROVIDER, MODEL, ACCOUNT_SCOPE, QuotaPolicy())

    time.sleep(0.35)
    assert store.get(PROVIDER, MODEL, ACCOUNT_SCOPE).state == "unknown"


def test_admission_fails_closed_when_shared_state_is_unavailable():
    broken = _BrokenEngine()
    quota = MysqlQuotaStore(engine=broken)
    with pytest.raises(ProviderNoEligibleCandidate):
        quota.admit(PROVIDER, MODEL, ACCOUNT_SCOPE, QuotaPolicy())

    health = MysqlHealthStore(engine=broken)
    with pytest.raises(ProviderNoEligibleCandidate):
        health.admit(PROVIDER, MODEL, BreakerPolicy())
    routable, state, reason = health.routing_status(PROVIDER, MODEL, BreakerPolicy())
    assert not routable and state == "disabled" and reason == "state_unavailable"


def test_failed_recording_rolls_back_the_whole_transaction(monkeypatch):
    def explode(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("app.ai.shared.apply_success", explode)
    store = MysqlHealthStore()

    with pytest.raises(RuntimeError):
        store.record_success(PROVIDER, MODEL, 10.0)

    assert store.get(PROVIDER, MODEL).successes == 0
    assert store.get(PROVIDER).successes == 0


def test_restart_clears_only_credential_disables():
    store = MysqlHealthStore()
    store.record_failure(
        PROVIDER, MODEL, ProviderAuthFailed("rejected"), 10.0, policy=BreakerPolicy()
    )
    assert store.get(PROVIDER).disabled_reason == "auth"

    restarted = MysqlHealthStore()
    assert restarted.get(PROVIDER).disabled_reason == "auth"  # survives the restart

    assert restarted.clear_credential_disables() >= 1
    record = restarted.get(PROVIDER)
    assert record.disabled_reason is None
    assert record.failures == 1  # counters are not part of the restart reset


def test_concurrent_probe_admission_allows_exactly_one():
    policy = BreakerPolicy(failure_threshold=1, cooldown_seconds=0.0)
    store = MysqlHealthStore()
    store.record_failure(PROVIDER, MODEL, ProviderUnavailable("down"), 10.0, policy=policy)

    barrier = threading.Barrier(2)
    results: list[str] = []
    guard = threading.Lock()

    def attempt() -> None:
        barrier.wait()
        try:
            store.admit(PROVIDER, MODEL, policy)
        except ProviderCircuitOpen:
            outcome = "rejected"
        except Exception as error:  # pragma: no cover - surfaced as a failed assertion
            outcome = type(error).__name__
        else:
            outcome = "admitted"
        with guard:
            results.append(outcome)

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == ["admitted", "rejected"]


def test_shared_mode_wiring_rebinds_every_consumer(monkeypatch):
    from app import main
    from app.ai import cloudflare, groq, health, quota
    from app.services import analysis

    for module, name in (
        (health, "health_store"),
        (quota, "quota_store"),
        (analysis, "health_store"),
        (analysis, "quota_store"),
        (cloudflare, "quota_store"),
        (groq, "quota_store"),
    ):
        monkeypatch.setattr(module, name, getattr(module, name))

    main._use_shared_ai_state()

    assert isinstance(health.health_store, MysqlHealthStore)
    assert isinstance(quota.quota_store, MysqlQuotaStore)
    assert analysis.health_store is health.health_store
    assert analysis.quota_store is quota.quota_store
    assert cloudflare.quota_store is quota.quota_store
    assert groq.quota_store is quota.quota_store


def test_quota_admission_is_observational_only():
    store = MysqlQuotaStore()
    store.admit(PROVIDER, MODEL, ACCOUNT_SCOPE, QuotaPolicy())

    bucket = store.get(PROVIDER, MODEL, ACCOUNT_SCOPE)
    assert bucket.remaining is None
    assert bucket.updates == 0
