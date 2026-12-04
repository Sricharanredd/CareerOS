# Stage 5.3 — Groq Provider Integration

Status labels are the same as Stage 5.1/5.2:

| Label | Meaning |
|---|---|
| **Implemented** | Code exists and is wired into the existing routing path. |
| **Locally tested** | Covered by the backend suite on the local MySQL `_test` schema. |
| **Mock-verified** | Behaviour proven with `httpx.MockTransport`; no live provider call. |
| **Privacy-approved** | Registry row carries `resume_pii` approval and a privacy verification date. |
| **Live-verified** | A real request succeeded against Groq under this code. |
| **Production-verified** | Observed working in a deployed environment with real traffic. |
| **Blocked** | Deliberately incomplete because evidence or approval is missing. |

**Status: Implemented, locally tested, mock-verified. Not privacy-approved, not live-verified,
not production-verified. Disabled by default.**

## 1. Objective and scope

Add Groq as a second *implemented* adapter behind the existing Stage 5.1 routing architecture,
without approving it for resume data and without changing routing semantics.

In scope:

- a `GroqProvider` adapter using the shared provider protocol and `httpx`;
- configuration fields and `.env.example` placeholders;
- provider/model registration with verified capability evidence;
- Groq-specific typed-error normalisation, including 429 vs confirmed daily exhaustion;
- mocked tests, including privacy and routing regressions.

Out of scope and deliberately not done:

- privacy approval or `AI_APPROVED_PROVIDERS` / `AI_PROVIDER_ORDER` changes;
- live Groq calls, real credentials in tests, or a Groq console/DPA action;
- a separate routing engine, new tables, migrations, or provider-management UI;
- changes to Cloudflare behaviour, the Analyzer interface or the job/API contract;
- frontend changes.

## 2. Configuration

Added to `backend/app/core/config.py`:

| Setting | Default | Purpose |
|---|---|---|
| `ai_groq_enabled` | `False` | Construct the adapter. Not approval; the privacy gate still decides. |
| `groq_api_key` | `None` | Backend-only credential, read from the environment. |
| `groq_model` | `openai/gpt-oss-120b` | Registry model id. |

`backend/.env.example` gained empty placeholders only:

```
AI_GROQ_ENABLED=false
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-120b
```

Unchanged defaults: `AI_PROVIDER_ORDER=cloudflare`, `AI_APPROVED_PROVIDERS=cloudflare`,
`AI_ALLOW_CROSS_PROVIDER_FALLBACK=false`. No real key is stored in the repository, docs or tests.

## 3. Adapter (`backend/app/ai/groq.py`)

- Endpoint: `https://api.groq.com/openai/v1/chat/completions`.
- Bearer authentication; key must start with `gsk_`; the adapter raises `ProviderUnavailable`
  before any HTTP call when the flag is off or the key is missing/malformed.
- One HTTP request per `analyze()`; retries and admission stay in `app.ai.retry` / `app.ai.router`.
- `response_format.type = "json_schema"` with the existing `AnalysisOutput` schema, validated by
  the shared `validate_or_repair` with `max_repairs=0` (no silent second request).
- Context budget from the registry (131,072 tokens); oversized input fails before any HTTP call.
- Token usage (`prompt_tokens`, `completion_tokens`, `total_tokens`) is logged; prompt, resume
  text and credential are never logged or echoed in errors.
- Fixed, non-leaking error strings only.

`shortcut:` structured output uses `strict: false` because `AnalysisOutput.evidence` is optional
and Groq strict mode requires every field to be required. The shared Pydantic validator still
enforces the model. Upgrade to strict mode if the output model becomes fully required.

## 4. Error normalisation

| Provider signal | Typed error | Failover class |
|---|---|---|
| `401` | `ProviderAuthFailed` | terminal |
| `403` | `ProviderPermissionDenied` | terminal |
| `404` | `ProviderInvalidModel` | terminal |
| `400` / `422` / other 4xx | `ProviderError` (`provider_rejected`) | terminal |
| `413` | `ProviderError` (`resume_too_large_for_provider`) | capability |
| `429` + documented exhausted evidence | `ProviderQuotaExhausted` | quota |
| `429` without exhaustion evidence | `ProviderRateLimited` (bounded `retry-after`) | rate limited |
| `498`, `500`, `502`, `503`, `504` | `ProviderUnavailable` | provider unavailable |
| Timeout | `ProviderTimeout` | timeout |
| Network/transport failure | `ProviderNetworkError` | network |
| Non-JSON body | `ProviderJsonParseError` | invalid output |
| Missing `choices` / empty content | `ProviderInvalidOutput` | invalid output |
| `finish_reason=content_filter` | `ProviderBlocked` | blocked |

A plain `429` is **not** quota exhaustion. Daily exhaustion is recorded only when
`x-ratelimit-remaining-requests: 0` is accompanied by a parseable
`x-ratelimit-reset-requests`; otherwise it remains a bounded rate limit. The quota recorder is a
side observation: a store failure cannot fail an analysis.

## 5. Registry and privacy status

`backend/app/ai/models.py` Groq rows were corrected with verified facts:

- `trains_on_content=False` — Groq Services Agreement §4.2 (last modified 2026-06-22) prohibits
  training on customer content.
- `scope="account"` — Groq limits are applied per organization (RPM/RPD/TPM/TPD).
- `retention` clarified (inference not retained by default; ≤30-day abuse/reliability logs; ZDR
  available), `capability_verified_on="2026-12-01"`.

Still **not** approved:

- `privacy_verified_on` remains `None`;
- `approved_data_classes` does not include `resume_pii`;
- `privacy_approved` / `eligible_for_resume` remain `False`.

`privacy.py` is untouched: eight checks, unknown evidence is denial. With the corrected training
fact, Groq is denied by `privacy_unverified` and `data_class_not_approved`, not by
`training_unknown`. This is a data correction, not an approval.

Open items from Stage 5.2 remain open: free-tier ZDR conditions, DPA applicability, the
"Eligible Customers" wording, and account-specific privacy controls.

## 6. Routing integration

Groq is mapped in `providers.PROVIDERS` and `providers.MODEL_SETTING`. It is **not** in
`AI_PROVIDER_ORDER` or `AI_APPROVED_PROVIDERS`. `build_decision()` therefore never ranks it as a
candidate, regardless of `AI_GROQ_ENABLED` or key presence. `route_and_run_chain()` rebuilds the
decision before each attempt and never relaxes privacy.

M7 shared state is reused: `main._use_shared_ai_state()` rebinds `groq.quota_store` alongside the
Cloudflare quota store and the shared health store. No new table, no migration.

## 7. Tests (`backend/tests/test_ai_groq.py`)

All tests use `httpx.MockTransport` and a fake `gsk_test_placeholder` key. No socket is opened
and no live provider is called. Coverage:

- disabled flag and missing/malformed key fail before any HTTP call;
- request shape, endpoint, Bearer header, structured-output schema;
- success validation, malformed JSON, missing fields, empty content, content filter;
- usage logging without content or key leakage;
- 401/403/404/400/413/429/498/5xx mapping and one-request-per-call;
- rate limit vs confirmed daily exhaustion, `retry-after`, reset-duration parsing;
- quota recorder failure does not fail an analysis;
- timeout, network failure, oversized input, unregistered model;
- breaker opening through the shared retry path;
- privacy gate still denies Groq when listed and "approved";
- routing chain selects only Cloudflare even with Groq listed/approved/enabled;
- shared-state wiring rebinds the Groq quota store;
- baseline suite updated: an implemented adapter is not an approval.

Regression tests for providers, privacy, router, failover, Cloudflare, shared state and the full
backend suite pass.

## 8. What is proven, and what is not

| Claim | Status |
|---|---|
| Groq adapter implemented and wired into the provider abstraction | Implemented |
| Error/quota/retry-economy behaviour | Locally tested, mock-verified |
| Groq selected only with privacy approval | Locally tested |
| Groq privacy-approved for resumes | **Not approved** |
| Groq called with a real resume/JD | **Never** |
| Live Groq request | Not live-verified |
| Production behaviour | Not production-verified |

## 9. Enablement (only after privacy approval)

Do not enable ahead of approval. When the Stage 5.2 gaps are closed:

1. Record the approval in the registry: `privacy_verified_on`, `privacy_approved`,
   `resume_pii` in `approved_data_classes`, and evidence notes.
2. Set `AI_GROQ_ENABLED=true` and `GROQ_API_KEY` in the backend environment only.
3. Add `groq` to `AI_APPROVED_PROVIDERS`; add it to `AI_PROVIDER_ORDER` only when it should be
   attempted (order still determines priority).
4. Keep `AI_ALLOW_CROSS_PROVIDER_FALLBACK` unchanged unless cross-provider failover is intended.
5. Restart the backend and confirm `GET /api/v1/auth/me` reports `ai_configured=true`.
6. Run one controlled analysis and inspect logs for provider attribution, usage counts and the
   absence of prompt content.

## 10. Rollback

1. Set `AI_GROQ_ENABLED=false` (fastest, no restart of routing code) or remove `groq` from
   `AI_APPROVED_PROVIDERS` / `AI_PROVIDER_ORDER`.
2. Remove `GROQ_API_KEY` from the environment and restart the backend.
3. If a privacy issue is suspected, also remove the registry approval fields; the gate then denies
   Groq immediately without a code change.

Rollback requires no migration and no data cleanup: the adapter writes only shared health/quota
evidence keyed by provider, exactly like Cloudflare, and no job stores Groq-specific payloads.
