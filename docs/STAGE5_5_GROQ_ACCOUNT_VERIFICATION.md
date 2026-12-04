# Stage 5.5 — Groq Account Evidence Capture and Synthetic Smoke Test

**Status: CONDITIONAL — MORE EVIDENCE REQUIRED. No live Groq request was made.**

No account evidence was supplied by the user during this stage, and no live test was authorized.
Everything account-specific below is therefore **UNVERIFIED**. This document records the checklist,
the evidence status, the smoke-test mechanism that is ready to run, and the exact results of what
*was* executed (mocked tests, full suite, lint, typecheck).

Evidence labels used throughout:

| Label | Meaning |
|---|---|
| **Repository-verified** | Read from the code in this working tree. |
| **Public-documentation verified** | Supported by an official Groq page or contract read on the date recorded. |
| **Mock-verified** | Proven with a mocked HTTP transport; no socket, no key, no provider call. |
| **Account-verified** | Confirmed inside the actual Groq account that owns the key. |
| **Live-verified** | A real request was sent to Groq and the response was observed. |
| **Production-verified** | Observed in a deployed environment with real traffic. |

Nothing in this document is Account-verified, Live-verified, or Production-verified.

---

## 1. Git safety findings

- Branch: `main`.
- `git status --short`: 23 modified files and 12 untracked entries — all expected pre-existing
  M7 / Stage 5.1 / 5.2 / 5.3 / 5.4 work, plus the two files added by this stage below.
- `git diff --check` and `git diff --cached --check`: clean. Only LF→CRLF warnings; no whitespace
  errors, no conflicts, nothing staged.
- No reset, clean, overwrite, commit, push, or branch change.
- Added by this stage: `backend/scripts/__init__.py`, `backend/scripts/groq_smoke.py`,
  `backend/tests/test_groq_smoke_harness.py`, this document. No existing file was modified.

---

## 2. Account evidence checklist and status

Every item below was requested. **None was supplied**, so all remain UNVERIFIED. Do not read a
row as "done" because Stage 5.4 listed it as an action.

| # | Item | Status | Evidence date | Remaining uncertainty |
|---|---|---|---|---|
| 1 | Account plan (Free / Developer / Enterprise) | **UNVERIFIED** | — | Determines rate limits and possibly ZDR eligibility. |
| 2 | Organization ID and legal contracting entity | **UNVERIFIED** | — | Groq LLC / Groq UK Limited / Groq Limited / Groq Public Sector change the governing law and transfer mechanism. |
| 3 | Country / applicable jurisdiction | **UNVERIFIED** | — | SCC module and DPA annexes depend on it; India DPDP is not named in the DPA. |
| 4 | Services Agreement acceptance (version + date) | **UNVERIFIED** | — | Stage 5.4 read the public text (last modified 2026-06-22); the account's accepted version is a separate fact. |
| 5 | DPA applicability (version + acceptance) | **UNVERIFIED** | — | Public DPA effective 2025-10-15 is auto-incorporated; acceptance record is account-specific. |
| 6 | ZDR availability for this account | **UNVERIFIED** | — | Docs say "All customers"; Services Agreement §4.2 says "Eligible Customers", undefined. |
| 7 | ZDR enabled state | **UNVERIFIED** | — | A toggle that exists is not a toggle that is on. |
| 8 | ZDR covers `/openai/v1/chat/completions` | **UNVERIFIED** | — | The public endpoint table says ZDR-eligible; the account's effective config is unread. |
| 9 | Model limits: RPM / RPD / TPM / TPD for `openai/gpt-oss-120b` | **UNVERIFIED** | — | Public free-plan table: 30 RPM, 1K RPD, 8K TPM, 200K TPD. Console may differ. |
| 10 | API key's project is permitted to call the model | **UNVERIFIED** | — | A key that authenticates may still lack model permission. |
| 11 | Subprocessor review (`trust.groq.com/subprocessors`) | **UNVERIFIED** | — | List contents and the 15-day objection window were not inspected. |
| 12 | Written Groq clarification of "Eligible Customers" | **UNVERIFIED** | — | The only public statement is the undefined term in §4.2. |

No API key, password, token, or credential was requested, received, printed, logged, or stored at
any point in this stage. The smoke harness accepts a key only from the process environment and
refuses to run without it.

---

## 3. Evidence still missing (blocking)

The three checks that keep Groq out of routing are unchanged:

1. `AI_APPROVED_PROVIDERS` does not contain `groq` — a deliberate policy decision, not a gap.
2. The Groq registry rows carry no `resume_pii` and `privacy_verified_on=None` — no dated
   privacy sign-off exists.
3. Account-level facts in §2 (plan, entity, acceptance, ZDR enablement, limits, model access)
   are unverified.

Items 1 and 2 must not be closed before item 3, and item 3 cannot be closed by research.

---

## 4. Eight-check privacy assessment (gate unchanged)

Gate: `backend/app/ai/privacy.py`. Unknown is denial. No line of the gate was modified.

| # | Check | Requirement | Verdict | Basis |
|---|---|---|---|---|
| 1 | Provider approved | `groq in AI_APPROVED_PROVIDERS` | **FAIL** | Repository: default `cloudflare`. |
| 2 | Model registered | Registry row for the configured model | **PASS** | Repository: `openai/gpt-oss-120b` row. |
| 3 | Resume data class + privacy date | `resume_pii` + `privacy_verified_on` | **FAIL** | Repository: both absent. |
| 4 | Retention documented | Non-empty, not `unknown` | **PASS** | Public docs + contract (§4.2, Your Data, DPA §10). |
| 5 | Training known and allowed | `trains_on_content is False` | **PASS** | Contract §4.2 (public-documentation verified). |
| 6 | Free-tier eligibility | `free_tier is True` under `AI_FREE_ONLY` | **PASS (capacity caveat)** | Public docs; 8K TPM free plan. |
| 7 | Structured JSON output | `json_output is True` | **PASS** | Public docs: JSON Schema mode. |
| 8 | Context ≥ 8,000 | `context_tokens >= required` | **PASS** | Public docs: 131,072. |

**Decision: CONDITIONAL — MORE EVIDENCE REQUIRED.** Unchanged from Stage 5.4. The decision is
independent of any API behaviour: a successful call proves the endpoint works, not that Groq may
process candidate data.

Defaults confirmed unchanged in `backend/app/core/config.py`:
`ai_groq_enabled=False`, `ai_provider_order="cloudflare"`, `ai_approved_providers="cloudflare"`,
`ai_free_only=True`.

---

## 5. Smoke-test mechanism (implemented; not executed)

The existing adapter could not be used safely as-is for an isolated test: `GroqProvider` is a
normal adapter whose only constructor-side requirement is `ai_groq_enabled=True` plus a key, but
there was no way to run it without a throwaway script that might leak the key or the prompt.
Rather than change the adapter (which would risk the production path), the smallest addition is a
subclass in a standalone operator script.

`backend/scripts/groq_smoke.py` — not imported by the application, not part of startup, no DB,
no router, no privacy-gate interaction.

| Requirement | Implementation |
|---|---|
| Synthetic input only | Fixed fake candidate ("Jordan Example", "Example Employer"), fake JD ("Example Corp"). No file, form, or DB input. |
| Configured adapter | `ObservingGroqProvider(GroqProvider)` — borrows the real request build, response parsing, error mapping, and budget check; overrides only `_post` to capture status/headers/usage. |
| Configured model | `openai/gpt-oss-120b`, asserted by `provider.model` in the summary. |
| JSON-schema output | Real adapter path: `response_format` JSON Schema, then the shared Pydantic validator. Summary reports `validated_schema`, `score`, `finding_count` — never the body. |
| Usage metadata | Only `prompt_tokens`, `completion_tokens`, `total_tokens`, ints only, no floats/bools. |
| HTTP status + rate-limit headers | Only the seven documented `retry-after` / `x-ratelimit-*` headers are retained. |
| Bounded timeout | `ai_timeout_seconds=30` (below the production default of 90). |
| No internal retries | One `analyze()` call, one `_post`. The script returns after the first outcome. |
| Never print/persist the key | Key read from `GROQ_API_KEY` only; never referenced in the summary; a test asserts a sentinel key never appears in output. |
| Never log prompts or bodies | The response body is parsed for `usage` and immediately discarded; the prompt is never serialized. A test plants a canary in the resume and asserts it is absent from the output. |
| No persistence | No SQLAlchemy session, no `AnalysisJob`, no file write, no cache. |
| No auto-run | `main()` exits with code 2 unless `GROQ_SMOKE_AUTHORIZED=1` is set for that single process. |
| No routing/gate change | Does not read `AI_APPROVED_PROVIDERS` or `AI_PROVIDER_ORDER`; does not touch `privacy.py`. |

Output shape (fixed):

```json
{
  "ok": true,
  "provider": "groq",
  "model": "openai/gpt-oss-120b",
  "synthetic_only": true,
  "http_status": 200,
  "rate_limit_headers": {"x-ratelimit-remaining-requests": "...", "retry-after": "..."},
  "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
  "elapsed_ms": 0.0,
  "validated_schema": true,
  "score": 0,
  "finding_count": 0
}
```

On failure the same summary carries `ok: false`, `error_type`, `error_code`, `error_message`. The
message is the adapter's fixed text (for example `"Groq authentication failed."`), never the
provider's body, which is why the 401 canary test passes.

Invocation, only after the user supplies evidence and explicitly authorizes a run:

```powershell
cd backend
$env:GROQ_API_KEY = "gsk_..."      # this process only; clear afterwards
$env:GROQ_SMOKE_AUTHORIZED = "1"
.\.venv\Scripts\python.exe -m scripts.groq_smoke
Remove-Item Env:\GROQ_API_KEY
```

---

## 6. Smoke-test case status

Not one case was executed against Groq. Column 3 states what the case would prove; column 4 how it
is currently covered.

| # | Case | Would prove | Current status |
|---|---|---|---|
| 1 | Authentication | Key valid, account active | **Mock-verified** (401 → `ProviderAuthFailed`) |
| 2 | Model availability | Key's project may call `openai/gpt-oss-120b` | **UNVERIFIED** live |
| 3 | Successful structured JSON | Endpoint accepts `response_format` | **Mock-verified** (200 + schema) |
| 4 | Parsing into `AnalysisOutput` | Real payload validates | **Mock-verified** |
| 5 | Usage metadata | Token counts present and typed | **Mock-verified** (210/90/300) |
| 6 | Rate-limit headers | Header names/format as documented | **Mock-verified** |
| 7 | HTTP 429 handling | Rate limit vs daily exhaustion split | **Mock-verified**, including TPM ≠ RPD |
| 8 | Invalid key | Terminal auth failure, no retry | **Mock-verified** |
| 9 | Timeout | Bounded client timeout | **Mock-verified** at the transport layer; live server behaviour unverified |
| 10 | Missing/malformed response | Terminal `ProviderInvalidOutput` | **Mock-verified** |

Disambiguation the harness preserves: a bare 429 is rate limiting; daily exhaustion is inferred
only from `x-ratelimit-remaining-requests: 0` plus a parseable reset; `remaining-tokens` is TPM
and never triggers exhaustion. That inference is documented in `backend/app/ai/groq.py` and pinned
by `test_token_per_minute_limit_is_not_daily_quota_exhaustion`.

**Live request executed: NO.** Authorization was not given and the account evidence in §2 is
absent. No status code, header value, token count, or latency from a real Groq call exists.

---

## 7. Routing protection verification (mock-verified + suite)

| Property | Evidence |
|---|---|
| Groq ineligible in normal routing | `test_routing_chain_never_selects_groq_even_when_listed_and_approved`, full-suite regressions |
| Disabled providers cannot be selected | `test_adapter_builder_returns_groq_only_when_enabled_and_configured` |
| Providers outside the approval list cannot be selected | `test_unapproved_providers_are_denied` |
| Privacy runs before provider execution | `test_job_privacy_denial_never_calls_an_adapter`, `test_privacy_denied_provider_is_never_called` |
| Priority cannot override privacy | `test_fallback_flag_does_not_bypass_privacy_filtering` |
| Cloudflare behaviour unchanged | `test_ai_b3_baseline.py` |
| Failover stays bounded | `test_ai_failover.py` |
| No credentials or prompts in logs | Harness canary tests; log assertions in the abort/failure tests |

The harness cannot change any of the above: it is a separate module with its own `Settings`
instance and invokes one adapter method directly.

---

## 8. Test results (exact)

Sequential runs, one process at a time, Windows, Python 3.12.10, backend virtualenv, MySQL `_test`
schema.

| Command | Result |
|---|---|
| `pytest tests/test_ai_groq.py tests/test_ai_privacy.py tests/test_ai_providers.py tests/test_ai_router.py tests/test_ai_failover.py tests/test_groq_smoke_harness.py` | **176 passed** |
| `pytest tests` | **454 passed** |
| `pytest tests/test_groq_smoke_harness.py tests/test_ai_groq.py` (after `ruff format`) | **51 passed** |
| `ruff check app tests scripts` | **All checks passed** |
| `ruff format --check scripts tests/test_groq_smoke_harness.py` | **3 files already formatted** |
| `npx --no-install tsc --noEmit -p tsconfig.json` | **Pass**, no output |

454 = the 449 from Stage 5.4 plus the 5 new harness tests.

### Incident during this stage (disclosed)

The first attempt ran the focused set and the full suite **concurrently**. Both processes recreate
tables in the same MySQL `_test` schema, which produced
`pymysql.err.OperationalError (1412, 'Table definition has changed, please retry transaction')`,
`StaleDataError: UPDATE statement on table 'analysis_job' expected to update 1 row(s); 0 were
matched`, and several HTTP 500s in tests that hit `/api/v1/auth/login`, `/api/v1/companies`,
`/api/v1/analyses`.

That was self-inflicted: two pytest processes against one schema. Both runs were repeated
sequentially and passed (176 and 454). No product regression was involved, and no test or config
was changed to make them pass.

Operational note: `pyproject.toml` sets `addopts = "-q"`; adding another `-q` makes it `-qq`, which
suppresses the final count line. Counts above come from single-`-q` runs.

---

## 9. Final Groq status

**CONDITIONAL — MORE EVIDENCE REQUIRED.**

- Not approved. Not in `AI_APPROVED_PROVIDERS`. Not in `AI_PROVIDER_ORDER`.
- `AI_GROQ_ENABLED=false`.
- Registry unchanged: no `resume_pii`, `privacy_verified_on=None`.
- No live, account, or production verification exists.
- `docs/DECISIONS.md` unchanged: no new architectural decision was made.

---

## 10. Remaining risks

| Risk | Severity | Note |
|---|---|---|
| Approval could be mistaken for API capability | High | The smoke test proves transport, never lawfulness. Keep the two decisions separate. |
| "Eligible Customers" undefined | Medium | Contract narrower than docs; unresolved. |
| ZDR may be off | Medium | Default reliability/abuse logs up to 30 days. |
| US-only processing | Medium | CareerOS's own lawful basis and notices are outstanding. |
| Special-category resume content | Medium/High | Minimize or redact before any future send. |
| Free-plan 8K TPM | Low/Medium | A long resume can 429 on the first attempt; bounded retry may fail fast. |
| Key handling in an operator shell | High if mishandled | Process-environment only; clear it and the shell history after a run. |
| Concurrent suite runs corrupt the shared `_test` schema | Low | Run test groups sequentially (see §8). |

---

## 11. Rollback

1. The stage added three files and one document; nothing existing was modified. Delete
   `backend/scripts/groq_smoke.py`, `backend/scripts/__init__.py`,
   `backend/tests/test_groq_smoke_harness.py`, and this document to revert.
2. If a live run is ever performed: remove `GROQ_API_KEY` and `GROQ_SMOKE_AUTHORIZED` from the
   environment, and keep `AI_GROQ_ENABLED=false`.
3. If a key may have been exposed, revoke it in the Groq console; never reuse it.
4. No database cleanup: the harness never writes.

---

## 12. Exact next actions

1. Supply the §2 evidence — plan, organization, entity, country, agreement/DPA acceptance dates,
   ZDR state, model limits, model access, subprocessor review — without pasting the API key.
2. If ZDR wording is still unclear, obtain a written Groq support answer on "Eligible Customers"
   and on ZDR coverage of `/openai/v1/chat/completions`.
3. Only then authorize the single synthetic run in §5, with the key in the process environment.
4. Record that run as **Live-verified (synthetic)** at most. Never as Production-verified.
5. Keep Groq outside `AI_APPROVED_PROVIDERS`. A dated registry approval is a separate, explicit
   decision after §2 and §3 close — not a consequence of a successful call.

If §2 shows the account cannot use ZDR or is consumer-only, Groq moves from CONDITIONAL to
BLOCKED.
