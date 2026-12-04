# Stage 5.1 — Intelligent AI Routing and Controlled Cross-Provider Failover

Status labels used throughout:

| Label | Meaning |
|---|---|
| **Implemented** | Code exists and is wired into the request path. |
| **Locally tested** | Covered by the automated backend suite on the local MySQL `_test` schema. |
| **Mock-verified** | Behaviour proven with scripted adapters and mocked transports; no live provider call. |
| **Live-verified** | A real request succeeded against a real provider under this code. |
| **Production-verified** | Observed working in a deployed environment with real traffic and monitoring. |
| **Blocked** | Deliberately not implemented because required evidence or approval is missing. |

## 1. Objective and scope

Add controlled cross-provider automatic failover to the existing AI analysis pipeline without
weakening the privacy-first architecture, the M7 shared-state guarantees or the API contract.

In scope:

- deterministic candidate discovery, privacy gating, capability filtering, quota/health filtering and
  ranking (reusing the existing M4 decision);
- an opt-in failover executor over that ranked list;
- a global attempt budget and terminal-failure rules;
- privacy-safe per-attempt and final-selection logging;
- configuration, tests and documentation.

Out of scope and deliberately not done:

- approving a new provider or model;
- paid tiers, training-enabled providers, or OpenRouter's upstream-dependent policy;
- a new database table, migration, Redis or other infrastructure;
- a large settings UI;
- changing the submitted job model, the API response shape or the migration history.

**Status: Implemented, locally tested, mock-verified.** Failover is **not** live-verified or
production-verified because only one provider is privacy-approved.

## 2. Baseline preserved

| Existing behaviour | Status |
|---|---|
| Privacy gate is the first filter; unknown evidence is denial | Unchanged |
| One logical `AnalysisJob` per submission; input-hash idempotency | Unchanged |
| `AI_ROUTING_ENABLED=false` reproduces the M3 single-provider path | Unchanged |
| M4 ranking, admission ownership and typed error taxonomy | Preserved; ranking extended only with deterministic tie-breakers |
| M7 `MysqlHealthStore` / `MysqlQuotaStore`, leased/fenced probe, fail-closed admission | Unchanged |
| API `AnalysisJobView` fields and status codes | Unchanged |
| Migration history | No new migration |

`route_and_run()` remains the single-provider path. Failover is a separate entry point,
`route_and_run_chain()`, used only when both `AI_ROUTING_ENABLED` and
`AI_ALLOW_CROSS_PROVIDER_FALLBACK` are true.

## 3. Routing pipeline

The pipeline is unchanged up to execution; Stage 5.1 adds the execution loop.

```
configured provider chain (AI_PROVIDER_ORDER)
  -> privacy gate (approval, data class, retention, training, free tier, JSON, context)
  -> operational filters (disabled, breaker, committed quota exhaustion)
  -> deterministic ranking
  -> per-provider admission (quota, then breaker) immediately before each HTTP attempt
  -> execution; on an allowed failure, rebuild the decision and consider the next candidate
```

Eligibility is rebuilt before every provider slot, not cached from the start of the request. A
quota exhaustion or breaker opening caused by attempt 1 is therefore visible before attempt 2.
Skipped candidates are recorded in `RouteDecision.skips` and logged at DEBUG, never called.

## 4. Provider discovery and eligibility

Discovery is configuration-driven, not hardcoded. `AI_PROVIDER_ORDER` defines membership and
priority; `AI_APPROVED_PROVIDERS` is a prerequisite, not a substitute for the registry.

| Provider | Privacy evidence today | Eligible | Notes |
|---|---|---|---|
| Cloudflare Workers AI | Verified row in `app/ai/models.py` | Yes | Only approved provider. |
| Gemini | Free-tier training terms fail the gate | No | Excluded |
| Groq | Training use not documented | No | Conditional |
| OpenAI | Policy passes, paid only | No | Excluded under free-only |
| xAI / Grok | No registry row or researched evidence | No | Blocked |
| OpenRouter | Policy depends on the underlying model | No | Blocked; per-model assessment required |

Adding a provider is a code change: a dated registry row with verified retention/training/context/
JSON/quota facts, plus approval and a privacy-notice update. Upstream model aggregators such as
OpenRouter cannot be approved as a single destination.

**Status: Implemented for the existing registry; provider expansion Blocked.**

## 5. Privacy gate (unchanged)

`app/ai/privacy.py` is evaluated before capability, health or quota. It denies when any of the
following is not affirmatively documented:

1. provider explicitly approved;
2. configured model registered;
3. model approved for the resume data class;
4. retention documented;
5. training use known and allowed;
6. free-tier eligibility holds under `AI_FREE_ONLY`;
7. structured JSON output documented;
8. context window known and large enough for the actual request.

Unknown is denial. Failover never relaxes this gate: a provider is only attempted if it appears in
the candidate list produced by a decision rebuilt immediately before the attempt. A privacy denial is
terminal and no adapter is constructed or called.

**Status: Implemented, locally tested, mock-verified.**

## 6. Capability filter

The capability checks are part of the same gate: JSON output must be documented and the model context
must fit the estimated request (resume + JD characters converted with the adapter's token rule, plus
prompt overhead). A candidate that cannot fit the input is skipped, never truncated.

If a provider rejects a request as too large at runtime (`resume_too_large_for_provider`), failover
may try a provider with a larger documented context. A malformed caller request is not retried
anywhere.

## 7. Quota and health

The existing M3/M2 stores are reused. Before every provider slot:

- a disabled provider is skipped;
- an open breaker is skipped; an elapsed cooldown exposes the provider as `half_open`;
- a committed quota exhaustion (`quota_exhausted`) is skipped; a short rate-limit window remains
  routable but ranks lower.

Admission still runs quota first, then breaker, atomically, immediately before each attempt.
`retry.py` remains the single admission owner on this path, so exactly one quota and one breaker
admission occur per attempt. A retry cannot bypass newly exhausted quota or an open breaker.

**Status: Implemented, locally tested, mock-verified; shared store tested on MySQL.**

## 8. Deterministic ranking

`rank_candidates()` is a total order with no randomness, score, ML or hidden weighting:

1. configured priority (index in `AI_PROVIDER_ORDER`);
2. health state (`healthy` < `degraded` < `half_open`);
3. quota state (`available`/`unknown` < `rate_limited`);
4. observed consecutive failures (existing health record);
5. observed latency EWMA (existing health record; missing sorts last);
6. provider name;
7. model id.

Priority stays first, so a chain with unique priorities keeps the documented operator order. The
observed values only break ties after priority, health and quota. They are read from the health store
as passive observations and never reserve capacity or claim a probe.

**Status: Implemented, locally tested.**

## 9. Failover execution

Entry point: `route_and_run_chain()` in `app/ai/router.py`.

Algorithm:

1. Start with `AI_MAX_TOTAL_ATTEMPTS` as the global HTTP-attempt budget.
2. Rebuild the decision; pick the highest-ranked candidate not already tried in this request.
3. Build its adapter. An unconfigured adapter is skipped (it is already normally filtered earlier).
4. Run the provider through `analyze_with_retry()` with `max_attempts = min(AI_MAX_ATTEMPTS,
   remaining_budget)`. Per-provider retries stay within the provider.
5. On success, return a `RouteOutcome` containing the output and the provider/model that actually
   served it; decrement the budget by attempts used.
6. On failure, classify it. A terminal failure re-raises immediately. A failover-eligible failure
   logs the reason, subtracts attempts used, and continues. A provider already tried is never
   selected again.
7. If the budget is exhausted or no untried candidate remains and something failed, raise
   `ProviderNoEligibleCandidate` (`ai_unavailable`) with a generic message.
8. If nothing was tried and the decision is empty, reuse the existing specific mapping (privacy,
   quota, breaker, capability, shared-state unavailable).

Properties:

- one logical job and one result;
- input idempotency and submit-time behaviour unchanged;
- no database lock held across provider HTTP (admission transactions are short and closed before the
  call);
- bounded attempts, no infinite loop, no repeated same-provider slot;
- first valid result wins;
- no privacy bypass.

**Status: Implemented, locally tested, mock-verified.**

## 10. Failure classification

| Failure | Class | Failover? | Reason |
|---|---|---|---|
| `ProviderQuotaExhausted` | quota | Yes | Another provider may still have quota |
| `ProviderRateLimited` | rate limit | Yes | Short window; another provider may serve now |
| `ProviderAuthFailed` | auth | Yes | Provider disabled; another provider may work |
| `ProviderPermissionDenied` / entitlement | permission | Yes | Account/model restriction is provider-specific |
| `ProviderTimeout` | timeout | Yes | Controlled retry in-provider, then next provider |
| `ProviderUnavailable` / network error | unavailable | Yes | Provider outage |
| `ProviderInvalidOutput` / schema / JSON | quality | Yes | Model-specific output failure; another provider may comply |
| `ProviderInvalidModel` | invalid model | Yes | Provider-specific model id |
| `ProviderUnsupportedCapability` | capability | Yes | Another provider may satisfy context/JSON |
| `resume_too_large_for_provider` | capability | Yes | Try a larger documented context |
| `ProviderCircuitOpen` | circuit | Yes | Breaker is per provider |
| `ProviderPrivacyDenied` | privacy | **No** | Gate result; no destination may receive the data |
| `ProviderBlocked` | safety | **No** | Same content is refused elsewhere; do not spray |
| Caller-rejected request | invalid request | **No** | Retrying cannot fix malformed input |
| `ProviderNoEligibleCandidate` (shared state down) | shared state | **No** | Fail closed when shared state is unavailable |

Same-provider retries are bounded by `AI_MAX_ATTEMPTS` and the existing retry policy; cross-provider
failover happens only after that policy gives up on the current provider. A rate-limit failure is not
retried against the same provider beyond the documented policy.

## 11. Configuration

All routing controls are settings, never hardcoded per provider.

| Setting | Default | Meaning |
|---|---|---|
| `AI_PROVIDER_ORDER` | `cloudflare` | Chain membership and priority |
| `AI_APPROVED_PROVIDERS` | `cloudflare` | Approval prerequisite; does not verify by itself |
| `AI_ROUTING_ENABLED` | `true` | M4 decision path; `false` reproduces M3 |
| `AI_ALLOW_CROSS_PROVIDER_FALLBACK` | `false` | Enables `route_and_run_chain()` |
| `AI_MAX_ATTEMPTS` | `2` | Per-provider adapter invocations |
| `AI_MAX_TOTAL_ATTEMPTS` | `4` | Global adapter invocations across the whole request (1–10) |
| `AI_FREE_ONLY` | `true` | Paid models are denied |
| `AI_ALLOW_TRAINING_PROVIDERS` | `false` | Training providers are denied |
| `AI_BREAKER_*` | existing | Breaker thresholds and cooldown |
| `AI_QUOTA_ENABLED` | `true` | Quota admission and evidence |
| `AI_SHARED_STATE_ENABLED` | `false` | M7 MySQL-backed health/quota stores |
| `AI_HEALTH_PROBE_LEASE_SECONDS` | `600` | Shared half-open probe lease |

Enable/disable is configuration too: a provider is enabled by being in `AI_PROVIDER_ORDER` and
approved in `AI_APPROVED_PROVIDERS`; removing it from the order disables it. There is no separate
per-provider switch or settings screen.

Safe default: failover off. Secrets (`CLOUDFLARE_API_TOKEN`, etc.) remain environment-only and are
never logged, returned or stored in the routing state.

## 12. Observability

Per attempt (`retry._log_attempt`, INFO, logger `careeros.ai`):

- job id (when supplied), provider, model, attempt number, status, failure code, failure class,
  latency, retry delay.

Per routing decision and final selection:

- `route failover`: job id, provider, model, failure code, failover reason (or `terminal`), attempts
  used, providers tried;
- `route success`: job id, final provider, final model, attempts used, duration;
- `route exhausted`: job id, last failure code, providers tried, total attempts, duration;
- skips remain DEBUG and carry only provider, model and reason.

Never logged: API keys or tokens, prompts, resume text, job-description text, company/user data,
provider response bodies or error messages.

There is no persisted per-attempt history. `analysis_job.attempts` still counts background runs, not
provider attempts, so the API contract is unchanged. Adding attempt history would require a schema
proposal and migration; it was deliberately not added.

**Status: Implemented, locally tested.**

## 13. Shared state and concurrency

When `AI_SHARED_STATE_ENABLED=true`, ranking and admission use the existing M7 MySQL stores:

- reads used for ranking are plain consistent reads and fail soft for observations;
- a shared-state read failure that affects routability fails closed with `ai_unavailable`;
- admission re-checks under a short row lock; no lock is held across a provider call or retry sleep;
- the half-open probe is leased and fenced, so only one worker probes and a stale worker cannot
  overwrite newer state.

Known limit (unchanged from M7): quota observations are **not reservations**. Two concurrent requests
can both pass admission before either observes an exhaustion. Failover does not change this and does
not fabricate capacity. Exact capacity reservation would need a product decision and additional
state, and is not implemented.

**Status: Implemented, locally tested against MySQL.**

## 14. API and frontend behaviour

API contract unchanged: the existing `AnalysisJobView` fields are reused. On success the job records
the provider and model that actually served the result. On total failure the job keeps its submit-time
attribution and reports `ai_unavailable`.

Frontend (`frontend/src/pages/AnalyzerPage.tsx`):

- when failover succeeds, the normal result view is shown; raw provider errors are never rendered;
- when every provider fails, the page shows “AI analysis is temporarily unavailable” with the generic
  message, no stack trace, no provider body and no credentials;
- the stale Gemini-only setup hint was replaced with provider-neutral guidance.

**Status: Implemented; frontend change is a small conditional, not a redesign.**

## 15. Testing and verification

New file `backend/tests/test_ai_failover.py` covers:

- routing: single/multiple candidates, configured priority, deterministic repeat decisions, privacy
  rejection, capability rejection, quota exhaustion, open breaker;
- ranking tie-breakers and the observable-only candidate fields;
- failure classification for every failover-eligible and terminal class;
- execution: quota-skip without an HTTP call, rate-limit failover, 5xx/timeout retry-then-failover,
  auth failover without retry, privacy/safety/invalid-request terminality, all-fail controlled error,
  global budget stop, no repeated provider, structured/content-free logs;
- shared state: MySQL quota exclusion, MySQL breaker exclusion, database failure fail-closed,
  concurrent decisions;
- job integration: actual provider persisted, idempotent resubmission, failover disabled keeps the
  single-provider path, all-fail error, privacy denial calls no adapter.

All provider traffic is mocked; no real credential or socket is used. Existing no-fallback tests were
kept: they exercise the default `route_and_run()` path and the privacy filter, which are unchanged.
`test_ranking_has_no_invented_cost_or_latency_fields` was updated for the two new observed fields.

Verification status:

| Scope | Status |
|---|---|
| Failover logic and job integration | Locally tested, mock-verified |
| Existing AI suite (router, retry, health, quota, breaker, integration, shared state, providers, B3 baseline, analysis) | Passed (228 tests in the targeted run) |
| Full backend suite | **402 tests pass**, verified in four sequential groups (146 + 97 + 26 + 133) with no failures. A single-process run had already passed 401 before the last test was added; the final single-process rerun exceeded the 30-minute shell timeout, so the final confirmation was grouped. |
| Live failover across two real providers | Not verified — only one provider is approved |
| Production behaviour | Not verified |

## 16. Rollout, rollback and limitations

Rollout:

1. Keep `AI_ALLOW_CROSS_PROVIDER_FALLBACK=false` (default). Behaviour is exactly M4.
2. Deploy; confirm the existing AI and full backend suites pass.
3. Only after a second provider is approved: add its dated registry evidence, name it in the privacy
   notice, add it to `AI_APPROVED_PROVIDERS` and `AI_PROVIDER_ORDER`, then enable failover.
4. Observe `route failover`, `route success` and `route exhausted` records, `ai_unavailable` rate and
   provider error codes.

Rollback: set `AI_ALLOW_CROSS_PROVIDER_FALLBACK=false` and restart. No migration, table or stored
state is involved. The M7 shared stores and all existing behaviour are unaffected.

Limitations and blocked work:

- **No second approved provider.** Failover is mock-verified only; production has one candidate.
  Enabling another provider is Blocked on dated official evidence and a privacy-notice update.
- **No attempt-history persistence.** Logs are the only record; retention is the operator's logging
  policy. A history table needs a schema/migration proposal and approval.
- **Quota is observational.** Concurrent requests are not reserved; see §13.
- **One model per provider.** Model-level routing (for example 70B → 8B) is not implemented.
- **OpenRouter and aggregators** need a per-underlying-model privacy assessment.
- **No live/production verification** for failover until a second provider exists.
- Invalid-output failover can mask a systematically broken prompt on one model; the failure code still
  appears in logs and health observations.
