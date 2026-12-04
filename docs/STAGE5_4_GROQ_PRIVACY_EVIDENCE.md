# Stage 5.4 — Groq Privacy Evidence Closure and Controlled Live-Verification Plan

Status labels:

| Label | Meaning |
|---|---|
| **Implemented** | Code exists and is wired into the request path. |
| **Locally tested** | Covered by the backend suite on the local MySQL `_test` schema. |
| **Mock-verified** | Behaviour proven with scripted transports; no live provider call. |
| **Public-documentation verified** | A claim is supported by an official provider page or contract read on the date recorded. |
| **Account-verified** | Confirmed inside the actual Groq account that owns the API key. |
| **Live-verified** | A real request succeeded against Groq. |
| **Production-verified** | Observed in a deployed environment with real traffic and monitoring. |

**Final status: CONDITIONAL — MORE EVIDENCE REQUIRED.** Groq stays disabled and outside
`AI_APPROVED_PROVIDERS`. No live Groq call was made in this stage, and no real resume or job
description was sent anywhere.

---

## 1. Executive summary

Stage 5.3 implemented the Groq adapter and kept it privacy-ineligible. Stage 5.4 re-read the
authoritative gate, re-checked the official Groq sources, and separated three kinds of evidence:

1. **Provider-level facts** (retention, training, structured output, context, rate-limit
   semantics) are now well documented in public sources.
2. **Contract-level facts** (DPA, training prohibition, subprocessors, deletion) are also public:
   the DPA is incorporated into the Services Agreement automatically and covers API Inputs and
   Outputs, including Personal Data.
3. **Account-level facts** (which plan, whether ZDR is enabled, which contracting entity, whether
   the current terms were accepted) cannot be read from public pages and were **not** verified.

The gate itself is unchanged. Groq is still denied by `not_approved`,
`data_class_not_approved`, and `privacy_unverified`. The only code-adjacent changes in this stage
are one evidence comment in the adapter and one focused regression test; no routing, gate, config
default, or registry approval changed.

The remaining blockers are no longer "does Groq train on content?" They are:

- the contractual meaning of **"Eligible Customers"** for ZDR;
- the **actual ZDR and plan state** of the account that would process resumes;
- a **dated, deliberate approval decision** for resume PII (a policy action, not an inference).

Nothing found in this stage justifies flipping any of those.

---

## 2. Eight-check privacy matrix

The gate is `backend/app/ai/privacy.py`; unknown is denial. Check numbering follows
`docs/STAGE5_2_PROVIDER_PRIVACY_ASSESSMENT.md` §4.

| # | Check | Requirement | Groq evidence | Evidence type | Verdict | Remaining uncertainty |
|---|---|---|---|---|---|---|
| 1 | Provider approved | `groq in AI_APPROVED_PROVIDERS` | Default is `AI_APPROVED_PROVIDERS=cloudflare`; Groq is absent | Repository state | **FAIL** | Deliberate policy decision. Approval must follow, not cause, evidence closure. |
| 2 | Model registered | Configured model has a registry row | `openai/gpt-oss-120b` and `openai/gpt-oss-20b` rows exist | Repository state | **PASS** | None. |
| 3 | Resume data class approved | `resume_pii in approved_data_classes` and `privacy_verified_on` set | Groq rows have no `resume_pii`; `privacy_verified_on=None` | Repository state | **FAIL** | Requires a dated privacy sign-off after the account-level gaps close. |
| 4 | Retention documented | Non-empty, not `unknown` | Inference not retained by default; reliability/abuse logs up to 30 days; ZDR opt-out; deletion terms | Public documentation + contract | **PASS** | Actual ZDR state is account-specific (see gap 2). The gate accepts documented retention, not only zero retention. |
| 5 | Training known and allowed | `trains_on_content is False` (or allowed by flag) | Services Agreement §4.2: Groq is not permitted to train or fine-tune on Inputs/Outputs unless the customer explicitly permits it | Contract | **PASS** | No free-tier carve-out found. |
| 6 | Free-tier eligibility holds | `free_tier is True` under `AI_FREE_ONLY` | Free plan is documented with limits for both GPT-OSS models | Public documentation | **PASS (capacity caveat)** | Free plan is 30 RPM / 1K RPD / 8K TPM / 200K TPD for GPT-OSS 120B; 8K TPM is tight for long resumes. |
| 7 | Structured JSON output documented | `json_output is True` | JSON Schema mode is documented and supported by GPT-OSS 120B | Public documentation | **PASS** | Best-effort mode (`strict: false`) may return HTTP 400 on schema mismatch; the adapter already maps that to a terminal error. |
| 8 | Context known and large enough | `context_tokens >= 8,000` | 131,072-token context; 65,536 max output | Public documentation | **PASS** | None. |

**Verdict: 5 PASS, 3 FAIL (all three are policy/registry state, not provider evidence).**

The three FAILs are exactly the checks that must remain red until a human decides to approve Groq
and records that decision in the registry. They cannot be closed by more research.

---

## 3. The four outstanding account-level gaps

### Gap 1 — Data Processing Agreement (DPA)

**Source:** `https://console.groq.com/docs/legal/customer-data-processing-addendum`
**Version:** "Effective: October 15, 2025" (accessed 2026-12-01)

What the document says:

- It is "incorporated into and made part of the Groq Services Agreement" for GroqCloud.
- §2.1: Groq is a Processor/sub-processor for Personal Data processed to provide the Cloud
  Services. §2.3 limits processing to providing the service, documented instructions, and law.
- Annex I(B): categories of personal data include "Any Personal Data incorporated within Customer
  Data ... including such data inputted by Customer when it uses the Cloud Services, and any
  Personal Data in the generated output (Input and Output ...)" and may include sensitive
  personal data.
- Annex I(A): "Customer's electronic acceptance of the Services Agreement constitutes Customer's
  signature to the DPA."
- §7: subprocessors are authorized generally; list at `https://trust.groq.com/subprocessors`,
  with a 15-day objection window.
- §8: EU SCCs (Module 2/3), UK SCCs, FADP and KSA PDPL mechanisms are incorporated.
- §10: deletion on request within a maximum of 180 days, except legally required retention and
  archived backups.

**What it proves:** a DPA exists, applies automatically to GroqCloud, covers API inputs/outputs
(including resume-like personal and sensitive data), and supplies transfer mechanisms and
subprocessor governance for the listed jurisdictions.

**What it does not prove:** that the account in question accepted the current terms rather than
an offline variant; which Groq contracting entity applies (Groq LLC vs Groq UK Limited vs
Groq Limited vs Groq Public Sector); or that any special term was negotiated. The 180-day DPA
deletion window is longer than the 30-day Services Agreement termination window and should be
read as the operative Personal Data deadline.

**Account-specific:** yes. The acceptance record, contracting entity and any offline agreement
must be confirmed inside the account or with Groq.

### Gap 2 — Zero Data Retention (ZDR)

**Sources:**

- `https://console.groq.com/docs/your-data` (accessed 2026-12-01): "All customers may enable
  Zero Data Retention (ZDR) in Data Controls settings." The summary table marks inference
  endpoints (`/openai/v1/chat/completions` and others) as "ZDR Eligible: Yes". Enabling ZDR
  disables features that require retention (batch, fine-tuning).
- `https://console.groq.com/docs/legal/services-agreement` §4.2 (last modified 2026-06-22):
  "Eligible Customers may enable Groq's zero data retention setting in the Console to prevent
  access by Groq to Inputs and Outputs for the purposes of ensuring reliable operation of the
  Cloud Services or compliance with the AUP."

**What it proves:** ZDR exists, is customer-controlled, covers the chat-completions endpoint the
adapter uses, and removes the default reliability/abuse logging when enabled.

**What it does not prove:** that this account is eligible, or that ZDR is currently enabled. The
docs say all customers; the contract says "Eligible Customers" without defining the term. That is
a real ambiguity, not a marketing detail.

**Account-specific:** yes. The toggle state and eligibility must be read from the console.

### Gap 3 — "Eligible Customers"

**Source:** Services Agreement §4.2 (the only occurrence). The §1 definitions list does not
define "Eligible Customers". No plan-specific eligibility table was found on the public pages.

**What it proves:** the term is undefined in the contract and is used only for the ZDR control.
The public Your Data page states a broader rule ("all customers").

**What it does not prove:** that a Free-plan API organization qualifies, or that a Developer-plan
organization qualifies without further conditions.

**Account-specific:** yes. A written answer from Groq support is the cleanest evidence. Until
then, treat ZDR availability as UNVERIFIED for this account.

### Gap 4 — Resume and personal-data processing

**Sources:** Services Agreement §6.2, §6.3, §11.5; DPA §2.4, §3, §5, §6, §10; Your Data page.

What the documents say:

- The Services Agreement is "not for consumer use" (preamble). CareerOS must use a business or
  organization account, not a personal consumer account.
- §3.4: Personal Data is processed under the DPA; PHI requires the BAA.
- §6.2: the customer warrants it has all consents and notices needed for Groq to process Customer
  Data. §6.3 restricts high-risk, PHI-without-BAA, and other prohibited uses.
- §4.2: no training; Inputs/Outputs are Customer Data; access is limited to service delivery,
  law, reliability, and AUP compliance.
- DPA Annex I(B) expressly contemplates sensitive personal data inside Customer Data; Annex II
  lists encryption, access control, logging, SOC 2 Type II audits, and subprocessor vetting.
- §6 of the DPA: breach notification within 72 hours.
- Your Data page: data is retained in GCP buckets in the United States; usage metadata never
  contains inputs/outputs; reliability/abuse logs up to 30 days.
- Services Agreement §4.1 allows Groq to share information about use of a Third-Party Offering
  that "does not include Customer Data" with the model developer.

**What it proves:** resume-like personal data is within the intended scope of the DPA; Groq is
contractually prohibited from training on it; subprocessors and transfer mechanisms exist.

**What it does not prove:**

- that CareerOS has a lawful basis and candidate notices for this processing (that is CareerOS's
  controller obligation under DPA §2.4 and Services Agreement §6.2);
- that human review never occurs (no such statement was found for API traffic; the documented
  access purposes are reliability, abuse and legal compliance);
- that resumes containing special-category data (health, ethnicity, etc.) are safe to send
  without minimization or redaction;
- that the DPA's enumerated laws cover every jurisdiction CareerOS serves (India's DPDP Act is
  not named; the list is "including without limitation", which is not the same as an explicit
  commitment);
- anything about the actual account's plan, controls or acceptance record.

**Account-specific:** partly. The contract is public; the account's acceptance, plan and controls
are not.

---

## 4. Official source references and evidence dates

All pages were read on 2026-12-01. "Published" is the date printed by Groq; several docs pages
are undated, which is recorded rather than guessed.

| # | Source | Version / date | Used for |
|---|---|---|---|
| 1 | `https://console.groq.com/docs/legal/services-agreement` | Last modified 2026-06-22 | §4.2 retention, ZDR, training; §3.4 DPA; §3.6 beta exclusion; §6 obligations; §11.5 deletion; preamble consumer-use restriction; §14.2 free-service liability cap |
| 2 | `https://console.groq.com/docs/legal/customer-data-processing-addendum` | Effective 2025-10-15 | Processor obligations, Inputs/Outputs, sensitive data, subprocessors, SCCs, breach notice, deletion |
| 3 | `https://console.groq.com/docs/your-data` | Undated; accessed 2026-12-01 | Default no inference retention, 30-day logs, ZDR control, US data location, endpoint retention table |
| 4 | `https://console.groq.com/docs/rate-limits` | Undated; accessed 2026-12-01 | Organization-level limits, free/developer plan table, header semantics, `retry-after` on 429 only |
| 5 | `https://console.groq.com/docs/errors` | Undated; accessed 2026-12-01 | 400/401/403/404/413/422/424/429/498/499/5xx meanings; error object shape; no quota-exhaustion code |
| 6 | `https://console.groq.com/docs/models` | Undated; accessed 2026-12-01 | GPT-OSS 120B is a Production model; 131,072 context; 65,536 max completion; pricing |
| 7 | `https://console.groq.com/docs/model/openai/gpt-oss-120b` | Undated; accessed 2026-12-01 | Model page: JSON Object Mode and JSON Schema Mode support |
| 8 | `https://console.groq.com/docs/structured-outputs` | Undated; accessed 2026-12-01 | Strict vs best-effort mode; strict supported on GPT-OSS 20B/120B; best-effort may return HTTP 400 on schema mismatch |
| 9 | `https://console.groq.com/docs/api-reference` | Undated; accessed 2026-12-01 | Chat completions contract, `max_completion_tokens`, `response_format`, `usage` fields, `x_groq.id` |

Not inspected: `https://trust.groq.com/subprocessors` (Trust Center is not a static doc page) and
any signed offline agreement. Both remain account-level actions.

---

## 5. API and model compatibility findings

### 5.1 Configured model

`openai/gpt-oss-120b` is a **Production** model on GroqCloud (not Preview), so it is not exposed to
the short-notice deprecation policy that applies to preview models. Documented limits:

| Property | Documented value |
|---|---|
| Model ID | `openai/gpt-oss-120b` |
| Context window | 131,072 tokens |
| Max completion tokens | 65,536 |
| Structured output | JSON Object Mode and JSON Schema Mode; `strict: true` supported |
| Token usage | `prompt_tokens`, `completion_tokens`, `total_tokens` plus Groq timing fields |
| Price | $0.33 input / $0.71 output per 1M tokens |
| Free-plan limits | 30 RPM, 1K RPD, 8K TPM, 200K TPD |
| Developer-plan limits | 1K RPM, 250K TPM (per the models page) |

### 5.2 Adapter conformance

| Adapter behaviour | Documented support | Result |
|---|---|---|
| `POST https://api.groq.com/openai/v1/chat/completions` | Exact endpoint in the API reference | Public-documentation verified |
| Bearer `Authorization` header | Standard | Public-documentation verified |
| `model="openai/gpt-oss-120b"` | Production model ID | Public-documentation verified |
| `max_completion_tokens` | Supported; `max_tokens` is deprecated | Public-documentation verified |
| `temperature` | Range 0–2; default 1 | Public-documentation verified |
| `response_format` JSON Schema | Supported; strict mode supported by this model | Public-documentation verified |
| `strict: false` with optional `evidence` | Best-effort mode; may 400 on schema mismatch | Public-documentation verified, with a known failure mode |
| `response.choices[0].message.content` | Documented response shape | Public-documentation verified |
| `usage.*` token counts | Documented | Public-documentation verified |
| `retry-after` on 429 | Documented, seconds | Public-documentation verified |
| `x-ratelimit-remaining-requests` / `reset-requests` | Always RPD, not RPM | Public-documentation verified |
| 401/403/404/413/4xx/498/5xx mapping | Matches the documented error table | Public-documentation verified |
| Timeout value | Adapter uses `AI_TIMEOUT_SECONDS=90`; Groq publishes no request timeout value | **UNVERIFIED** server behaviour |
| 429 = exhausted quota | **Not documented**; Groq documents only "too many requests" | Quota classification is **derived** from the RPD header pair, never from a bare 429 |
| Streaming and tool use with structured outputs | Not supported together | Not used by the adapter |

### 5.3 Quota vs rate limit

Groq documents `429 Too Many Requests` as "too many requests were sent in a given timeframe".
There is **no** documented permanent quota-exhausted status code. The adapter therefore:

- treats a bare 429 as `ProviderRateLimited` with a bounded `retry-after`;
- treats a 429 as `ProviderQuotaExhausted` **only** when
  `x-ratelimit-remaining-requests: 0` is accompanied by a parseable
  `x-ratelimit-reset-requests` duration;
- ignores token-per-minute headers for this decision, because `remaining-tokens` is TPM and
  resets in seconds.

That is an inference from documented header semantics, not a documented error contract. It is
conservative: a wrong guess can only fail the request earlier, never admit traffic past a known
exhaustion. The new regression test pins the TPM-vs-RPD distinction.

### 5.4 Capacity risk on the free plan

The free plan allows **8,000 tokens per minute** for GPT-OSS 120B. CareerOS sends the resume and
job description in one prompt and reserves 4,096 output tokens, so a long resume can consume most
or all of the minute budget in a single request. Two analyses in the same minute will often hit
TPM. `retry-after` can exceed `AI_RETRY_MAX_DELAY_SECONDS=10`, in which case the existing bounded
policy correctly fails fast instead of sleeping. This is a capacity limitation, not a privacy
failure, but it makes the free plan a poor fit for anything beyond light use.

---

## 6. Groq approval decision and rationale

**Decision: CONDITIONAL — MORE EVIDENCE REQUIRED.**

Not APPROVED because:

- checks 1 and 3 are still failed by policy and registry state;
- ZDR availability for this account, the plan, the contracting entity, and the accepted terms are
  unverified;
- "Eligible Customers" remains undefined and could restrict the ZDR control the contract relies
  on;
- no human has made a dated resume-PII approval decision;
- no live or account-level test has been run.

Not BLOCKED because:

- no evidence shows a failed privacy requirement;
- training is contractually prohibited;
- retention is documented and ZDR exists;
- the DPA covers API input/output personal data;
- structured output and context are documented;
- a free tier exists.

The difference between BLOCKED and CONDITIONAL is evidence, not optimism: Gemini is blocked
because its free tier *trains*; Groq is conditional because its remaining questions are about the
specific account's controls and the approval decision.

**Registry remains:** `privacy_verified_on=None`, no `resume_pii`, `AI_GROQ_ENABLED=false`, Groq
absent from `AI_APPROVED_PROVIDERS` and `AI_PROVIDER_ORDER`.

No update to `docs/DECISIONS.md` was made: this stage records evidence, not a new architectural
decision.

---

## 7. Required user actions

These must be performed manually. None of them should be done with a real resume.

1. **Sign in to the account that owns the key** at `https://console.groq.com`.
2. **Record the organization and plan.** Settings → Billing/Plans (or Organization). Note Free vs
   Developer, organization ID, and country. The Services Agreement is not for consumer use.
3. **Record the contracting entity.** Confirm whether the account is under Groq LLC, Groq UK
   Limited, Groq Limited, or Groq Public Sector, and whether an offline agreement exists.
4. **Accept/confirm the current Services Agreement** (last modified 2026-06-22) and DPA
   (effective 2025-10-15). Capture the acceptance date and download or archive the DPA and SCCs
   for the account's jurisdiction.
5. **Open Settings → Data Controls.** Record the current ZDR state. If the toggle is available,
   enable ZDR and capture the confirmation. Confirm the chat-completions endpoint remains usable
   (it should; only batch/fine-tuning features are disabled).
6. **Open Settings → Limits.** Record the exact RPM/RPD/TPM/TPD for `openai/gpt-oss-120b` and
   whether the account shows separate ITPM/OTPM limits.
7. **Confirm model access.** Settings → Model Permissions or Projects: the key's project must be
   allowed to call `openai/gpt-oss-120b`.
8. **If ZDR is not available or the wording matters,** open a Groq support ticket asking, in
   writing: (a) whether "Eligible Customers" in Services Agreement §4.2 includes the account's
   plan; (b) whether ZDR covers `/openai/v1/chat/completions`; (c) the deletion period that
   applies to API personal data; (d) whether any human review applies to API inference traffic.
   Keep the reply.
9. **Review the subprocessor list** at `https://trust.groq.com/subprocessors` and decide whether
   to object to any subprocessor; note the 15-day window.
10. **Update CareerOS's own privacy notice and lawful-basis analysis** for sending candidate data
    to a US processor, including special-category data minimization/redaction. This is a
    controller obligation, not a Groq setting.
11. **Only after all of the above**, make a dated approval decision and record it in the registry.
    Until then, keep Groq disabled and unapproved.

---

## 8. Safe live-verification procedure (not executed in this stage)

This procedure is for a **future, synthetic-data compatibility test**. It must not be run with
real resumes, real job descriptions, or user data, and it must not route production traffic.

### 8.1 Local key handling

1. Put the key in `backend/.env` (gitignored), not in `.env.example`, source code, tests, shell
   history, or chat:
   ```
   AI_GROQ_ENABLED=false
   GROQ_API_KEY=gsk_...
   ```
2. Verify it is ignored: `git check-ignore -v backend/.env`.
3. Verify it is not tracked or present in the diff: `git grep -n "gsk_" -- .` and
   `git status --short`.
4. Keep `AI_GROQ_ENABLED=false` for the first pass so the privacy gate still denies routing.

### 8.2 Account pre-flight (from §7)

Record plan, ZDR state, limits, contracting entity, accepted terms, and model access. Stop if ZDR
is unavailable and the approval decision requires it.

### 8.3 Synthetic-only smoke test

Use a clearly fake candidate and job:

```
resume: "Jordan Example. Five years building Python APIs with FastAPI and MySQL.
         Example Employer, 2021-2026. Education: Example University."
jd:     "Senior Backend Engineer. Required: Python, FastAPI, MySQL. Example Corp."
```

Run the adapter directly, not through the API, so no job row is created and the privacy gate is
not bypassed:

1. Construct `Settings` with `ai_groq_enabled=True`, the key, and
   `groq_model="openai/gpt-oss-120b"`.
2. Construct `GroqProvider(settings)` and call `analyze(AnalysisRequest(...))` with the synthetic
   text.
3. Assert the result validates as `AnalysisOutput` (score in range, findings non-empty).
4. Capture the response `usage` counts and the `x-ratelimit-*` headers from the adapter's log or a
   one-off transport wrapper. Do not log prompt content.
5. Assert the request used exactly one HTTP call and no retry loop.

### 8.4 Safe negative tests

| Case | Safe method | Do not do |
|---|---|---|
| Authentication failure | Use a deliberately invalid key in a separate throwaway settings object | Use the real key in a way that could be logged |
| Model unavailable | Request an unregistered model id and assert `ProviderInvalidModel` | Hammer a deprecated model |
| Invalid request / schema | Send a deliberately mismatched schema once and assert a terminal error | Loop retries |
| Rate limit | Read `retry-after` from normal traffic; rely on the mocked 429 tests | Deliberately flood the account |
| Quota exhaustion | Rely on the mocked header tests; optionally wait for a real daily reset and observe headers | Exhaust the daily allowance intentionally |
| Timeout | Verify with the mocked transport; adopt the configured 90s client timeout | Kill the network or set an unsafe global timeout |
| 5xx / unavailable | Rely on mocked tests | Induce outages |

### 8.5 Teardown

1. Set `AI_GROQ_ENABLED=false` and remove `GROQ_API_KEY` from `backend/.env`; restart the backend.
2. Confirm `GET /api/v1/auth/me` still reports the same `ai_configured` state as before the test
   (Groq does not affect it).
3. Confirm no new `AnalysisJob` rows contain Groq attribution.
4. Confirm `git status --short` shows no key and no new secret-bearing file.
5. Rotate the key if it was ever printed, logged, or pasted outside `.env`.
6. Record the result as **Live-verified (synthetic)** only if a real call succeeded. Do not call
   it production-verified.

---

## 9. Security and privacy risks

| Risk | Severity | Notes |
|---|---|---|
| US-only data location | Medium | GCP buckets in the United States. EEA/UK/Swiss/KSA transfers rely on the DPA's SCC mechanisms; other jurisdictions (e.g. India DPDP) are not explicitly named. |
| Default 30-day reliability/abuse logs | Medium | Documented; ZDR removes them, but ZDR eligibility/enablement is account-specific and ambiguously worded. |
| DPA deletion window up to 180 days | Medium | Longer than the Services Agreement's 30-day termination clause; DPA precedence applies to Personal Data. |
| "Eligible Customers" ambiguity | Medium | Contract and docs disagree on ZDR availability scope; unresolved. |
| Free-plan 8K TPM | Low/Medium | Long resumes can 429; bounded retry may fail fast. Not a privacy issue. |
| Free-service liability cap $5,000 | Low | Services Agreement §14.2 caps free-service liability. |
| Consumer-use restriction | Low | Services Agreement is not for consumer use; use a business/organization account. |
| No documented "no human review" guarantee | Medium | Access is limited to service delivery, reliability, abuse and legal compliance; absence of a broader statement is not a guarantee. |
| Special-category resume content | Medium/High | DPA contemplates sensitive data, but CareerOS must have a lawful condition and should minimize/redact before sending. |
| Third-party model provider | Low | Groq contractually may share only information that does not include Customer Data with model providers; no evidence of content sharing. |
| Key exposure | High if mishandled | Never commit, log, paste, or send the key. The Stage 5.3 key must not be reused in docs or tests. |

---

## 10. Test results

Executed on Windows, Python 3.12.10, backend virtualenv, local MySQL `_test` schema. Test groups
were run sequentially, never concurrently.

| Command | Result |
|---|---|
| `.\.venv\Scripts\python.exe -m pytest tests/test_ai_groq.py -q` | **46 passed** |
| `.\.venv\Scripts\python.exe -m pytest tests -q` | **449 passed**, 0 failed |
| `.\.venv\Scripts\python.exe -m ruff check app tests` | **All checks passed** |
| `npx --no-install tsc --noEmit -p tsconfig.json` (frontend) | **Pass**, no output |

Coverage relevant to this stage:

- Groq remains ineligible when account evidence is unverified
  (`test_privacy_gate_still_denies_groq_despite_the_adapter`,
  `test_groq_training_is_documented_but_privacy_is_still_unverified`).
- Groq cannot be selected when disabled or absent from the allowlist
  (`test_adapter_builder_returns_groq_only_when_enabled_and_configured`,
  `test_routing_chain_never_selects_groq_even_when_listed_and_approved`).
- Config priority cannot override privacy (`test_fallback_flag_does_not_bypass_privacy_filtering`,
  `test_routing_chain_never_selects_groq...`).
- Unknown evidence fails closed (`test_unapproved_providers_are_denied`,
  `test_privacy_gate_still_denies_groq...`).
- Cloudflare routing, single-provider behaviour, and bounded failover are unchanged (full suite).
- New: token-per-minute exhaustion is not mistaken for daily quota exhaustion
  (`test_token_per_minute_limit_is_not_daily_quota_exhaustion`).

No live Groq request was made. No test used a real key or real resume.

---

## 11. Rollback procedure

Groq is already off, so rollback mainly protects against accidental enablement or key exposure.

1. Set `AI_GROQ_ENABLED=false`; remove `GROQ_API_KEY` from the environment; restart the backend.
2. Confirm Groq is absent from `AI_APPROVED_PROVIDERS` and `AI_PROVIDER_ORDER`.
3. If a registry approval was recorded, remove `privacy_verified_on`, `resume_pii`, and the
   `privacy_approved`/`eligible_for_resume` state; the gate then denies Groq immediately with no
   code change.
4. If a key may have leaked, revoke it in the Groq console and issue a new one; do not reuse it.
5. No database migration or data cleanup is required: the adapter writes only provider-keyed
   health/quota evidence, and Groq has never processed a resume.

The code change in this stage is limited to a comment and a test, so reverting it is a one-line
`git checkout` of `backend/app/ai/groq.py` and `backend/tests/test_ai_groq.py` if desired.

---

## 12. Explicit limitations and unverified claims

The following are **not** verified and must not be described as such:

- **Account plan, organization, and contracting entity** — not inspected.
- **ZDR state and eligibility** — not inspected; the contract wording is ambiguous.
- **Acceptance of the current Services Agreement/DPA** — not inspected; an offline variant may
  apply.
- **Subprocessor list contents** — not inspected.
- **Exact free-tier limits for this account** — the public table is used; the console may differ.
- **Human review of API traffic** — no statement found either way.
- **Server-side timeout and retry behaviour** — not documented; the adapter's 90s client timeout is
  a local setting.
- **A real Groq request** — never made; no live-verified or production-verified claim exists.
- **Legal sufficiency of the DPA for CareerOS's jurisdictions** — no legal review was performed.
- **Lawful basis and candidate notices** — a CareerOS controller obligation, not a Groq fact.
- **Annual/enterprise terms, custom DPAs, or negotiated SLAs** — not applicable to the public
  self-serve account and not reviewed.

Nothing in this document approves Groq. Approval requires the user actions in §7, a dated
registry decision, and then the synthetic live test in §8.

---

## 13. Recommended next stage

**Stage 5.5 — Account evidence capture and synthetic Groq smoke test.** The user performs §7,
records the console facts, and (only if ZDR and plan questions are resolved) runs the §8 synthetic
test with `AI_GROQ_ENABLED=true` but **still outside** `AI_APPROVED_PROVIDERS`. Approval and
routing activation remain a separate, explicit stage after that evidence exists. If any §7 answer
shows the account cannot use ZDR or is consumer-only, Groq moves to BLOCKED instead.
