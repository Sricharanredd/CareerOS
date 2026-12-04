# Architecture Decision Record

## ADR-001 — MySQL 8.0 as the only database
Accepted. Single deployment target, transactions and constraints we rely on, and the owner
inspects the schema in MySQL Workbench. `app/db/session.py` refuses to build an engine for
any dialect other than `mysql+pymysql`, and `app/main.py` calls `assert_mysql_8()` at startup.
There is no SQLite fallback in runtime code. Tests use a separate MySQL schema whose name
must end in `_test`, guarded by `CAREEROS_ENV=test`.

## ADR-002 — UUID (CHAR(36)) primary keys
Accepted. PRD allows BIGINT or UUID. UUIDs keep client-side optimistic creation and merging
trivial, and CHAR(36) keeps rows readable when browsing in Workbench. Index bloat is
irrelevant at single-owner scale.

## ADR-003 — Access token in memory, refresh token in an HttpOnly cookie
Accepted. Access token: JWT, 15 minutes, sent as `Authorization: Bearer`. Refresh token:
opaque 256-bit value, stored hashed (SHA-256) in `session.refresh_hash`, sent only as an
HttpOnly cookie scoped to `/api/v1/auth`. The SPA never persists the access token, so XSS
cannot exfiltrate a long-lived credential. Rotating refresh tokens with family-based reuse
detection: presenting a revoked token revokes the whole family.

## ADR-004 — Double-submit CSRF for cookie-authenticated endpoints
Accepted. `POST /auth/refresh` and `/auth/logout` are the only cookie-authenticated routes.
They require `X-CSRF-Token` to equal the readable `careeros_csrf` cookie. Bearer-authenticated
routes are immune to CSRF by construction.

## ADR-005 — Alembic owns the schema; nothing is auto-created at startup
Accepted. `Base.metadata.create_all` appears only in the test fixture. Startup validates
connectivity and version, nothing more.

## ADR-006 — Full entity graph in one initial migration
Accepted. The initial revision creates every PRD entity, including tables whose endpoints
arrive in later phases. This is preferable to five migrations that rewrite relationships
later, and it lets the owner review the complete model in Workbench on day one.

## ADR-007 — Local private filesystem for uploads
Accepted. Files are written to `backend/storage/<kind>/<uuid>` with generated names, the
original name kept only as metadata, and served exclusively through an authenticated
endpoint. Object storage stays out of v1 (PRD non-goal without approval).

## ADR-008 — Provider-independent AI adapter
Accepted. `app/ai/` defines the `AnalysisProvider` protocol, a Gemini REST implementation and
a deterministic stub used by tests. Prompt version and input hash live with the job row, so
results are reproducible and duplicate requests are idempotent. A missing key marks the job
failed with `ai_not_configured` instead of fabricating a result. The analyzer exposes
`/api/v1/analyses`, `/stats` and `/resume-scores`; jobs run through FastAPI background tasks.

## ADR-009 — Soft archive instead of hard delete for user data
Accepted. Companies, job descriptions, resumes and applications archive. Hard delete is
blocked when a resume version is referenced by an application or analysis, and the API
explains why.

## ADR-010 — Error envelope and pagination contract
Accepted. Errors always return `{"error": {"code", "message", "details", "request_id"}}`.
Lists return `{"items": [...], "total": n, "page": p, "page_size": s}`, `page_size <= 100`.

## ADR-011 — Commit before the response leaves the app
Accepted. FastAPI exits `yield` dependencies after sending the response, so a client that
immediately refetches a list after a mutation could read pre-commit rows. `app/core/routing.py`
defines `CommittingAPIRouter`/`CommitBeforeResponseRoute`; the session is exposed on
`request.state` by `get_db` and committed once the endpoint has produced its response. The
teardown commit remains as a fallback for requests that bypass a route handler. An
`IntegrityError` raised by the pre-response commit is not translated into the error
envelope; services must keep flushing so constraint failures surface inside the handler.
Fixing the residual 500 path is deferred to the v2 schema work.

## ADR-012 — `tzdata` is a runtime dependency (D11)
Accepted. Windows has no system IANA timezone database, so `zoneinfo.ZoneInfo("UTC")`
raises `ZoneInfoNotFoundError` on a fresh machine. `tzdata` is pinned in
`backend/requirements.txt` and installed with the rest of the runtime dependencies. No
application code uses `ZoneInfo` yet; the first consumer is the owner-timezone work in v2.

## ADR-013 — `Application.follow_up_on` is derived at read time (D12)
Accepted. The earliest pending follow-up due date is authoritative. The serializer computes
`MIN(follow_up.due_on)` for pending rows; the `application.follow_up_on` column becomes
dormant and is dropped in a later migration (M6). Until that migration, the column stays in
the table so the previous values remain recoverable; writes to it are removed together with
the projection, not before.

## ADR-014 — One-time backfill preserves the existing follow-up date (D13)
Accepted. Before derivation ships, rows whose `follow_up_on` is earlier than their earliest
pending follow-up (or that have none) get a pending follow-up inserted from the stored
value. Deferred data (a stale date) is preserved rather than silently discarded, and no
derived value changes on deploy day.

## ADR-015 — Explicit up/down ordering, no drag-and-drop (D14)
Accepted. Kanban columns sort by a server-defined order (updated or created) and each card
can be moved with an explicit control. Drag-and-drop needs pointer, keyboard and touch
fallbacks plus an ordering column; it is not part of v1.

## ADR-016 — Last contact is global, not per-application (D15)
Accepted. "Last contact" is the newest interaction timestamp for the owner, used where a
single recency signal is needed. Per-application recency stays available by filtering the
interactions relation; no denormalized per-application column is added.

## ADR-017 — Deleting a contact cascades to its interactions (D16)
Accepted. Interactions belong to a contact and have no meaning without it. The foreign key
is `ON DELETE CASCADE`, matching the owner-scoped delete endpoint, which is the only path
that removes a contact.

## ADR-018 — JD/company consistency is a separate change (D17)
Accepted. `validate_references` currently checks ownership only, so a job description from
company A can be attached to an application for company B. The fix validates
`job_description.company_id == application.company_id` in the service layer and adds a
regression test. It is deliberately not bundled into Stage 0 static validation.

## ADR-019 — Interview rounds stay free text (D18)
Accepted. `interview.round_no` remains an integer the owner chooses, and any round label
("System design", "Bar raiser") lives in the free-text fields. Auto-numbering and a rounds
catalog are out of scope; the API only supplies the next integer as a default.

## ADR-020 — M7 shared provider health/quota state is deferred

Accepted. M7 was researched and a full architecture proposal was produced in
`docs/STAGE2_B3_M7_ARCHITECTURE_PROPOSAL.md`. Implementation is **deferred** until the backend is
actually deployed with more than one worker or instance. No shared-state infrastructure, table,
migration, dependency or configuration exists, and none was added.

Why deferred: the current deployment is a single `uvicorn` process (`SETUP.md`). With one process,
health and quota state cannot diverge, and a restart reset is safe by design (the worst case is one
wasted request; the paid path does not exist and the privacy gate is stateless). Shared state would
add an availability dependency and the largest code change since B3 for no current runtime benefit.

Preferred technology if it is built: **MySQL-backed stores**, reusing the existing database, engine
and connection pool, behind `AI_SHARED_STATE_ENABLED` (default `false`). No Redis and no new service,
because MySQL 8 is already a hard startup requirement and therefore not an additional single point of
failure. This preference is subject to validation during implementation; Redis remains the better
option if the backend ever runs multi-host.

Four design refinements must be settled before implementation:

1. **Probe lease fencing/ownership** — a crashed worker must not hold the half-open probe, and a
   stale lease owner must not be able to complete a claim it no longer owns.
2. **Short database transactions** — locks are held only for the read-modify-write, never across a
   provider call or a retry sleep.
3. **UTC/database-authoritative lease timing** — the shared store must use one authoritative clock
   (UTC wall clock, preferably the database) rather than per-process `monotonic`.
4. **Explicit startup-reset semantics** — persisted health state, especially `disabled_reason`, must
   be cleared deliberately at startup or given a TTL so a fixed credential is not stranded.

Shared quota observations **do not** provide exact neuron-capacity reservation. There is no
remaining-capacity counter for Cloudflare Workers AI; sharing state only guarantees that a committed
`3036` exhaustion is visible to every worker. Concurrent requests already in flight are not
prevented, and no capacity number is fabricated.

Reconsider M7 when any of these becomes true: multiple Uvicorn workers, multiple backend instances,
horizontal scaling, or a demonstrated need for shared provider health/quota state.

## ADR-021 — M7 shared provider health/quota state is implemented (MySQL, default off)

Accepted. This ADR authorizes and records the M7 implementation that ADR-020 deferred; ADR-020 is
preserved unchanged as the historical decision and rationale. The reconsideration triggers were met
by an explicit product decision to make the backend safe for more than one worker, not by a claim
that the current single-process deployment needs it. `AI_SHARED_STATE_ENABLED` defaults to `false`,
so a single worker and the test suite keep the process-local behaviour exactly.

Implementation:

- Two tables, `ai_provider_health` and `ai_provider_quota`, created by one reversible Alembic
  migration. The existing MySQL 8 engine and pool are reused; there is no Redis, no new service, no
  new dependency and no new credential.
- `MysqlHealthStore` and `MysqlQuotaStore` implement the unchanged `HealthStore`/`QuotaStore`
  protocols. The in-memory stores remain the default, the test double and the rollback path.
- Mutations reuse the existing pure transition functions (`apply_success`, `apply_failure`,
  `advance_breaker`, `apply_observation`, `apply_success_observation`, `check_admission`), so breaker
  and quota semantics cannot drift between backends.
- Every mutation is a short transaction: materialise the row, `SELECT ... FOR UPDATE`, apply the
  transition, update. No lock is held across a provider call or a retry sleep.
- Half-open admission is atomic across workers: exactly one worker claims the probe. The claim is
  leased (`AI_HEALTH_PROBE_LEASE_SECONDS`, default 600 s) and fenced by a `probe_owner` token, so a
  crashed worker cannot lock the provider out and a stale owner cannot overwrite a newer claim.
- Timing is database-authoritative UTC (`UNIX_TIMESTAMP(UTC_TIMESTAMP(6))`), never per-process
  `monotonic`, so workers agree on cooldown and lease boundaries.
- Quota remains observational. Admission rejects only committed exhaustion; it never reserves
  capacity, decrements a counter or invents a remaining number. The protected `3036` window survives
  success observations and clears only at its documented reset.
- Admission fails closed when the shared store is unavailable (`ai_unavailable`), recording stays
  best-effort through the existing recorder guards, and no database error is exposed to the API.
  There is no silent fallback to memory while shared mode is on.
- Restart semantics are explicit: `disabled_reason` values `auth` and `permission` are cleared once at
  startup so a fixed credential is not stranded; counters, breaker cooldown, probe leases and quota
  evidence survive. Manual disables and all other state are not reset.
- Tests: 11 new tests cover cross-connection persistence, exclusive and leased half-open admission,
  concurrent probe claims, stale-result fencing, `3036` protection, fail-closed admission, transaction
  rollback, restart semantics, observational quota and startup wiring. The full backend suite is
  **361 passed** and the migration was verified `downgrade` then `upgrade` on the `_test` schema.

Shared quota observations still do **not** provide exact neuron-capacity reservation; they only make
a committed exhaustion visible to every worker. Concurrent requests already in flight are not
prevented, and no capacity number is fabricated.

## ADR-022 — Controlled cross-provider failover (Stage 5.1, default off)

Accepted. This ADR authorizes a failover executor over the existing M4 candidate list. It does not
approve a new provider, model, paid tier or training policy; only Cloudflare passes the privacy gate
today. `AI_ALLOW_CROSS_PROVIDER_FALLBACK` defaults to `false`, so the M4 single-provider path and its
error codes are unchanged unless an operator opts in.

Decision:

- `route_and_run_chain()` rebuilds `RouteDecision` before every provider slot and attempts only
  candidates the privacy gate approved in that same rebuild. Privacy is never bypassed by failover.
- Per-provider retries and quota/breaker admission stay owned by `app.ai.retry`; the chain only
  chooses the next provider. No database lock is held across a provider call.
- Failover is attempted only for failures another provider could plausibly fix (rate limit, quota,
  auth/permission, timeout, unavailability, invalid output/model, capability). Privacy denial, safety
  blocks, caller-rejected requests and shared-state unavailability are terminal and fail closed.
- A global `AI_MAX_TOTAL_ATTEMPTS` budget bounds the chain; a provider already tried is never selected
  again in the same logical request. If every eligible provider fails, the job fails with
  `ai_unavailable` and a generic user-facing message.
- No attempt-history table and no migration are added. Per-attempt facts are structured logs only
  (job id, provider, model, attempt, outcome, failure class, failover reason, latency, final provider,
  duration); no prompt, resume, JD, credential or provider body is logged.
- Enabling a second provider remains blocked on dated, verified official evidence for privacy,
  retention, training, free-tier quota and capability, and on naming it in the privacy notice.
  OpenRouter would need a per-underlying-model assessment before any use.

Consequences: failover is **mock-verified only** until a second provider is approved. With one
approved provider the chain contains one candidate and behaviour is identical to M4. Quota
observations are still not reservations, so concurrent requests can both be admitted before an
exhaustion is recorded.
