# Stage 5.6 — Groq Evidence Adjudication and Dated Privacy Decision

**Assessment date: 2026-12-02.** Public contract text re-read on 2026-12-02; the remaining Groq
documentation pages were read on 2026-12-01 (Stage 5.4) and were not re-fetched for this milestone.

**Decision: CONDITIONAL — MORE EVIDENCE REQUIRED.**

No new account-specific evidence was supplied during Stage 5.6. Groq remains disabled, unapproved,
and ineligible through the normal routing path.

Provenance labels used in every table below:

| Label | Meaning |
|---|---|
| **Repo** | Read from the code or configuration in this working tree. |
| **Public docs** | Official Groq page or contract read on the date shown. |
| **Account** | Confirmed inside the Groq account that owns the key. |
| **Mock** | Proven with a scripted HTTP transport; no provider call. |
| **Live** | A real request to Groq observed. |
| **Production** | Observed in a deployed environment. |

Nothing in this document is Account, Live, or Production evidence.

---

## 1. Executive decision

Groq is **CONDITIONAL — MORE EVIDENCE REQUIRED**. It is not approved for resume PII, it is not in
`AI_APPROVED_PROVIDERS`, it is not in `AI_PROVIDER_ORDER`, `AI_GROQ_ENABLED` is `false`, and the
privacy registry rows still carry no `resume_pii` and no `privacy_verified_on`.

The provider-side facts are now stable and favourable: contractual training prohibition, documented
retention, a documented DPA that covers API Inputs and Outputs including sensitive personal data,
JSON Schema output, a 131,072-token context, and a free tier. What is missing is not a Groq policy
fact. It is the state of a specific account — plan, contracting entity, acceptance record, ZDR
enablement — and a human decision to approve resume processing.

A successful API call would not change that, and none was attempted.

## 2. Assessment date

- Assessment date: **2026-12-02**.
- Services Agreement re-read 2026-12-02: "Last Modified: June 22, 2026" — unchanged from Stage 5.4.
- DPA re-read 2026-12-02: "Effective: October 15, 2025" — unchanged.
- `your-data`, `rate-limits`, `errors`, `models`, `structured-outputs`, `api-reference`: read
  2026-12-01 (Stage 5.4), not re-read today.
- No evidence date is claimed for any account fact, because none was supplied.

## 3. Current repository state

All of the following is **Repo** evidence, inspected directly rather than quoted from earlier reports.

| Fact | Value |
|---|---|
| Gate file | `backend/app/ai/privacy.py`, eight checks, `MIN_CONTEXT_TOKENS = 8_000` |
| Gate semantics | Unknown is denial; approval list alone cannot approve a model (`privacy.py` docstring, lines 14–15) |
| Groq registry rows | `openai/gpt-oss-120b`, `openai/gpt-oss-20b` |
| Groq `free_tier` / `json_output` / `context_tokens` | `True` / `True` / `131_072` |
| Groq `trains_on_content` | `False` |
| Groq `capability_verified_on` | `2026-12-01` |
| Groq `privacy_verified_on` | `None` |
| Groq `approved_data_classes` | empty — no `resume_pii` |
| `ModelSpec.privacy_approved` for Groq | `False` |
| `ai_approved_providers` | `"cloudflare"` |
| `ai_provider_chain` | `["cloudflare"]` |
| `ai_free_only` | `True` |
| `ai_groq_enabled` | `False` |

Runtime confirmation (read-only, no provider call):

```
approved_providers= ['cloudflare']
denials= ('not_approved', 'data_class_not_approved', 'privacy_unverified')
privacy_approved= False  resume_pii_in_classes= False  verified_on= None
```

## 4. Evidence reviewed

| Source | Date | Used for | Type |
|---|---|---|---|
| `backend/app/ai/privacy.py` | current tree | Eight checks, fail-closed order | Repo |
| `backend/app/ai/models.py` | current tree | Registry rows, approval fields | Repo |
| `backend/app/ai/providers.py` | current tree | Provider → model mapping, chain order | Repo |
| `backend/app/ai/groq.py` | current tree | Adapter contract, quota inference caveat | Repo |
| `backend/app/core/config.py` | current tree | Defaults for enablement, allowlist, order, free-only | Repo |
| `docs/STAGE5_2`…`STAGE5_5` | — | Prior findings and open items | Repo (historical) |
| `docs/DECISIONS.md` | current tree | No ADR approves Groq | Repo |
| Groq Services Agreement | 2026-06-22, re-read 2026-12-02 | Retention, ZDR wording, training, entity/jurisdiction table, termination deletion, liability cap | Public docs |
| Groq DPA | 2025-10-15, re-read 2026-12-02 | Processor scope, sensitive data, subprocessors, transfers, deletion, security measures | Public docs |
| Groq Your Data / Rate Limits / Errors / Models / Structured Outputs / API Reference | 2026-12-01 | Retention default, plan limits, error semantics, model capabilities | Public docs |
| Test suite results | 2026-12-01 (Stage 5.5) | Mock-level behaviour of adapter and harness | Mock |

No account-specific artefact (console screenshot, plan record, acceptance receipt, support reply,
subprocessor acknowledgement) exists in the repository or was supplied in conversation.

## 5. Account-specific evidence received

**No new account-specific evidence was supplied during Stage 5.6.**

| # | Item | Received | Status |
|---|---|---|---|
| 1 | Account plan (Free / Developer / Enterprise) | No | UNVERIFIED |
| 2 | Organization ID and contracting entity | No | UNVERIFIED |
| 3 | Country / applicable jurisdiction | No | UNVERIFIED |
| 4 | Services Agreement version accepted + date | No | UNVERIFIED |
| 5 | DPA applicability + acceptance record | No | UNVERIFIED |
| 6 | ZDR availability for this account | No | UNVERIFIED |
| 7 | ZDR enabled state | No | UNVERIFIED |
| 8 | ZDR covers `/openai/v1/chat/completions` | No | UNVERIFIED |
| 9 | Model RPM / RPD / TPM / TPD for `openai/gpt-oss-120b` | No | UNVERIFIED |
| 10 | Key's project permission to call the model | No | UNVERIFIED |
| 11 | Subprocessor review / objection decision | No | UNVERIFIED |
| 12 | Written Groq answer on "Eligible Customers" | No | UNVERIFIED |

No password, API key, token, or secret was requested or received.

## 6. Account-specific evidence missing (and why it blocks)

- **Plan and limits** determine whether free-tier use is viable at all. The public free-plan figures
  (30 RPM, 1K RPD, 8K TPM, 200K TPD) are a planning input, not a statement about this account.
- **Contracting entity and jurisdiction** change the governing law and the transfer mechanism.
  The Services Agreement maps domicile to entity: Americas/Asia/Oceania → Groq LLC (California law,
  Santa Clara courts); EMEA excluding KSA → Groq UK Limited (England and Wales); KSA → Groq Limited.
  A CareerOS deployment serving Indian candidates therefore contracts with Groq LLC, with data
  processed in the United States under the DPA's SCCs. India's DPDP Act is not named in the DPA's
  list of Data Protection Laws, which is written as "including, without limitation".
- **Acceptance record** is the only proof the current DPA applies. The DPA says electronic acceptance
  of the Services Agreement constitutes the DPA signature, and §3.5.b treats continued use after a
  posted update as acceptance — which means the account is very likely bound, but "very likely" is
  not a dated fact.
- **ZDR state** decides whether the default 30-day reliability/abuse logging is removed. The docs
  say all customers may enable it; §4.2 says "Eligible Customers". That contradiction is unresolved.
- **Subprocessor review** is a 15-day objection right that expires silently if never exercised.

None of these can be closed by reading another public page.

## 7. Eight-check privacy adjudication

Gate: `backend/app/ai/privacy.py`. Requirements unchanged; the gate was not edited.

| # | Check | Requirement | Evidence | Evidence type | Verdict | Reason | Next action |
|---|---|---|---|---|---|---|---|
| 1 | Provider approved | `groq in ai_approved_provider_set` | `ai_approved_providers="cloudflare"`; runtime set `{'cloudflare'}` | Repo | **FAIL** | CareerOS has not approved Groq. This is a policy fact, not evidence that Groq breaches its own policy. | Deliberate approval decision after items 3 and the §5 account facts close. |
| 2 | Model registered | `get_model("groq", configured_model)` returns a row | Rows for `openai/gpt-oss-120b` and `openai/gpt-oss-20b` | Repo | **PASS** | Registry covers the configured model. | None. |
| 3 | Resume data class + privacy date | `resume_pii` in `approved_data_classes` and `privacy_verified_on` set | Both absent; `privacy_approved=False` | Repo | **FAIL** | No dated privacy sign-off for resume PII exists. | Only after §5 evidence is captured and adjudicated. |
| 4 | Retention documented | `retention` non-empty and not `unknown` | Registry: "inference not retained by default; <=30d abuse/reliability logs; ZDR available"; Your Data page and §4.2 agree | Repo + Public docs | **PASS** | Retention is documented at provider level. | Confirm the account's *effective* retention (ZDR on/off) — tracked separately, not a gate input. |
| 5 | Training known and allowed | `trains_on_content is False` | §4.2: "Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or other models, unless explicitly granted permission or instructed by Customer" — re-read 2026-12-02 | Public docs | **PASS** | Binding prohibition, no free-tier carve-out found. | None. |
| 6 | Free-tier eligibility | `free_tier is True` under `AI_FREE_ONLY` | Registry `free_tier=True`; free plan documented | Repo + Public docs | **PASS** | A free tier exists. | Capacity is a separate constraint (see §9). |
| 7 | Structured JSON output | `json_output is True` | Registry `json_output=True`; JSON Schema mode documented for this model | Repo + Public docs | **PASS** | Schema-constrained output is documented. | None; adapter keeps best-effort mode for the optional `evidence` field. |
| 8 | Context ≥ 8,000 | `context_tokens >= 8_000` | 131,072 | Repo + Public docs | **PASS** | Well above the minimum. | None. |

**5 PASS, 3 FAIL.** All three FAILs are repository policy state. None is a failed Groq requirement.

Separately, four *account-level* conditions are **UNVERIFIED** and are not gate inputs: ZDR
eligibility/enablement, plan and limits, acceptance record, subprocessor review. They gate the
approval decision, not the code path.

## 8. Contractual and privacy risks

All items are Public docs unless stated.

| Risk | Severity | Detail |
|---|---|---|
| "Eligible Customers" undefined | Medium | §4.2 defines the ZDR control this way and never defines the term. Docs say "all customers". Unresolved. |
| Default 30-day reliability/abuse logs | Medium | Applies unless ZDR is enabled; enablement is account-specific. |
| US processing for non-EEA/UK/KSA customers | Medium | Groq LLC contracting party; DPA §8.1 permits transfers to the US and other countries behind SCCs. India DPDP is not named. |
| DPA deletion window up to 180 days | Medium | §10 of the DPA. Longer than the Services Agreement's 30-day termination deletion (§11.5); the DPA takes precedence for Personal Data. |
| Free-service liability cap $5,000 | Low | §14.2; §15.3(c) excludes indemnity for free services. |
| No "no human review" guarantee | Medium | §4.2 limits access to service delivery, customer instruction, law, reliability, and AUP compliance. Absence of a broader statement is not a guarantee. |
| Sensitive/special-category resume content | Medium/High | DPA Annex I.B expressly contemplates sensitive data in Inputs/Outputs. That is permission, not a substitute for CareerOS's lawful basis and minimisation. |
| Beta Services excluded from DPA/BAA | Low | §3.6. `openai/gpt-oss-120b` is a Production model, so it is outside this carve-out today; a future preview model would not be. |
| Consumer-use restriction | Low | Agreement is "not for consumer use"; a business/organization account is required. |
| Continued-use acceptance | Low | §3.5.b: material updates take effect 30 days after posting and continued use accepts them. The account may bind itself to future terms without a click. |
| Third-party model provider | Low | §4.1 allows sharing usage information that "does not include Customer Data" with the model developer. No evidence of content sharing. |

## 9. Free-tier constraints

Public docs (2026-12-01) and the model page:

| Constraint | Value | Consequence |
|---|---|---|
| Requests per minute | 30 | Fine for single analyses. |
| Requests per day | 1,000 | Fine for early use. |
| Tokens per minute | 8,000 | A long resume plus a 4,096-token output reservation can consume most of a minute in one call. |
| Tokens per day | 200,000 | Roughly a few dozen full analyses per day at realistic sizes. |
| Max completion | 65,536 | Not the binding constraint. |
| Context | 131,072 | Not the binding constraint. |

The adapter fails fast when `retry-after` exceeds `AI_RETRY_MAX_DELAY_SECONDS` (default 10s), so
TPM pressure surfaces as a controlled failure rather than a long sleep. This is a capacity
limitation, not a privacy one. Exact limits for the account remain UNVERIFIED.

## 10. Model and API compatibility findings

Public docs, 2026-12-01, unchanged today:

- `openai/gpt-oss-120b` is a **Production** model — not subject to the preview deprecation policy
  and not a Beta Service under §3.6.
- JSON Object Mode and JSON Schema Mode are both supported; strict mode requires all fields
  required and `additionalProperties: false`, which does not fit `AnalysisOutput.evidence:
  str | None`. The adapter keeps `strict: false` plus the shared Pydantic validator, and a schema
  mismatch returns HTTP 400, which the adapter maps to a terminal error.
- `max_completion_tokens` is the supported field; `max_tokens` is deprecated.
- Error semantics: 400/401/403/404/413/422/424/429/498/499/5xx. There is **no documented
  quota-exhausted status**. The adapter's `ProviderQuotaExhausted` is an inference from
  `x-ratelimit-remaining-requests: 0` plus a parseable `x-ratelimit-reset-requests`; a bare 429 is
  `ProviderRateLimited`. `remaining-tokens` is TPM and never triggers exhaustion.
- These are documentation facts, not observations of this account. **Mock**-verified behaviour is
  in §14; nothing is Live-verified.

## 11. Formal Groq decision

**CONDITIONAL — MORE EVIDENCE REQUIRED.** Unchanged from Stages 5.4 and 5.5.

Why not APPROVED FOR IMPLEMENTATION:

- checks 1 and 3 fail by policy and registry state;
- all twelve account facts in §5 are UNVERIFIED;
- the contract term the ZDR control depends on is undefined;
- no dated human decision exists to process resume PII through Groq.

Why not BLOCKED:

- no evidence shows a failed privacy requirement;
- training is contractually prohibited;
- retention is documented and a ZDR control exists;
- the DPA covers API Inputs and Outputs including sensitive personal data;
- structured output and context comfortably satisfy the gate;
- a free tier exists.

The distinction is evidential, not optimistic. Gemini is BLOCKED because its free tier trains.
Groq is CONDITIONAL because the open questions are about one account's controls and one human
decision.

`docs/DECISIONS.md` was not modified: no architectural decision was taken.

## 12. Conditions required for reconsideration

All must hold before a dated approval is recorded.

1. Plan, organization, contracting entity, and jurisdiction recorded with a date.
2. Services Agreement version and DPA version recorded as accepted, with the acceptance date.
3. ZDR availability confirmed for the account; if available, enabled, with confirmation captured;
   coverage of `/openai/v1/chat/completions` confirmed.
4. If "Eligible Customers" cannot be resolved from the console, a written Groq support answer.
5. Subprocessor list reviewed and any objection decided inside the 15-day window.
6. Model limits and the key's model permission recorded.
7. CareerOS's own lawful basis, candidate notice, retention statement, and special-category
   minimisation decided — a controller obligation, independent of Groq.
8. Optionally, the Stage 5.5 synthetic harness run once (Live-verified synthetic at most).
9. A dated registry decision setting `resume_pii` and `privacy_verified_on`.
10. A separate, explicit activation step for `AI_APPROVED_PROVIDERS` and `AI_PROVIDER_ORDER`.

Steps 9 and 10 must stay separate: recording an approval is not the same act as routing traffic to
Groq.

## 13. Required user actions

1. Sign in to the account that owns the key at `https://console.groq.com`.
2. Settings → Billing/Plans: record plan, organization ID, country.
3. Confirm the contracting entity against the Services Agreement table (Groq LLC / Groq UK Limited
   / Groq Limited / Groq Public Sector) and whether an offline agreement exists.
4. Confirm or complete acceptance of the current Services Agreement (2026-06-22) and DPA
   (2025-10-15); archive both for the account's jurisdiction.
5. Settings → Data Controls: record ZDR state; enable it if available and capture the confirmation.
6. Settings → Limits: record RPM / RPD / TPM / TPD for `openai/gpt-oss-120b`.
7. Settings → Projects/Model Permissions: confirm the key's project may call the model.
8. If ZDR wording matters, ask Groq support in writing whether "Eligible Customers" includes the
   plan and whether ZDR covers `/openai/v1/chat/completions`; keep the reply.
9. Review `https://trust.groq.com/subprocessors`; note the 15-day objection window.
10. Write the CareerOS notice and lawful-basis analysis for a US processor, including
    special-category minimisation.
11. Only then make the dated approval decision. Until then keep Groq disabled and unapproved.

Do not paste the API key, passwords, or tokens into chat, documents, or commits.

## 14. Rollback considerations

No application code changed in this stage, so there is nothing to revert but the new document.

If a future stage records an approval:

1. Remove `resume_pii` from `approved_data_classes` and set `privacy_verified_on=None`; the gate
   denies Groq immediately with no code change.
2. Remove `groq` from `AI_APPROVED_PROVIDERS` and `AI_PROVIDER_ORDER`; restart the backend.
3. Set `AI_GROQ_ENABLED=false` and remove `GROQ_API_KEY`.
4. If a key may have leaked, revoke it in the console; never reuse it.
5. No database cleanup: Groq has never processed a CareerOS resume. Only provider-keyed
   health/quota rows would exist, and only if it had been called.

## 15. Explicit limitations

- No account evidence was supplied; every account fact in §5 is UNVERIFIED.
- No live Groq request was made in this stage or any prior stage. No status code, header value,
  token count, or latency has been observed from Groq.
- No production deployment was inspected.
- No legal review was performed. The DPA's sufficiency for India, and for special-category resume
  content, is an open legal question, not a settled fact.
- The Services Agreement and DPA were re-read 2026-12-02; the other Groq documentation pages are
  quoted from 2026-12-01 and may have changed.
- `docs/STAGE5_2` and `docs/STAGE5_3` contain two statements superseded by later evidence; see §16
  rather than editing those historical reports.

## 16. Documentation consistency findings

Two dated clarifications. Both historical documents are left untouched; this section supersedes
the specific statements.

1. **Free-tier limits (Stage 5.2 → Stage 5.4).** Stage 5.2 records that the published rate-limit
   table reflects the Developer plan and that free-tier limits are "visible in the console".
   Stage 5.4 found a public free-plan table (30 RPM / 1K RPD / 8K TPM / 200K TPD). Clarification
   dated 2026-12-02: public free-plan figures exist and should be used for planning; the account's
   actual limits still require console confirmation.
2. **Denial reasons (Stage 5.3 → runtime).** Stage 5.3 states Groq is denied by
   `privacy_unverified` and `data_class_not_approved`. The runtime denial set with current defaults
   is `('not_approved', 'data_class_not_approved', 'privacy_unverified')` — provider approval also
   fails. Clarification dated 2026-12-02: three reasons apply, and the Stage 5.3 statement is
   incomplete rather than wrong in substance, because Stage 5.3 was describing the registry.

No contradiction was found between Stages 5.4, 5.5 and this document on decision status, test
counts (449 → 454 with five new harness tests), or configuration defaults.
