"""MySQL-backed shared provider health and quota state (M7).

Both classes implement the existing ``HealthStore`` / ``QuotaStore`` protocols. Every mutation
is a short transaction:

    materialise the row -> SELECT ... FOR UPDATE -> apply the shared pure transition -> UPDATE

The row lock is never held across a provider call or a retry sleep. Reads used for ranking are
plain consistent reads; health admission re-checks under the lock. Admission fails closed when the
database is unavailable; recording is best-effort because the existing callers already catch
recorder errors.

Timing is database-authoritative UTC (``UNIX_TIMESTAMP(UTC_TIMESTAMP(6))``), so workers with
different local clocks agree on cooldown and lease boundaries.
"""

from __future__ import annotations

import logging
import secrets
import threading
from collections.abc import Callable
from typing import Any, TypeVar

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.ai.base import (
    ProviderCircuitOpen,
    ProviderNoEligibleCandidate,
    ProviderQuotaExhausted,
)
from app.ai.health import (
    QUALITY,
    BreakerPolicy,
    HealthRecord,
    HealthState,
    advance_breaker,
    apply_failure,
    apply_success,
    classify_failure,
)
from app.ai.quota import (
    ACCOUNT_SCOPE,
    MODEL_SCOPE,
    QuotaBucket,
    QuotaObservation,
    QuotaPolicy,
    QuotaScope,
    apply_observation,
    apply_success_observation,
    check_admission,
    expire_bucket,
)
from app.db.session import get_engine

logger = logging.getLogger("careeros.ai")

SHARED_UNAVAILABLE_MESSAGE = "AI provider state is temporarily unavailable. Try again later."

T = TypeVar("T")

_HEALTH_COLUMNS = (
    "successes, failures, quality_failures, consecutive_failures, last_success_at, "
    "last_failure_at, last_failure_class, latency_ms_ewma, latency_samples, opened_at, "
    "cooldown_seconds, half_open_in_flight, probe_expires_at, probe_owner, disabled_reason"
)

_QUOTA_COLUMNS = (
    "remaining, quota_limit, unit, resets_at, exhausted_until, exhausted_unknown_reset, "
    "exhausted_source, rate_limited_until, observed_at, source, updates"
)


def _now(conn: Connection) -> float:
    return float(conn.scalar(text("SELECT UNIX_TIMESTAMP(UTC_TIMESTAMP(6))")))


def _mysql_code(error: OperationalError) -> int | None:
    args = getattr(error.orig, "args", None)
    return int(args[0]) if args and isinstance(args[0], int) else None


def _retry_deadlock(call: Callable[[], T], attempts: int = 3) -> T:
    """Deadlocks are possible only if lock order is ever violated; retry twice, then surface."""
    for index in range(attempts):
        try:
            return call()
        except OperationalError as error:
            if index == attempts - 1 or _mysql_code(error) != 1213:
                raise
    raise AssertionError("unreachable")  # pragma: no cover


def _log_unavailable(provider: str, operation: str, error: Exception) -> None:
    logger.warning(
        "shared state unavailable",
        extra={"provider": provider, "reason": operation, "exc_type": type(error).__name__},
    )


def _scope_key(model: str | None) -> str:
    return "" if model is None else model


def _health_targets(model: str | None) -> tuple[tuple[str, bool], ...]:
    """Provider row first, then model row: the lock order every method uses."""
    return (("", True), (_scope_key(model), False)) if model else (("", True),)


def _health_record(row: Any) -> HealthRecord:
    scope_key = row["scope_key"]
    return HealthRecord(
        provider=row["provider"],
        model=None if scope_key == "" else scope_key,
        successes=int(row["successes"]),
        failures=int(row["failures"]),
        quality_failures=int(row["quality_failures"]),
        consecutive_failures=int(row["consecutive_failures"]),
        last_success_at=_optional_float(row["last_success_at"]),
        last_failure_at=_optional_float(row["last_failure_at"]),
        last_failure_class=row["last_failure_class"],
        latency_ms_ewma=_optional_float(row["latency_ms_ewma"]),
        latency_samples=int(row["latency_samples"]),
        opened_at=_optional_float(row["opened_at"]),
        cooldown_seconds=float(row["cooldown_seconds"]),
        half_open_in_flight=bool(row["half_open_in_flight"]),
        probe_expires_at=_optional_float(row["probe_expires_at"]),
        probe_owner=row["probe_owner"],
        disabled_reason=row["disabled_reason"],
    )


def _quota_bucket(row: Any) -> QuotaBucket:
    scope_key = row["scope_key"]
    return QuotaBucket(
        provider=row["provider"],
        scope=ACCOUNT_SCOPE if scope_key == ACCOUNT_SCOPE else MODEL_SCOPE,
        scope_key=scope_key,
        remaining=_optional_float(row["remaining"]),
        limit=_optional_float(row["quota_limit"]),
        unit=row["unit"],
        resets_at=_optional_float(row["resets_at"]),
        exhausted_until=_optional_float(row["exhausted_until"]),
        exhausted_unknown_reset=bool(row["exhausted_unknown_reset"]),
        exhausted_source=row["exhausted_source"],
        rate_limited_until=_optional_float(row["rate_limited_until"]),
        observed_at=_optional_float(row["observed_at"]),
        source=row["source"],
        updates=int(row["updates"]),
    )


def _optional_float(value: Any) -> float | None:
    return None if value is None else float(value)


def _lease_live(record: HealthRecord, now: float) -> bool:
    """A missing expiry counts as expired: an inconsistent claim is reclaimable, not a lockout."""
    return record.probe_expires_at is not None and now < record.probe_expires_at


class MysqlHealthStore:
    """Shared health/breaker store. Provider-level row is ``scope_key = ''``."""

    def __init__(self, engine: Engine | None = None) -> None:
        self._engine = engine
        self._local = threading.local()

    @property
    def engine(self) -> Engine:
        return self._engine or get_engine()

    # -- reads -----------------------------------------------------------------------------

    def get(self, provider: str, model: str | None = None) -> HealthRecord:
        try:
            with self.engine.connect() as conn:
                row = self._fetch(conn, provider, _scope_key(model), lock=False)
        except SQLAlchemyError as error:
            _log_unavailable(provider, "health.get", error)
            return HealthRecord(provider, model)
        return _health_record(row) if row is not None else HealthRecord(provider, model)

    def routing_status(
        self, provider: str, model: str | None, policy: BreakerPolicy
    ) -> tuple[bool, HealthState, str | None]:
        """Read-only view. A database failure denies routing rather than guessing."""
        try:
            with self.engine.connect() as conn:
                row = self._fetch(conn, provider, "", lock=False)
                now = _now(conn)
        except SQLAlchemyError as error:
            _log_unavailable(provider, "health.routing_status", error)
            return False, "disabled", "state_unavailable"
        if row is None:
            return True, "healthy", None
        record = _health_record(row)
        if not policy.enabled:
            return True, record.state, None
        if record.disabled_reason is not None:
            return False, "disabled", "disabled"
        if record.opened_at is None:
            return True, record.state, None
        if record.half_open_in_flight and _lease_live(record, now):
            return False, "half_open", "circuit_half_open"
        if now < record.opened_at + record.cooldown_seconds:
            return False, "open", "circuit_open"
        return True, "half_open", None

    def snapshot(self) -> dict[tuple[str, str | None], HealthRecord]:
        try:
            with self.engine.connect() as conn:
                rows = conn.execute(text("SELECT * FROM ai_provider_health")).mappings().all()
        except SQLAlchemyError as error:
            _log_unavailable("-", "health.snapshot", error)
            return {}
        records = (_health_record(row) for row in rows)
        return {(record.provider, record.model): record for record in records}

    # -- admission -------------------------------------------------------------------------

    def admit(self, provider: str, model: str | None, policy: BreakerPolicy) -> None:
        """Atomically claim the single half-open probe, or raise."""
        self._local.token = None
        if not policy.enabled:
            return
        try:
            token = _retry_deadlock(lambda: self._admit_once(provider, policy))
        except SQLAlchemyError as error:
            _log_unavailable(provider, "health.admit", error)
            raise ProviderNoEligibleCandidate(SHARED_UNAVAILABLE_MESSAGE) from error
        self._local.token = token

    def _admit_once(self, provider: str, policy: BreakerPolicy) -> str | None:
        with self.engine.begin() as conn:
            self._materialise(conn, provider, "")
            row = self._fetch(conn, provider, "", lock=True)
            record = _health_record(row)
            now = _now(conn)
            if record.disabled_reason is not None:
                raise ProviderCircuitOpen(f"{provider} is disabled ({record.disabled_reason})")
            if record.opened_at is None:
                return None
            if record.half_open_in_flight and _lease_live(record, now):
                raise ProviderCircuitOpen(f"{provider} circuit is half-open")
            if now < record.opened_at + record.cooldown_seconds:
                raise ProviderCircuitOpen(f"{provider} circuit is open")
            token = secrets.token_hex(16)
            record.half_open_in_flight = True
            record.probe_expires_at = now + policy.probe_lease_seconds
            record.probe_owner = token
            self._update(conn, record, now)
            return token

    def abandon(self, provider: str, model: str | None = None) -> None:
        """Release only our own half-open slot; never steal a newer owner's lease."""
        token = self._take_token()
        if token is None:
            return
        try:
            _retry_deadlock(lambda: self._abandon_once(provider, token))
        except SQLAlchemyError as error:
            _log_unavailable(provider, "health.abandon", error)

    def _abandon_once(self, provider: str, token: str) -> None:
        with self.engine.begin() as conn:
            row = self._fetch(conn, provider, "", lock=True)
            if row is None:
                return
            record = _health_record(row)
            if record.probe_owner != token:
                return
            record.half_open_in_flight = False
            record.probe_expires_at = None
            self._update(conn, record, _now(conn))

    # -- observations ----------------------------------------------------------------------

    def record_success(self, provider: str, model: str | None, latency_ms: float) -> None:
        token = self._take_token()
        _retry_deadlock(lambda: self._record_success_once(provider, model, latency_ms, token))

    def _record_success_once(
        self, provider: str, model: str | None, latency_ms: float, token: str | None
    ) -> None:
        with self.engine.begin() as conn:
            now = _now(conn)
            for scope_key, provider_level in _health_targets(model):
                self._materialise(conn, provider, scope_key)
                record = _health_record(self._fetch(conn, provider, scope_key, lock=True))
                if provider_level and self._is_stale(record, token):
                    continue
                apply_success(record, latency_ms, now, provider_level=provider_level)
                self._update(conn, record, now)

    def record_failure(
        self,
        provider: str,
        model: str | None,
        error: Any,
        latency_ms: float,
        *,
        policy: BreakerPolicy | None = None,
    ) -> None:
        token = self._take_token()
        failure_class = classify_failure(error)
        if failure_class is None:
            return
        _retry_deadlock(
            lambda: self._record_failure_once(
                provider, model, failure_class, latency_ms, policy, token
            )
        )

    def _record_failure_once(
        self,
        provider: str,
        model: str | None,
        failure_class: Any,
        latency_ms: float,
        policy: BreakerPolicy | None,
        token: str | None,
    ) -> None:
        quality_only = failure_class == QUALITY and model is not None
        targets = ((_scope_key(model), False),) if quality_only else _health_targets(model)
        with self.engine.begin() as conn:
            now = _now(conn)
            for scope_key, provider_level in targets:
                self._materialise(conn, provider, scope_key)
                record = _health_record(self._fetch(conn, provider, scope_key, lock=True))
                if provider_level and self._is_stale(record, token):
                    continue
                apply_failure(record, failure_class, latency_ms, now)
                if provider_level:
                    advance_breaker(record, failure_class, policy, now)
                self._update(conn, record, now)

    # -- administrative --------------------------------------------------------------------

    def disable(self, provider: str, model: str | None, reason: str) -> None:
        with self.engine.begin() as conn:
            now = _now(conn)
            if model is not None:
                keys = ("", model)
            else:
                keys = tuple(
                    row[0]
                    for row in conn.execute(
                        text("SELECT scope_key FROM ai_provider_health WHERE provider = :p"),
                        {"p": provider},
                    )
                ) or ("",)
            for scope_key in keys:
                self._materialise(conn, provider, scope_key)
                record = _health_record(self._fetch(conn, provider, scope_key, lock=True))
                record.disabled_reason = reason
                self._update(conn, record, now)

    def recover_credentials(self, provider: str, model: str | None = None) -> None:
        with self.engine.begin() as conn:
            now = _now(conn)
            rows = conn.execute(
                text(
                    "SELECT scope_key FROM ai_provider_health "
                    "WHERE provider = :p AND disabled_reason IN ('auth', 'permission')"
                ),
                {"p": provider},
            ).all()
            for (scope_key,) in rows:
                if model is not None and scope_key not in {"", model}:
                    continue
                record = _health_record(self._fetch(conn, provider, scope_key, lock=True))
                record.disabled_reason = None
                self._update(conn, record, now)

    def clear_credential_disables(self) -> int:
        """Startup recovery for persisted auth/permission disables only.

        Counters, breaker cooldown and quota evidence are deliberately left untouched. The
        provider is re-disabled by the next real 401/403, so the window is one request.
        """
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    "UPDATE ai_provider_health SET disabled_reason = NULL, updated_at = :now "
                    "WHERE disabled_reason IN ('auth', 'permission')"
                ),
                {"now": _now(conn)},
            )
            return int(result.rowcount or 0)

    def reset(self) -> None:
        with self.engine.begin() as conn:
            conn.execute(text("DELETE FROM ai_provider_health"))

    # -- internals -------------------------------------------------------------------------

    def _take_token(self) -> str | None:
        token = getattr(self._local, "token", None)
        self._local.token = None
        return token

    @staticmethod
    def _is_stale(record: HealthRecord, token: str | None) -> bool:
        """A newer lease owner exists, so this result must not overwrite its state.

        ``probe_owner`` is retained after a claim is resolved, so a stale result is rejected even
        when the newer owner has already closed or re-opened the breaker.
        """
        return (
            token is not None
            and record.probe_owner is not None
            and record.probe_owner != token
        )

    @staticmethod
    def _materialise(conn: Connection, provider: str, scope_key: str) -> None:
        conn.execute(
            text(
                "INSERT INTO ai_provider_health (provider, scope_key) VALUES (:p, :k) "
                "ON DUPLICATE KEY UPDATE provider = provider"
            ),
            {"p": provider, "k": scope_key},
        )

    @staticmethod
    def _fetch(
        conn: Connection, provider: str, scope_key: str, *, lock: bool
    ) -> Any:
        sql = (
            "SELECT provider, scope_key, "
            + _HEALTH_COLUMNS
            + " FROM ai_provider_health WHERE provider = :p AND scope_key = :k"
        )
        if lock:
            sql += " FOR UPDATE"
        return conn.execute(text(sql), {"p": provider, "k": scope_key}).mappings().first()

    @staticmethod
    def _update(conn: Connection, record: HealthRecord, now: float) -> None:
        conn.execute(
            text(
                "UPDATE ai_provider_health SET "
                "successes = :successes, failures = :failures, "
                "quality_failures = :quality_failures, "
                "consecutive_failures = :consecutive_failures, "
                "last_success_at = :last_success_at, last_failure_at = :last_failure_at, "
                "last_failure_class = :last_failure_class, "
                "latency_ms_ewma = :latency_ms_ewma, latency_samples = :latency_samples, "
                "opened_at = :opened_at, cooldown_seconds = :cooldown_seconds, "
                "half_open_in_flight = :half_open_in_flight, "
                "probe_expires_at = :probe_expires_at, probe_owner = :probe_owner, "
                "disabled_reason = :disabled_reason, updated_at = :now "
                "WHERE provider = :provider AND scope_key = :scope_key"
            ),
            {
                "successes": record.successes,
                "failures": record.failures,
                "quality_failures": record.quality_failures,
                "consecutive_failures": record.consecutive_failures,
                "last_success_at": record.last_success_at,
                "last_failure_at": record.last_failure_at,
                "last_failure_class": record.last_failure_class,
                "latency_ms_ewma": record.latency_ms_ewma,
                "latency_samples": record.latency_samples,
                "opened_at": record.opened_at,
                "cooldown_seconds": record.cooldown_seconds,
                "half_open_in_flight": 1 if record.half_open_in_flight else 0,
                "probe_expires_at": record.probe_expires_at,
                "probe_owner": record.probe_owner,
                "disabled_reason": record.disabled_reason,
                "now": now,
                "provider": record.provider,
                "scope_key": _scope_key(record.model),
            },
        )


class MysqlQuotaStore:
    """Shared quota-evidence store. Account scope is the literal ``'account'`` key."""

    def __init__(self, engine: Engine | None = None) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        return self._engine or get_engine()

    def now(self) -> float:
        with self.engine.connect() as conn:
            return _now(conn)

    def get(
        self, provider: str, model: str | None = None, scope: QuotaScope = ACCOUNT_SCOPE
    ) -> QuotaBucket:
        scope_key = _quota_scope_key(model, scope)
        try:
            with self.engine.connect() as conn:
                row = self._fetch(conn, provider, scope_key, lock=False)
                now = _now(conn)
        except SQLAlchemyError as error:
            _log_unavailable(provider, "quota.get", error)
            return QuotaBucket(provider, _scope(scope), scope_key)
        if row is None:
            return QuotaBucket(provider, _scope(scope), scope_key)
        bucket = _quota_bucket(row)
        expire_bucket(bucket, now)
        return bucket

    def observe(
        self,
        provider: str,
        model: str | None,
        scope: QuotaScope,
        observation: QuotaObservation,
    ) -> None:
        _retry_deadlock(lambda: self._observe_once(provider, model, scope, observation))

    def _observe_once(
        self,
        provider: str,
        model: str | None,
        scope: QuotaScope,
        observation: QuotaObservation,
    ) -> None:
        scope_key = _quota_scope_key(model, scope)
        with self.engine.begin() as conn:
            self._materialise(conn, provider, scope_key)
            bucket = _quota_bucket(self._fetch(conn, provider, scope_key, lock=True))
            now = _now(conn)
            expire_bucket(bucket, now)
            bucket.updates += 1
            apply_observation(bucket, observation, now)
            self._update(conn, bucket, now)

    def observe_success(self, provider: str, model: str | None, scope: QuotaScope) -> None:
        _retry_deadlock(lambda: self._observe_success_once(provider, model, scope))

    def _observe_success_once(
        self, provider: str, model: str | None, scope: QuotaScope
    ) -> None:
        scope_key = _quota_scope_key(model, scope)
        with self.engine.begin() as conn:
            self._materialise(conn, provider, scope_key)
            bucket = _quota_bucket(self._fetch(conn, provider, scope_key, lock=True))
            now = _now(conn)
            expire_bucket(bucket, now)
            bucket.updates += 1
            apply_success_observation(bucket, now)
            self._update(conn, bucket, now)

    def admit(
        self,
        provider: str,
        model: str | None,
        scope: QuotaScope,
        policy: QuotaPolicy,
    ) -> None:
        """Reject only committed exhaustion. No capacity is reserved or invented.

        Admission is fail-closed: unlike the ranking read, a database failure here denies the
        attempt instead of treating the bucket as unknown.
        """
        if not policy.enabled:
            return
        try:
            with self.engine.connect() as conn:
                row = self._fetch(conn, provider, _quota_scope_key(model, scope), lock=False)
                now = _now(conn)
                if row is None:
                    return
                bucket = _quota_bucket(row)
                expire_bucket(bucket, now)
                check_admission(bucket, now)
        except ProviderQuotaExhausted:
            raise
        except SQLAlchemyError as error:
            _log_unavailable(provider, "quota.admit", error)
            raise ProviderNoEligibleCandidate(SHARED_UNAVAILABLE_MESSAGE) from error

    def snapshot(self) -> dict[tuple[str, str], QuotaBucket]:
        try:
            with self.engine.connect() as conn:
                rows = conn.execute(text("SELECT * FROM ai_provider_quota")).mappings().all()
                now = _now(conn)
        except SQLAlchemyError as error:
            _log_unavailable("-", "quota.snapshot", error)
            return {}
        result: dict[tuple[str, str], QuotaBucket] = {}
        for row in rows:
            bucket = _quota_bucket(row)
            expire_bucket(bucket, now)
            result[(bucket.provider, bucket.scope_key)] = bucket
        return result

    def reset(self) -> None:
        with self.engine.begin() as conn:
            conn.execute(text("DELETE FROM ai_provider_quota"))

    @staticmethod
    def _materialise(conn: Connection, provider: str, scope_key: str) -> None:
        conn.execute(
            text(
                "INSERT INTO ai_provider_quota (provider, scope_key) VALUES (:p, :k) "
                "ON DUPLICATE KEY UPDATE provider = provider"
            ),
            {"p": provider, "k": scope_key},
        )

    @staticmethod
    def _fetch(
        conn: Connection, provider: str, scope_key: str, *, lock: bool
    ) -> Any:
        sql = (
            "SELECT provider, scope_key, "
            + _QUOTA_COLUMNS
            + " FROM ai_provider_quota WHERE provider = :p AND scope_key = :k"
        )
        if lock:
            sql += " FOR UPDATE"
        return conn.execute(text(sql), {"p": provider, "k": scope_key}).mappings().first()

    @staticmethod
    def _update(conn: Connection, bucket: QuotaBucket, now: float) -> None:
        conn.execute(
            text(
                "UPDATE ai_provider_quota SET "
                "remaining = :remaining, quota_limit = :quota_limit, unit = :unit, "
                "resets_at = :resets_at, exhausted_until = :exhausted_until, "
                "exhausted_unknown_reset = :exhausted_unknown_reset, "
                "exhausted_source = :exhausted_source, "
                "rate_limited_until = :rate_limited_until, observed_at = :observed_at, "
                "source = :source, updates = :updates "
                "WHERE provider = :provider AND scope_key = :scope_key"
            ),
            {
                "remaining": bucket.remaining,
                "quota_limit": bucket.limit,
                "unit": bucket.unit,
                "resets_at": bucket.resets_at,
                "exhausted_until": bucket.exhausted_until,
                "exhausted_unknown_reset": 1 if bucket.exhausted_unknown_reset else 0,
                "exhausted_source": bucket.exhausted_source,
                "rate_limited_until": bucket.rate_limited_until,
                "observed_at": bucket.observed_at,
                "source": bucket.source,
                "updates": bucket.updates,
                "provider": bucket.provider,
                "scope_key": bucket.scope_key,
            },
        )


def _quota_scope_key(model: str | None, scope: QuotaScope) -> str:
    return ACCOUNT_SCOPE if scope == ACCOUNT_SCOPE else (model or "unknown")


def _scope(scope: QuotaScope) -> QuotaScope:
    return MODEL_SCOPE if scope == MODEL_SCOPE else ACCOUNT_SCOPE
