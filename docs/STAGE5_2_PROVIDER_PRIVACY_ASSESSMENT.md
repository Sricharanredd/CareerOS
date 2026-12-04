# Stage 5.2 — Provider Privacy and Technical Assessment

**Status:** Research complete; no provider approved by this document; no code, configuration, registry, routing or schema change made.

**Research access date:** 2026-12-01. All URLs below were read on that date.

**Scope:** Google Gemini, Groq, xAI / Grok, OpenRouter and OpenAI, assessed against the existing eight-check privacy gate and the Stage 5.1 routing architecture. Cloudflare is used only as the reference implementation.

This document is a decision input, not an approval. Nothing here authorises an adapter, a registry row, a provider enablement, a routing change or a live call. Where evidence is missing, ambiguous or account-specific, the result is denial.

---

## Section 1 — Objective and scope

The objective is to determine, from official provider documentation and legal terms, whether any provider other than Cloudflare can safely receive resume data under the current policy:

- `AI_FREE_ONLY=true`
- `AI_ALLOW_TRAINING_PROVIDERS=false`
- the eight-check gate in `backend/app/ai/privacy.py`
- the Stage 5.1 routing and failover contract

In scope:

- official privacy, data-usage, retention, training, security and zero-data-retention material;
- API authentication, request/response shape, JSON/structured-output support, context limits, timeouts, rate limits, quota exhaustion, retry guidance, `Retry-After`, usage metadata and error classification;
- account- and model-tier restrictions that change the privacy answer;
- fit with the one-request-per-`analyze()` adapter contract, `httpx`, JSON validation, context budgeting and the typed error taxonomy;
- pricing and quota, documented separately from privacy eligibility.

Out of scope and deliberately not done:

- adding or editing an adapter;
- editing `backend/app/ai/models.py`, `providers.py`, `privacy.py`, `router.py`, `retry.py` or `config.py`;
- enabling a provider, changing `AI_PROVIDER_ORDER`, `AI_APPROVED_PROVIDERS` or priorities;
- changing routing, failover, health, quota or shared state;
- schema or migration changes;
- new dependencies;
- frontend changes;
- API keys or live AI calls;
- deployment, commit or push.

**Status of this deliverable: researched and verified against official sources; not approved, not implemented, not production-tested.**

---

## Section 2 — Evidence standard, status labels and method

### 2.1 Status labels

| Label | Meaning in this document |
|---|---|
| **Researched** | Official pages were read and recorded. |
| **Verified** | The claim is stated in a source with the cited date and scope. |
| **Approved** | The provider/model is named in `AI_APPROVED_PROVIDERS` and has a privacy-approved registry row. |
| **Implemented** | An adapter exists and is wired into `providers.py`. |
| **Production-tested** | Real traffic has been observed in a deployed environment. |
| **Conditional** | Evidence is sufficient to continue, but one or more mandatory facts are still unverified. |
| **Blocked** | A mandatory privacy check fails, or the provider cannot be represented under the current gate. |
| **Unknown** | No reliable official evidence. Under the gate this is a denial. |

A provider can be **researched** and **verified** while remaining **not approved**, **not implemented** and **not production-tested**.

### 2.2 Evidence-quality scale

| Quality | Definition |
|---|---|
| **High** | Binding contract, legal term, or explicit official policy with a date and defined scope. |
| **Medium** | Official documentation that is undated, non-contractual, or applies only to a named plan. |
| **Low** | Marketing page, console-only value, or a statement that is not publicly reproducible. |
| **Repository** | Authoritative for the current code and configuration only. |

### 2.3 Method

1. Read the current code and configuration first, so the assessment is against the actual gate, not a remembered one.
2. Read each provider's own terms, privacy/data pages, API documentation and pricing pages.
3. Record the exact claim, the source URL, the publication or last-updated date where stated, the access date, and the evidence quality.
4. Apply the eight checks in order. Any unknown or ambiguous answer is a fail.
5. Separate privacy eligibility from price and quota. A cheap provider is not thereby privacy-eligible; an expensive one is not thereby blocked.
6. Record account- and model-tier restrictions, because a policy that is true on a paid enterprise tier is not true on a free tier.
7. Do not fill a gap with inference. If the provider does not say it, the answer is Unknown.

---

## Section 3 — Repository state and preserved Stage 5.1 baseline

Verified on 2026-12-01.

| Fact | Value |
|---|---|
| `HEAD` | `95b13ae feat: complete CareerOS Stage 2 B3 AI provider architecture` |
| Stage 5.1 and M7 work | Present and uncommitted, as before this assessment |
| Stage 5.2 file before this work | Did not exist |
| `AI_PROVIDER_ORDER` default | `cloudflare` |
| `AI_APPROVED_PROVIDERS` default | `cloudflare` |
| `AI_FREE_ONLY` default | `true` |
| `AI_ALLOW_TRAINING_PROVIDERS` default | `false` |
| `AI_MAX_ATTEMPTS` | `2` (1–5) |
| `AI_MAX_TOTAL_ATTEMPTS` | `4` (1–10) |
| Providers with an adapter | `cloudflare`, `gemini` |
| Providers with a registry row | `cloudflare`, `gemini`, `groq` |
| Providers approved for `resume_pii` | `cloudflare` only |

The Stage 5.1 baseline remains: privacy first, then operational eligibility, then deterministic ranking, then per-attempt quota/breaker admission. Failover is off by default and can only try a provider that a freshly rebuilt decision placed in the candidate list.

**No code, configuration, registry, routing, schema, dependency or frontend change was made in Stage 5.2.** This document is the only new file.

---

## Section 4 — The eight-check privacy gate and decision rule

`backend/app/ai/privacy.py` is the authority. It is evaluated before capability, health or quota.

| # | Check | Code condition | Unknown behaviour |
|---|---|---|---|
| 1 | Provider explicitly approved | `spec.provider in AI_APPROVED_PROVIDERS` | Denied |
| 2 | Configured model registered | `get_model(provider, configured_model)` returns a row | Denied |
| 3 | Model approved for the resume data class | `resume_pii in approved_data_classes` | Denied |
| 4 | Retention documented | `retention` is non-empty and not `unknown` | Denied |
| 5 | Training known and allowed | `trains_on_content is False`, or `True` only with `AI_ALLOW_TRAINING_PROVIDERS` | Denied |
| 6 | Free-tier eligibility holds | `spec.free_tier is True` under `AI_FREE_ONLY` | Denied |
| 7 | Structured JSON output documented | `spec.json_output is True` | Denied |
| 8 | Context known and large enough | `context_tokens >= required_context_tokens` (minimum 8,000) | Denied |

Two consequences matter for this assessment:

- Adding a name to `AI_APPROVED_PROVIDERS` is not enough. The registry row must carry dated, verified facts.
- The gate accepts documented retention, not only zero retention. A 30-day abuse log can pass check 4. It does not follow that the provider is desirable; it follows only that check 4 is satisfied.

---

## Section 5 — Google Gemini — evidence matrix and assessment

### 5.1 Provider facts

- Free-tier prompts and responses are used to improve Google products; human reviewers may read them.
- Paid-tier prompts and responses are not used to improve products, but are logged for a limited period for abuse enforcement and legal compliance.
- The API is a Paid Service only when accessed through a Cloud Project with an active billing account.
- Guaranteed zero data retention or enterprise processing requires Vertex AI, not the Gemini Developer API.
- The Interactions API stores conversation state by default; `store=false` is required to opt out.
- Grounding with Google Search or Maps stores data for 30 days and cannot be disabled.
- Structured JSON output is documented and schema-based.
- Context windows are large (for example `gemini-3.5-flash-lite` is documented at 1M tokens).

### 5.2 Eight-check matrix

| Check | Requirement | Evidence | Source | Published / last updated | Accessed | Quality | Verdict | Explanation |
|---|---|---|---|---|---|---|---|---|
| 1 | Provider approved | Default `AI_APPROVED_PROVIDERS=cloudflare`; Gemini is not approved | `backend/app/core/config.py` | Repository state | 2026-12-01 | Repository | **Fail** | Approval is a policy fact, not a provider capability. |
| 2 | Model registered | `gemini-3.5-flash-lite` row exists | `backend/app/ai/models.py` | Repository state | 2026-12-01 | Repository | **Pass** | The configured model is in the registry. |
| 3 | Data class approved | Gemini row has no `resume_pii` approval | `backend/app/ai/models.py` | Repository state | 2026-12-01 | Repository | **Fail** | `approved_data_classes` is empty. |
| 4 | Retention documented | Unpaid: content used to improve products. Paid: prompts/responses logged for a limited period for prohibited-use enforcement and legal disclosure. | https://ai.google.dev/gemini-api/terms | Effective 2026-03-23 | 2026-12-01 | High | **Pass** | Retention is documented for both tiers, but the free-tier purpose is training/improvement. |
| 5 | Training known and allowed | Unpaid Services: Google uses submitted content and responses to improve products and machine learning technologies; human review possible. Paid Services: does not use prompts/responses to improve products. | https://ai.google.dev/gemini-api/terms | Effective 2026-03-23 | 2026-12-01 | High | **Fail (free tier)** | Under `AI_FREE_ONLY=true` the free tier trains, so check 5 fails. Paid would pass check 5 but fails check 6. |
| 6 | Free-tier eligibility holds | Free tier exists and is free of charge for eligible models. | https://ai.google.dev/gemini-api/docs/pricing | Undated official page | 2026-12-01 | Medium | **Pass** | The free tier exists; its privacy terms fail check 5. |
| 7 | JSON output documented | JSON Schema structured outputs are documented. | https://ai.google.dev/gemini-api/docs/structured-output | Undated official page | 2026-12-01 | Medium | **Pass** | Schema-constrained JSON is documented. |
| 8 | Context known and ≥ 8,000 | `gemini-3.5-flash-lite` has a 1,048,576-token context in the registry; current pricing page also documents 1M-class context for Gemini 3/4 families. | `backend/app/ai/models.py`; https://ai.google.dev/gemini-api/docs/pricing | Repository plus undated pricing page | 2026-12-01 | Repository / Medium | **Pass** | The context is documented and far above the minimum. |

### 5.3 Technical and account-tier notes

| Area | Finding |
|---|---|
| Auth | API key (`x-goog-api-key` for the Interactions API; `key` query parameter on the legacy `generateContent` endpoint). |
| Request/response | The current docs centre on the Interactions API. The existing `backend/app/ai/gemini.py` adapter uses the older `v1beta/models/{model}:generateContent` shape, so it is stale relative to current documentation. |
| JSON | Structured outputs with a JSON Schema are documented. The existing adapter uses `responseMimeType: application/json` without a schema, which is weaker than the documented structured-output feature. |
| Context | Large; not a constraint. |
| Timeouts / retries | No provider-specific guidance needed for a one-request adapter; retries remain in `app.ai.retry`. |
| Rate limits | RPM, TPM and RPD per project; RPD resets at midnight Pacific. 429 on any dimension. |
| Usage metadata | Token usage is returned in the response. |
| Error taxonomy | The existing adapter maps 429/5xx to `ProviderUnavailable`, which is too coarse: it would not distinguish a rate limit from a quota exhaustion. A production Gemini adapter would need explicit 429 classification. |
| Account tier | **Critical:** free tier trains; paid tier does not. The privacy answer changes with billing status. |
| Aggravating feature | Grounding stores data for 30 days and cannot be disabled. Do not enable grounding for resume analysis. |
| Aggravating feature | Interactions API stores state by default; `store=false` would be mandatory. |
| Enterprise ZDR | The Developer API does not guarantee zero data retention; Vertex AI is required for enterprise ZDR. |

### 5.4 Gemini verdict

**Blocked — fails privacy requirements under the current policy.**

The free tier fails check 5 because Google uses unpaid-tier prompts and responses to improve its products and may human-review them. The paid tier would satisfy the training and retention checks, but it is not free, so it fails check 6 under `AI_FREE_ONLY=true`. Gemini also fails checks 1 and 3 because it is not approved and its registry row has no `resume_pii` approval.

A future paid-tier decision would require, at minimum: a new configuration decision, billing-enabled Cloud Project, Vertex AI if ZDR is required, `store=false`, no grounding, a refreshed adapter against the Interactions API, and a new dated registry row. That is a policy change, not a technical tweak, and is outside Stage 5.2.

---

## Section 6 — Groq — evidence matrix and assessment

> **Stage 5.3 note:** the registry rows were corrected to `trains_on_content=False` and
> `scope="account"`, with the Services Agreement citation. Groq remains unapproved:
> `privacy_verified_on` is still empty and `resume_pii` is not approved. See
> `docs/STAGE5_3_GROQ_INTEGRATION.md`. The statements below are the Stage 5.2 assessment as
> written.

### 6.1 Provider facts

- By default, Groq does not retain customer data for inference requests. Customer inputs and outputs are retained only for features that require persistence, or for system reliability and abuse monitoring, for up to 30 days.
- The Your Data page says all customers may enable Zero Data Retention (ZDR) in Data Controls; the Services Agreement §4.2 refers to "Eligible Customers". That wording difference is an open item for any specific account.
- Enabling ZDR disables features that require retention.
- All customer data is retained in Google Cloud Platform buckets in the United States.
- Usage metadata is always collected but does not contain inputs or outputs.
- The Groq Services Agreement (last modified 2026-06-22) §4.2 states that Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI model services or other models unless the customer explicitly grants permission or instructs it.
- The privacy policy (effective 2025-11-12) does not govern Customer Data; the Services Agreement and DPA do.
- Structured outputs are documented.
- `openai/gpt-oss-120b` and `openai/gpt-oss-20b` have 131,072-token contexts.
- The published rate-limit table reflects the Developer plan; free-tier limits are lower and visible in the console.

### 6.2 Eight-check matrix

| Check | Requirement | Evidence | Source | Published / last updated | Accessed | Quality | Verdict | Explanation |
|---|---|---|---|---|---|---|---|---|
| 1 | Provider approved | Default `AI_APPROVED_PROVIDERS=cloudflare`; Groq is not approved | `backend/app/core/config.py` | Repository state | 2026-12-01 | Repository | **Fail** | Approval is a policy fact. |
| 2 | Model registered | `openai/gpt-oss-120b` and `openai/gpt-oss-20b` rows exist | `backend/app/ai/models.py` | Repository state | 2026-12-01 | Repository | **Pass** | Both models are registered. |
| 3 | Data class approved | Groq rows have no `resume_pii` approval | `backend/app/ai/models.py` | Repository state | 2026-12-01 | Repository | **Fail** | `approved_data_classes` is empty. |
| 4 | Retention documented | Inference requests not retained by default; reliability/abuse logs up to 30 days; ZDR is a documented customer control (availability wording differs by page). | https://console.groq.com/docs/your-data; https://console.groq.com/docs/legal/services-agreement | Your Data undated; Services Agreement 2026-06-22 | 2026-12-01 | Medium / High | **Pass** | Retention is documented, and ZDR is a customer control, subject to resolving the "Eligible Customers" wording. |
| 5 | Training known and allowed | Groq is not permitted to use Inputs or Outputs for training or fine-tuning unless the customer explicitly permits it. | https://console.groq.com/docs/legal/services-agreement | Last modified 2026-06-22 | 2026-12-01 | High | **Pass (documented)** | The contract now answers the question that the registry still marks `unknown`. The website Terms of Use at `groq.com/terms-of-service` explicitly excludes Cloud Services and is not the governing contract. |
| 6 | Free-tier eligibility holds | GroqCloud offers a free tier; the public rate-limit table is labelled Developer plan, implying lower free-tier limits. | https://console.groq.com/docs/rate-limits; https://console.groq.com/docs/models | Undated official pages | 2026-12-01 | Medium | **Pass (existence)** | A free tier exists. Exact free-tier limits and ZDR-on-free-tier are account-specific and not publicly fixed. |
| 7 | JSON output documented | Structured outputs with JSON Schema are documented. | https://console.groq.com/docs/structured-outputs | Undated official page | 2026-12-01 | Medium | **Pass** | Structured output is documented. |
| 8 | Context known and ≥ 8,000 | Both registered models have 131,072-token contexts. | https://console.groq.com/docs/models | Undated official page | 2026-12-01 | Medium | **Pass** | Far above the minimum. |

### 6.3 Technical and account-tier notes

| Area | Finding |
|---|---|
| Auth | Bearer API key. |
| Request/response | OpenAI-compatible: `https://api.groq.com/openai/v1`, with `/chat/completions` and `/responses`. |
| JSON | `response_format` with JSON Schema is documented. |
| Context | 131,072 tokens for the registered models. |
| Timeouts / retries | 429 on rate limit; `retry-after` is set on 429. `x-ratelimit-*` headers expose remaining requests/tokens. |
| Usage metadata | Token usage and rate-limit headers are returned. |
| Error taxonomy | Groq documents an error-code table; 429, 401, 403, 404 and 5xx are distinguishable. An adapter would still need to separate quota exhaustion from a short rate limit. |
| Account scope | Rate limits apply at the organization level, not per user. The registry currently says `scope="model"`; an org-level limit is better represented as `scope="account"`. |
| Account tier | Free vs Developer changes rate limits, not the training contract. The Your Data page says all customers may enable ZDR; the Services Agreement §4.2 says "Eligible Customers". Confirm which applies to the free-tier account and record it. |
| Registry mismatch | The Groq rows still say `trains_on_content="unknown"` and `notes="training use is not documented"`. That is stale relative to the 2026-06-22 Services Agreement. The code was not changed in Stage 5.2. |

### 6.4 Groq verdict

**Conditional — additional evidence required.**

Groq is the closest candidate. The training question is now answered by a binding contract, retention is documented, ZDR is a customer control, JSON and context are documented, and a free tier exists. It is still not approvable today because:

1. the registry row still encodes `training_unknown` and must be updated with the Services Agreement citation and a new `privacy_verified_on` date;
2. the free-tier ZDR path and the exact free-tier limits should be confirmed in the Groq console for the account that would be used;
3. the DPA and the Services Agreement should be confirmed as applying to the free tier for this account;
4. no Groq adapter exists;
5. approval and a privacy-notice update are policy actions, not code actions.

None of those gaps is evidence that Groq fails. They are evidence that the gate has not yet been satisfied on paper.

---

## Section 7 — xAI / Grok — evidence matrix and assessment

### 7.1 Provider facts

- xAI Enterprise Terms are the relevant terms for business/API use; the consumer privacy policy does not govern API business data.
- xAI states it does not train on business inputs or outputs. It may offer free credits in exchange for permission to train on business data.
- Inputs and outputs are automatically deleted within 30 days unless otherwise agreed in writing or legally required because they are flagged as potentially violating the Terms or Acceptable Use Policy.
- A limited number of authorised personnel may review data when legally required, such as investigating security incidents or misuse.
- The DPA is automatically incorporated into the Enterprise Terms.
- Structured outputs are documented.
- `grok-4.7` has a 500k context at $2 input / $6 output per 1M tokens; `grok-4.3` has a 1M context at $1.25 / $2.50 per 1M, with long-context pricing at ≥200k prompt tokens.
- Rate limits are per team on RPS and TPM, scaling by spend tier.

### 7.2 Eight-check matrix

| Check | Requirement | Evidence | Source | Published / last updated | Accessed | Quality | Verdict | Explanation |
|---|---|---|---|---|---|---|---|---|
| 1 | Provider approved | Default `AI_APPROVED_PROVIDERS=cloudflare`; xAI is not approved | `backend/app/core/config.py` | Repository state | 2026-12-01 | Repository | **Fail** | Approval is a policy fact. |
| 2 | Model registered | No xAI row exists | `backend/app/ai/models.py` | Repository state | 2026-12-01 | Repository | **Fail** | No model is registered. |
| 3 | Data class approved | No xAI row, therefore no `resume_pii` approval | `backend/app/ai/models.py` | Repository state | 2026-12-01 | Repository | **Fail** | No data-class approval. |
| 4 | Retention documented | Inputs and outputs auto-deleted within 30 days unless agreed otherwise or legally required/flagged. | https://x.ai/legal/faq-enterprise | Last updated 2025-02-25 | 2026-12-01 | Medium / High | **Pass** | Retention is documented. |
| 5 | Training known and allowed | No training on business data, including inputs or outputs. Free credits may be offered in exchange for permission to train. | https://x.ai/legal/faq-enterprise; https://x.ai/legal/terms-of-service-enterprise | FAQ last updated 2025-02-25; Terms last updated 2026-10-27 | 2026-12-01 | High | **Pass (paid path)** | The default business path is no-training. The free-credit training exchange is an explicit opt-in trap and must not be accepted. |
| 6 | Free-tier eligibility holds | No documented permanent free API tier. Free credits are described as a training-permission exchange. | https://x.ai/legal/faq-enterprise; https://docs.x.ai/docs/models | FAQ 2025-02-25; models page undated | 2026-12-01 | Medium | **Fail / Unknown** | There is no documented free tier comparable to Cloudflare or Gemini. Free credits are not a free tier and are conditioned on training. |
| 7 | JSON output documented | `text.format` supports `json_schema`, `json_object` and `text`; tool arguments are strict by default. | https://docs.x.ai/docs/guides/structured-outputs | Undated official page | 2026-12-01 | Medium | **Pass** | Structured output is documented. |
| 8 | Context known and ≥ 8,000 | `grok-4.7` 500k; `grok-4.3` 1M. | https://docs.x.ai/docs/models | Undated official page | 2026-12-01 | Medium | **Pass** | Far above the minimum. |

### 7.3 Technical and account-tier notes

| Area | Finding |
|---|---|
| Auth | Bearer API key. |
| Request/response | OpenAI-compatible Responses API and chat completions; structured outputs via `text.format`. |
| JSON | JSON Schema documented. |
| Context | 500k–1M. |
| Timeouts / retries | Rate limits are per team on RPS and TPM. Tier 0 is the default; higher tiers unlock by spend. |
| Usage metadata | Token usage is returned. |
| Error taxonomy | xAI documents API errors; an adapter would still need explicit 429/quota/auth/permission mapping. |
| Account scope | Limits are per team, so `scope="account"` is the honest representation. |
| Account tier | The no-training promise is the business/enterprise path. The free-credit training exchange must be explicitly refused; accepting it would flip check 5. |
| Missing evidence | No official xAI page documents a permanent free API tier. The absence is the finding. |

### 7.4 xAI verdict

**Blocked — fails privacy requirements under the current policy.**

The paid enterprise path has strong privacy terms: no training on business data, 30-day deletion, an automatically incorporated DPA, and documented structured outputs. The blocker is check 6: there is no documented permanent free API tier, and the only free-credit path is explicitly conditioned on permission to train. Under `AI_FREE_ONLY=true` that is a denial. xAI also fails checks 1, 2 and 3 because no approval or registry row exists.

If the project ever allows paid providers, xAI would move to **Conditional** pending a dated registry row, a DPA review, an adapter, and an explicit prohibition on accepting training-conditioned credits.

---

## Section 8 — OpenRouter — evidence matrix and assessment

### 8.1 Provider facts

- OpenRouter is a router/proxy, not a single model provider. It forwards inputs to underlying model providers.
- OpenRouter itself states it does not use inputs or outputs for model training.
- Underlying model providers have different policies; some retain and train. OpenRouter labels endpoints with three data-policy tiers: ZDR, Safety Retention, and Retention and Training.
- If OpenRouter cannot establish or ascertain a provider's policy, it conservatively assumes the endpoint both retains and trains.
- ZDR can be enforced per account, per model group, per guardrail or per request (`provider.zdr: true`).
- A CSAM-screening exception can retain flagged content even under ZDR.
- Google models served through Vertex may use Safety Retention, retaining flagged prompts for up to 90 days.
- Free models exist with low limits: 50 requests/day, or 1,000/day after purchasing at least 10 credits.
- OpenRouter passes through underlying pricing and charges a credit-purchase fee.

### 8.2 Eight-check matrix

| Check | Requirement | Evidence | Source | Published / last updated | Accessed | Quality | Verdict | Explanation |
|---|---|---|---|---|---|---|---|---|
| 1 | Provider approved | Default `AI_APPROVED_PROVIDERS=cloudflare`; OpenRouter is not approved | `backend/app/core/config.py` | Repository state | 2026-12-01 | Repository | **Fail** | Approval is a policy fact. |
| 2 | Model registered | No OpenRouter row exists; a single row cannot identify the underlying provider | `backend/app/ai/models.py` | Repository state | 2026-12-01 | Repository | **Fail** | No model is registered. |
| 3 | Data class approved | No row, therefore no `resume_pii` approval | `backend/app/ai/models.py` | Repository state | 2026-12-01 | Repository | **Fail** | No data-class approval. |
| 4 | Retention documented | OpenRouter does not log prompts/completions by default; endpoint policy varies across ZDR, Safety Retention and Retention and Training. | https://openrouter.ai/privacy; https://openrouter.ai/docs/guides/features/zdr | Privacy policy last updated 2026-08-31; ZDR doc undated | 2026-12-01 | High / Medium | **Unknown as a single provider** | OpenRouter's own retention is documented, but the destination endpoint's retention is not fixed. The gate needs one answer per registry row. |
| 5 | Training known and allowed | OpenRouter does not train on inputs/outputs; some underlying model providers may. | https://openrouter.ai/privacy; https://openrouter.ai/docs/guides/features/zdr | Privacy policy 2026-08-31; ZDR doc undated | 2026-12-01 | High / Medium | **Fail as a single provider** | The training answer depends on the endpoint actually chosen. It is not a property of "OpenRouter" alone. |
| 6 | Free-tier eligibility holds | Free models exist at 50 requests/day, or 1,000/day with at least 10 purchased credits. | https://openrouter.ai/docs/faq; https://openrouter.ai/docs/guides/routing/model-variants/free | Undated official pages | 2026-12-01 | Medium | **Pass (existence)** | A free path exists, but its upstream policy is the unresolved question. |
| 7 | JSON output documented | OpenAI-compatible API; structured outputs depend on the selected model/endpoint. | https://openrouter.ai/docs/faq | Undated official page | 2026-12-01 | Medium | **Pass (endpoint-dependent)** | The proxy supports the shape; the model must support the schema. |
| 8 | Context known and ≥ 8,000 | Context is per model/endpoint and is exposed in the models API. | https://openrouter.ai/docs/faq | Undated official page | 2026-12-01 | Medium | **Pass (endpoint-dependent)** | Known per endpoint, not per proxy. |

### 8.3 Technical and account-tier notes

| Area | Finding |
|---|---|
| Auth | Bearer API key. |
| Request/response | OpenAI-compatible `/responses`, `/chat/completions` and `/completions`. |
| JSON | Structured outputs depend on the selected model. |
| Context | Per model/endpoint. |
| Timeouts / retries | Credit limits, budget limits and rate limits are separate. Free-model caps are low. |
| Usage metadata | Token counts and cost are returned. |
| Error taxonomy | OpenAI-compatible errors plus OpenRouter metadata (`error.metadata.limit_source`). An adapter would need mapping. |
| Account scope | Rate limits are global per account/key, not per model. |
| Architectural mismatch | The registry's `ModelSpec` has one `provider` and one `model_id`. OpenRouter's privacy answer is a property of the **underlying endpoint**, not the proxy. Approving "OpenRouter" would approve an unknown set of downstream providers. |
| ZDR caveat | Even with `zdr: true`, Safety Retention endpoints and the CSAM exception can retain content. "ZDR only" is stricter but excludes many models. |
| Per-model-group enforcement | ZDR is enforced per Anthropic, OpenAI, Google, SpaceXSI and "all other" groups. This is more granular than the current registry can express. |

### 8.4 OpenRouter verdict

**Blocked — fails privacy requirements as a single provider.**

OpenRouter cannot be treated as one destination. Its own policy is privacy-friendly, but the gate asks a question about the entity that receives the resume. With OpenRouter, that entity is whichever underlying provider the router selects, and those policies vary and can include training. The conservative fallback in OpenRouter's own docs (unknown policy = retains and trains) is the correct reading under the gate.

A future OpenRouter path would require a per-underlying-provider/model registry design, enforceable ZDR-only routing, and evidence for each endpoint actually reachable. That is a routing-model change, not a registry row, and was not designed or implemented in Stage 5.2.

---

## Section 9 — OpenAI — evidence matrix and assessment

### 9.1 Provider facts

- Since 2023-03-01, API data is not used to train or improve OpenAI models unless the customer explicitly opts in.
- Abuse-monitoring logs are generated by default and retained for up to 30 days, unless longer retention is legally required or reasonably necessary to protect services or third parties.
- Zero Data Retention and Modified Abuse Monitoring exclude customer content from abuse logs, but require prior OpenAI approval and acceptance of additional requirements.
- `/v1/chat/completions` and `/v1/responses` are ZDR-eligible subject to limitations; `store` is treated as `false` when ZDR is enabled.
- The rate-limit guide lists a "Free" usage tier with a $100/month usage limit for allowed geographies, but OpenAI has historically required prepaid credits for API access and does not document a permanent no-cost API allowance comparable to Cloudflare or Gemini.
- Structured outputs are documented.
- Pricing is model-specific; example: `gpt-6.2-astra` $8 input / $40 output per 1M; `gpt-6-luna` $0.10 / $0.50 per 1M.

### 9.2 Eight-check matrix

| Check | Requirement | Evidence | Source | Published / last updated | Accessed | Quality | Verdict | Explanation |
|---|---|---|---|---|---|---|---|---|
| 1 | Provider approved | Default `AI_APPROVED_PROVIDERS=cloudflare`; OpenAI is not approved | `backend/app/core/config.py` | Repository state | 2026-12-01 | Repository | **Fail** | Approval is a policy fact. |
| 2 | Model registered | No OpenAI row exists | `backend/app/ai/models.py` | Repository state | 2026-12-01 | Repository | **Fail** | No model is registered. |
| 3 | Data class approved | No row, therefore no `resume_pii` approval | `backend/app/ai/models.py` | Repository state | 2026-12-01 | Repository | **Fail** | No data-class approval. |
| 4 | Retention documented | Abuse-monitoring logs up to 30 days by default; ZDR/Modified Abuse Monitoring available after approval. | https://platform.openai.com/docs/guides/your-data | Undated official page; policy date 2023-03-01 | 2026-12-01 | High / Medium | **Pass** | Retention is documented, but the default is 30-day abuse logging. ZDR is not automatic. |
| 5 | Training known and allowed | API data not used for training since 2023-03-01 unless explicitly opted in. | https://platform.openai.com/docs/guides/your-data | Policy date 2023-03-01; page undated | 2026-12-01 | High | **Pass** | The default is no training. |
| 6 | Free-tier eligibility holds | A "Free" usage tier with a $100/month usage limit is listed; no permanent no-cost API allowance is documented. | https://platform.openai.com/docs/guides/rate-limits | Undated official page | 2026-12-01 | Medium / Low | **Fail / Unknown** | Under `AI_FREE_ONLY=true`, an undocumented permanent free allowance cannot be relied on. The "Free" tier is a usage cap, not evidence of a sustainable free API. |
| 7 | JSON output documented | Structured outputs with JSON Schema are documented. | https://platform.openai.com/docs/guides/structured-outputs | Undated official page | 2026-12-01 | Medium | **Pass** | Structured output is documented. |
| 8 | Context known and ≥ 8,000 | Context is model-specific and documented. | https://platform.openai.com/docs/pricing | Undated official page | 2026-12-01 | Medium | **Pass (model-specific)** | A model must be chosen and its context recorded. |

### 9.3 Technical and account-tier notes

| Area | Finding |
|---|---|
| Auth | Bearer API key; organisation/project headers optional. |
| Request/response | `/v1/responses` and `/v1/chat/completions`; OpenAI-compatible shape. |
| JSON | Structured outputs with JSON Schema documented. |
| Context | Model-specific. |
| Timeouts / retries | 429 for rate limits, 503 for model overload; `Retry-After` may be present. SDK retries can nest with application retries and must be disabled or accounted for. |
| Usage metadata | Token usage is returned. |
| Error taxonomy | Distinct `rate_limit_error`, `insufficient_quota`, `server_is_overloaded` and auth/permission errors. An adapter would need explicit mapping, including "do not retry quota/billing errors". |
| Account scope | Rate limits are organisation- and project-level. |
| Account tier | ZDR and Modified Abuse Monitoring require prior approval and additional requirements. The default is 30-day abuse logging. |
| Free tier | The "Free" usage tier is a spending cap; it is not evidence of a no-cost API. Do not treat it as `free_tier=True` without an explicit official statement. |
| Privacy verdict vs price | OpenAI passes checks 4 and 5. It fails check 6 under the current policy. That is a policy constraint, not a finding that OpenAI's privacy terms are bad. |

### 9.4 OpenAI verdict

**Blocked — fails privacy requirements under the current policy.**

OpenAI's default training position is strong and its retention is documented. The blockers are check 6 (no documented permanent free tier) and the lack of approval/registry. ZDR is available but gated behind a separate approval, so the default state is 30-day abuse logging, which passes check 4 but is not zero retention.

If `AI_FREE_ONLY` were relaxed, OpenAI would move to **Conditional** pending ZDR or Modified Abuse Monitoring approval, a dated registry row, an adapter, and a privacy-notice update.

---

## Section 10 — Consolidated provider comparison

Only the four permitted labels are used.

| Provider | Consolidated status | Deciding checks | Summary |
|---|---|---|---|
| **Cloudflare Workers AI** | **Approved for implementation** | All eight pass for the verified `llama-3.3-70b-instruct-fp8-fast` row | Already the approved primary; JSON Mode is documented but not schema-guaranteed, and the shared validator handles that. |
| **Google Gemini** | **Blocked — fails privacy requirements** | Fails 1, 3, 5. Free tier trains; paid tier is not free. | Free-tier prompts/responses improve Google products and may be human-reviewed. Paid would pass training/retention but fails free-only. Vertex AI is required for enterprise ZDR. |
| **Groq** | **Conditional — additional evidence required** | Passes 2, 4, 5, 6, 7, 8; fails 1, 3 as policy facts. | Closest candidate. Training is now contractually prohibited; retention and ZDR are documented; JSON and context pass. Registry is stale (`training_unknown`) and no adapter exists. Free-tier ZDR/DPA should be confirmed. |
| **xAI / Grok** | **Blocked — fails privacy requirements** | Fails 1, 2, 3, 6. | Paid enterprise path is privacy-strong (no training, 30-day deletion, DPA), but there is no documented permanent free tier; free credits are conditioned on training permission. |
| **OpenRouter** | **Blocked — fails privacy requirements** | Fails 1, 2, 3; 4 and 5 are Unknown as a single provider. | A proxy, not one destination. Underlying providers vary; some train. The registry cannot express per-endpoint privacy facts. |
| **OpenAI** | **Blocked — fails privacy requirements** | Fails 1, 2, 3, 6. Passes 4, 5, 7, 8. | Default no-training and documented 30-day abuse logs. No documented permanent free tier; ZDR requires prior approval. |

**Bottom line:** no new provider is approved by this assessment. Cloudflare remains the only approved and implemented provider. Groq is the only provider that could become approvable without changing the privacy policy, and only after its registry evidence and free-tier/ZDR/DPA facts are completed.

---

## Section 11 — Technical compatibility with the Stage 5.1 routing and adapter contract

The adapter contract is deliberately narrow: one `analyze(request) -> AnalysisOutput` call, one HTTP request per attempt, retries owned by `app.ai.retry`, typed errors from `app.ai.base`, and a shared validator that never trusts the provider's JSON.

### 11.1 Contract summary

| Contract element | Current rule |
|---|---|
| Adapter surface | `AnalysisProvider.analyze(request)` returns `AnalysisOutput`. |
| HTTP | `httpx.Client` with `settings.ai_timeout_seconds`; network/timeout errors become typed errors. |
| Budget | `(len(resume) + len(jd)) // 4 + 512` tokens; must fit `context_tokens - 4096`. |
| JSON | Provider returns text; shared validator parses and validates against the Pydantic output model. No repair by default (`MAX_REPAIRS = 0`). |
| Errors | `ProviderAuthFailed`, `ProviderPermissionDenied`, `ProviderEntitlementDenied`, `ProviderInvalidModel`, `ProviderRateLimited`, `ProviderQuotaExhausted`, `ProviderTimeout`, `ProviderNetworkError`, `ProviderUnavailable`, `ProviderBlocked`, `ProviderInvalidOutput`, `ProviderJsonParseError`, `ProviderUnsupportedCapability`. |
| Retry | `app.ai.retry` owns per-provider attempts and admission. Adapters do not retry. |
| Health | Provider/model keyed; a transient failure may open the breaker; rate limits, quota, invalid output and blocked content do not. |
| Quota | `scope` is `model` or `account`; admission is observational, not a reservation. |

### 11.2 Per-provider compatibility

| Provider | Auth | Endpoint shape | JSON | Context | Error mapping effort | `Retry-After` | Usage metadata | Health/quota fit |
|---|---|---|---|---|---|---|---|---|
| Cloudflare (reference) | Bearer token + account id | Native `/ai/run`; `result.response` | JSON Mode (`json_object`), validator-enforced | 24k registered | Already implemented | Parsed | Token usage in body | Implemented |
| Gemini | API key | Interactions API (current) or legacy `generateContent` | JSON Schema documented | 1M-class | Existing adapter is coarse (429/5xx → unavailable) | Gemini returns 429; parse header | Token usage | Adapter exists but is stale and gate-denied |
| Groq | Bearer key | OpenAI-compatible `/openai/v1` | JSON Schema documented | 131,072 | Medium: document error table exists; still map quota vs rate limit | `retry-after` on 429; `x-ratelimit-*` | Token usage + rate headers | New adapter needed; `scope="account"` more honest than `model` |
| xAI / Grok | Bearer key | OpenAI-compatible Responses/chat | JSON Schema documented | 500k–1M | Medium | Rate-limit headers / 429 | Token usage | New adapter needed; `scope="account"` |
| OpenRouter | Bearer key | OpenAI-compatible proxy | Model-dependent | Model-dependent | Medium plus proxy metadata | 429; credit/budget/rate limits separate | Token usage + cost | New adapter plus per-endpoint registry design |
| OpenAI | Bearer key | `/v1/responses`, `/v1/chat/completions` | JSON Schema documented | Model-specific | Medium: distinct `insufficient_quota`, `slow_down`, `server_is_overloaded` | `Retry-After` on 429/503 | Token usage | New adapter needed; `scope="account"` |

### 11.3 Compatibility conclusions

- **Groq** is the most straightforward second adapter: OpenAI-compatible, documented JSON Schema, 131k context, documented error codes and rate-limit headers.
- **xAI / OpenAI** are also technically straightforward OpenAI-shaped integrations, but their privacy/price status blocks them.
- **Gemini** has an adapter, but it is not compatible with the current documentation: it uses the legacy `generateContent` endpoint and `responseMimeType` without a schema, and it maps 429 to `ProviderUnavailable`. It should not be treated as a ready fallback.
- **OpenRouter** is technically easy and architecturally wrong for the current gate: one `ModelSpec` cannot represent the downstream provider that actually receives the data.

No adapter, registry or routing change was made. The table is an assessment of effort, not an implementation.

---

## Section 12 — Pricing, quota, rate limits and operational behaviour (kept distinct from privacy)

Prices and limits change. This section records what the official pages said on 2026-12-01 and is **not** a privacy finding. A provider is not more private because it is cheap, and not less private because it is expensive.

### 12.1 Pricing snapshot

| Provider | Free path | Paid example | Notes |
|---|---|---|---|
| **Cloudflare Workers AI** | Documented free daily allocation | Usage-based | Reference provider; see `docs/STAGE2_AI_PROVIDER_RESEARCH.md` for the previously verified pricing. |
| **Gemini** | Free tier for eligible models, content used to improve products | `gemini-3.5-flash-lite`: $0.30 input / $2.50 output per 1M | Paid tier does not train. Batch/Flex/Priority variants differ. |
| **Groq** | Free tier; exact limits in console | `openai/gpt-oss-120b`: $0.33 input / $0.71 output per 1M; `gpt-oss-20b`: $0.17 / $0.36 | Developer plan is the published reference; free-tier limits are lower. |
| **xAI / Grok** | No documented permanent free tier; free credits may require training permission | `grok-4.7`: $2 / $6 per 1M, 500k context; `grok-4.3`: $1.25 / $2.50 per 1M, 1M context | Long-context tier doubles rates at ≥200k prompt tokens. |
| **OpenRouter** | Free models: 50 requests/day, or 1,000/day after ≥10 credits purchased | Pass-through provider pricing plus a credit-purchase fee (5.5%, $0.80 minimum) | A proxy, not a model provider. |
| **OpenAI** | "Free" usage tier listed with a $100/month cap; no documented permanent no-cost API allowance | `gpt-6.2-astra`: $8 / $40 per 1M; `gpt-6-luna`: $0.10 / $0.50 per 1M | Usage tiers Build/Launch/Grow unlock by credit purchases. |

### 12.2 Quota and rate-limit behaviour

| Provider | Limit dimensions | Exhaustion signal | Retry signal | Notes |
|---|---|---|---|---|
| Cloudflare | Account/plan daily allowance | Documented error codes | Existing adapter parses `Retry-After` | Implemented. |
| Gemini | RPM, input TPM, RPD per project | 429 on any dimension; RPD resets midnight Pacific | 429; parse header | Per project, not per key. |
| Groq | RPM, RPD, TPM, TPD, ITPM/OTPM per organisation | 429 | `retry-after` on 429; `x-ratelimit-*` always included | Cached tokens do not count. |
| xAI | RPS and TPM per team; tier by cumulative spend | 429 | Rate-limit headers | Tier 0 default; tiers unlock automatically. |
| OpenRouter | Credit limits, budget limits, rate limits | 429 with `error.metadata.limit_source` | 429; `X-RateLimit-*` | Free-model caps are per account; extra keys do not raise them. |
| OpenAI | RPM, RPD, TPM, TPD, IPM; org/project | 429 for rate limit; `insufficient_quota`/billing errors require action | `Retry-After` on 429; also 503 `server_is_overloaded` | Do not retry quota/billing errors. |

### 12.3 What pricing does not decide

- A free tier does not make a provider privacy-eligible. Gemini's free tier is free and fails check 5.
- A paid tier does not make a provider eligible under `AI_FREE_ONLY=true`. Gemini's paid tier is privacy-stronger but fails check 6.
- A cheap paid model does not justify relaxing the policy. That is a product decision, not a routing decision.
- OpenRouter's free models are cheap and do not make the underlying provider's training policy known.

---

## Section 13 — Stage 5.1 routing fit, required changes, recommendations and limitations

### 13.1 Fit with Stage 5.1

The Stage 5.1 routing engine already supports a second provider **if** the provider can be expressed as one registry row with verified facts and one adapter. It does not need a routing change for Groq, xAI or OpenAI in principle:

- `build_decision()` enumerates `AI_PROVIDER_ORDER`, applies `denial_reasons()`, then health/quota filters.
- `route_and_run_chain()` rebuilds the decision before every slot and never relaxes privacy.
- `retry.py` owns per-provider retries and admission.
- `classify_failover()` already distinguishes quota, rate limit, auth, permission, timeout, unavailable, invalid output, invalid model and capability failures.
- The breaker is per provider/model; rate limits, quota and invalid output do not trip it.

What the engine does **not** support:

1. **A proxy with per-endpoint privacy.** OpenRouter's privacy answer belongs to the downstream endpoint, not the `provider` string. One `ModelSpec` cannot carry it.
2. **Account-level quota for a provider whose limits are org-wide.** Groq, xAI, OpenAI and OpenRouter all enforce org/team/account limits. The registry's `scope` field can express `account`, but the current Groq rows say `model`. That is a data correction, not a router change.
3. **A free-tier privacy answer that changes with billing.** Gemini's training answer flips between unpaid and paid. The registry has one row per model, so it cannot represent "free = trains, paid = does not" without a policy decision about which tier is being approved.
4. **A provider whose free tier is not permanent.** xAI and OpenAI do not document a permanent free API tier. `free_tier=True` would be a fabrication, not a routing choice.

### 13.2 Required changes, if a provider is ever approved

These are listed for planning only. **None was implemented in Stage 5.2.**

**Groq (the only near-term candidate):**

1. Update the Groq registry rows: `trains_on_content=False`, cite the 2026-06-22 Services Agreement §4.2, add a new `privacy_verified_on` date, and change the note that says training is undocumented.
2. Confirm in the Groq console that ZDR is enabled for the account, resolve the "All customers" (Your Data page) vs "Eligible Customers" (Services Agreement §4.2) wording for that account, confirm the free tier is covered by the Services Agreement/DPA, and record the exact free-tier limits.
3. Confirm `openai/gpt-oss-120b` (or 20b) supports the required JSON Schema on the free tier.
4. Add a Groq adapter using `httpx`, one request per `analyze()`, explicit 429 quota-vs-rate-limit mapping, `Retry-After` parsing, and the shared validator.
5. Set `scope="account"` if the limits are org-wide.
6. Add Groq to `AI_APPROVED_PROVIDERS` and `AI_PROVIDER_ORDER`, update the privacy notice, and add the adapter to `providers.py`.
7. Add tests for privacy gating, error mapping, free-tier denial and failover.

**Gemini:**

- No change while `AI_FREE_ONLY=true`.
- If paid is ever allowed: new decision, billing-enabled Cloud Project, Vertex AI if ZDR is required, `store=false`, no grounding, a refreshed Interactions-API adapter, and a new registry row.
- The existing `gemini.py` adapter should not be treated as production-ready; it is legacy and gate-denied.

**xAI / OpenAI:**

- No change under the current policy. Both fail check 6.
- If paid is ever allowed: dated registry row, DPA review, adapter, explicit refusal of training-conditioned credits (xAI) or ZDR/Modified Abuse Monitoring approval (OpenAI).

**OpenRouter:**

- No change. A per-underlying-provider registry design would be required; do not add a single "openrouter" row.

**Routing engine:**

- No change is required to add a second single-provider candidate.
- A per-endpoint privacy model for aggregators would be a separate design and is not proposed here.

### 13.3 Recommendations

1. **Keep Cloudflare as the only approved provider.** It is the only row that passes all eight checks and has an implemented adapter.
2. **Do not enable Gemini.** The free tier fails training; the paid tier is a policy change.
3. **Treat Groq as Conditional, not approved.** Complete the registry and free-tier/ZDR/DPA evidence first.
4. **Leave xAI, OpenRouter and OpenAI blocked.** Their technical integration is plausible; their current privacy/price status is not.
5. **Do not relax `AI_FREE_ONLY` as a side effect of provider research.** Any relaxation is a product/privacy decision with its own review.
6. **Do not represent any provider as approved, implemented or production-tested** until the registry, adapter, approval and privacy notice all exist.
7. **Keep pricing out of the privacy decision.** Use it only for cost planning after a provider is eligible.

### 13.4 Limitations of this assessment

- All research used official pages on 2026-12-01; no live provider call, credential, console inspection or DPA negotiation was performed.
- Some official pages are undated or marketing-oriented; those are marked Medium or Low.
- Free-tier limits and console settings are account-specific and were not verified against a real Groq, xAI, OpenRouter or OpenAI account.
- The Groq Services Agreement and DPA were read for the training clause; a full legal review of the DPA, SCCs and free-tier applicability was not performed.
- The xAI Enterprise FAQ is dated 2025-02-25 while the Enterprise Terms are dated 2026-10-27; the newer Terms were treated as authoritative for the contract, but a clause-by-clause review was not performed.
- OpenRouter's per-endpoint policies were not enumerated; the assessment is about the proxy as a single registry entry.
- OpenAI's "Free" usage tier is ambiguous; it was not treated as a permanent no-cost API allowance.
- This document is not legal advice.
- No provider was approved, implemented, enabled, deployed or production-tested as a result of this work.

### 13.5 Stage 5.3 gate

Stage 5.3 implementation should not begin for any provider until:

1. the consolidated status is **Approved for implementation**, not Conditional or Blocked;
2. the registry row carries dated, official evidence for all eight checks;
3. the adapter contract, error mapping and `Retry-After` handling are specified;
4. the free-tier, account-scope and ZDR facts are confirmed for the actual account;
5. approval, configuration and privacy-notice changes are explicitly authorised.

Today, only Cloudflare satisfies condition 1.

---

## Appendix A — Source register

| # | Source | URL | Date | Used for |
|---|---|---|---|---|
| 1 | Gemini API Additional Terms | https://ai.google.dev/gemini-api/terms | Effective 2026-03-23 | Paid vs unpaid data use; training; retention |
| 2 | Gemini ZDR | https://ai.google.dev/gemini-api/docs/zdr | Undated | ZDR, Interactions API state, grounding, caching |
| 3 | Gemini pricing | https://ai.google.dev/gemini-api/docs/pricing | Undated | Free vs paid; training column; prices |
| 4 | Gemini rate limits | https://ai.google.dev/gemini-api/docs/rate-limits | Undated | RPM/TPM/RPD; resets |
| 5 | Gemini structured outputs | https://ai.google.dev/gemini-api/docs/structured-output | Undated | JSON Schema support |
| 6 | Groq Your Data | https://console.groq.com/docs/your-data | Undated | Retention, ZDR, data location |
| 7 | Groq Services Agreement | https://console.groq.com/docs/legal/services-agreement | Last modified 2026-06-22 | §4.2 training prohibition; ZDR wording |
| 7a | Groq website Terms of Use | https://groq.com/terms-of-service | Effective 2025-10-15 | Confirms the website terms exclude Cloud Services |
| 8 | Groq privacy policy | https://groq.com/privacy-policy | Effective 2025-11-12 | Scope of policy; Customer Data excluded |
| 9 | Groq models | https://console.groq.com/docs/models | Undated | Context, prices, Developer-plan limits |
| 10 | Groq rate limits | https://console.groq.com/docs/rate-limits | Undated | Headers, 429, retry-after |
| 11 | Groq structured outputs | https://console.groq.com/docs/structured-outputs | Undated | JSON Schema |
| 12 | Groq errors | https://console.groq.com/docs/errors | Undated | Error codes |
| 13 | xAI Enterprise Terms | https://x.ai/legal/terms-of-service-enterprise | Last updated 2026-10-27 | Contractual terms |
| 14 | xAI Enterprise FAQ | https://x.ai/legal/faq-enterprise | Last updated 2025-02-25 | Training, retention, DPA, free credits |
| 15 | xAI models | https://docs.x.ai/docs/models | Undated | Context and pricing |
| 16 | xAI rate limits | https://docs.x.ai/docs/rate-limits | Undated | RPS/TPM, tiers |
| 17 | xAI structured outputs | https://docs.x.ai/docs/guides/structured-outputs | Undated | JSON Schema |
| 18 | OpenRouter privacy policy | https://openrouter.ai/privacy | Last updated 2026-08-31 | Proxy policy; upstream variance |
| 19 | OpenRouter ZDR | https://openrouter.ai/docs/guides/features/zdr | Undated | ZDR tiers, Safety Retention, CSAM |
| 20 | OpenRouter FAQ | https://openrouter.ai/docs/faq | Undated | Free models, pricing, auth |
| 21 | OpenRouter limits | https://openrouter.ai/docs/api-reference/limits | Undated | Credit/budget/rate limits |
| 22 | OpenRouter free variant | https://openrouter.ai/docs/guides/routing/model-variants/free | Undated | `:free` behaviour |
| 23 | OpenAI data controls | https://platform.openai.com/docs/guides/your-data | Undated; policy from 2023-03-01 | Training, retention, ZDR |
| 24 | OpenAI rate limits | https://platform.openai.com/docs/guides/rate-limits | Undated | Tiers, headers, retry guidance |
| 25 | OpenAI pricing | https://platform.openai.com/docs/pricing | Undated | Prices |
| 26 | OpenAI structured outputs | https://platform.openai.com/docs/guides/structured-outputs | Undated | JSON Schema |
| 27 | Cloudflare pricing | https://developers.cloudflare.com/workers-ai/platform/pricing/ | Undated | Reference free allocation |

---

## Appendix B — One-page decision record

| Question | Answer |
|---|---|
| Can a new provider be approved today? | No. |
| Which provider is approved? | Cloudflare only. |
| Which provider is closest? | Groq — Conditional, pending registry/free-tier/ZDR/DPA evidence and an adapter. |
| Does Gemini pass under free-only? | No. Free tier trains; paid tier is not free. |
| Does xAI pass under free-only? | No. No documented permanent free tier; free credits may require training permission. |
| Does OpenAI pass under free-only? | No. No documented permanent free tier; ZDR requires approval. |
| Can OpenRouter be approved as one provider? | No. It is a proxy; downstream policies vary. |
| Was any code changed? | No. |
| Was any provider enabled? | No. |
| Was any provider called? | No. |
| What is the next step? | Review this assessment; if Groq is pursued, complete its registry and free-tier/ZDR/DPA evidence before any Stage 5.3 adapter work. |

---

*End of Stage 5.2 assessment. Researched and verified on 2026-12-01. Not approved, not implemented, not production-tested.*
