# Stage 2 — B3 M7: Shared Multi-Worker Health & Quota State

**Status:** **implemented** after B3 by [ADR-021](DECISIONS.md), behind
`AI_SHARED_STATE_ENABLED` (default `false`). ADR-020 is preserved as the historical deferral decision.
This document remains the design of record; the as-built summary and exact test results are in
`docs/STAGE2_B3_FINAL_REPORT.md` §16.

Decision summary: MySQL is the shared-state technology. The four earlier refinements are resolved in
the implementation: a leased `probe_owner` fences the half-open probe, transactions are short and
never cover a provider call, timing is database-authoritative UTC, and startup clears only
`auth`/`permission` disables. Shared quota observations do **not** provide exact neuron-capacity
reservation.

**Inspected:** `docs/STAGE2_AI_ARCHITECTURE.md`, `docs/STAGE2_B3_ARCHITECTURE.md`,
`docs/STAGE2_B3_IMPLEMENTATION_PLAN.md`, `docs/STAGE2_B3_TEST_STRATEGY.md`,
`docs/STAGE2_B3_FINAL_REPORT.md`, `docs/STAGE2_B3_ROLLOUT.md`, `backend/app/ai/health.py`,
`quota.py`, `retry.py`, `router.py`, `cloudflare.py`, `providers.py`, `registry.py`,
`app/core/config.py`, `app/services/analysis.py`, `app/db/session.py`, `app/db/base.py`,
`app/db/models/analysis.py`, `app/main.py`, `alembic/env.py`, `tests/conftest.py`, the AI tests,
`requirements.txt`, `pyproject.toml`, `SETUP.md`.

---

## 1. Verified current architecture and its limitations

### 1.1 What the code actually does today

| Fact | Evidence |
|---|---|
| Health and quota live in two module-level singletons, `app.ai.health.health_store` and `app.ai.quota.quota_store`. | `health.py:351`, `quota.py:373` |
| `services/analysis.py` imports both singletons and passes them to `route_and_run()`. | `analysis.py:12,14,160-166` |
| `CloudflareProvider` **does not receive** a store. It imports the `quota_store` singleton and writes observations from `_record_quota()`. | `cloudflare.py:45,139,160-180` |
| Health uses `time.monotonic`; quota uses `time.time`. | `health.py:150`, `quota.py:153` |
| Each store is one `dict` behind one `threading.RLock`. | `health.py:152-153`, `quota.py:155-156` |
| The breaker reads and writes only the **provider-level** record (`model=None`); model-level records keep counters/latency. | `health.py:172,191,258` |
| `routing_status()` is read-only and never consumes the probe; `admit()` claims `half_open_in_flight` under the lock. | `health.py:160-200` |
| `disabled_reason` (auth/permission) has **no expiry**. Only a process restart or `recover_credentials()` clears it. | `health.py:253-255,273-281` |
| Quota `admit()` is read-only: it rejects `exhausted_unknown_reset`, a future `exhausted_until`, or `remaining <= 0`. It never decrements anything. | `quota.py:245-269` |
| `3036` exhaustion is protected: `observe()` and `observe_success()` return early while `exhausted_source == "error_3036"`. | `quota.py:183-187,235-236` |
| Expiry is lazy (`_expire`), never a background job. | `quota.py:346-357` |
| The quota account scope key is the literal `"account"`, **not** the Cloudflare account id. | `quota.py:364-365` |
| `latency_ms_ewma` and `recent_outcomes` are written but **never read** by routing or admission. | grep: only `health.py` internal use |
| Deployment is a single `uvicorn app.main:app` process. There is no Dockerfile, gunicorn config, or worker-count setting in the repo. | `SETUP.md:64`; repo scan |
| Analysis runs as a FastAPI `BackgroundTasks` task, i.e. a thread in the same process. | `api/v1/analyses.py:35` |
| MySQL 8 is a hard startup requirement (`assert_mysql_8()`), sync PyMySQL, `pool_size=10`, `max_overflow=5`. | `main.py:28`, `db/session.py:44-52,98` |
| Alembic has 2 revisions; naming convention is centralised; `legacy_*` tables are excluded from autogenerate. | `alembic/versions/`, `db/base.py:15-21`, `alembic/env.py:29-33` |
| `analysis.run()` wraps everything in `except Exception` and fails the job as `internal_error`. | `analysis.py:181-188` |
| No Redis, no cache service, no second datastore anywhere in the dependency set. | `requirements.txt` |

### 1.2 Limitations M7 is meant to remove

1. **Divergent state.** With N workers, a 401 or three transient failures observed by worker A are
   invisible to worker B. Worker B keeps sending requests to a provider A has already disabled.
2. **Duplicate half-open probes.** Each worker has its own `half_open_in_flight` flag, so N workers
   can each send one probe during the same cooldown window. The breaker's "single probe" guarantee
   is per process, not per deployment.
3. **Independent quota views.** A `3036` exhaustion committed by one worker does not stop another
   worker from attempting the same exhausted account.
4. **Restart resets observations.** A restart returns the breaker to `CLOSED` and quota to
   `unknown`.

### 1.3 The limitation that is *not* a defect

Restart reset is **safe by design** and documented as such: `CLOSED` + `unknown` can cost at most one
wasted request and can never cause spend, because the privacy gate is stateless and the paid path
does not exist. M7 should therefore make state **shared, not durable**. Persisting breaker state
across deploys is not a goal and actively introduces the stale-`disabled` problem (§8.4).

### 1.4 Premise check

The current deployment is one process. On one process, items 1–3 cannot occur, and item 4 is benign.
**M7 has zero runtime value until the backend runs with more than one worker.** That is a decision
for the owner (§11, D1), not an implementation detail. This proposal is written so that the change
can be made later without redesign, and so that it is a no-op today.

---

## 2. Proposed shared-state architecture

Keep the two protocols (`HealthStore`, `QuotaStore`) exactly as they are. Add two MySQL-backed
implementations that satisfy them, and choose the implementation once per process at startup.

```
services/analysis.py ──┐
                       ├─► app/ai/state.py: health_store_for(settings), quota_store_for(settings)
cloudflare.py ─────────┘        │
                                ├─ AI_SHARED_STATE_ENABLED=false ─► InMemoryHealthStore / InMemoryQuotaStore
                                └─ AI_SHARED_STATE_ENABLED=true  ─► MysqlHealthStore / MysqlQuotaStore
                                                                        │
                                                                        └─► get_engine() (existing pool)
```

- `router.py`, `retry.py`, `analysis.py` are unchanged in behaviour: they already accept the stores
  as arguments.
- The only interface change is that `CloudflareProvider` receives the quota store instead of
  importing the singleton (`__init__(..., quota: QuotaStore | None = None)`), because the adapter is
  the writer of quota evidence and must write to the shared store.
- The in-memory stores remain the default, the test double, and the rollback path.

**Why a factory and not a settings branch inside the stores:** one place decides which
implementation exists; the stores stay free of configuration logic and remain independently testable.

**Why not a proxy object that forwards to memory or MySQL:** it hides the failure mode, doubles the
locking surface, and makes "which state am I reading" unanswerable in a traceback.

---

## 3. Technology comparison

Scored against the requirements in §3 of the brief.

| Criterion | MySQL tables (recommended) | Redis | Shared filesystem / SQLite on a share |
|---|---|---|---|
| Atomicity | `SELECT ... FOR UPDATE` + short transaction; row lock is a real mutex | `SET NX PX`, `INCR`, Lua CAS; simplest | Not safe across hosts; no reliable locks |
| Concurrent worker safety | Yes, if every mutation locks the row | Yes | No |
| Failure handling | Fail closed (§7); DB is already a hard dependency | New SPOF; still needs fail-closed logic | Silent corruption |
| Persistence / restart | Survives restart — must be cleared deliberately (§8.4) | Ephemeral by default (matches desired semantics) | Survives, including garbage |
| Operational complexity | One migration, two tables, no new process | New service to install, secure, monitor, back up, keep running on Windows | None, but unsafe |
| Deployment requirements | None new; MySQL 8 already mandatory | New host/port/credentials/TLS, new health check | Shared volume |
| Testing complexity | Existing MySQL `_test` schema; two store instances = two workers | Needs a live Redis or fakeredis; new fixture | Not testable |
| Security | State holds provider/model names, counters, timestamps. No PII, no account id (`scope_key` is `"account"`) | Same data, but a new network service holding it | Same data, weaker isolation |
| Cost / maintenance | Zero marginal cost; a few short queries per attempt | Extra service + dependency + upgrade path | Zero, but unusable |
| Privacy review | No new processor | Self-hosted: no new processor; managed: new processor for non-PII metadata | None |

**Why MySQL wins here:** it is the only option that adds no infrastructure, no dependency, no new
network service, no credential and no new processor. The app already refuses to start without MySQL,
so it is not an additional single point of failure — it is the existing one. The cost is code
volume: read-modify-write under a row lock instead of a single Redis command. That cost is contained
by reusing the already-tested transition functions (§5.2, §5.3) rather than reimplementing them in
SQL.

**Why Redis is the better choice *if* the app ever runs multi-host:** TTL and compare-and-set are
native, so the lease and staleness logic disappears. Revisit if the backend moves off a single host
or if MySQL load from admission becomes measurable.

**Rejected:** shared filesystem / SQLite on a share (not atomic across hosts); memory hot path with
write-behind to MySQL (a worker can admit on stale local state, which is the exact bug M7 removes);
process-shared memory (does not survive a host or container boundary).

---

## 4. Recommended approach

**MySQL-backed `HealthStore` and `QuotaStore` in two new tables, behind
`AI_SHARED_STATE_ENABLED` (default `false`).** In-memory stays the default so the change ships dark.

Design rules:

1. **Shared, not durable.** The tables are a coordination medium. Credential disables are cleared at
   startup (§8.4); nothing else is expected to outlive a deploy.
2. **Reuse the transition logic.** Extract the bodies of `InMemoryHealthStore.record_success/
   record_failure` and `InMemoryQuotaStore.observe/observe_success` into module-level pure functions
   that mutate a record. Both stores call the same functions. Quota semantics (`3036` protection,
   00:00 UTC reset, unknown ≠ zero, `_expire`) cannot drift because there is one implementation.
3. **One lock, short.** Every mutation is `INSERT ... ON DUPLICATE KEY UPDATE` (materialise) →
   `SELECT ... FOR UPDATE` → apply the pure function → `UPDATE` → `COMMIT`. The row lock is held for
   microseconds, never across an HTTP call or a retry sleep.
4. **Admission is fail-closed.** A store error during admission denies the attempt with a typed error
   (§7). Recording is best-effort, matching the existing defensive wrappers.
5. **No reservation.** Quota admission stays read-only. "Atomic" means every worker sees the same
   committed exhaustion state, not that capacity is decremented — the capacity number does not exist
   for Cloudflare, and inventing one is forbidden.

---

## 5. Implementation design

### 5.1 Shared store interface

No protocol changes. Both new classes implement the existing `HealthStore` and `QuotaStore`
protocols verbatim (`get`, `routing_status`, `admit`, `abandon`, `record_success`, `record_failure`,
`disable`, `recover_credentials`, `snapshot`, `reset`; and `now`, `get`, `observe`, `observe_success`,
`admit`, `snapshot`, `reset`).

Two additive methods, used only by the shared store and the lifespan hook:

- `MysqlHealthStore.clear_credential_disables() -> int` — deletes `disabled_reason IN
  ('auth','permission')` from all rows. Called once at startup (§8.4).
- `MysqlHealthStore.claim_stats()` / no other additions. Keep the surface minimal.

`reset()` stays (tests and admin only) and is documented as destructive across workers.

### 5.2 Health state representation

```sql
CREATE TABLE ai_provider_health (
  provider            VARCHAR(64)  NOT NULL,
  scope_key           VARCHAR(120) NOT NULL,   -- '' = provider-level, else model id
  successes           INT          NOT NULL DEFAULT 0,
  failures            INT          NOT NULL DEFAULT 0,
  quality_failures    INT          NOT NULL DEFAULT 0,
  consecutive_failures INT         NOT NULL DEFAULT 0,
  last_success_at     DOUBLE       NULL,
  last_failure_at     DOUBLE       NULL,
  last_failure_class  VARCHAR(16)  NULL,
  latency_ms_ewma     DOUBLE       NULL,
  latency_samples     INT          NOT NULL DEFAULT 0,
  opened_at           DOUBLE       NULL,
  cooldown_seconds    DOUBLE       NOT NULL DEFAULT 0,
  half_open_in_flight TINYINT(1)   NOT NULL DEFAULT 0,
  probe_expires_at    DOUBLE       NULL,
  probe_owner         VARCHAR(64)  NULL,   -- fencing token of the worker that claimed the probe
  disabled_reason     VARCHAR(32)  NULL,
  updated_at          DOUBLE       NOT NULL,
  PRIMARY KEY (provider, scope_key)
);
```

- `scope_key` is `''` for the provider row. **A nullable column cannot be part of a MySQL primary
  key** — NULLs are distinct, so `(provider, NULL)` would insert duplicates. This is why the existing
  `model: str | None` key becomes an empty-string sentinel at the storage boundary only; the Python
  API keeps `None`.
- Timestamps are **wall-clock epoch seconds**, because `time.monotonic` origins are per process and
  cannot be compared across workers. Consequence: an NTP step can open or close the breaker early by
  the size of the step. Accepted and documented (§9).
- `latency_ms_ewma`, `latency_samples` and the counters are persisted for `get()`/`snapshot()` parity,
  even though routing ignores them. `recent_outcomes` is **not** persisted: it is a 20-element
  diagnostic ring that nothing reads, and sharing it would mean a JSON column rewritten on every
  attempt for no decision value. The DB store returns an empty tuple and documents it.
- `probe_expires_at` is new and exists only to recover from a worker that dies mid-probe (§5.4).
- No `disabled_until` column: TTL-on-disable is a behaviour change and is a decision (§11, D3).

### 5.3 Quota state representation

```sql
CREATE TABLE ai_provider_quota (
  provider                VARCHAR(64)  NOT NULL,
  scope_key               VARCHAR(120) NOT NULL,   -- 'account' or model id
  remaining               DOUBLE       NULL,       -- NULL = unknown, never 0
  quota_limit             DOUBLE       NULL,       -- `limit` is a MySQL reserved word
  unit                    VARCHAR(32)  NULL,
  resets_at               DOUBLE       NULL,
  exhausted_until         DOUBLE       NULL,
  exhausted_unknown_reset TINYINT(1)   NOT NULL DEFAULT 0,
  exhausted_source        VARCHAR(32)  NULL,
  rate_limited_until      DOUBLE       NULL,
  observed_at             DOUBLE       NULL,
  source                  VARCHAR(32)  NOT NULL DEFAULT 'unknown',
  updates                 INT          NOT NULL DEFAULT 0,
  PRIMARY KEY (provider, scope_key)
);
```

- `scope_key` is the existing `_scope_key()` output: the literal `"account"` for account scope, the
  model id for model scope. No Cloudflare account id, no token, no response body is ever stored.
- `remaining = NULL` keeps its exact meaning: unknown. The column is nullable on purpose; `0` is a
  real value and is never used as a sentinel.
- `3036` protection is preserved because `observe()`/`observe_success()` reuse the same pure function
  and the same `exhausted_source == "error_3036"` early return, executed under the row lock.

### 5.4 Atomic circuit-breaker admission

```python
def admit(provider, model, policy):
    if not policy.enabled:
        return
    with short_tx() as (conn, now):
        row = select_for_update(conn, provider, "")          # provider-level row
        if row is None:                                      # no evidence = healthy
            return
        if row.disabled_reason is not None:
            raise ProviderCircuitOpen(f"{provider} is disabled ({row.disabled_reason})")
        if row.half_open_in_flight and (row.probe_expires_at or 0) > now:
            raise ProviderCircuitOpen(f"{provider} circuit is half-open")
        if row.opened_at is not None and now < row.opened_at + row.cooldown_seconds:
            raise ProviderCircuitOpen(f"{provider} circuit is open")
        if row.opened_at is not None:                        # cooldown elapsed: claim the probe
            row.half_open_in_flight = 1
            row.probe_expires_at = now + policy.probe_lease_seconds
            row.probe_owner = token_hex(16)                  # fencing token for this claim
            update(conn, row)
```

- The row lock makes check-and-set atomic across processes. Two workers racing get one winner.
- An **expired lease** (`probe_expires_at <= now`) falls through and is re-claimed, so a crashed
  worker cannot block the provider forever. Without this, shared state would turn a process crash
  into a permanent outage — the in-memory store has no such failure mode because the flag dies with
  the process.
- The lease must exceed the longest possible attempt: `AI_MAX_ATTEMPTS` × (initial call + one repair
  call) × `AI_TIMEOUT_SECONDS` + retry delays. With today's defaults that is 2 × 2 × 90 s = 360 s.
  Default `AI_HEALTH_PROBE_LEASE_SECONDS = 600`.
- `record_success` clears `opened_at`, `cooldown_seconds`, `half_open_in_flight` and
  `probe_expires_at`; it never clears `disabled_reason` (unchanged semantics). `probe_owner` is kept
  as the fencing token after resolution.
- `record_failure` reuses `_advance_breaker()` unchanged: a failed probe doubles the cooldown and
  re-opens; a transient failure below threshold only increments counters.
- `record_success`/`record_failure` consume the claim token from the worker's thread-local state.
  If a newer owner has replaced the lease, the stale result is ignored at the provider level, so an
  old worker cannot close or re-open a claim it no longer owns.
- `abandon()` clears `half_open_in_flight` and `probe_expires_at` only when the stored owner is still
  this worker's token; it leaves the breaker open and keeps `probe_owner` for fencing.
- Lock order is always provider row → model row, so no deadlock cycle exists. Deadlock (1213) is
  still retried twice, then surfaced as a store failure (§7).

### 5.5 Atomic quota admission

```python
def admit(provider, model, scope, policy):
    if not policy.enabled:
        return
    with read_tx() as (conn, now):                 # plain SELECT, no lock
        bucket = select(conn, provider, scope_key(model, scope))
        if bucket is None:
            return
        _expire(bucket, now)                       # existing lazy expiry
        if bucket.exhausted_unknown_reset:
            raise ProviderQuotaExhausted(QUOTA_EXHAUSTED_MESSAGE)
        if bucket.exhausted_until is not None:
            raise ProviderQuotaExhausted(QUOTA_EXHAUSTED_MESSAGE,
                                         retry_after_seconds=max(0.0, bucket.exhausted_until - now))
        if bucket.remaining is not None and bucket.remaining <= 0:
            raise ProviderQuotaExhausted(QUOTA_EXHAUSTED_MESSAGE)
```

- Read-only, so no lock and no write. It sees the last committed row, which is the same guarantee a
  single-process store gives.
- **What "atomic" cannot mean here:** there is no counter to decrement. Two workers admitting at the
  same instant both correctly see "not known exhausted". Requests already in flight when a `3036`
  lands are unavoidable — exactly as today. The guarantee M7 adds is: once exhaustion is committed,
  *every* worker rejects, and no worker can bypass it.
- `observe()` / `observe_success()` take `SELECT ... FOR UPDATE`, apply the extracted pure function,
  and commit. This preserves `3036` protection, `3040`/`Retry-After` handling, the 00:00 UTC reset,
  and "unknown is never zero" without re-deriving them in SQL.

### 5.6 State expiration and reset rules

| State | Expiry rule | Where enforced |
|---|---|---|
| Breaker `opened_at` + `cooldown_seconds` | wall clock comparison on every read | `routing_status`, `admit` |
| `half_open_in_flight` | `probe_expires_at` lease, default 600 s | `admit` |
| `disabled_reason` (auth/permission) | cleared once at startup (§8.4) | lifespan hook |
| `exhausted_until` | existing lazy `_expire`; `3036` protected until the documented reset | `get`, `admit`, `observe` |
| `exhausted_unknown_reset` | only a new authoritative observation clears it | unchanged |
| `rate_limited_until`, `resets_at` | existing lazy `_expire` | unchanged |
| Table growth | bounded: providers × (1 + models) + quota buckets. No cleanup job. | n/a |

### 5.7 Shared-store failure behaviour

| Operation | Store unavailable | Rationale |
|---|---|---|
| `routing_status()` | not routable, reason `state_unavailable` | Cannot prove the provider is admissible. |
| `admit()` | raise `ProviderNoEligibleCandidate(NO_ELIGIBLE_MESSAGE)` (`ai_unavailable`) | Fail closed, typed, honest. Not `ProviderCircuitOpen`: the circuit is unknown, not open. |
| `get()` (used for ranking only) | treat as unknown/healthy **only if** admission will still run | Admission is the gate; ranking is advisory. |
| `record_success` / `record_failure` / `abandon` | log WARNING, continue | Matches the existing defensive wrappers; recording must never fail an analysis. |
| `observe` / `observe_success` | log WARNING, continue | Same; the adapter already swallows recorder errors. |

Logging: one WARNING record `shared state unavailable` with allowlisted fields `provider`, `reason`
(the operation) and `exc_type` (class name only). Exception messages are not logged — they can contain
a DSN. No retry storm: the failure is raised immediately and the job fails with `ai_unavailable`.

**No automatic fallback to in-memory.** Falling back would mean two workers silently disagreeing,
which is precisely the defect M7 removes. If the operator wants memory behaviour, they set the flag
to `false` and restart — an explicit, logged, deliberate act.

### 5.8 Worker initialization and lifecycle

1. `get_settings()` (already cached) decides the mode once per process.
2. `app/main.py` lifespan, after `assert_mysql_8()`: if shared state is enabled, rebind the module
   store attributes and call `clear_credential_disables()`, then log the allowlisted event
   `shared_ai_state_enabled`.
3. No background threads, no timers, no scheduler. Expiry stays lazy, as today.
4. No shutdown hook: there is nothing to flush.
5. A worker that dies mid-probe leaves a lease that expires; a worker that dies mid-write leaves
   either the old or the new committed row (single-statement transaction).

### 5.9 Configuration changes

| Setting | Default | Effect |
|---|---|---|
| `AI_SHARED_STATE_ENABLED` | `false` | `false` = today's in-memory singletons exactly. `true` = MySQL stores. |
| `AI_HEALTH_PROBE_LEASE_SECONDS` | `600` | Crash recovery for the half-open claim; must exceed the worst-case attempt. |

That is the whole list. No flag for "fall back on failure", no TTL for disables, no per-store toggle
— each would be a second decision hidden in configuration.

### 5.10 Migration and rollback strategy

- **Up:** one Alembic revision creating the two tables. No data backfill: state is ephemeral.
- **Down:** `DROP TABLE ai_provider_quota`, `DROP TABLE ai_provider_health`. Losing rows is safe by
  construction (optimistic, never spend).
- **Code rollback:** set `AI_SHARED_STATE_ENABLED=false` and restart. The tables become inert; no
  downgrade needed. This is the primary rollback and it is one flag.
- The tables may be created and left empty before the flag is ever enabled, so schema and code
  deploy independently.

### 5.11 Multi-worker testing strategy

| Level | Test | What it proves |
|---|---|---|
| Unit, in-memory (existing) | all 350 B3 tests, unchanged | No regression; memory stays the default |
| Unit, DB store | transitions via `MysqlHealthStore`/`MysqlQuotaStore` against the `_test` schema | Same semantics as memory (same pure functions) |
| Cross-worker | two independent store instances over one DB; A fails to the threshold, assert B sees the open/half-open state | State is actually shared |
| Concurrency | 2 threads call `admit()` simultaneously after cooldown; exactly 1 succeeds | Probe claim is atomic |
| Crash recovery | set `probe_expires_at` in the past, assert the probe is re-claimable | No permanent lockout |
| Quota | A observes `3036`, B's `admit()` raises; a later success does not clear it | `3036` protection survives sharing |
| Failure | monkeypatch the engine to raise; assert admission → `ai_unavailable`, recording → no raise | Fail-closed + best-effort asymmetry |
| Isolation | assert the tables contain no resume text, token, account id or provider body | Privacy |
| Migration | `upgrade head` / `downgrade -1` on the test DB | Reversible |

Threads, not processes, are sufficient to prove the SQL is atomic: the lock is in MySQL, not in
Python. A true multi-process run is a staging check, not a CI test.

---

## 6. Files changed (as built)

**New**

| File | Purpose |
|---|---|
| `backend/app/db/models/ai_state.py` | `AiProviderHealth`, `AiProviderQuota` ORM models |
| `backend/alembic/versions/20261129_d4b7f2a91c03_ai_shared_provider_state.py` | create/drop the two tables |
| `backend/app/ai/shared.py` | `MysqlHealthStore`, `MysqlQuotaStore` |
| `backend/tests/test_ai_shared_state.py` | persistence, cross-connection, concurrency, failure, rollback, restart and wiring tests |

**Modified**

| File | Change |
|---|---|
| `backend/app/ai/health.py` | extract `apply_success`/`apply_failure`/`advance_breaker`; add `probe_expires_at`/`probe_owner` to `HealthRecord` and `probe_lease_seconds` to `BreakerPolicy`; `InMemoryHealthStore` behaviour unchanged |
| `backend/app/ai/quota.py` | extract `expire_bucket`/`apply_observation`/`apply_success_observation`/`check_admission`; `InMemoryQuotaStore` behaviour unchanged |
| `backend/app/core/config.py` | `ai_shared_state_enabled`, `ai_health_probe_lease_seconds` |
| `backend/app/db/models/__init__.py` | register the new models |
| `backend/app/main.py` | `_use_shared_ai_state()` in the lifespan: rebind the module singletons, then clear credential disables |
| `docs/STAGE2_AI_ARCHITECTURE.md` §9/§15 | shared-state mode, lease, failure behaviour |
| `docs/STAGE2_B3_ARCHITECTURE.md` §6.7/§8.7/§12 | as-built shared mode |
| `docs/STAGE2_B3_FINAL_REPORT.md` §14–§18 | M7 counts and status |

**Not changed:** privacy gate, model registry, provider allowlist, free-only policy, retry policy,
ranking rules, error taxonomy, API schemas, frontend, `requirements.txt`. `analysis.py`,
`cloudflare.py`, `providers.py` and `registry.py` keep their existing code; startup rebinds the
module-level store attributes they already use.

---

## 7. New dependencies or infrastructure required

**None.** No Redis, no client library, no new service, no new credential, no new network path. One
Alembic migration and two tables in the existing MySQL database. The only new runtime coupling is
the existing connection pool, which already backs every request.

---

## 8. Security and privacy implications

### 8.1 Data written to shared state

| Column | Content | Sensitive? |
|---|---|---|
| `provider`, `scope_key` | provider name, `"account"` or a model id | No — public identifiers |
| counters, timestamps, states | integers/floats | No |
| `disabled_reason` | `"auth"` / `"permission"` / admin string | No |
| `source`, `exhausted_source` | `"error_3036"`, `"retry_after"`, … | No |

Never written: resume text, JD text, prompt, response body, token, `Authorization`, Cloudflare
account id, error message, stack trace, request id, owner id, job id.

### 8.2 Preserved guarantees

- Privacy remains a **pure function of the request and the registry**, evaluated before any health or
  quota read. M7 does not touch `privacy.py` or `models.py`.
- Unknown retention/training/privacy evidence still fails closed.
- No new provider or model is approved; the allowlist and `AI_FREE_ONLY` are untouched.
- Cross-provider fallback stays unimplemented and unread.
- Ranking and error taxonomy are unchanged.

### 8.3 Logging

New records: `shared state enabled`, `shared state unavailable`, `shared state cleanup`. Allowlisted
fields only (`backend`, `provider`, `operation`, `error_type`, `rows`). Exception text is not logged.
The existing `ALLOWED_LOG_FIELDS` formatter drops anything else and counts it.

### 8.4 The stale-disable problem (new, caused by persistence)

Today a 401 disables the provider until the process restarts. With a shared persistent row, that
disable would survive every deploy: an operator who fixes the token would still be blocked with no
error explaining why. **Proposal:** clear `disabled_reason IN ('auth','permission')` once in the
startup lifespan, which reproduces today's restart semantics. In a rolling deploy each new worker
clears it; the provider is re-disabled by the next 401, so the window is at most one request. This is
an approval decision (§11, D3).

### 8.5 Least privilege

The tables need only `SELECT`, `INSERT`, `UPDATE`, `DELETE` on two tables for the existing
application user. No new grant, no DDL at runtime.

---

## 9. Failure-mode analysis

| # | Failure | Consequence with this design | Detection |
|---|---|---|---|
| 1 | Worker dies holding a half-open probe | Lease expires (600 s), next attempt re-claims | `shared state` logs; `probe_expires_at` |
| 2 | Worker dies mid-write | Transaction not committed; previous row intact | DB transaction semantics |
| 3 | MySQL unavailable | Admission denies with `ai_unavailable`; recordings log WARNING. The app cannot create or update jobs anyway. | `/ready` already fails; new WARNING |
| 4 | MySQL slow | Admission latency added to every attempt; bounded by driver timeout | latency in `provider attempt` |
| 5 | Two workers race the probe | Exactly one claims it (row lock) | concurrency test |
| 6 | Two workers observe 429 concurrently | Both write; last commit wins; `3036` protection cannot be cleared by the loser because it early-returns under the lock | unit test |
| 7 | NTP step backwards | Breaker may stay open or half-open slightly longer/shorter | documented; cooldown-bounded |
| 8 | Clock skew between hosts | Same, bounded by skew | documented; single-host deployment today |
| 9 | Deadlock (1213) | Bounded retry (2), then store failure → fail closed | WARNING `error_type=OperationalError` |
| 10 | Connection-pool exhaustion | Each analysis holds 1 connection for its whole run (pre-existing), plus short admission connections | `/ready` degradation; pool metrics absent — a gap |
| 11 | Stale `open` row after a long outage | Cooldown elapses, probe allowed, real request recovers it | same as today |
| 12 | Stale `disabled` row | Cleared at startup (§8.4); otherwise permanent | startup log `rows` |
| 13 | Operator sets the flag on a DB without the migration | Startup fails fast on first query; do not start | fail loud, no silent degradation |
| 14 | Flag flipped off mid-flight | Next process start uses memory; in-flight jobs finish on the old store | expected |

**Can stale observations incorrectly permit a request?** Only in two bounded ways, both inherent:
(a) a request already in flight when exhaustion is observed, and (b) a wall-clock step that expires a
cooldown early. Neither can cause spend — the paid path does not exist — and both cost at most one
request. No stale state can *bypass the privacy gate*, which is stateless.

---

## 10. Rollout and rollback plan

**Rollout (flag off by default, so the first deploy is a no-op):**

1. Deploy the migration alone. Verify both tables exist and are empty. Run the full suite.
2. Deploy the code with `AI_SHARED_STATE_ENABLED=false`. Behaviour is byte-identical to B3; the
   startup log says `shared state disabled`.
3. Staging, two workers: set the flag `true`, run the checks — one job succeeds, exactly one probe is
   claimed under induced failure, a `3036` observation blocks both workers, no sensitive field in the
   tables or logs.
4. Production: enable with the intended worker count. Confirm `/health`, `/ready`, one analysis,
   `route selected` with `health=healthy`, and the startup `shared state enabled` record.
5. Do not change provider approval, free-only, retry, routing or error settings.

**Rollback:** set `AI_SHARED_STATE_ENABLED=false`, restart. State reverts to in-memory; the tables
stay inert. Downgrade the migration only if the schema must be removed; dropping the tables loses
nothing.

**Not reversible:** observations are ephemeral by design, so there is no data to restore.

---

## 11. Risks and unresolved decisions

### Decisions requiring approval

| # | Decision | Recommendation |
|---|---|---|
| **D1** | **Does M7 get built now?** The deployment is one process; M7 is a scale-out enabler with zero current runtime benefit and a real availability cost (AI depends on DB admission). | Build the design into the docs now; implement only when a second worker is planned. If the answer is "stay single-process", the honest M7 deliverable is this document plus a one-line note in the architecture doc. |
| **D2** | Shared store: MySQL or Redis? | MySQL. Revisit if multi-host or if admission load is measurable. |
| **D3** | Stale `disabled_reason`: clear at startup, add a TTL, or persist until manual action? | Clear at startup — reproduces today's semantics with no new configuration. |
| **D4** | Fail-closed on store outage, or allow an explicit memory-degradation switch? | Fail closed. A degradation switch recreates worker divergence under load, which is when it matters most. |
| **D5** | Probe lease value and the wall-clock dependency. | 600 s, documented. Accept clock-skew boundedness. |
| **D6** | Migration timing: ship the tables dark before the flag is ever enabled? | Yes — schema and code deploy independently, and the flag stays off until staging passes. |

### Risks

1. **Availability coupling.** Every attempt now depends on a DB round trip. MySQL is already required
   to create the job, so this is a marginal increase, not a new dependency — but it is real, and it
   converts a DB hiccup into `ai_unavailable` rather than a best-effort attempt.
2. **Code volume.** Two store classes, two models, one migration, ~10 modified files. This is the
   largest change since B3 and the one most likely to introduce a subtle semantic drift, which is why
   §4 rule 2 (share the pure functions) is non-negotiable.
3. **Wall-clock semantics.** Health currently uses `monotonic`; shared state must use wall clock. A
   clock step changes cooldown behaviour. Bounded and documented, but it is a behaviour change for the
   health path even with the flag off if the extraction is careless — the in-memory store must keep
   its injected clock.
4. **Test-suite coupling.** `conftest.py` resets module singletons; the shared store needs table
   cleanup. If the default is off, existing tests are untouched, but a developer who enables the flag
   locally will see cross-test state leaks unless the fixture is right.
5. **Pool pressure.** Each in-flight analysis holds one connection for up to ~6 minutes; admission
   adds short-lived ones. With 2 workers × 10 pool and a handful of concurrent jobs this is fine;
   beyond that it needs measurement, and there are no pool metrics today.
6. **Semantics that cannot be shared.** `latency_ms_ewma` and `recent_outcomes` are diagnostic only;
   sharing them is deliberately skipped. Anyone later using them for routing would need to revisit.
7. **A false sense of consistency.** "Shared" does not mean "serialised": quota has no capacity
   counter, so concurrent requests are still allowed until exhaustion is observed. This must be
   documented, or a reader will assume M7 makes the 10k-neuron limit exact. It does not.

### Assumptions

- MySQL 8 remains the only datastore and the app keeps starting only when it is reachable.
- The application DB user may write to two new tables.
- The deployment stays single-host while M7 is evaluated.
- `AI_SHARED_STATE_ENABLED=false` remains the default and the rollback path.

### Work not performed

- No code, test, configuration, migration or dependency change.
- No commit, push, branch change or service restart.
- No live provider request.
- No production or multi-worker verification.
- No benchmark of the added DB latency.

---

## 12. Recommendation summary

Implement M7 as **two MySQL tables behind `AI_SHARED_STATE_ENABLED`, default off**, with the existing
in-memory stores kept as the default, the test double and the rollback path. Reuse the existing
transition functions so quota and breaker semantics cannot drift. Fail closed on admission when the
store is unavailable; keep recording best-effort. Add a probe lease so a crashed worker cannot lock
the provider out. Clear credential disables at startup so persistence does not strand a fixed token.

Before any of that, decide **D1**: if the backend stays a single process, M7 buys nothing and should
remain a documented design rather than shipped code.

---

## Outcome (decision recorded)

**D1 resolved: implemented (ADR-021).** The design above was built as specified: two MySQL tables,
one reversible migration, `MysqlHealthStore`/`MysqlQuotaStore` behind `AI_SHARED_STATE_ENABLED`
(default `false`), the existing pure transition functions reused, a leased/fenced half-open probe,
database UTC timing, fail-closed admission and best-effort recording. In-memory remains the default
and the rollback path. Shared quota observations still do not reserve neuron capacity.

ADR-020 remains unchanged in `docs/DECISIONS.md` as the historical deferral decision. The as-built
state is recorded in ADR-021 and `docs/STAGE2_B3_FINAL_REPORT.md` §16; tests live in
`backend/tests/test_ai_shared_state.py` (11 passed, full suite 361 passed).
